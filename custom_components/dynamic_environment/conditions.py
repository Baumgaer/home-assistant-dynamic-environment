"""Condition stacks — the full condition tree of an automation (D-2026-111).

A condition node is one dictionary, nested freely through the group
blocks:

``{"and": [nodes]}`` / ``{"or": [nodes]}`` / ``{"not": [nodes]}``
    the group blocks, nestable without limit.

``{"entity": e, "is": "on" | ["on", "off"], "for_min": int}``
    the entity reports one of the states — for at least ``for_min``
    minutes continuously, when given.

``{"entity": e, "attribute": a?, "op": op, "value": v}``
    the entity's state (or one attribute of it) compared against a
    number or a word; ``op`` is one of ``== != < <= > >=``. Numbers
    compare as numbers, everything else as words.

``{"scope": s, "is": "closed" | [...], "match": "all" | "any",
"for_min": int}``
    a whole corner of the house asked at once: ``s`` is
    ``{"kind": "area" | "floor" | "device" | "label", "id": id,
    "domains": [d]?, "device_class": [c]?}`` — everything the entity
    registries attribute to that area, floor, device or label,
    narrowed by domain and device class when given. ``match`` decides
    whether every entity must report the state ("are all the blinds
    down?") or at least one ("is any light on?"). An unreadable entity
    never counts as reporting, so an empty corner answers *no* to
    both; whoever evaluates hands a resolver that maps the scope to
    entity ids — without one the leaf cannot answer and says *no*.

``{"time": {"from": "22:00", "to": "06:00", "days": [0, 6]}}``
    the clock stands inside the window (wrapping midnight), on one of
    the days (Monday is 0) — each part optional, days alone is a day
    condition, the window alone a time condition.

The legacy sleep-gate row ``{"entity": e, "state": "playing",
"for_min": 5}`` loads as sugar for the state leaf and is stored in the
new shape from the first save on.

``evaluate`` answers for one node; a *gate list* is an OR — any node
that holds lets the gate bite. Conditions with ``for_min`` keep their
clock across ticks in a caller-owned dict: the evaluator stamps when
a leaf first matched and only lets it hold once the stretch passed;
whoever evaluates keeps the dict and hands back the matched set, so
the clocks of leaves that stopped matching start fresh next time.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import voluptuous as vol

from .engine.timeutil import in_window, minutes_of, parse_hhmm

#: the comparisons a numeric leaf knows
OPS = ("==", "!=", "<", "<=", ">", ">=")
#: the group blocks the editor offers as building blocks
GROUPS = ("and", "or", "not")
#: every state the unknown/unavailable world may answer — never a match
_UNREADABLE = ("unknown", "unavailable")

_HHMM = vol.Match(r"^([01]?\d|2[0-3]):[0-5]\d$")


def _bad(node: Any, why: str) -> vol.Invalid:
    return vol.Invalid(f"condition {node!r}: {why}")


def validate_condition(node: Any) -> dict:
    """Validate one condition node (and its children) and return it.

    The legacy ``state`` key is normalised to ``is`` on the way, so
    every stored config speaks exactly one shape afterwards.
    """
    if not isinstance(node, dict) or not node:
        raise _bad(node, "a condition object is required")
    keys = set(node)
    groups = keys & set(GROUPS)
    if len(groups) > 1:
        raise _bad(node, "only one group block per node")
    if groups:
        group = groups.pop()
        if keys - {group}:
            raise _bad(node, f"{group} takes only its child list")
        children = node[group]
        if not isinstance(children, list) or not children:
            raise _bad(node, f"{group} needs at least one condition")
        for child in children:
            validate_condition(child)
        return node
    if "time" in keys:
        if keys - {"time"}:
            raise _bad(node, "time takes only its window")
        window = node["time"]
        if not isinstance(window, dict) or not window:
            raise _bad(node, "time needs from/to/days")
        extra = set(window) - {"from", "to", "days"}
        if extra:
            raise _bad(node, f"unknown time part {extra.pop()!r}")
        for part in ("from", "to"):
            if part in window and window[part] is not None:
                _HHMM(window[part])
        days = window.get("days") or []
        if not isinstance(days, list) or any(
            not isinstance(d, int) or not 0 <= d <= 6 for d in days
        ):
            raise _bad(node, "days must be weekday numbers 0..6")
        return node
    if "scope" in keys:
        # the scope leaf — a whole corner of the house asked at once
        if keys - {"scope", "is", "match", "for_min"}:
            raise _bad(node, "scope takes is, match and for_min only")
        scope = node["scope"]
        if not isinstance(scope, dict) or not scope:
            raise _bad(node, "scope needs kind and id")
        extra = set(scope) - {"kind", "id", "domains", "device_class"}
        if extra:
            raise _bad(node, f"unknown scope part {extra.pop()!r}")
        if scope.get("kind") not in ("area", "floor", "device", "label"):
            raise _bad(node, "scope kind must be area, floor, device or label")
        if not isinstance(scope.get("id"), str) or not scope["id"]:
            raise _bad(node, "scope needs an id")
        for part in ("domains", "device_class"):
            words = scope.get(part)
            if words is not None and (
                not isinstance(words, list)
                or not words
                or not all(isinstance(w, str) and w for w in words)
            ):
                raise _bad(node, f"scope {part} must be a list of words")
        wanted = node.get("is")
        if isinstance(wanted, str):
            node["is"] = wanted = [w.strip() for w in wanted.split(",") if w.strip()]
        if (
            not isinstance(wanted, list)
            or not wanted
            or not all(isinstance(w, str) for w in wanted)
        ):
            raise _bad(node, "a scope asks for states as words")
        match = node.get("match", "all")
        if match not in ("any", "all"):
            raise _bad(node, "match must be any or all")
        node["match"] = match
        for_min = node.get("for_min", 0) or 0
        if not isinstance(for_min, int) or not 0 <= for_min <= 720:
            raise _bad(node, "for_min must be 0..720")
        node["for_min"] = for_min
        return node
    if "entity" not in keys:
        raise _bad(node, "entity, time or a group block is required")
    _entity = vol.Any(vol.Match(r"^[a-z_][a-z0-9_]*\.[a-z0-9_]+$"), vol.In([""]))
    _entity(node["entity"])
    if "is" in keys or "state" in keys:
        # the state leaf — also the legacy gate row's shape
        if "is" not in node:
            node["is"] = node.pop("state")
            keys.discard("state")
            keys.add("is")
        extra = keys - {"entity", "is", "for_min"}
        if extra:
            raise _bad(node, f"unknown state part {extra.pop()!r}")
        wanted = node["is"]
        if isinstance(wanted, str):
            node["is"] = wanted = [w.strip() for w in wanted.split(",") if w.strip()]
        if not isinstance(wanted, list) or not all(isinstance(w, str) for w in wanted):
            raise _bad(node, "is wants states as words or a list of words")
        for_min = node.get("for_min", 0) or 0
        if not isinstance(for_min, int) or not 0 <= for_min <= 720:
            raise _bad(node, "for_min must be 0..720")
        node["for_min"] = for_min
        return node
    # the numeric leaf
    extra = keys - {"entity", "attribute", "op", "value"}
    if extra:
        raise _bad(node, f"unknown comparison part {extra.pop()!r}")
    if "op" not in keys or "value" not in keys:
        raise _bad(node, "op and value are required for a comparison")
    if node["op"] not in OPS:
        raise _bad(node, f"op must be one of {', '.join(OPS)}")
    if not isinstance(node["value"], (int, float, str)) or isinstance(
        node["value"], bool
    ):
        raise _bad(node, "value must be a number or a word")
    if "attribute" in keys and not isinstance(node["attribute"], str):
        raise _bad(node, "attribute must be a word")
    return node


def validate_condition_list(nodes: Any) -> list[dict]:
    """Validate a gate list and return it."""
    if not isinstance(nodes, list):
        raise vol.Invalid("a condition list is required")
    return [validate_condition(node) for node in nodes]


def _as_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _compare(op: str, left: Any, right: Any) -> bool:
    ln, rn = _as_number(left), _as_number(right)
    if op in ("==", "!="):
        # equality reads two numbers as numbers, everything else as words
        if ln is not None and rn is not None:
            return ln == rn if op == "==" else ln != rn
        left_s, right_s = str(left), str(right)
        return left_s == right_s if op == "==" else left_s != right_s
    # an order needs two numbers — a word never wins it
    if ln is None or rn is None:
        return False
    return {
        "<": ln < rn,
        "<=": ln <= rn,
        ">": ln > rn,
        ">=": ln >= rn,
    }[op]


def evaluate(
    node: dict,
    states: Any,
    now: datetime,
    clocks: dict[str, datetime] | None,
    matched: set[str],
    path: str = "$",
    resolver: Any = None,
) -> bool:
    """Does this condition hold right now?

    ``clocks`` and ``matched`` implement the ``for_min`` stretch (the
    D-2026-44 doctrine): every leaf that matches reports its ``path``
    into ``matched``; whoever drives the evaluation prunes ``clocks``
    to those paths afterwards, so a leaf that stopped matching loses
    its clock and a leaf that keeps matching matures into holding.
    Every branch is evaluated — short-circuiting would freeze the
    clocks of the branches that did not speak. With ``clocks`` None
    the check is a one-shot: a ``for_min`` leaf reads the entity's own
    report of how long the state has stood instead of a register
    (D-2026-111 — the moment a mode script is asked whether it may
    fire). ``resolver`` maps a scope leaf's scope to entity ids;
    without it a scope leaf cannot answer and says no.
    """
    keys = set(node)
    if "and" in keys:
        # every child is evaluated even when one has already said no —
        # short-circuiting would freeze the for-min clocks of the rest
        said = [
            evaluate(child, states, now, clocks, matched, f"{path}.and[{i}]", resolver)
            for i, child in enumerate(node["and"])
        ]
        return all(said)
    if "or" in keys:
        said = [
            evaluate(child, states, now, clocks, matched, f"{path}.or[{i}]", resolver)
            for i, child in enumerate(node["or"])
        ]
        return any(said)
    if "not" in keys:
        # holds while none of the children hold (the automation's not)
        said = [
            evaluate(child, states, now, clocks, matched, f"{path}.not[{i}]", resolver)
            for i, child in enumerate(node["not"])
        ]
        return not any(said)
    if "time" in keys:
        window = node["time"]
        days = window.get("days") or []
        if days and now.weekday() not in days:
            return False
        start, end = window.get("from"), window.get("to")
        if start and end:
            return in_window(minutes_of(now), start, end)
        if start:
            return minutes_of(now) >= parse_hhmm(start)
        if end:
            return minutes_of(now) < parse_hhmm(end)
        return True
    if "scope" in keys:
        wanted = node["is"]
        if isinstance(wanted, str):
            wanted = [wanted]  # the validated shape is a list — be kind
        eids = resolver(node["scope"]) if resolver else []
        # an unreadable entity never counts as reporting; an empty
        # scope holds nothing to answer with, so it says no either way
        said = []
        for eid in eids:
            state = states.get(eid)
            said.append(
                state is not None
                and state.state not in _UNREADABLE
                and state.state in [w for w in wanted if w]
            )
        if said:
            holds = all(said) if node.get("match", "all") == "all" else any(said)
        else:
            holds = False
        if not holds:
            return False
        for_min = node.get("for_min") or 0
        if not for_min:
            return True
        if clocks is None:
            return True  # one-shot: the group reports no clock of its own
        since = clocks.setdefault(path, now)
        matched.add(path)
        return now - since >= timedelta(minutes=for_min)
    state = states.get(node["entity"])
    if "is" in node:
        if state is None or state.state in _UNREADABLE:
            return False
        wanted = node["is"]
        if isinstance(wanted, str):
            wanted = [wanted]  # the validated shape is a list — be kind
        if state.state not in [w for w in wanted if w]:
            return False
        for_min = node.get("for_min") or 0
        if not for_min:
            return True
        since = state.last_changed if clocks is None else clocks.setdefault(path, now)
        if clocks is not None:
            matched.add(path)
        return now - since >= timedelta(minutes=for_min)
    if state is None or state.state in _UNREADABLE:
        return False
    attribute = node.get("attribute")
    left = state.attributes.get(attribute) if attribute else state.state
    if left is None or isinstance(left, (list, dict)):
        return False
    return _compare(node["op"], left, node["value"])
