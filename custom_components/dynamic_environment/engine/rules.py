"""Rule interpreter for the ``when``/``then``/``release`` DSL (plan §9).

Grammar (YAML, German keywords):

.. code-block:: yaml

    - id: anti_glare
      domain: shading
      scope: area            # area | house
      when:
        sun.elevation: [10, 45]          # range [min, max] inclusive
        weather.state: [sunny, partlycloudy]  # set membership
        area.lux: { above: shade_lux_min }  # bound reference (bare word)
        house.mode: !not [Manual]             # negated set
        or:                                  # disjunction of conditions
          - area.occupied: true
          - area.occupied_for_min: { above: eco_delay_min }
      then: { position: 40, reason: anti_glare }
      release:
        when: [{ sun.elevation: { below: 10 } }, { area.occupied: false }]
        return: open

Semantics: condition maps AND; a two-number list is the inclusive range
``[min, max]``, any other list is set membership; ``!not`` negates a matcher;
later rules in file order override earlier ones (decisions D-2026-09);
``release.when`` ORs its entries. Comparison ops: ``above``,
``at_least``, ``below``, ``at_most``, ``between``, ``equals``,
``not_equals``. Comparison operands may be numbers or bare bound names resolved
per area by the caller.

No Home Assistant imports here (decisions D-2026-07).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

import yaml

from ..const import ALL_DOMAINS

#: Sentinel returned by :class:`FactSource` for facts that do not exist.
MISSING = object()

SCOPES = ("area", "house")
COMPARISON_OPS = (
    "above",
    "at_least",
    "below",
    "at_most",
    "between",
    "equals",
    "not_equals",
)


class RuleError(ValueError):
    """A ruleset is malformed. Carries the source for the error message."""


# ---------------------------------------------------------------------------
# AST
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Not:
    """Negation of a matcher (the ``!not`` tag)."""

    matcher: Any


@dataclass(frozen=True, slots=True)
class Comparison:
    """Numeric/string comparison with an optional bound reference."""

    op: str
    operand: Any  # number, [lo, hi] or bound name (str)
    bound_name: str | None = None


@dataclass(frozen=True, slots=True)
class Condition:
    """One ``when`` condition: AND over items, plus ``any_of``."""

    tests: tuple[tuple[str, Any], ...]  # (fact path, matcher)
    any_of: tuple[Condition, ...] = ()


@dataclass(frozen=True, slots=True)
class Release:
    """Release behavior (plan §9): OR over ``when``, then ``return`` token."""

    when: tuple[Condition, ...]
    return_to: str


@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    domain: str
    scope: str
    when: Condition
    then: dict[str, Any]
    release: Release | None
    source: str

    def matches(self, facts: FactSource) -> bool:
        return self.when.evaluate(facts)


# ---------------------------------------------------------------------------
# Fact access
# ---------------------------------------------------------------------------
class FactSource(Protocol):
    """Anything that can resolve a fact path to a value (or ``MISSING``)."""

    def fact(self, path: str) -> Any: ...

    def bound(self, name: str) -> float | None: ...


@dataclass(slots=True)
class DictFacts:
    """Reference :class:`FactSource` over a flat mapping + bound mapping.

    Bare names try ``name`` → ``area.<name>`` → ``house.<name>`` so rules
    can say ``occupied_for_min`` instead of ``area.occupied_for_min``.
    """

    facts: dict[str, Any]
    bounds: dict[str, float]

    def fact(self, path: str) -> Any:
        if path in self.facts:
            return self.facts[path]
        for prefix in ("area.", "house."):
            if path.startswith(prefix):
                bare = path[len(prefix) :]
                if bare in self.facts:
                    return self.facts[bare]
            elif prefix + path in self.facts:
                return self.facts[prefix + path]
        return MISSING

    def bound(self, name: str) -> float | None:
        return self.bounds.get(name)


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------
def _to_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _resolve_operand(op: Comparison, facts: FactSource) -> Any:
    if op.bound_name is not None:
        resolved = facts.bound(op.bound_name)
        if resolved is None:
            raise RuleError(f"unknown bound reference '{op.bound_name}'")
        return resolved
    return op.operand


def _test_matcher(path: str, matcher: Any, facts: FactSource) -> bool:
    if isinstance(matcher, Not):
        return not _test_matcher(path, matcher.matcher, facts)

    actual = facts.fact(path)
    if actual is MISSING:
        return False  # an unknown fact never satisfies a condition

    if isinstance(matcher, Comparison):
        operand = _resolve_operand(matcher, facts)
        if matcher.op == "between":
            lo, hi = operand
            num, lo_n, hi_n = _to_number(actual), _to_number(lo), _to_number(hi)
            return None not in (num, lo_n, hi_n) and lo_n <= num <= hi_n
        if matcher.op in ("equals", "not_equals"):
            equal = actual == operand or _to_number(actual) == _to_number(operand)
            return equal if matcher.op == "equals" else not equal
        num, op_num = _to_number(actual), _to_number(operand)
        if num is None or op_num is None:
            return False
        return {
            "above": lambda: num > op_num,
            "at_least": lambda: num >= op_num,
            "below": lambda: num < op_num,
            "at_most": lambda: num <= op_num,
        }[matcher.op]()

    if isinstance(matcher, list):
        return any(actual == item or _same_number(actual, item) for item in matcher)

    if isinstance(matcher, dict):  # compiled matchers never keep raw dicts
        raise RuleError(f"{path}: unexpected mapping matcher")

    return actual == matcher or _same_number(actual, matcher)


def _same_number(actual: Any, expected: Any) -> bool:
    a, b = _to_number(actual), _to_number(expected)
    return a is not None and b is not None and a == b


def _evaluate_condition(cond: Condition, facts: FactSource) -> bool:
    for path, matcher in cond.tests:
        if not _test_matcher(path, matcher, facts):
            return False
    return not cond.any_of or any(o.evaluate(facts) for o in cond.any_of)


Condition.evaluate = _evaluate_condition  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# Compilation
# ---------------------------------------------------------------------------
def _compile_matcher(value: Any, path: str) -> Any:
    if isinstance(value, Not):
        return Not(_compile_matcher(value.matcher, path))
    if isinstance(value, dict):
        unknown = set(value) - set(COMPARISON_OPS)
        if unknown or not value:
            raise RuleError(f"{path}: comparison keys must be one of {COMPARISON_OPS}")
        if len(value) > 1:
            raise RuleError(f"{path}: only one comparison key allowed")
        op, operand = next(iter(value.items()))
        bound_name = None
        if isinstance(operand, str) and _to_number(operand) is None:
            if op == "between":
                raise RuleError(f"{path}: 'between' needs [lo, hi]")
            bound_name = operand
        elif op == "between" and (not isinstance(operand, list) or len(operand) != 2):
            raise RuleError(f"{path}: 'between' needs [lo, hi]")
        return Comparison(op=op, operand=operand, bound_name=bound_name)
    if isinstance(value, list):
        if len(value) == 2 and all(_to_number(item) is not None for item in value):
            # PLAN §9: a two-number list is the inclusive range [min, max].
            return Comparison(op="between", operand=[float(v) for v in value])
        return [
            _compile_matcher(item, path) if isinstance(item, dict | Not) else item
            for item in value
        ]
    return value


def _compile_condition(raw: Any, *, where: str) -> Condition:
    if not isinstance(raw, dict):
        raise RuleError(f"{where}: condition must be a mapping")
    tests: list[tuple[str, Any]] = []
    any_of: list[Condition] = []
    for key, value in raw.items():
        if key == "or":
            entries = value if isinstance(value, list) else [value]
            any_of.extend(
                _compile_condition(entry, where=f"{where}.any_of") for entry in entries
            )
        elif key == "and":
            entries = value if isinstance(value, list) else [value]
            for entry in entries:  # splice nested AND conditions
                sub = _compile_condition(entry, where=f"{where}.all_of")
                tests.extend(sub.tests)
                any_of.extend(sub.any_of)
        else:
            tests.append((key, _compile_matcher(value, f"{where}.{key}")))
    return Condition(tests=tuple(tests), any_of=tuple(any_of))


def _compile_release(raw: Any, *, where: str) -> Release:
    if not isinstance(raw, dict) or "return" not in raw:
        raise RuleError(f"{where}: release needs 'return'")
    entries = raw.get("when", [])
    if isinstance(entries, dict):
        entries = [entries]
    return Release(
        when=tuple(
            _compile_condition(entry, where=f"{where}.release") for entry in entries
        ),
        return_to=str(raw["return"]),
    )


def compile_rule(raw: Any, *, source: str, index: int) -> Rule:
    """Validate and compile one mapping from a ruleset file."""
    where = f"{source}:rule[{index}]"
    if not isinstance(raw, dict):
        raise RuleError(f"{where}: rule must be a mapping")
    missing = {"id", "domain", "scope", "when", "then"} - set(raw)
    if missing:
        raise RuleError(f"{where}: missing keys {sorted(missing)}")
    rule_id, domain, scope = str(raw["id"]), str(raw["domain"]), str(raw["scope"])
    where = f"{source}:{rule_id}"
    if domain not in ALL_DOMAINS:
        raise RuleError(f"{where}: unknown domain '{domain}'")
    if scope not in SCOPES:
        raise RuleError(f"{where}: scope must be one of {SCOPES}")
    if not isinstance(raw["then"], dict):
        raise RuleError(f"{where}: 'then' must be a mapping")
    # YAML 1.1 parses bare ``on:``/``off:`` keys as booleans — spell them back
    # so domain code can rely on the string keys (D-2026-20 follow-up).
    then = {
        ("on" if key is True else "off" if key is False else key): value
        for key, value in raw["then"].items()
    }
    release = None
    if "release" in raw:
        release = _compile_release(raw["release"], where=where)
    return Rule(
        id=rule_id,
        domain=domain,
        scope=scope,
        when=_compile_condition(raw["when"], where=where),
        then=then,
        release=release,
        source=source,
    )


class _Loader(yaml.SafeLoader):
    """SafeLoader plus the ``!not`` tag."""


def _not_constructor(loader: yaml.SafeLoader, node: yaml.Node) -> Not:
    """Construct ``!not <scalar|sequence|mapping>`` without re-dispatching."""
    if isinstance(node, yaml.SequenceNode):
        return Not(loader.construct_sequence(node))
    if isinstance(node, yaml.MappingNode):
        return Not(loader.construct_mapping(node))
    return Not(loader.construct_scalar(node))


_Loader.add_constructor("!not", _not_constructor)


def load_rules(text: str, *, source: str = "<string>") -> list[Rule]:
    """Parse and compile one ruleset document (a list of rules)."""
    try:
        raw = yaml.load(text, Loader=_Loader)  # _Loader derives from SafeLoader
    except yaml.YAMLError as err:
        raise RuleError(f"{source}: YAML error: {err}") from err
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise RuleError(f"{source}: top level must be a list of rules")
    return [compile_rule(item, source=source, index=i) for i, item in enumerate(raw)]
