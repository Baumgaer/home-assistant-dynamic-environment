"""Tests for the rule DSL: parsing, matchers, aufhebung, errors."""

import pytest

from custom_components.dynamic_environment.engine.rules import (
    DictFacts,
    RuleError,
    load_rules,
)

FACTS = {
    "sonne.elevation": 23.0,
    "wetter.zustand": "sunny",
    "flaeche.lux": 3000.0,
    "flaeche.belegt": True,
    "flaeche.belegt_seit_min": 45.0,
    "haus.modus": "Auto",
}
BOUNDS = {"blend_lux_min": 2000.0, "eco_verzug_min": 30.0}


def facts(**over):
    return DictFacts(facts={**FACTS, **over}, bounds=BOUNDS)


BLEND_RULE = """
- id: blendfrei
  domain: beschattung
  scope: flaeche
  when:
    sonne.elevation: [10, 45]
    wetter.zustand: [sunny, partlycloudy]
    flaeche.lux: { ueber: blend_lux_min }
    flaeche.belegt: true
    haus.modus: !not [Manuell]
  then: { position: 40, grund: blendfrei }
  aufhebung:
    wenn: [{ sonne.elevation: { unter: 10 } }, { flaeche.belegt: false }]
    zurueck: offen
"""


def test_plan_example_rule_matches_and_releases():
    (rule,) = load_rules(BLEND_RULE, source="t.yaml")
    assert rule.matches(facts())
    assert rule.then == {"position": 40, "grund": "blendfrei"}
    assert rule.aufhebung is not None
    assert rule.aufhebung.zurueck == "offen"
    # release when the sun is low OR nobody is there
    assert any(
        w.evaluate(facts(**{"sonne.elevation": 5.0})) for w in rule.aufhebung.wenn
    )
    assert any(
        w.evaluate(facts(**{"flaeche.belegt": False})) for w in rule.aufhebung.wenn
    )
    assert not any(w.evaluate(facts()) for w in rule.aufhebung.wenn)
    # set membership + negation
    assert not rule.matches(facts(**{"wetter.zustand": "rainy"}))
    assert not rule.matches(facts(**{"haus.modus": "Manuell"}))
    assert not rule.matches(facts(**{"sonne.elevation": 60.0}))


def test_heiz_regel_mit_oder_und_bound_referenz():
    (rule,) = load_rules(
        """
- id: heizung_eco
  domain: heizung
  scope: flaeche
  when:
    oder:
      - haus.modus: [Abwesenheit, Energiespar]
      - flaeche.belegt_seit_min: { ueber: eco_verzug_min }
  then: { preset: eco }
""",
        source="t.yaml",
    )
    assert rule.matches(facts())  # belegt_seit 45 > bound 30
    assert rule.matches(
        facts(**{"haus.modus": "Energiespar", "flaeche.belegt_seit_min": 5})
    )
    assert not rule.matches(facts(**{"flaeche.belegt_seit_min": 5}))


def test_bare_fact_paths_resolve_with_prefixes():
    (rule,) = load_rules(
        """
- id: rueckholung
  domain: heizung
  scope: flaeche
  when:
    erwartet_ab_min: { unter: 30 }
    preset: [eco, eco_tief, schlaf]
  then: { preset: comfort, grund: rueckholung }
""",
        source="t.yaml",
    )
    f = DictFacts(
        facts={"flaeche.erwartet_ab_min": 12.0, "flaeche.preset": "eco"}, bounds={}
    )
    assert rule.matches(f)
    f2 = DictFacts(facts={"haus.modus": "Auto"}, bounds={})
    assert not rule.matches(f2)  # missing facts never match


def test_unknown_bound_reference_raises():
    (rule,) = load_rules(
        """
- id: x
  domain: heizung
  scope: flaeche
  when: { flaeche.lux: { ueber: kein_bound } }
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
            "- id: a\n  domain: unbkannt\n  scope: flaeche\n  when: {}\n  then: {}\n",
            "domain",
        ),
        (
            "- id: a\n  domain: heizung\n  scope: welt\n  when: {}\n  then: {}\n",
            "scope",
        ),
        (
            "- id: a\n  domain: heizung\n  scope: flaeche\n"
            "  when: {x: {quer: 1}}\n  then: {}\n",
            "comparison",
        ),
        (
            "- id: a\n  domain: heizung\n  scope: flaeche\n  when: {}\n  then: 7\n",
            "then",
        ),
        ("{id: kein-list}", "list"),
        (
            "- id: a\n  domain: heizung\n  scope: flaeche\n"
            "  when: {}\n  then: {}\n  aufhebung: {}\n",
            "zurueck",
        ),
    ],
)
def test_malformed_rules_rejected(text, pattern):
    with pytest.raises(RuleError, match=pattern):
        load_rules(text, source="bad.yaml")


def test_und_splices_and_semantics():
    (rule,) = load_rules(
        """
- id: kombi
  domain: licht
  scope: flaeche
  when:
    und:
      - haus.modus: Auto
      - flaeche.belegt: true
    sonne.elevation: { ueber_gleich: 0 }
  then: { an: true }
""",
        source="t.yaml",
    )
    assert rule.matches(facts())
    assert not rule.matches(facts(**{"haus.modus": "Party"}))


def test_shipped_docs_examples_compile() -> None:
    """The copy-paste artifacts stay in sync with the real DSL."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent

    beispiel = root / "docs" / "beispiel-regelwerk.yaml"
    rules = load_rules(beispiel.read_text("utf-8"), source=str(beispiel))
    assert len(rules) >= 3

    doc = (root / "docs" / "regeln.md").read_text("utf-8")
    blocks = re.findall(r"```yaml\n(.*?)```", doc, re.S)
    assert len(blocks) >= 2
    for i, block in enumerate(blocks):
        assert load_rules(block, source=f"regeln.md block {i}")


def test_readme_teaser_rule_compiles() -> None:
    """The README teaser is a real rule, not pseudocode."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    readme = (root / "README.md").read_text("utf-8")
    block = re.search(r"```yaml\n(.*?)```", readme, re.S)
    assert block is not None
    (rule,) = load_rules(block.group(1), source="README.md")
    assert rule.domain == "licht"
