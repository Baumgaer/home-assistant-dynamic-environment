"""Rule interpreter for the ``when``/``then``/``aufhebung`` DSL (plan §9).

Grammar (YAML, German keywords):

.. code-block:: yaml

    - id: blendfrei
      domain: beschattung
      scope: flaeche            # flaeche | haus
      when:
        sonne.elevation: [10, 45]          # range [min, max] inclusive
        wetter.zustand: [sunny, partlycloudy]  # set membership
        flaeche.lux: { ueber: blend_lux_min }  # bound reference (bare word)
        haus.modus: !not [Manuell]             # negated set
        oder:                                  # disjunction of conditions
          - flaeche.belegt: true
          - flaeche.belegt_seit_min: { ueber: eco_verzug_min }
      then: { position: 40, grund: blendfrei }
      aufhebung:
        wenn: [{ sonne.elevation: { unter: 10 } }, { flaeche.belegt: false }]
        zurueck: offen

Semantics: condition maps AND; a two-number list is the inclusive range
``[min, max]``, any other list is set membership; ``!not`` negates a matcher;
later rules in file order override earlier ones (decisions D-2026-09);
``aufhebung.wenn`` ORs its entries. Comparison ops: ``ueber``,
``ueber_gleich``, ``unter``, ``unter_gleich``, ``zwischen``, ``gleich``,
``ungleich``. Comparison operands may be numbers or bare bound names resolved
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

SCOPES = ("flaeche", "haus")
VERGLEICHS_OPS = (
    "ueber",
    "ueber_gleich",
    "unter",
    "unter_gleich",
    "zwischen",
    "gleich",
    "ungleich",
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
class Vergleich:
    """Numeric/string comparison with an optional bound reference."""

    op: str
    operand: Any  # number, [lo, hi] or bound name (str)
    bound_name: str | None = None


@dataclass(frozen=True, slots=True)
class Bedingung:
    """One ``when``/``wenn`` condition: AND over items, plus ``oder``."""

    tests: tuple[tuple[str, Any], ...]  # (fact path, matcher)
    oder: tuple[Bedingung, ...] = ()


@dataclass(frozen=True, slots=True)
class Aufhebung:
    """Release behavior (plan §9): OR over ``wenn``, then ``zurueck`` token."""

    wenn: tuple[Bedingung, ...]
    zurueck: str


@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    domain: str
    scope: str
    when: Bedingung
    then: dict[str, Any]
    aufhebung: Aufhebung | None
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

    Bare names try ``name`` → ``flaeche.<name>`` → ``haus.<name>`` so rules
    can say ``belegt_seit_min`` instead of ``flaeche.belegt_seit_min``.
    """

    facts: dict[str, Any]
    bounds: dict[str, float]

    def fact(self, path: str) -> Any:
        if path in self.facts:
            return self.facts[path]
        for prefix in ("flaeche.", "haus."):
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


def _resolve_operand(op: Vergleich, facts: FactSource) -> Any:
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

    if isinstance(matcher, Vergleich):
        operand = _resolve_operand(matcher, facts)
        if matcher.op == "zwischen":
            lo, hi = operand
            num, lo_n, hi_n = _to_number(actual), _to_number(lo), _to_number(hi)
            return None not in (num, lo_n, hi_n) and lo_n <= num <= hi_n
        if matcher.op in ("gleich", "ungleich"):
            equal = actual == operand or _to_number(actual) == _to_number(operand)
            return equal if matcher.op == "gleich" else not equal
        num, op_num = _to_number(actual), _to_number(operand)
        if num is None or op_num is None:
            return False
        return {
            "ueber": lambda: num > op_num,
            "ueber_gleich": lambda: num >= op_num,
            "unter": lambda: num < op_num,
            "unter_gleich": lambda: num <= op_num,
        }[matcher.op]()

    if isinstance(matcher, list):
        return any(actual == item or _same_number(actual, item) for item in matcher)

    if isinstance(matcher, dict):  # compiled matchers never keep raw dicts
        raise RuleError(f"{path}: unexpected mapping matcher")

    return actual == matcher or _same_number(actual, matcher)


def _same_number(actual: Any, expected: Any) -> bool:
    a, b = _to_number(actual), _to_number(expected)
    return a is not None and b is not None and a == b


def _evaluate_bedingung(cond: Bedingung, facts: FactSource) -> bool:
    for path, matcher in cond.tests:
        if not _test_matcher(path, matcher, facts):
            return False
    return not cond.oder or any(o.evaluate(facts) for o in cond.oder)


Bedingung.evaluate = _evaluate_bedingung  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# Compilation
# ---------------------------------------------------------------------------
def _compile_matcher(value: Any, path: str) -> Any:
    if isinstance(value, Not):
        return Not(_compile_matcher(value.matcher, path))
    if isinstance(value, dict):
        unknown = set(value) - set(VERGLEICHS_OPS)
        if unknown or not value:
            raise RuleError(f"{path}: comparison keys must be one of {VERGLEICHS_OPS}")
        if len(value) > 1:
            raise RuleError(f"{path}: only one comparison key allowed")
        op, operand = next(iter(value.items()))
        bound_name = None
        if isinstance(operand, str) and _to_number(operand) is None:
            if op == "zwischen":
                raise RuleError(f"{path}: 'zwischen' needs [lo, hi]")
            bound_name = operand
        elif op == "zwischen" and (not isinstance(operand, list) or len(operand) != 2):
            raise RuleError(f"{path}: 'zwischen' needs [lo, hi]")
        return Vergleich(op=op, operand=operand, bound_name=bound_name)
    if isinstance(value, list):
        if len(value) == 2 and all(_to_number(item) is not None for item in value):
            # PLAN §9: a two-number list is the inclusive range [min, max].
            return Vergleich(op="zwischen", operand=[float(v) for v in value])
        return [
            _compile_matcher(item, path) if isinstance(item, dict | Not) else item
            for item in value
        ]
    return value


def _compile_condition(raw: Any, *, where: str) -> Bedingung:
    if not isinstance(raw, dict):
        raise RuleError(f"{where}: condition must be a mapping")
    tests: list[tuple[str, Any]] = []
    oder: list[Bedingung] = []
    for key, value in raw.items():
        if key == "oder":
            entries = value if isinstance(value, list) else [value]
            oder.extend(
                _compile_condition(entry, where=f"{where}.oder") for entry in entries
            )
        elif key == "und":
            entries = value if isinstance(value, list) else [value]
            for entry in entries:  # splice nested AND conditions
                sub = _compile_condition(entry, where=f"{where}.und")
                tests.extend(sub.tests)
                oder.extend(sub.oder)
        else:
            tests.append((key, _compile_matcher(value, f"{where}.{key}")))
    return Bedingung(tests=tuple(tests), oder=tuple(oder))


def _compile_aufhebung(raw: Any, *, where: str) -> Aufhebung:
    if not isinstance(raw, dict) or "zurueck" not in raw:
        raise RuleError(f"{where}: aufhebung needs 'zurueck'")
    wenn = raw.get("wenn", [])
    if isinstance(wenn, dict):
        wenn = [wenn]
    return Aufhebung(
        wenn=tuple(
            _compile_condition(entry, where=f"{where}.aufhebung") for entry in wenn
        ),
        zurueck=str(raw["zurueck"]),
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
    aufhebung = None
    if "aufhebung" in raw:
        aufhebung = _compile_aufhebung(raw["aufhebung"], where=where)
    return Rule(
        id=rule_id,
        domain=domain,
        scope=scope,
        when=_compile_condition(raw["when"], where=where),
        then=dict(raw["then"]),
        aufhebung=aufhebung,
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
