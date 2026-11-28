"""Integration tests (pytest-homeassistant-custom-component).

Drive the real entry setup: entities, mode resolution, the lighting and
heating controllers through mocked services, the notification grants and
the export/import round trip. The config flow is covered last.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)
from sample_config import raw_for_test_house

from custom_components.dynamic_environment.const import DOMAIN
from custom_components.dynamic_environment.coordinator import (
    DynamicEnvironmentCoordinator,
)


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations) -> Generator[None]:
    yield


@pytest.fixture(autouse=True)
async def _base_platforms(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "persistent_notification", {})


def seed_entity_states(hass: HomeAssistant, raw: dict) -> None:
    """Give configured backend entities a placeholder state.

    Controllers refuse to issue at entities that do not exist (a missing
    target is a silent no-op in HA) — the tests must look like a house
    where the devices are at least paired.
    """
    entities: set[str] = set()
    for area in raw["areas"].values():
        entities.update(area.get("teilnahme", []))
        for listed in area.get("rollen", {}).values():
            entities.update(listed)
        for zone in area.get("zonen", {}).values():
            entities.update(zone.get("praesenz", []))
            entities.update(zone.get("lampen", []))
    for entity_id in sorted(entities):
        if hass.states.get(entity_id) is None:
            hass.states.async_set(entity_id, "unknown")


async def setup_de(hass: HomeAssistant) -> MockConfigEntry:
    raw = raw_for_test_house()
    seed_entity_states(hass, raw)
    entry = MockConfigEntry(domain=DOMAIN, title="Dynamic Environment", data=raw)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def coord_of(hass: HomeAssistant) -> DynamicEnvironmentCoordinator:
    return next(iter(hass.data[DOMAIN]["entries"].values()))


async def test_setup_creates_named_entities(hass: HomeAssistant) -> None:
    async_mock_service(hass, "light", "turn_off")
    await setup_de(hass)
    for entity_id, expected in [
        ("select.dynamic_environment_hausmodus", "Auto"),
        ("select.dynamic_environment_wohnzimmer_modus", "Folge Haus"),
        ("select.dynamic_environment_flur_modus", "Auto (leiten ab)"),
        ("number.dynamic_environment_wohnzimmer_lux_min", "45"),
        ("switch.dynamic_environment_wohnzimmer_licht", "on"),
        ("switch.dynamic_environment_kuche_heizung", "off"),
        ("binary_sensor.dynamic_environment_wohnzimmer_belegt", "off"),
        ("sensor.dynamic_environment_hausmodus_quelle", "anwesenheit"),
    ]:
        state = hass.states.get(entity_id)
        assert state is not None, f"missing {entity_id}"
        if expected is not None:
            try:
                assert float(state.state) == float(expected), (entity_id, state.state)
            except ValueError:
                assert state.state == expected, (entity_id, state.state)


async def test_house_mode_sources_and_transit_derivation(hass: HomeAssistant) -> None:
    await setup_de(hass)
    coord = coord_of(hass)
    assert coord.house.mode == "Abwesenheit"  # nobody home
    assert coord.house.quelle == "anwesenheit"

    hass.states.async_set("person.rene", "home")
    await coord.force_recompute()
    assert coord.house.mode == "Auto"

    # wohnzimmer on Party → transit flur derives the most active mode
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.dynamic_environment_wohnzimmer_modus", "option": "Party"},
        blocking=True,
    )
    await coord.force_recompute()
    assert coord.areas["flur"].mode == "Party"

    # Manuell freezes the house resolution
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.dynamic_environment_hausmodus", "option": "Manuell"},
        blocking=True,
    )
    await coord.force_recompute()
    assert coord.house.mode == "Manuell"
    assert coord.house.quelle == "manuell"


async def test_lighting_auto_flow_and_override(hass: HomeAssistant) -> None:
    on_calls = async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    await setup_de(hass)

    hass.states.async_set("person.rene", "home")  # house → Auto
    hass.states.async_set("sensor.lux_wz", "30")
    hass.states.async_set("binary_sensor.praesenz_wz", "on")
    coord = coord_of(hass)
    await coord.force_recompute()

    lit = [c.data.get("entity_id") for c in on_calls]
    assert ["light.wz_decke"] in lit and ["light.wz_stehlampe"] in lit

    # a human switches a light (own context, no parent) → override window
    hass.states.async_set("light.wz_decke", "off")
    await hass.async_block_till_done()
    assert coord.areas["wohnzimmer"].override_aktiv(datetime.now())
    await coord.force_recompute()  # refresh entity states
    state = hass.states.get(
        "binary_sensor.dynamic_environment_wohnzimmer_manueller_eingriff"
    )
    assert state is not None and state.state == "on"

    # while the window is open the auto path stays its hands off
    on_calls.clear()
    await coord.force_recompute()
    assert not on_calls

    # clearing the window resumes the automation
    coord.clear_override("wohnzimmer")
    await coord.force_recompute()
    assert on_calls, "auto path must resume after the override is cleared"


async def test_empty_room_ends_override(hass: HomeAssistant) -> None:
    """Legacy parity: an empty room is a fresh start (deaktivierte_lampe)."""
    async_mock_service(hass, "light", "turn_on")
    off_calls = async_mock_service(hass, "light", "turn_off")
    await setup_de(hass)
    coord = coord_of(hass)

    hass.states.async_set("person.rene", "home")
    hass.states.async_set("sensor.lux_wz", "30")
    hass.states.async_set("binary_sensor.praesenz_wz", "on")
    await coord.force_recompute()

    coord.open_override("wohnzimmer", 90.0)
    await coord.force_recompute()

    # the room empties while the window is open: lights off, window ends
    off_calls.clear()
    hass.states.async_set("binary_sensor.praesenz_wz", "off")
    await coord.force_recompute()
    assert not coord.areas["wohnzimmer"].override_aktiv(datetime.now())
    assert off_calls, "empty room must switch off the lights even during an override"


async def test_heating_setback_and_bounds_roundtrip(hass: HomeAssistant) -> None:
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    calls = async_mock_service(hass, "climate", "set_temperature")
    await setup_de(hass)
    coord = coord_of(hass)

    hass.states.async_set("person.rene", "home")
    hass.states.async_set(
        "climate.wz_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.2},
    )
    # simulate "empty since 45 min" (eco_verzug_min default is 30)
    coord._umschaltzeiten["wohnzimmer"] = datetime.now() - timedelta(minutes=45)
    await coord.force_recompute()

    assert any(c.data.get("temperature") == 19.0 for c in calls), [
        c.data for c in calls
    ]  # comfort 21.0 - eco_delta 2.0
    assert coord.config.areas["wohnzimmer"].gelernt.get("comfort_temp") == 21.0

    # anti-thrash: an identical preset is not re-issued
    count = len(calls)
    await coord.force_recompute()
    assert len(calls) == count

    # bound edits persist through the store and fan out
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.dynamic_environment_wohnzimmer_eco_delta", "value": 3.0},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert coord.config.areas["wohnzimmer"].bound("eco_delta") == 3.0
    assert coord.entry.data["areas"]["wohnzimmer"]["schranken"]["eco_delta"] == 3.0


async def test_missing_target_is_not_marked_delivered(hass: HomeAssistant) -> None:
    """Unpaired entities: the call is skipped and nothing is remembered."""
    off = async_mock_service(hass, "light", "turn_off")
    raw = raw_for_test_house()
    entry = MockConfigEntry(domain=DOMAIN, title="Dynamic Environment", data=raw)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert not off  # no lamp paired at setup → skipped, cache stays clean

    hass.states.async_set("light.wz_decke", "on")
    hass.states.async_set("light.wz_stehlampe", "on")
    coord = coord_of(hass)
    await coord.force_recompute()
    assert off, "the pending turn_off must go out once the lamps pair"


async def test_second_presence_relights_room(hass: HomeAssistant) -> None:
    """on→off→on at identical circadian values must physically re-light."""
    on = async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("sensor.lux_wz", "30")
    hass.states.async_set("binary_sensor.praesenz_wz", "on")
    await coord.force_recompute()
    first = len(on)
    assert first > 0
    await coord.force_recompute()
    assert len(on) == first  # identical look is held, no spam

    hass.states.async_set("binary_sensor.praesenz_wz", "off")
    await coord.force_recompute()
    hass.states.async_set("binary_sensor.praesenz_wz", "on")
    await coord.force_recompute()
    assert len(on) > first, "the second presence must re-issue turn_on"


async def test_heizung_intent_hold_change_lapse(hass: HomeAssistant) -> None:
    """Changed heating intents punch through anti-thrash; identical ones hold."""
    import yaml

    from custom_components.dynamic_environment.const import (
        DATA_DIR,
        RULESETS_USER_DIR,
    )

    calls = async_mock_service(hass, "climate", "set_temperature")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set(
        "climate.wz_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.2},
    )
    coord._umschaltzeiten["wohnzimmer"] = datetime.now() - timedelta(minutes=45)
    await coord.force_recompute()
    assert [c.data["temperature"] for c in calls] == [19.0]  # auto eco

    user = Path(hass.config.path(DATA_DIR)) / RULESETS_USER_DIR
    user.mkdir(parents=True, exist_ok=True)
    warm = user / "warmhalten.yaml"
    try:
        warm.write_text(
            yaml.safe_dump(
                [
                    {
                        "id": "warmhalten",
                        "domain": "heizung",
                        "scope": "flaeche",
                        "when": {"flaeche.klasse": "bewohnt"},
                        "then": {"preset": "comfort"},
                    }
                ],
                allow_unicode=True,
            ),
            "utf-8",
        )
        # reload evaluates a tick itself: the comfort intent must override
        # the fresh eco write despite the 30-min preset hold
        assert await coord.async_reload_rules() == []
        temps = [c.data["temperature"] for c in calls]
        assert temps[-1] == 21.0, temps

        # the identical intent holds — one call is enough
        n = len(calls)
        await coord.force_recompute()
        assert len(calls) == n

        # lapse: the ladder re-asserts eco against the comfort the rule left
        warm.unlink()
        assert await coord.async_reload_rules() == []
        temps = [c.data["temperature"] for c in calls]
        assert temps[-1] == 19.0, temps
    finally:
        warm.unlink(missing_ok=True)
        assert await coord.async_reload_rules() == []


async def test_security_bridge_forces_abwesenheit(hass: HomeAssistant) -> None:
    """The optional security bridge (D-2026-04) outranks presence."""
    raw = raw_for_test_house()
    raw["global"]["security_entity"] = "input_text.alarm"
    raw["global"]["security_armed_state"] = "armed_away"
    entry = MockConfigEntry(domain=DOMAIN, title="Dynamic Environment", data=raw)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coord = coord_of(hass)

    hass.states.async_set("person.rene", "home")
    await coord.force_recompute()
    assert coord.house.mode == "Auto"  # the bridge has no state yet

    hass.states.async_set("input_text.alarm", "armed_away")
    # the bridge entity must be watched (ticks are debounced, so we tick)
    assert "input_text.alarm" in coord._watched
    await coord.force_recompute()
    assert coord.house.mode == "Abwesenheit"
    assert coord.house.quelle == "alarm"

    hass.states.async_set("input_text.alarm", "armed_home")
    await coord.force_recompute()
    assert coord.house.mode == "Schlafen"

    hass.states.async_set("input_text.alarm", "disarmed")
    await coord.force_recompute()
    assert coord.house.mode == "Auto"


async def test_aufheizrate_learning_window_filter(hass: HomeAssistant) -> None:
    """Open windows must poison the reheat-rate sample (plan §13 point 3)."""
    from custom_components.dynamic_environment.domains.heizung import _Rampe

    raw = raw_for_test_house()
    raw["areas"]["wohnzimmer"]["rollen"]["fensterkontakt"] = [
        "binary_sensor.fenster_wz"
    ]
    entry = MockConfigEntry(domain=DOMAIN, title="Dynamic Environment", data=raw)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coord = coord_of(hass)
    heiz = next(c for c in coord.controllers if c.domain == "heizung")
    now_min = datetime.now().hour * 60 + datetime.now().minute
    ramp = lambda: _Rampe(  # noqa: E731 - seeded observation helper
        start_temp=16.0, start_min=now_min - 60, ziel=21.0
    )

    # clean ramp finishing now: 5 K in 1 h → 5.0 K/h persisted
    heiz._zuletzt["wohnzimmer"] = ("comfort", 21.0)
    hass.states.async_set(
        "climate.wz_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 21.0},
    )
    heiz._raeume["wohnzimmer"] = ramp()
    await coord.force_recompute()
    assert coord.config.areas["wohnzimmer"].gelernt.get("aufheizrate") == 5.0

    # same ramp, but the window is venting → sample dropped, value unchanged
    heiz._raeume["wohnzimmer"] = ramp()
    hass.states.async_set("binary_sensor.fenster_wz", "on")
    await coord.force_recompute()
    assert "wohnzimmer" not in heiz._raeume
    assert coord.config.areas["wohnzimmer"].gelernt.get("aufheizrate") == 5.0


async def test_notify_service_respects_mode_grants(hass: HomeAssistant) -> None:
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    calls = async_mock_service(hass, "notify", "mobile_app_rene")
    speaker = async_mock_service(hass, "notify", "alexa_media")
    await setup_de(hass)

    # house starts in Abwesenheit: speaker grant is "nie" — even kritisch
    # must never reach a closed channel
    await hass.services.async_call(
        DOMAIN,
        "benachrichtige",
        {"nachricht": "Alarm", "dringlichkeit": "kritisch"},
        blocking=True,
    )
    assert len(speaker) == 0, "nie must close the channel for every urgency"

    # Auto grants speaker at info; kritisch also passes the Nachtruhe guard
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.praesenz_wz", "on")
    await coord_of(hass).force_recompute()
    await hass.services.async_call(
        DOMAIN,
        "benachrichtige",
        {"nachricht": "Alarm", "dringlichkeit": "kritisch"},
        blocking=True,
    )
    assert len(speaker) == 1
    assert "media_player.wohnzimmer" in speaker[0].data["target"]

    # Auto grants push at info
    calls.clear()
    await hass.services.async_call(
        DOMAIN,
        "benachrichtige",
        {"nachricht": "Test", "dringlichkeit": "info"},
        blocking=True,
    )
    assert len(calls) == 1

    # Manuell only grants "wichtig" and above
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.dynamic_environment_hausmodus", "option": "Manuell"},
        blocking=True,
    )
    await coord_of(hass).force_recompute()
    calls.clear()
    await hass.services.async_call(
        DOMAIN,
        "benachrichtige",
        {"nachricht": "Leise", "dringlichkeit": "info"},
        blocking=True,
    )
    assert len(calls) == 0
    await hass.services.async_call(
        DOMAIN,
        "benachrichtige",
        {"nachricht": "Wasser!", "dringlichkeit": "kritisch"},
        blocking=True,
    )
    assert len(calls) == 1
    assert calls[0].data["message"] == "Wasser!"


async def test_broken_ruleset_surfaces_repair_issue(hass: HomeAssistant) -> None:
    """A broken user ruleset appears in repairs and vanishes once fixed."""
    from homeassistant.helpers import issue_registry as ir

    from custom_components.dynamic_environment.const import (
        DATA_DIR,
        RULESETS_USER_DIR,
    )

    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    await setup_de(hass)
    coord = coord_of(hass)
    user = Path(hass.config.path(DATA_DIR)) / RULESETS_USER_DIR
    user.mkdir(parents=True, exist_ok=True)
    kaputt = user / "kaputt.yaml"
    try:
        kaputt.write_text("- id: kaputt\n  domain: licht\n   then: [\n", "utf-8")
        errors = await coord.async_reload_rules()
        assert errors
        registry = ir.async_get(hass)
        issue = registry.async_get_issue(DOMAIN, "ruleset_errors")
        assert issue is not None
        assert "kaputt" in issue.translation_placeholders["errors"]

        kaputt.unlink()
        assert await coord.async_reload_rules() == []
        assert registry.async_get_issue(DOMAIN, "ruleset_errors") is None
    finally:
        kaputt.unlink(missing_ok=True)
        await coord.async_reload_rules()


async def test_diagnostics_expose_config_and_runtime(hass: HomeAssistant) -> None:
    from custom_components.dynamic_environment.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    entry = await setup_de(hass)
    hass.states.async_set("person.rene", "home")
    await coord_of(hass).force_recompute()

    data = await async_get_config_entry_diagnostics(hass, entry)
    assert "wohnzimmer" in data["areas"]
    assert data["rules"]["errors"] == []
    assert data["rules"]["loaded"]  # the hausintern rulesets are listed
    assert data["house"]["at_home"] is True
    assert data["runtime"]["wohnzimmer"]["mode"] == "Auto"


async def test_unload_and_setup_entry_again(hass: HomeAssistant) -> None:
    """Unload must drop entities and services; setup must work again."""
    from homeassistant.config_entries import ConfigEntryState

    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    entry = await setup_de(hass)
    assert hass.states.get("select.dynamic_environment_hausmodus") is not None

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    st = hass.states.get("select.dynamic_environment_hausmodus")
    assert st is None or st.state == "unavailable"  # restored placeholder only
    assert not hass.services.has_service(DOMAIN, "recompute")

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert hass.services.has_service(DOMAIN, "recompute")
    hass.states.async_set("person.rene", "home")
    await hass.async_block_till_done()
    assert hass.states.get("select.dynamic_environment_hausmodus").state == "Auto"


async def test_export_import_roundtrip(hass: HomeAssistant) -> None:
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    await setup_de(hass)
    coord = coord_of(hass)

    await hass.services.async_call(DOMAIN, "export", {}, blocking=True)
    await hass.async_block_till_done()
    export_dir = Path(hass.config.path("dynamic_environment"))
    exports = sorted(export_dir.glob("export_*.yaml"))
    assert exports, "no export file written"

    def _tune(cfg) -> None:
        cfg.areas["wohnzimmer"].schranken["eco_delta"] = 4.5

    coord.store.mutate(_tune)
    assert coord.config.areas["wohnzimmer"].bound("eco_delta") == 4.5

    await hass.services.async_call(
        DOMAIN, "import", {"datei": str(exports[0])}, blocking=True
    )
    await hass.async_block_till_done()
    assert coord.config.areas["wohnzimmer"].bound("eco_delta") == 2.0


async def test_config_flow_end_to_end(hass: HomeAssistant) -> None:
    area_registry = ar.async_get(hass)
    for name in ("wohnzimmer", "kuche", "flur"):
        area_registry.async_create(name)
    hass.states.async_set("binary_sensor.tuer_flur_kueche", "on")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["step_id"] == "user"

    async def submit(flow_id: str, data: dict) -> dict:
        return await hass.config_entries.flow.async_configure(flow_id, data)

    result = await submit(result["flow_id"], {})
    assert result["step_id"] == "global"
    result = await submit(result["flow_id"], {})
    assert result["step_id"] == "bereiche"
    result = await submit(result["flow_id"], {"bereiche": ["wohnzimmer", "flur"]})
    assert result["step_id"] == "area_klasse"

    classes = iter(["bewohnt", "transit"])
    while result["step_id"] == "area_klasse":
        result = await submit(result["flow_id"], {"klasse": next(classes)})
        assert result["step_id"] == "area_rollen"
        result = await submit(result["flow_id"], {})  # accept (empty) proposals
        assert result["step_id"] == "area_domains"
        result = await submit(
            result["flow_id"], {"dom_licht": True, "dom_beschattung": False}
        )
    assert result["step_id"] == "graph"
    result = await submit(
        result["flow_id"],
        {
            "sensor": "binary_sensor.tuer_flur_kueche",
            "zwischen": ["flur", "wohnzimmer"],
        },
    )
    assert result["step_id"] == "graph"
    result = await submit(result["flow_id"], {})  # no more edges → menu
    assert result["type"] == "menu"
    result = await submit(result["flow_id"], {"next_step_id": "anlegen"})
    assert result["type"] == "create_entry"

    await hass.async_block_till_done()
    assert hass.states.get("select.dynamic_environment_hausmodus") is not None

    # single entry: a second flow aborts
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] == "abort"
    assert result["reason"] == "single_entry_allowed"


async def test_aufgaben_cleaning_schedule(hass: HomeAssistant) -> None:
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    start = async_mock_service(hass, "vacuum", "start")
    home = async_mock_service(hass, "vacuum", "return_to_base")
    await setup_de(hass)
    coord = coord_of(hass)

    hass.states.async_set("person.rene", "home")
    hass.states.async_set("vacuum.staubsauger", "docked")
    # the setup tick already saw an empty room and started a run
    await coord.force_recompute()
    assert start, "empty area inside the time window must be cleaned"
    start.clear()

    # running: single lane, nothing re-issued
    hass.states.async_set("vacuum.staubsauger", "cleaning")
    await coord.force_recompute()
    await coord.force_recompute()
    assert not start and not home

    # docked again → run finished; the interval blocks an immediate retry
    hass.states.async_set("vacuum.staubsauger", "docked")
    await coord.force_recompute()
    await coord.force_recompute()
    assert not start

    # occupied → not cleaned even when explicitly re-queued
    controller = coord._controller_for("aufgaben")
    assert controller is not None
    hass.states.async_set("binary_sensor.praesenz_wz", "on")
    await coord.force_recompute()
    controller._zuletzt.clear()
    coord.store.mutate(  # the persisted lock goes with the memory one
        lambda cfg: cfg.areas["wohnzimmer"].gelernt.__setitem__("sauge_ende", 0.0)
    )
    await coord.force_recompute()
    assert not start, "occupied area must not be cleaned"

    # empty again → the queue picks it up
    hass.states.async_set("binary_sensor.praesenz_wz", "off")
    await coord.force_recompute()
    assert start, "empty area must be cleaned again after re-queue"


async def test_held_an_true_intent_settles(hass: HomeAssistant) -> None:
    """A permanent re-queue intent must converge — not persist every tick.

    Live found a feedback storm: the an:true intent zeroed the persisted
    run lock on every tick, each write re-scheduled a tick, forever.
    """
    import asyncio

    import yaml

    from custom_components.dynamic_environment.const import (
        DATA_DIR,
        RULESETS_USER_DIR,
    )

    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    async_mock_service(hass, "vacuum", "start")
    async_mock_service(hass, "vacuum", "return_to_base")
    entry = await setup_de(hass)
    coord = coord_of(hass)

    # finish a real run so a persisted lock exists to clear
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("vacuum.staubsauger", "docked")
    await coord.force_recompute()  # setup tick started a run
    hass.states.async_set("vacuum.staubsauger", "cleaning")
    await coord.force_recompute()
    hass.states.async_set("vacuum.staubsauger", "docked")
    await coord.force_recompute()  # run ends, lock persists
    assert entry.data["areas"]["wohnzimmer"]["gelernt"].get("sauge_ende", 0) > 0

    notifies: list[bool] = []
    orig = coord.store.mutate

    def counting(cb, *, notify: bool = True):  # type: ignore[no-untyped-def]
        notifies.append(notify)
        return orig(cb, notify=notify)

    coord.store.mutate = counting  # type: ignore[method-assign]
    user = Path(hass.config.path(DATA_DIR)) / RULESETS_USER_DIR
    user.mkdir(parents=True, exist_ok=True)
    sauger = user / "dauer_saufen.yaml"
    try:
        sauger.write_text(
            yaml.safe_dump(
                [
                    {
                        "id": "dauer_saufen",
                        "domain": "aufgaben",
                        "scope": "flaeche",
                        "when": {"flaeche.klasse": "bewohnt"},
                        "then": {"an": True, "grund": "test"},
                    }
                ],
                allow_unicode=True,
            ),
            "utf-8",
        )
        await coord.async_reload_rules()
        await asyncio.wait_for(hass.async_block_till_done(), timeout=10)
        await asyncio.sleep(0.1)
        await asyncio.wait_for(hass.async_block_till_done(), timeout=10)
        # exactly the one zeroing write — the held intent must then stay quiet
        assert len(notifies) <= 2, notifies
        assert all(not notify for notify in notifies), "must be silent writes"
        assert entry.data["areas"]["wohnzimmer"]["gelernt"].get("sauge_ende") == 0.0
    finally:
        sauger.unlink(missing_ok=True)
        coord.store.mutate = orig  # type: ignore[method-assign]
        await coord.async_reload_rules()


async def test_aufgaben_interval_survives_restart(hass: HomeAssistant) -> None:
    """The finished-run lock is persisted, not just memory (legacy parity)."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    start = async_mock_service(hass, "vacuum", "start")
    async_mock_service(hass, "vacuum", "return_to_base")
    entry = await setup_de(hass)
    coord = coord_of(hass)

    hass.states.async_set("person.rene", "home")
    hass.states.async_set("vacuum.staubsauger", "docked")
    await coord.force_recompute()  # setup tick started a run
    assert start
    hass.states.async_set("vacuum.staubsauger", "cleaning")
    await coord.force_recompute()
    hass.states.async_set("vacuum.staubsauger", "docked")
    await coord.force_recompute()  # run ends and flushes the learned lock
    gelernt = entry.data["areas"]["wohnzimmer"]["gelernt"]
    assert gelernt.get("sauge_ende", 0) > 0, "finish must persist"

    # "restart": fresh coordinators and controllers, same entry.data
    start.clear()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("vacuum.staubsauger", "docked")
    await coord_of(hass).force_recompute()
    await coord_of(hass).force_recompute()
    assert not start, "the interval lock must survive the restart"


async def test_rule_intent_release_reasserts(hass: HomeAssistant) -> None:
    """A lapsed rule intent must not be swallowed by the issue dedup cache."""
    import yaml

    from custom_components.dynamic_environment.const import (
        DATA_DIR,
        RULESETS_USER_DIR,
    )

    on = async_mock_service(hass, "light", "turn_on")
    off = async_mock_service(hass, "light", "turn_off")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("sensor.lux_wz", "30")
    hass.states.async_set("binary_sensor.praesenz_wz", "on")
    await coord.force_recompute()
    assert on, "auto path lights the occupied room"

    user = Path(hass.config.path(DATA_DIR)) / RULESETS_USER_DIR
    user.mkdir(parents=True, exist_ok=True)
    dark = user / "dunkel.yaml"
    # NOTE: PHCC shares one testing_config dir across tests — never leave
    # files behind or every later test inherits the ruleset
    try:
        dark.write_text(
            yaml.safe_dump(
                [
                    {
                        "id": "dunkel",
                        "domain": "licht",
                        "scope": "flaeche",
                        "when": {"flaeche.belegt": True},
                        "then": {"an": False},
                    }
                ]
            ),
            "utf-8",
        )
        on.clear()
        off.clear()
        # note: reload evaluates a tick itself — clear before, assert after
        assert await coord.async_reload_rules() == []
        await coord.force_recompute()
        assert off, "the rule must force the lights off"

        on.clear()
        off.clear()
        dark.unlink()
        assert await coord.async_reload_rules() == []
        await coord.force_recompute()
        assert on, "auto path must re-assert identical payloads after the lapse"
    finally:
        dark.unlink(missing_ok=True)
        assert await coord.async_reload_rules() == []
