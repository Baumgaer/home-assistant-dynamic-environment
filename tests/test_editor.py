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


PROBE_MATCHER: dict[str, Any] = {
    "bool": True,
    "number": {"between": [0, 1]},
    "degrees": {"between": [0, 1]},
    "text": "whatever",
    "mode": "Auto",
    "class": "inhabited",
    "select": "sunny",
}


# ---------------------------------------------------------------------------
# pure-python: serializer round trip + schema pins
# ---------------------------------------------------------------------------
def test_not_tag_round_trip() -> None:
    rules = [
        {
            "id": "r1",
            "domain": "lighting",
            "scope": "house",
            "when": {"house.mode": {"!not": ["Manual"]}},
            "then": {"on": True, "reason": "test"},
        }
    ]
    text = editor.dump_rules_yaml(rules)
    assert "!not" in text
    load_rules(text, source="roundtrip")  # must compile
    again, errors = editor.parse_rules_yaml(text)
    assert errors == []
    assert again == rules


def test_area_bound_and_release_round_trip() -> None:
    rules = [
        {
            "id": "r2",
            "domain": "shading",
            "scope": "area",
            "when": {
                "sun.elevation": {"between": [10, 45]},
                "area.lux": {"above": "shade_lux_min"},
                "or": [{"area.occupied": True}, {"house.at_home": True}],
            },
            "then": {"position": 40, "reason": "anti_glare"},
            "release": {
                "when": [{"sun.elevation": {"below": 10}}],
                "return": "open",
            },
        }
    ]
    text = editor.dump_rules_yaml(rules)
    load_rules(text, source="roundtrip")
    first, errors = editor.parse_rules_yaml(text)
    assert errors == []
    # fixed point: serializing the parsed model again yields identical text
    assert editor.dump_rules_yaml(first) == text


def test_schema_facts_compile_against_the_interpreter() -> None:
    """Every editor fact + its default matcher compiles as a real rule."""
    schema = editor.build_schema()
    for fakt in schema["facts"]:
        matcher = PROBE_MATCHER[fakt["type"]]
        rules = [
            {
                "id": "probe",
                "domain": "lighting",
                "scope": fakt["scope"],
                "when": {fakt["key"]: matcher},
                "then": {"reason": "probe"},
            }
        ]
        load_rules(editor.dump_rules_yaml(rules), source=f"probe {fakt['key']}")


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
            keys.add(token if "." in token else f"area.{token}")
    editable = {f["key"] for f in editor.build_schema()["facts"]}
    assert keys - editable == set()


def test_schema_domains_have_controllers() -> None:
    schema = editor.build_schema()
    ids = [d["id"] for d in schema["domains"]]
    assert ids == ["lighting", "shading", "heating", "tasks", "notifications"]
    assert all(d["actions"] for d in schema["domains"])


@pytest.mark.parametrize(
    ("name", "ok"),
    [
        ("mein-ruleset.yaml", True),
        ("A_b.c-d.yaml", True),
        ("consideration.yaml", True),
        ("../boese.yaml", False),
        ("../boese.yml", False),
        ("a/b.yaml", False),
        (".hidden.yaml", False),
        ("no-extension", False),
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
        f["key"] == "sun.azimuth" and f["helper"] == "azimuth" for f in schema["facts"]
    )
    assert "Auto" in schema["modes"]

    resp = await client.get(f"{base}/rulesets")
    assert resp.status == 200
    listen = await resp.json()
    # D-2026-21: the integration ships no rules — only the user's own files
    assert listen["user"] == [] and "builtin" not in listen

    payload = {
        "rules": [
            {
                "id": "editor-test",
                "domain": "lighting",
                "scope": "area",
                "when": {"house.mode": {"!not": ["Manual"]}, "area.occupied": True},
                "then": {"on": True, "reason": "editor"},
            }
        ]
    }
    try:
        resp = await client.post(f"{base}/ruleset/editor-test.yaml", json=payload)
        assert resp.status == 200
        response = await resp.json()
        assert response["ok"] and response["errors"] == []
        assert "!not" in response["text"]

        # the running engine sees the new rule
        coord = next(iter(hass.data[DOMAIN]["entries"].values()))
        assert any(r.id == "editor-test" for r in coord.rules.rules)

        resp = await client.get(f"{base}/ruleset/editor-test.yaml")
        assert resp.status == 200
        payload = await resp.json()
        assert "read_only" not in payload  # user files are always editable
        assert payload["rules"][0]["then"]["reason"] == "editor"

        # broken rules are refused and never written
        broken = {
            "rules": [
                {
                    "id": "editor-broken",
                    "domain": "lighting",
                    "scope": "area",
                    "when": {"area.lux": {"moechtegern": 5}},
                    "then": {"on": True},
                }
            ]
        }
        resp = await client.post(f"{base}/ruleset/editor-test.yaml", json=broken)
        assert resp.status == 400
        assert (await resp.json())["errors"]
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


async def test_editor_config_api_reports_cover_direction(
    hass: HomeAssistant, hass_client, de_entry
) -> None:
    """D-2026-100: the panel needs the counting direction per cover.

    The meta carries, for every cover the shading can reach, whether
    the device counts from the open end — the panel mirrors percent
    fields exactly where the dashboard card will show the complement
    (mirrored fields are marked ``dash``)."""
    client = await hass_client()
    base = "/api/dynamic_environment_editor"
    hass.states.async_set("cover.kitchen_west", "closed", {"current_position": 0})
    body = await (await client.get(f"{base}/config")).json()
    meta = body["meta"]
    # an HA-conventioned cover (closed at 0) counts from the closed end
    assert meta["cover_from_open"]["cover.kitchen_west"] is False
    # blinds with nothing reported yet fall back to the convention
    assert meta["cover_from_open"]["cover.kitchen_blind"] is False
    # percent bounds the household reads back from cards are mirrored
    assert meta["bounds"]["night_blind_position"]["dash"] is True
    assert meta["bounds"]["shade_position"]["dash"] is True
    assert meta["bounds"]["vent_position"]["dash"] is True
    assert meta["bounds"]["lux_min"]["dash"] is False
    # D-2026-101: temperature bounds arrive typed — on this °C instance
    # the frame is Celsius and the panel converts only if the instance
    # speaks another unit
    assert meta["bounds"]["comfort_temp"]["temp"] == "abs"
    assert meta["bounds"]["comfort_temp"]["unit"] == "°C"
    assert meta["bounds"]["eco_delta"]["temp"] == "delta"
    assert meta["bounds"]["eco_delta"]["unit"] == "°C"
    assert meta["bounds"]["lux_min"]["temp"] == ""
    # D-2026-139: controllers with many bounds cluster them into titled
    # groups — the panel renders one section per group and needs the
    # grouping straight from the registry
    assert meta["bounds"]["lux_min"]["group"] == "daylight"
    assert meta["bounds"]["ambient_drop_pct"]["group"] == "brightness"
    assert meta["bounds"]["comfort_temp"]["group"] == "temps"
    assert meta["bounds"]["reheat_lead_min"]["group"] == "reheat"
    # bounds without a group keep the plain comfort-ranges section
    assert meta["bounds"]["shade_position"]["group"] == ""


async def test_editor_config_api(hass: HomeAssistant, hass_client, de_entry) -> None:
    """D-2026-23: the Environment editor reads and writes the whole config."""
    import test_integration
    from homeassistant.helpers import area_registry as ar

    registry = ar.async_get(hass)
    for name in ("Living Room", "Kitchen", "Hallway"):
        registry.async_create(name)
    client = await hass_client()
    base = "/api/dynamic_environment_editor"

    resp = await client.get(f"{base}/config")
    assert resp.status == 200
    body = await resp.json()
    raw = body["config"]
    assert set(raw["areas"]) == {"living_room", "kitchen", "hallway"}
    configured = {a["id"] for a in body["ha_areas"] if a["configured"]}
    assert configured == {"living_room", "kitchen", "hallway"}

    # D-2026-76: floors are the HA floor registry and rooms carry their
    # floor id; D-2026-75: the entity list shows what lives in each room
    from homeassistant.helpers import entity_registry as er
    from homeassistant.helpers import floor_registry as fr

    floors = fr.async_get(hass)
    floor = floors.async_create("Ground", level=-1)
    registry.async_update(
        registry.async_get_area_by_name("Living Room").id, floor_id=floor.floor_id
    )
    ent_reg = er.async_get(hass)
    blind = ent_reg.async_get_or_create(
        "cover", "demo", "editor-blind", suggested_object_id="editor_blind"
    )
    ent_reg.async_update_entity(blind.entity_id, area_id="living_room")
    hass.states.async_set(blind.entity_id, "open")
    body = await (await client.get(f"{base}/config")).json()
    assert [f["id"] for f in body["ha_floors"]] == [floor.floor_id]
    lr = next(a for a in body["ha_areas"] if a["id"] == "living_room")
    assert lr["floor_id"] == floor.floor_id
    listed = {e["id"] for e in body["area_entities"]["living_room"]}
    assert "cover.editor_blind" in listed

    # meta + proposals drive the panel UI (classes, roles, bounds tuning,
    # and per-area entity candidates discovered from the registry)
    meta = body["meta"]
    assert {"inhabited", "mixed", "transit"} == set(meta["classes"])
    assert "main_light" in meta["roles"] and "presence" in meta["roles"]
    assert meta["bounds"]["lux_min"]["domain"] == "lighting"
    assert "lighting" in meta["domains"]
    assert meta["light_types"] == ["main", "ambient", "task", "night"]
    assert "living_room" in body["proposals"]

    # add one area, switch another off — the write reloads the entry.
    # since D-2026-77 a room opts out with `enabled: false` instead of
    # being deleted: a registry area missing from the config would just
    # be materialised as the default (all-on) room again
    raw["areas"]["study"] = {
        "class": "inhabited",
        "domains": {"lighting": True},
        "membership": [],
    }
    raw["areas"]["kitchen"]["enabled"] = False
    raw["graph"]["edges"] = [
        e for e in raw["graph"]["edges"] if set(e["between"]) <= set(raw["areas"])
    ]
    resp = await client.post(f"{base}/config", json=raw)
    assert resp.status == 200
    await hass.async_block_till_done()
    coord = test_integration.coord_of(hass)
    assert "study" in coord.config.areas
    assert "kitchen" in coord.config.areas  # settings survive the switch-off
    assert not coord.config.areas["kitchen"].enabled
    assert "kitchen" not in coord.config.live_areas()
    # the per-room controller devices follow the configuration (D-2026-27)
    from homeassistant.helpers import device_registry as dr

    devices = dr.async_get(hass)
    assert (
        devices.async_get_device_by_identifier(
            (DOMAIN, "area:kitchen"), de_entry.entry_id
        )
        is None
    )
    study_dev = devices.async_get_device_by_identifier(
        (DOMAIN, "area:study"), de_entry.entry_id
    )
    assert study_dev is not None
    assert hass.states.get("switch.dynamic_environment_study_lighting")
    assert hass.states.get("switch.dynamic_environment_kitchen_lighting") is None
    # the editor panel survives the reload — the user stays on screen
    from homeassistant.components.frontend import async_panel_exists

    assert async_panel_exists(hass, "dynamic-environment-editor")

    # a rejected candidate answers 422 and changes nothing
    bad = dict(raw)
    bad["areas"] = {**raw["areas"], "study": {**raw["areas"]["study"], "class": "ufo"}}
    resp = await client.post(f"{base}/config", json=bad)
    assert resp.status == 422
    assert "study" in test_integration.coord_of(hass).config.areas

    # persons and the global zone library ride along (the People/Zones
    # cards edit through here; D-2026-74: zones are house-wide and lamps
    # join them via the room's entity settings)
    again = (await (await client.get(f"{base}/config")).json())["config"]
    again["global"]["persons"][0]["wake_times"] = [
        {"days": [0, 1, 2, 3, 4], "start": "05:45", "end": "06:30"}
    ]
    again["global"]["zones"] = {
        "sofa_corner": {
            "presence": ["binary_sensor.hall_presence"],
            "rooms": ["living_room"],
        }
    }
    again["areas"]["living_room"]["entities"] = {
        "light.lr_floor": {"light_type": "main", "zone": "sofa_corner"}
    }
    resp = await client.post(f"{base}/config", json=again)
    assert resp.status == 200
    await hass.async_block_till_done()
    coord = test_integration.coord_of(hass)
    assert coord.config.global_.persons[0].wake_times[0].start == "05:45"
    assert "sofa_corner" in coord.config.global_.zones
    assert "sofa_corner" in coord.config.areas["living_room"].zones

    # typed lamps and global exceptions edit through here too
    again = (await (await client.get(f"{base}/config")).json())["config"]
    again["global"]["excluded_entities"] = ["vacuum.cleaner"]
    again["areas"]["living_room"]["entities"]["light.lr_floor_lamp"] = {
        "light_type": "ambient",
        "zone": "sofa_corner",
    }
    resp = await client.post(f"{base}/config", json=again)
    assert resp.status == 200
    await hass.async_block_till_done()
    coord = test_integration.coord_of(hass)
    zone = coord.config.areas["living_room"].zones["sofa_corner"]
    assert sorted((light.entity, light.type) for light in zone.lights) == [
        ("light.lr_floor", "main"),
        ("light.lr_floor_lamp", "ambient"),
    ]
    assert coord.config.is_excluded("vacuum.cleaner")
    assert coord.config.areas["living_room"].role("cleaner") == []


async def test_editor_strings_api(hass: HomeAssistant, hass_client, de_entry) -> None:
    """The panel fetches its UI strings (labels + help) per language."""
    client = await hass_client()
    base = "/api/dynamic_environment_editor"

    resp = await client.get(f"{base}/strings")
    assert resp.status == 200
    en = await resp.json()
    assert en["editor"]["title"] == "Environment editor"
    assert en["editor"]["bounds"]["lux_min"]["label"]

    resp = await client.get(f"{base}/strings?lang=de")
    de = await resp.json()
    assert de["editor"]["title"] == "Umgebungs-Editor"
    assert de["editor"]["role_names"]["main_light"] == "Hauptlicht"

    # unknown or malformed languages fall back to the English master
    resp = await client.get(f"{base}/strings?lang=zz;jq")
    assert resp.status == 200
    assert (await resp.json())["editor"]["title"] == "Environment editor"


async def test_editor_windows_api(hass: HomeAssistant, hass_client, de_entry) -> None:
    """D-2026-20: the compass dialog edits per-area windows through the API."""
    client = await hass_client()
    base = "/api/dynamic_environment_editor"

    resp = await client.get(f"{base}/windows")
    assert resp.status == 200
    data = await resp.json()
    kitchen = next(a for a in data["areas"] if a["area_id"] == "kitchen")
    assert kitchen["shading"] is True
    assert {w["id"] for w in kitchen["windows"]} == {"west", "south"}
    hallway = next(a for a in data["areas"] if a["area_id"] == "hallway")
    assert hallway["shading"] is False and hallway["windows"] == []

    resp = await client.post(
        f"{base}/windows/kitchen",
        json={
            "windows": [
                {
                    "id": "north",
                    "cover": "cover.kitchen_north",
                    "azimuth": 0,
                    "sector": 45,
                }
            ]
        },
    )
    assert resp.status == 200
    coord = next(iter(hass.data[DOMAIN]["entries"].values()))
    saved = coord.config.areas["kitchen"].windows
    assert [w.id for w in saved] == ["north"]
    assert saved[0].azimuth == 0.0 and saved[0].position is None

    # invalid azimuth → 400 and the config stays untouched
    resp = await client.post(
        f"{base}/windows/kitchen",
        json={"windows": [{"id": "x", "cover": "cover.x", "azimuth": 400}]},
    )
    assert resp.status == 400
    assert [w.id for w in coord.config.areas["kitchen"].windows] == ["north"]

    # duplicate ids surface from the semantic gate, not the constructor
    resp = await client.post(
        f"{base}/windows/kitchen",
        json={
            "windows": [
                {"id": "dup", "cover": "cover.a", "azimuth": 10},
                {"id": "dup", "cover": "cover.b", "azimuth": 20},
            ]
        },
    )
    assert resp.status == 400
    assert [w.id for w in coord.config.areas["kitchen"].windows] == ["north"]

    resp = await client.post(f"{base}/windows/nowhere", json={"windows": []})
    assert resp.status == 404


def test_jsonable_boolean_keys() -> None:
    """The API contract spells YAML-1.1 bool keys ``on``/``off`` again."""
    assert editor._jsonable({True: True, False: False, "plain": 1}) == {
        "on": True,
        "off": False,
        "plain": 1,
    }


async def test_owned_group_helpers_stay_out_of_the_editor(
    hass: HomeAssistant, hass_client, de_entry
) -> None:
    """D-2026-135: the helper groups this house created (D-2026-125) are
    its own reports - the editor must never offer them as devices. A
    user's own group (no unique id of ours) stays selectable."""
    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import entity_registry as er

    for name in ("Living Room",):
        ar.async_get(hass).async_create(name)
    # the house's own cover group: a group config entry marked with our
    # unique id, its entity sitting in the room like any blind
    owned = MockConfigEntry(
        domain="group",
        title="Living Room blinds",
        unique_id=f"{DOMAIN}:{de_entry.entry_id}:group:living_room.cover",
        data={},
    )
    owned.add_to_hass(hass)
    # the user's own cover group, unmarked - stays a device like any other
    theirs = MockConfigEntry(domain="group", title="My blinds", data={})
    theirs.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    mine = ent_reg.async_get_or_create(
        "cover",
        "group",
        "de-owned-blinds",
        config_entry=owned,
        suggested_object_id="living_room_rollos",
    )
    theirs_id = ent_reg.async_get_or_create(
        "cover",
        "group",
        "users-own-blinds",
        config_entry=theirs,
        suggested_object_id="my_blinds",
    )
    for one in (mine, theirs_id):
        ent_reg.async_update_entity(one.entity_id, area_id="living_room")
        hass.states.async_set(one.entity_id, "open")

    client = await hass_client()
    body = await (await client.get("/api/dynamic_environment_editor/config")).json()
    listed = {e["id"] for e in body["area_entities"]["living_room"]}
    assert mine.entity_id not in listed, "the house must not wire its own mirror"
    assert theirs_id.entity_id in listed
    # the test house's own auto groups (D-2026-125) are in the list too
    assert mine.entity_id in body["owned_entities"]
    assert theirs_id.entity_id not in body["owned_entities"]
    assert "cover.all_blinds" in body["owned_entities"]
    # the discovery proposals hide it too (blinds is a plain cover role)
    assert mine.entity_id not in body["proposals"]["living_room"].get("blinds", [])
    assert theirs_id.entity_id in body["proposals"]["living_room"]["blinds"]
