"""Tests for the rule DSL: parsing, matchers, release, errors."""

import pytest

from custom_components.dynamic_environment.engine.rules import (
    DictFacts,
    RuleError,
    load_rules,
)

FACTS = {
    "sun.elevation": 23.0,
    "weather.state": "sunny",
    "area.lux": 3000.0,
    "area.occupied": True,
    "area.occupied_for_min": 45.0,
    "house.mode": "Auto",
}
BOUNDS = {"shade_lux_min": 2000.0, "eco_delay_min": 30.0}


def facts(**over):
    return DictFacts(facts={**FACTS, **over}, bounds=BOUNDS)


BLEND_RULE = """
- id: anti_glare
  domain: shading
  scope: area
  when:
    sun.elevation: [10, 45]
    weather.state: [sunny, partlycloudy]
    area.lux: { above: shade_lux_min }
    area.occupied: true
    house.mode: !not [Manual]
  then: { position: 40, reason: anti_glare }
  release:
    when: [{ sun.elevation: { below: 10 } }, { area.occupied: false }]
    return: open
"""


def test_plan_example_rule_matches_and_releases():
    (rule,) = load_rules(BLEND_RULE, source="t.yaml")
    assert rule.matches(facts())
    assert rule.then == {"position": 40, "reason": "anti_glare"}
    assert rule.release is not None
    assert rule.release.return_to == "open"
    # release when the sun is low OR nobody is there
    assert any(w.evaluate(facts(**{"sun.elevation": 5.0})) for w in rule.release.when)
    assert any(w.evaluate(facts(**{"area.occupied": False})) for w in rule.release.when)
    assert not any(w.evaluate(facts()) for w in rule.release.when)
    # set membership + negation
    assert not rule.matches(facts(**{"weather.state": "rainy"}))
    assert not rule.matches(facts(**{"house.mode": "Manual"}))
    assert not rule.matches(facts(**{"sun.elevation": 60.0}))


def test_heating_rule_mit_oder_und_bound_referenz():
    (rule,) = load_rules(
        """
- id: heizung_eco
  domain: heating
  scope: area
  when:
    or:
      - house.mode: [Away, Eco]
      - area.occupied_for_min: { above: eco_delay_min }
  then: { preset: eco }
""",
        source="t.yaml",
    )
    assert rule.matches(facts())  # occupied_for 45 > bound 30
    assert rule.matches(facts(**{"house.mode": "Eco", "area.occupied_for_min": 5}))
    assert not rule.matches(facts(**{"area.occupied_for_min": 5}))


def test_bare_fact_paths_resolve_with_prefixes():
    (rule,) = load_rules(
        """
- id: reheat
  domain: heating
  scope: area
  when:
    away_in_min: { below: 30 }
    preset: [eco, eco_deep, schlaf]
  then: { preset: comfort, reason: reheat }
""",
        source="t.yaml",
    )
    f = DictFacts(facts={"area.away_in_min": 12.0, "area.preset": "eco"}, bounds={})
    assert rule.matches(f)
    f2 = DictFacts(facts={"house.mode": "Auto"}, bounds={})
    assert not rule.matches(f2)  # missing facts never match


def test_unknown_bound_reference_raises():
    (rule,) = load_rules(
        """
- id: x
  domain: heating
  scope: area
  when: { area.lux: { above: kein_bound } }
  then: { preset: eco }
""",
        source="t.yaml",
    )
    with pytest.raises(RuleError, match="unknown bound"):
        rule.matches(facts())


@pytest.mark.parametrize(
    ("text", "pattern"),
    [
        (
            "- id: a\n  domain: unbkannt\n  scope: area\n  when: {}\n  then: {}\n",
            "domain",
        ),
        (
            "- id: a\n  domain: heating\n  scope: welt\n  when: {}\n  then: {}\n",
            "scope",
        ),
        (
            "- id: a\n  domain: heating\n  scope: area\n"
            "  when: {x: {quer: 1}}\n  then: {}\n",
            "comparison",
        ),
        (
            "- id: a\n  domain: heating\n  scope: area\n  when: {}\n  then: 7\n",
            "then",
        ),
        ("{id: not-a-list}", "list"),
        (
            "- id: a\n  domain: heating\n  scope: area\n"
            "  when: {}\n  then: {}\n  release: {}\n",
            "return",
        ),
    ],
)
def test_malformed_rules_rejected(text, pattern):
    with pytest.raises(RuleError, match=pattern):
        load_rules(text, source="bad.yaml")


def test_and_splices_and_semantics():
    (rule,) = load_rules(
        """
- id: kombi
  domain: lighting
  scope: area
  when:
    and:
      - house.mode: Auto
      - area.occupied: true
    sun.elevation: { at_least: 0 }
  then: { an: true }
""",
        source="t.yaml",
    )
    assert rule.matches(facts())
    assert not rule.matches(facts(**{"house.mode": "Party"}))


def test_shipped_docs_examples_compile() -> None:
    """The copy-paste artifacts stay in sync with the real DSL."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent

    example = root / "docs" / "example-rules.yaml"
    rules = load_rules(example.read_text("utf-8"), source=str(example))
    assert len(rules) >= 3

    doc = (root / "docs" / "RULES.md").read_text("utf-8")
    blocks = re.findall(r"```yaml\n(.*?)```", doc, re.S)
    assert len(blocks) >= 2
    for i, block in enumerate(blocks):
        assert load_rules(block, source=f"RULES.md block {i}")


def test_readme_teaser_rule_compiles() -> None:
    """The README teaser is a real rule, not pseudocode."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    readme = (root / "README.md").read_text("utf-8")
    block = re.search(r"```yaml\n(.*?)```", readme, re.S)
    assert block is not None
    (rule,) = load_rules(block.group(1), source="README.md")
    assert rule.domain == "lighting"


def test_yaml_boolean_then_keys_are_normalized() -> None:
    """YAML 1.1 reads bare ``on:``/``off:`` as booleans (D-2026-20 follow-up).

    The interpreter must see the string spellings, otherwise a ``then:
    { on: true }`` intent silently does nothing.
    """
    (rule,) = load_rules(
        "- id: movie\n"
        "  domain: lighting\n"
        "  scope: area\n"
        "  when: { area.occupied: true }\n"
        "  then: { on: true, reason: movie }\n",
        source="t.yaml",
    )
    assert rule.then["on"] is True
    (rule,) = load_rules(
        "- id: dark\n"
        "  domain: lighting\n"
        "  scope: area\n"
        "  when: { area.occupied: true }\n"
        "  then: { off: true, reason: dark }\n",
        source="t.yaml",
    )
    assert rule.then["off"] is True
