"""Rules runtime: loads shipped + user rulesets, evaluates them per tick and
tracks ``aufhebung`` activations (plan §9, decisions D-2026-09)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import Any

from .const import DATA_DIR, RULESETS_USER_DIR
from .engine.rules import DictFacts, Rule, RuleError, load_rules

_LOGGER = logging.getLogger(__name__)

#: intent key: (domain, scope key) where scope key is area id or "" for house
IntentKey = tuple[str, str]


@dataclass(frozen=True, slots=True)
class Intent:
    """One winning rule action for a (domain, scope)."""

    domain: str
    scope_key: str  # area id or "" (house)
    rule_id: str
    action: dict[str, Any]
    source: str


@dataclass(slots=True)
class _Activation:
    rule: Rule
    scope_key: str
    active_since: float


@dataclass(slots=True)
class RulesRuntime:
    """Holds compiled rules plus their current activations."""

    rules: list[Rule] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    _active: dict[tuple[str, str], _Activation] = field(default_factory=dict)

    # -- loading -------------------------------------------------------------
    def load(self, hass_config_dir: str | Path) -> None:
        """Load shipped rulesets, then user rulesets (user overrides)."""
        self.errors = []
        rules: list[Rule] = []
        sources: list[tuple[str, str]] = []
        try:
            pkg = files("custom_components.dynamic_environment") / "rulesets_hausintern"
            for item in sorted(pkg.iterdir(), key=lambda p: p.name):
                if item.suffix == ".yaml" and not item.name.startswith("."):
                    sources.append((f"hausintern/{item.name}", item.read_text("utf-8")))
        except (FileNotFoundError, OSError):  # pragma: no cover - packaging defect
            _LOGGER.warning("built-in rulesets not found")
        user_dir = Path(hass_config_dir) / DATA_DIR / RULESETS_USER_DIR
        if user_dir.is_dir():
            for path in sorted(user_dir.glob("*.yaml")):
                sources.append((f"nutzer/{path.name}", path.read_text("utf-8")))
        for source, text in sources:
            try:
                rules.extend(load_rules(text, source=source))
            except RuleError as err:
                # a broken user file must not take the whole engine down
                self.errors.append(str(err))
                _LOGGER.error("ruleset %s rejected: %s", source, err)
        self.rules = rules

    def by_domain(self, domain: str) -> list[Rule]:
        return [r for r in self.rules if r.domain == domain]

    # -- evaluation ------------------------------------------------------------
    def evaluate(
        self,
        *,
        now_min: float,
        scopes: dict[str, DictFacts],  # area id → facts; "" → house facts
        domain_enabled,  # callable (domain, area_id|"") -> bool
    ) -> tuple[dict[IntentKey, Intent], list[tuple[Rule, str, str]]]:
        """Evaluate all rules for the current tick.

        Returns ``(intents, releases)`` where releases are
        ``(rule, scope_key, zurueck)`` tuples for activations whose
        ``aufhebung.wenn`` fired. Rules with ``aufhebung`` hold their intent
        even after ``when`` stopped matching — until they are released
        (decisions D-2026-09).
        """
        intents: dict[IntentKey, Intent] = {}
        releases: list[tuple[Rule, str, str]] = []
        matched: set[tuple[str, str]] = set()

        for rule in self.rules:
            for scope_key, facts in scopes.items():
                if (scope_key == "") != (rule.scope == "haus"):
                    continue
                if not domain_enabled(rule.domain, scope_key):
                    continue
                if rule.matches(facts):
                    matched.add((rule.id, scope_key))
                    intents[(rule.domain, scope_key)] = Intent(
                        domain=rule.domain,
                        scope_key=scope_key,
                        rule_id=rule.id,
                        action=rule.then,
                        source=rule.source,
                    )

        # activations from previous ticks
        known_ids = {r.id for r in self.rules}
        for key, activation in list(self._active.items()):
            rule, scope_key = activation.rule, key[1]
            facts = scopes.get(scope_key)
            if key not in matched:
                release_now = (
                    bool(rule.aufhebung)
                    and facts is not None
                    and any(w.evaluate(facts) for w in rule.aufhebung.wenn)
                )
                if release_now:
                    releases.append((rule, scope_key, rule.aufhebung.zurueck))
                    del self._active[key]
                    continue
                if rule.aufhebung:
                    # hold the intent until released
                    intents.setdefault(
                        (rule.domain, scope_key),
                        Intent(
                            domain=rule.domain,
                            scope_key=scope_key,
                            rule_id=rule.id,
                            action=rule.then,
                            source=rule.source,
                        ),
                    )
                    continue
                del self._active[key]

        # fresh activations
        for rule_id, scope_key in matched:
            if (rule_id, scope_key) not in self._active:
                rule = next(r for r in self.rules if r.id == rule_id)
                self._active[(rule_id, scope_key)] = _Activation(
                    rule, scope_key, now_min
                )
        # activations of rules that disappeared on reload
        for key in [k for k in self._active if k[0] not in known_ids]:
            del self._active[key]
        return intents, releases
