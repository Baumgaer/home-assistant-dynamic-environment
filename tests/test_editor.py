"""Rule editor tests: YAML round trip, schema pins, REST endpoints."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dynamic_environment import editor
from custom_components.dynamic_environment.const import DOMAIN
from custom_components.dynamic_environment.engine.rules import load_rules

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations) -> None:
    return None


@pytest.fixture(autouse=True)
async def _base_platforms(hass: HomeAssistant) -> None:
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "persistent_notification", {})


BUILTIN = Path(editor.__file__).parent / "rulesets_hausintern"

PROBE_MATCHER: dict[str, Any] = {
    "bool": True,
    "zahl": {"zwischen": [0, 1]},
    "grad": {"zwischen": [0, 1]},
    "text": "irgendwas",
    "modus": "Auto",
    "klasse": "bewohnt",
    "liste": "sonnig",
}


# ---------------------------------------------------------------------------
# pure-python: serializer round trip + schema pins
# ---------------------------------------------------------------------------
def test_not_tag_round_trip() -> None:
    regeln = [
        {
            "id": "r1",
            "domain": "licht",
            "scope": "haus",
            "when": {"haus.modus": {"!not": ["Manuell"]}},
            "then": {"an": True, "grund": "test"},
        }
    ]
    text = editor.dump_rules_yaml(regeln)
    assert "!not" in text
    load_rules(text, source="roundtrip")  # must compile
    again, fehler = editor.parse_rules_yaml(text)
    assert fehler == []
    assert again == regeln


def test_bezirk_und_bound_und_aufhebung_round_trip() -> None:
    regeln = [
        {
            "id": "r2",
            "domain": "beschattung",
            "scope": "flaeche",
            "when": {
                "sonne.elevation": {"zwischen": [10, 45]},
                "flaeche.lux": {"ueber": "blend_lux_min"},
                "oder": [{"flaeche.belegt": True}, {"haus.anwesend": True}],
            },
            "then": {"position": 40, "grund": "blendfrei"},
            "aufhebung": {
                "wenn": [{"sonne.elevation": {"unter": 10}}],
                "zurueck": "offen",
            },
        }
    ]
    text = editor.dump_rules_yaml(regeln)
    load_rules(text, source="roundtrip")
    erste, fehler = editor.parse_rules_yaml(text)
    assert fehler == []
    # fixed point: serializing the parsed model again yields identical text
    assert editor.dump_rules_yaml(erste) == text


@pytest.mark.parametrize("path", sorted(BUILTIN.glob("*.yaml")), ids=lambda p: p.name)
def test_shipped_rulesets_survive_editor_round_trip(path: Path) -> None:
    text = path.read_text("utf-8")
    regeln, fehler = editor.parse_rules_yaml(text)
    assert fehler == [], fehler
    again = editor.dump_rules_yaml(regeln)
    load_rules(again, source=f"roundtrip {path.name}")
    erneut, _ = editor.parse_rules_yaml(again)
    assert editor.dump_rules_yaml(erneut) == again  # stable after one pass


def test_schema_facts_compile_against_the_interpreter() -> None:
    """Every editor fact + its default matcher compiles as a real rule."""
    schema = editor.build_schema()
    for fakt in schema["fakten"]:
        matcher = PROBE_MATCHER[fakt["typ"]]
        regeln = [
            {
                "id": "probe",
                "domain": "licht",
                "scope": fakt["scope"],
                "when": {fakt["key"]: matcher},
                "then": {"grund": "probe"},
            }
        ]
        load_rules(editor.dump_rules_yaml(regeln), source=f"probe {fakt['key']}")


def test_schema_facts_cover_the_documented_facts() -> None:
    """docs/RULES.md is normative: every documented fact must be editable."""
    doc = (ROOT / "docs" / "RULES.md").read_text("utf-8")
    section = doc.split("## Facts", 1)[1].split("## Matchers", 1)[0]
    house_part, _, area_part = section.partition("Area scope")
    keys = set()
    for cell in re.findall(r"^\|\s*([^|]+)\|", house_part, re.M):
        keys.update(t.strip() for t in re.findall(r"`([^`]+)`", cell))
    for cell in re.findall(r"^\|\s*([^|]+)\|", area_part, re.M):
        for token in (t.strip() for t in re.findall(r"`([^`]+)`", cell)):
            keys.add(token if "." in token else f"flaeche.{token}")
    editable = {f["key"] for f in editor.build_schema()["fakten"]}
    assert keys - editable == set()


def test_schema_domains_have_controllers() -> None:
    schema = editor.build_schema()
    ids = [d["id"] for d in schema["domaenen"]]
    assert ids == ["licht", "beschattung", "heizung", "aufgaben", "benachrichtigung"]
    assert all(d["aktionen"] for d in schema["domaenen"])


@pytest.mark.parametrize(
    ("name", "ok"),
    [
        ("mein-regelwerk.yaml", True),
        ("A_b.c-d.yaml", True),
        ("rücksicht.yaml", True),
        ("../boese.yaml", False),
        ("../boese.yml", False),
        ("a/b.yaml", False),
        (".versteckt.yaml", False),
        ("ohne-endung", False),
        ("", False),
    ],
)
def test_filename_guard(name: str, ok: bool) -> None:
    if ok:
        assert editor._safe_name(name) == name
    else:
        with pytest.raises(ValueError):
            editor._safe_name(name)


# ---------------------------------------------------------------------------
# REST API against a set-up entry
# ---------------------------------------------------------------------------
@pytest.fixture
async def de_entry(hass: HomeAssistant) -> MockConfigEntry:
    import test_integration  # sibling module (tests dir is on sys.path)
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "http", {})
    return await test_integration.setup_de(hass)


async def test_editor_api_round_trip(
    hass: HomeAssistant, hass_client, de_entry
) -> None:
    client = await hass_client()
    base = "/api/dynamic_environment_editor"

    resp = await client.get(f"{base}/schema")
    assert resp.status == 200
    schema = await resp.json()
    assert any(
        f["key"] == "sonne.azimut" and f["helper"] == "azimut" for f in schema["fakten"]
    )
    assert "Auto" in schema["modi"]

    resp = await client.get(f"{base}/rulesets")
    assert resp.status == 200
    listen = await resp.json()
    assert listen["hausintern"], "shipped rulesets must be listed read-only"

    payload = {
        "regeln": [
            {
                "id": "editor-test",
                "domain": "licht",
                "scope": "flaeche",
                "when": {"haus.modus": {"!not": ["Manuell"]}, "flaeche.belegt": True},
                "then": {"an": True, "grund": "editor"},
            }
        ]
    }
    try:
        resp = await client.post(f"{base}/ruleset/editor-test.yaml", json=payload)
        assert resp.status == 200
        antwort = await resp.json()
        assert antwort["ok"] and antwort["fehler"] == []
        assert "!not" in antwort["text"]

        # the running engine sees the new rule
        coord = next(iter(hass.data[DOMAIN]["entries"].values()))
        assert any(r.id == "editor-test" for r in coord.rules.rules)

        resp = await client.get(f"{base}/ruleset/editor-test.yaml")
        assert resp.status == 200
        daten = await resp.json()
        assert daten["nur_lesen"] is False
        assert daten["regeln"][0]["then"]["grund"] == "editor"

        # broken rules are refused and never written
        kaputt = {
            "regeln": [
                {
                    "id": "editor-kaputt",
                    "domain": "licht",
                    "scope": "flaeche",
                    "when": {"flaeche.lux": {"moechtegern": 5}},
                    "then": {"an": True},
                }
            ]
        }
        resp = await client.post(f"{base}/ruleset/editor-test.yaml", json=kaputt)
        assert resp.status == 400
        assert (await resp.json())["fehler"]
        resp = await client.get(f"{base}/ruleset/editor-test.yaml")
        assert "editor-test" in (await resp.json())["text"]  # old content intact

        # traversal attempts cannot escape the user dir
        resp = await client.post(
            "/api/dynamic_environment_editor/ruleset/..%2Fboese.yaml", json=payload
        )
        assert resp.status in (400, 404)
        assert not Path(hass.config.path("dynamic_environment", "boese.yaml")).exists()

        resp = await client.delete(f"{base}/ruleset/editor-test.yaml")
        assert resp.status == 200
    finally:
        await client.delete(f"{base}/ruleset/editor-test.yaml")


async def test_editor_panel_registered(hass: HomeAssistant, de_entry) -> None:
    from homeassistant.components.frontend import async_panel_exists

    assert async_panel_exists(hass, "dynamic-environment-editor")
