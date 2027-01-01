"""Integration tests (pytest-homeassistant-custom-component).

Drive the real entry setup: entities, mode resolution, the lighting and
heating controllers through mocked services, the notification grants and
the export/import round trip. The config flow is covered last.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import homeassistant.util.dt as dt_util
import pytest
from freezegun import freeze_time
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)
from sample_config import raw_for_test_house

from custom_components.dynamic_environment.const import (
    BOUNDS,
    DEFAULT_MANUAL_RELEASE_H,
    DOMAIN,
    DOMAIN_HEATING,
    DOMAIN_LIGHTING,
    DOMAIN_NOTIFICATIONS,
    DOMAIN_SHADING,
    DOMAIN_TASKS,
)
from custom_components.dynamic_environment.coordinator import (
    DynamicEnvironmentCoordinator,
)
from custom_components.dynamic_environment.groups import async_sync_groups


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations) -> Generator[None]:
    yield


@pytest.fixture(autouse=True)
async def _base_platforms(hass: HomeAssistant) -> None:
    # light and cover are set up before any test so the mocked services
    # always sit on top: the dashboard groups (D-2026-125) create real
    # helper entities, whose setup would otherwise replace the mocks
    assert await async_setup_component(hass, "persistent_notification", {})
    assert await async_setup_component(hass, "light", {})
    assert await async_setup_component(hass, "cover", {})


def seed_entity_states(hass: HomeAssistant, raw: dict) -> None:
    """Give configured backend entities a placeholder state.

    Controllers refuse to issue at entities that do not exist (a missing
    target is a silent no-op in HA) — the tests must look like a house
    where the devices are at least paired.
    """
    entities: set[str] = set()
    for area in raw["areas"].values():
        entities.update(area.get("membership", []))
        for listed in area.get("roles", {}).values():
            entities.update(listed)
        for zone in area.get("zones", {}).values():
            entities.update(zone.get("presence", []))
            entities.update(zone.get("lights", []))
    for entity_id in sorted(entities):
        if hass.states.get(entity_id) is None:
            hass.states.async_set(entity_id, "unknown")


async def setup_de(hass: HomeAssistant, raw: dict | None = None) -> MockConfigEntry:
    if raw is None:
        raw = raw_for_test_house()
    seed_entity_states(hass, raw)
    entry = MockConfigEntry(domain=DOMAIN, title="Dynamic Environment", data=raw)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def coord_of(hass: HomeAssistant) -> DynamicEnvironmentCoordinator:
    return next(iter(hass.data[DOMAIN]["entries"].values()))


@contextmanager
def frozen_clock(instant: str):
    """Freeze the clock *and* pin the wall-time zone.

    The integration reads the wall clock through ``dt_util.now()``; the
    test harness ships ``US/Pacific`` as the default zone, which would
    slide the frozen instant's minutes around. Inside this context the
    frozen instant *is* the wall time; the yielded freezer can still
    ``tick`` it forward (D-2026-94's attempt waits need that).
    """
    old = dt_util.DEFAULT_TIME_ZONE
    dt_util.DEFAULT_TIME_ZONE = ZoneInfo("UTC")
    try:
        with freeze_time(instant) as frozen:
            yield frozen
    finally:
        dt_util.DEFAULT_TIME_ZONE = old


async def test_setup_creates_named_entities(hass: HomeAssistant) -> None:
    async_mock_service(hass, "light", "turn_off")
    await setup_de(hass)
    for entity_id, expected in [
        ("select.dynamic_environment_house_mode", "Auto"),
        ("select.dynamic_environment_living_room_mode", "Follow house"),
        ("select.dynamic_environment_hallway_mode", "Auto (derive)"),
        ("number.dynamic_environment_living_room_lux_min", "45"),
        ("switch.dynamic_environment_living_room_lighting", "on"),
        ("switch.dynamic_environment_kitchen_heating", "off"),
        ("binary_sensor.dynamic_environment_living_room_occupied", "off"),
        ("sensor.dynamic_environment_house_mode_source", "presence"),
        ("sensor.dynamic_environment_house_mode_hypothetical", None),
        ("sensor.dynamic_environment_living_room_hypothetical", None),
    ]:
        state = hass.states.get(entity_id)
        assert state is not None, f"missing {entity_id}"
        if expected is not None:
            try:
                assert float(state.state) == float(expected), (entity_id, state.state)
            except ValueError:
                assert state.state == expected, (entity_id, state.state)


async def test_translated_display_names(
    hass: HomeAssistant, area_registry: ar.AreaRegistry
) -> None:
    """Display names are translated, area-prefixed, and free of the
    ``dynamic_environment`` prefix; entity_ids stay stable (D-2026-22)."""
    area_registry.async_create("Living Room")
    await setup_de(hass)
    expected = {
        "select.dynamic_environment_house_mode": "House mode",
        "select.dynamic_environment_living_room_mode": "Living Room Mode",
        "number.dynamic_environment_living_room_lux_max": "Living Room Max Brightness",
        "number.dynamic_environment_living_room_eco_delta": "Living Room Eco Reduction",
        "switch.dynamic_environment_living_room_lighting": "Living Room Lighting",
        "binary_sensor.dynamic_environment_living_room_occupied": (
            "Living Room Occupied"
        ),
        "binary_sensor.dynamic_environment_living_room_manual_override": (
            "Living Room Manual Override"
        ),
        "sensor.dynamic_environment_living_room_away_in": (
            "Living Room Expected Away In"
        ),
        "sensor.dynamic_environment_house_mode_source": "House Mode Source",
        "sensor.dynamic_environment_living_room_hypothetical": (
            "Living Room Hypothetical Mode"
        ),
        "sensor.dynamic_environment_house_mode_hypothetical": (
            "House Hypothetical Mode"
        ),
    }
    for entity_id, name in expected.items():
        state = hass.states.get(entity_id)
        assert state is not None, f"missing {entity_id}"
        assert state.attributes["friendly_name"] == name, entity_id
        assert "dynamic_environment" not in state.attributes["friendly_name"]


async def test_rooms_appear_as_devices(
    hass: HomeAssistant, area_registry: ar.AreaRegistry
) -> None:
    """Each configured room is one controller device carrying the area's
    entities and placed in that HA area; house entities stay device-less
    (D-2026-27)."""
    from homeassistant.helpers import device_registry as device_registry
    from homeassistant.helpers import entity_registry as entity_registry

    area_registry.async_create("Living Room")
    entry = await setup_de(hass)
    devices = device_registry.async_get(hass)
    dev = devices.async_get_device_by_identifier(
        (DOMAIN, "area:living_room"), entry.entry_id
    )
    assert dev is not None
    assert dev.name == "Living Room"
    assert dev.area_id == "living_room"
    registry = entity_registry.async_get(hass)
    room_entity = registry.async_get("number.dynamic_environment_living_room_lux_max")
    assert room_entity is not None and room_entity.device_id == dev.id
    house_entity = registry.async_get("select.dynamic_environment_house_mode")
    assert house_entity is not None and house_entity.device_id is None


async def test_stale_entries_are_pruned_on_setup(
    hass: HomeAssistant, area_registry: ar.AreaRegistry
) -> None:
    """Registry entries of ours that no platform provides (removed area,
    disabled controller) are gone after the next setup (D-2026-27)."""
    from homeassistant.helpers import entity_registry as entity_registry

    area_registry.async_create("Living Room")
    entry = await setup_de(hass)
    registry = entity_registry.async_get(hass)
    stale = registry.async_get_or_create(
        "number",
        DOMAIN,
        f"{DOMAIN}:{entry.entry_id}:living_room:bound:legacy_thing",
        suggested_object_id="dynamic_environment_living_room_legacy_thing",
        config_entry=entry,
    )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entity_registry.async_get(hass).async_get(stale.entity_id) is None
    # live entities survive the prune
    assert (
        entity_registry.async_get(hass).async_get(
            "number.dynamic_environment_living_room_lux_max"
        )
        is not None
    )


async def test_translated_display_names_german(
    hass: HomeAssistant, area_registry: ar.AreaRegistry
) -> None:
    """Every entity shows the German name when the instance language is de."""
    hass.config.language = "de"
    area_registry.async_create("Living Room")
    await setup_de(hass)
    # english-ok: begin — this test asserts the German translation itself
    expected = {
        "select.dynamic_environment_house_mode": "Hausmodus",
        "select.dynamic_environment_living_room_mode": "Living Room Modus",
        "number.dynamic_environment_living_room_lux_max": "Living Room Max. Helligkeit",
        "number.dynamic_environment_living_room_eco_delta": (
            "Living Room Eco-Absenkung"
        ),
        "number.dynamic_environment_living_room_ducking_level": (
            "Living Room Benachrichtigungs-Ducking"
        ),
        "switch.dynamic_environment_living_room_lighting": "Living Room Beleuchtung",
        "binary_sensor.dynamic_environment_living_room_manual_override": (
            "Living Room Manuelle Übersteuerung"
        ),
        "sensor.dynamic_environment_house_mode_source": "Hausmodus-Quelle",
    }
    # english-ok: end
    for entity_id, name in expected.items():
        state = hass.states.get(entity_id)
        assert state is not None, f"missing {entity_id}"
        assert state.attributes["friendly_name"] == name, (
            entity_id,
            state.attributes["friendly_name"],
        )
    # no entity anywhere keeps the technical prefix or an English fallback
    for state in hass.states.async_all():
        if "dynamic_environment" not in state.entity_id:
            continue
        friendly = state.attributes["friendly_name"]
        assert "dynamic_environment" not in friendly, state.entity_id
        assert friendly not in {
            "Living Room Shading Position",
            "Living Room Notification Ducking",
        }, state.entity_id


async def test_sleeping_zone_and_alarm_end_the_night(hass: HomeAssistant) -> None:
    """D-2026-24: beds/sleep zones mark the area asleep; an alarm ends night."""
    from homeassistant.helpers import entity_registry as entity_registry

    raw = raw_for_test_house()
    person = raw["global"]["persons"][0]
    person["bedroom"] = "living_room"
    person["alarm"] = "binary_sensor.alex_alarm"
    person["bed_sides"] = [
        {"name": "left", "side": "left", "entity": "binary_sensor.bed_left"}
    ]
    raw["areas"]["living_room"].setdefault("zones", {})["sofa"] = {
        "presence": ["binary_sensor.sofa_zone"],
        "lights": [],
        "sleep": True,
    }
    # bind the bed sensor to the living room through the entity registry
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "binary_sensor",
        "template",
        "bed-left-uid",
        suggested_object_id="bed_left",
    )
    reg.async_update_entity("binary_sensor.bed_left", area_id="living_room")
    seed_entity_states(hass, raw)
    hass.states.async_set("binary_sensor.alex_alarm", "off")
    hass.states.async_set("binary_sensor.sofa_zone", "off")
    hass.states.async_set("binary_sensor.bed_left", "off")
    hass.states.async_set("person.rene", "home")
    await setup_de(hass, raw)
    coord = coord_of(hass)

    # alarm entity is watched, sleeping starts out off (D-2026-24; the
    # sleeping *binary sensor* was retired in D-2026-120 — the fact
    # lives on for the wake logic, it just speaks no entity any more)
    assert "binary_sensor.alex_alarm" in coord._watched
    assert not coord.areas["living_room"].sleeping
    assert (
        hass.states.get("binary_sensor.dynamic_environment_living_room_sleeping")
        is None
    )

    # occupied bed side → someone sleeps here (exercises the wake-state loop)
    hass.states.async_set("binary_sensor.bed_left", "on")
    await coord.force_recompute()
    assert coord.areas["living_room"].sleeping

    # occupied sleep zone keeps the area asleep without a person bed
    hass.states.async_set("binary_sensor.bed_left", "off")
    await coord.force_recompute()
    assert not coord.areas["living_room"].sleeping
    hass.states.async_set("binary_sensor.sofa_zone", "on")
    await coord.force_recompute()
    assert coord.areas["living_room"].sleeping

    # someone lies there while the alarm rings — while the alarm is
    # speaking, the night is not over (D-2026-186): the morning begins
    # with silence, never against a ringing alarm
    hass.states.async_set("binary_sensor.bed_left", "on")
    await coord.force_recompute()
    hass.states.async_set("binary_sensor.alex_alarm", "on")
    await coord.force_recompute()
    assert coord.areas["living_room"].wake_held, (
        "no morning against a ringing alarm (D-2026-186)"
    )
    # the alarm also counts as motion for the awake detection
    await coord.force_recompute()
    awake = coord.areas["living_room"].awake["person.rene:left"]
    assert awake.awake or awake.movements  # fed with motion=True
    # silenced — the rung alarm has its say (D-2026-24): the night is
    # over now, inside the band and all, and away is expected
    hass.states.async_set("binary_sensor.alex_alarm", "off")
    await coord.force_recompute()
    assert not coord.areas["living_room"].wake_held
    assert coord.areas["living_room"].away_in_min == 0


async def test_wake_bands_drive_the_morning_gate(hass: HomeAssistant) -> None:
    """D-2026-90: the band answers for the morning — no band and no
    sensor holds nothing, an occupied bed holds without a clock, and a
    band whose end passed releases even the bed."""
    from homeassistant.helpers import entity_registry as entity_registry

    from custom_components.dynamic_environment.engine.timeutil import minutes_of
    from custom_components.dynamic_environment.models import WakeTime

    raw = raw_for_test_house()
    person = raw["global"]["persons"][0]
    person["bedroom"] = "living_room"
    today = dt_util.now().weekday()
    # a band deliberately *not* covering today
    person["wake_times"] = [
        {"days": [(today + 1) % 7], "start": "06:30", "end": "07:30"}
    ]
    person["bed_sides"] = [
        {"name": "left", "side": "left", "entity": "binary_sensor.bed_left"}
    ]
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "binary_sensor",
        "template",
        "bed-left-uid",
        suggested_object_id="bed_left",
    )
    reg.async_update_entity("binary_sensor.bed_left", area_id="living_room")
    seed_entity_states(hass, raw)
    hass.states.async_set("binary_sensor.bed_left", "off")
    hass.states.async_set("person.rene", "home")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    lr = coord.areas["living_room"]

    # no band for this weekday, no sensor speaking — nothing holds
    assert lr.wake_held is False

    # the occupied bed becomes the only authority without a band
    hass.states.async_set("binary_sensor.bed_left", "on")
    await coord.force_recompute()
    assert lr.wake_held is True

    # a band whose end has passed (midnight) releases even the bed —
    # the snooze grace ran out, whatever still lies there
    band = coord.config.global_.persons[0].wake_times
    band[:] = [WakeTime(days=list(range(7)), start="00:00", end="00:00")]
    await coord.force_recompute()
    assert lr.wake_held is False

    # inside a live band the occupied bed holds again …
    band[:] = [WakeTime(days=list(range(7)), start="23:00", end="23:59")]
    await coord.force_recompute()
    if minutes_of(dt_util.now()) < 23 * 60 + 59:
        assert lr.wake_held is True

    # … and an empty bed releases at any time of the band
    hass.states.async_set("binary_sensor.bed_left", "off")
    await coord.force_recompute()
    assert lr.wake_held is False


def _snooze_house(raw: dict, snooze_min: int) -> dict:
    """The test house as a bedroom: rene sleeps in the living room, the
    band ends at eight, the alarm is a sensor and gets a snooze (D-2026-117)."""
    person = raw["global"]["persons"][0]
    person["bedroom"] = "living_room"
    person["alarm"] = "binary_sensor.alex_alarm"
    person["alarm_snooze_min"] = snooze_min
    person["wake_times"] = [{"days": list(range(7)), "start": "06:00", "end": "08:00"}]
    person["bed_sides"] = [
        {"name": "left", "side": "left", "entity": "binary_sensor.bed_left"}
    ]
    return raw


async def test_a_snoozing_alarm_holds_the_morning(
    hass: HomeAssistant,
) -> None:
    """D-2026-117: the alarm rings at the wake band's very end — with a
    snooze configured the morning does not begin in that second. The
    ringing is respected for its minutes, the window outlives the
    silencing, and only when it runs out does the house wake."""
    from homeassistant.helpers import entity_registry as entity_registry

    raw = _snooze_house(raw_for_test_house(), 10)
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "binary_sensor",
        "template",
        "bed-left-uid",
        suggested_object_id="bed_left",
    )
    reg.async_update_entity("binary_sensor.bed_left", area_id="living_room")
    seed_entity_states(hass, raw)
    hass.states.async_set("binary_sensor.alex_alarm", "off")
    hass.states.async_set("binary_sensor.bed_left", "on")
    hass.states.async_set("person.rene", "home")
    with frozen_clock("2026-06-22 07:55:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        lr = coord.areas["living_room"]
        assert lr.wake_held is True, "inside the band the bed holds"

        # 08:00 — the alarm rings as the band ends. Without a snooze
        # this second would open the blinds (D-2026-24)
        clock.tick(timedelta(minutes=5))
        hass.states.async_set("binary_sensor.alex_alarm", "on")
        await coord.force_recompute()
        assert lr.wake_held is True, "the ringing alarm is respected"

        # silenced a minute later — the grace window outlives the ringing
        clock.tick(timedelta(minutes=1))
        hass.states.async_set("binary_sensor.alex_alarm", "off")
        await coord.force_recompute()
        assert lr.wake_held is True, "the snooze runs on in silence"

        # 08:06 — still inside the window …
        clock.tick(timedelta(minutes=6))
        await coord.force_recompute()
        assert lr.wake_held is True

        # … and at 08:11 the ten minutes since the ring have run out:
        # the alarm was heard — the bed wakes, the day begins
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()
        assert lr.wake_held is False, "after the snooze the morning comes"
        assert lr.awake["person.rene:left"].awake is True, "the ring woke them"
        assert lr.sleeping is False
        assert lr.away_in_min == 0.0


async def test_an_alarm_outrunning_its_snooze_ends_the_night(
    hass: HomeAssistant,
) -> None:
    """D-2026-117/186: a snooze is a grace, not a mute — but an alarm
    that is still speaking past its minutes no longer opens the blinds:
    the sleeper's heat may rise, a body still lies in bed, and the
    morning begins with silence, never against the ringing."""
    from homeassistant.helpers import entity_registry as entity_registry

    raw = _snooze_house(raw_for_test_house(), 5)
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "binary_sensor",
        "template",
        "bed-left-uid",
        suggested_object_id="bed_left",
    )
    reg.async_update_entity("binary_sensor.bed_left", area_id="living_room")
    seed_entity_states(hass, raw)
    hass.states.async_set("binary_sensor.alex_alarm", "off")
    hass.states.async_set("binary_sensor.bed_left", "on")
    hass.states.async_set("person.rene", "home")
    with frozen_clock("2026-06-22 06:55:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        lr = coord.areas["living_room"]
        assert lr.wake_held is True

        # 07:00 — the alarm rings well inside the band; for five minutes
        # the snooze holds the night …
        clock.tick(timedelta(minutes=5))
        hass.states.async_set("binary_sensor.alex_alarm", "on")
        await coord.force_recompute()
        assert lr.wake_held is True, "the snooze is granted"
        clock.tick(timedelta(minutes=3))
        await coord.force_recompute()
        assert lr.wake_held is True

        # … at 07:05 it is still going. Their heat rises (D-2026-117) —
        # but no blind rises against a still speaking alarm
        # (D-2026-186): the gate holds on.
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        assert lr.wake_held is True, "no morning against a ringing alarm"
        assert lr.awake["person.rene:left"].awake is True

        # silenced — the answered ring is the morning's proof, away is
        # expected now
        hass.states.async_set("binary_sensor.alex_alarm", "off")
        await coord.force_recompute()
        assert lr.wake_held is False, "silence after the ring ends the night"
        assert lr.away_in_min == 0.0


async def test_house_mode_sources_and_transit_derivation(hass: HomeAssistant) -> None:
    await setup_de(hass)
    coord = coord_of(hass)
    assert coord.house.mode == "Away"  # nobody home
    assert coord.house.source == "presence"

    hass.states.async_set("person.rene", "home")
    await coord.force_recompute()
    assert coord.house.mode == "Auto"

    # living_room on Party → transit hallway derives the most active mode
    await hass.services.async_call(
        "select",
        "select_option",
        {
            "entity_id": "select.dynamic_environment_living_room_mode",
            "option": "Party",
        },
        blocking=True,
    )
    await coord.force_recompute()
    assert coord.areas["hallway"].mode == "Party"

    # Manual freezes the house resolution
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.dynamic_environment_house_mode", "option": "Manual"},
        blocking=True,
    )
    await coord.force_recompute()
    assert coord.house.mode == "Manual"
    assert coord.house.source == "manual"


async def test_plug_lamp_promoted_to_lighting(hass: HomeAssistant) -> None:
    """D-2026-102: a plug drives a lamp only when the household says so.

    Auto-discovery keeps plugs (and a blind's switches) out of the
    lighting whatever stands in the room; an explicit role moves one
    into a lighting role, and power commands reach it through the
    generic services — HA rejects ``light.turn_on`` at a switch."""
    from homeassistant.helpers import entity_registry as er

    from custom_components.dynamic_environment.const import ROLE_MAIN_LIGHT

    reg = er.async_get(hass)
    for name in ("lr_plug", "lr_dumb_plug"):
        entry = reg.async_get_or_create(
            "switch", "test", name, suggested_object_id=name
        )
        reg.async_update_entity(entry.entity_id, area_id="living_room")
    raw = raw_for_test_house()
    raw["areas"]["living_room"]["entities"] = {
        "switch.lr_plug": {"role": "main_light"},
    }
    # _apply_auto buckets live states — both plugs must be present at setup
    hass.states.async_set("switch.lr_plug", "off")
    hass.states.async_set("switch.lr_dumb_plug", "off")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    area = coord.config.areas["living_room"]
    assert "switch.lr_plug" in area.role(ROLE_MAIN_LIGHT), "promoted by role"
    assert "switch.lr_dumb_plug" not in area.role(ROLE_MAIN_LIGHT)

    lighting = next(c for c in coord.controllers if c.domain == "lighting")
    light_calls = async_mock_service(hass, "light", "turn_on")
    power_calls = async_mock_service(hass, "homeassistant", "turn_on")
    # issue() never fires at ghosts — the states must exist
    hass.states.async_set("light.lr_ceiling", "off")
    hass.states.async_set("switch.lr_plug", "off")
    assert await lighting.issue(
        "light",
        "turn_on",
        entity_id=["light.lr_ceiling", "switch.lr_plug"],
        brightness=200,
    )
    assert [c.data["entity_id"] for c in light_calls] == [["light.lr_ceiling"]]
    assert light_calls[0].data["brightness"] == 200
    assert [c.data for c in power_calls] == [{"entity_id": ["switch.lr_plug"]}], (
        "a switch takes power, not brightness"
    )

    # and a hand on the plug lamp — app or the plug's own button — is a
    # hand like any other: the house keeps its hands off the lamp now
    # (D-2026-103)
    hass.states.async_set("switch.lr_plug", "on")
    await hass.async_block_till_done()
    assert "switch.lr_plug" in coord.areas["living_room"].held


async def test_role_none_retires_entities_to_plain_facts(
    hass: HomeAssistant,
) -> None:
    """D-2026-105: a retired entity belongs to no controller at all.

    Home Assistant mislabels devices — a "lamp" that is really only a
    socket, a cover that is a projector screen. *Role none* retires
    them: neither explicit role lists, auto-discovery, nor configured
    openings may claim them again, while everything unretained keeps
    running as before.
    """
    on_calls = async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    from homeassistant.helpers import entity_registry as er

    reg = er.async_get(hass)
    for name in ("kitchen_deco", "kitchen_deco2"):
        entry = reg.async_get_or_create("light", "test", name, suggested_object_id=name)
        reg.async_update_entity(entry.entity_id, area_id="kitchen")
    hass.states.async_set("light.kitchen_deco", "off")
    hass.states.async_set("light.kitchen_deco2", "off")
    raw = raw_for_test_house()
    raw["areas"]["living_room"]["entities"] = {"light.lr_ceiling": {"role": "none"}}
    raw["areas"]["kitchen"]["entities"] = {
        # the fake blind behind a configured opening retires with it
        "cover.kitchen_west": {"role": "none"},
        # the mislabelled lamp never joins the lighting...
        "light.kitchen_deco": {"role": "none"},
        # ...while its unretained neighbour is auto-discovered as usual
    }
    await setup_de(hass, raw)
    coord = coord_of(hass)

    lr = coord.config.areas["living_room"]
    assert "light.lr_ceiling" not in lr.role("main_light")
    assert "light.lr_floor_lamp" in lr.role("main_light")
    assert not lr.controlled_by("light.lr_ceiling")

    kit = coord.config.areas["kitchen"]
    assert "light.kitchen_deco" not in kit.role("main_light")
    assert "light.kitchen_deco2" in kit.role("main_light")
    covers = [w.cover for w in kit.all_windows()]
    assert "cover.kitchen_west" not in covers
    assert "cover.kitchen_south" in covers

    # and the household feels it: the room lights up — over the retired
    # lamp, which the house no longer touches
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    hass.states.async_set("sensor.lux_lr", "30")
    await coord.force_recompute()
    lit = {
        e
        for call in on_calls
        for e in (
            call.data["entity_id"]
            if isinstance(call.data.get("entity_id"), list)
            else [call.data.get("entity_id")]
        )
    }
    assert "light.lr_floor_lamp" in lit
    assert not {"light.lr_ceiling", "light.kitchen_deco"} & lit


async def test_automation_flips_count_as_hands_for_lighting(
    hass: HomeAssistant,
) -> None:
    """D-2026-103: a smart switch behind an automation is still a hand.

    The context cannot tell a button press from a night scene, but the
    press itself speaks on the bus — so a lighting flip through an
    automation is a hand only right after a seen interaction. A flip
    without one (a scene, a schedule, a simulation) is not, an
    attribute-only move never is, and blinds keep answering other
    automations untouched."""
    from homeassistant.const import EVENT_STATE_CHANGED
    from homeassistant.core import Context, State

    await setup_de(hass)
    coord = coord_of(hass)
    automation = Context(parent_id="automation-run")

    def flip(entity_id: str, to: str, frm: str) -> None:
        hass.bus.async_fire(
            EVENT_STATE_CHANGED,
            {
                "entity_id": entity_id,
                "old_state": State(entity_id, frm),
                "new_state": State(entity_id, to),
            },
            context=automation,
        )

    def press() -> None:
        # the standardized event domain — a Zigbee button's single press
        hass.bus.async_fire(
            "event",
            {"entity_id": "event.lr_button", "event_type": "button_single"},
        )

    # a night scene flips the light with no press before → no hand
    flip("light.lr_ceiling", "off", "on")
    await hass.async_block_till_done()
    assert "light.lr_ceiling" not in coord.areas["living_room"].held

    # a press, and the automation behind the button switches off → hold
    press()
    await hass.async_block_till_done()
    flip("light.lr_ceiling", "on", "off")
    await hass.async_block_till_done()
    assert "light.lr_ceiling" in coord.areas["living_room"].held

    # an automation that only trims attributes → no hand, even right
    # after a press (adaptive lighting moves no switch)
    press()
    await hass.async_block_till_done()
    hass.bus.async_fire(
        EVENT_STATE_CHANGED,
        {
            "entity_id": "light.lr_floor_lamp",
            "old_state": State("light.lr_floor_lamp", "on", {"brightness": 128}),
            "new_state": State("light.lr_floor_lamp", "on", {"brightness": 200}),
        },
        context=automation,
    )
    await hass.async_block_till_done()
    assert "light.lr_floor_lamp" not in coord.areas["living_room"].held

    # a blind flipped right after a press still stays drivable
    press()
    await hass.async_block_till_done()
    flip("cover.kitchen_west", "closed", "open")
    await hass.async_block_till_done()
    assert "cover.kitchen_west" not in coord.areas["kitchen"].held


async def test_lighting_auto_flow_and_override(hass: HomeAssistant) -> None:
    on_calls = async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    await setup_de(hass)

    hass.states.async_set("person.rene", "home")  # house → Auto
    hass.states.async_set("sensor.lux_lr", "30")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    coord = coord_of(hass)
    await coord.force_recompute()

    lit = [c.data.get("entity_id") for c in on_calls]
    assert ["light.lr_ceiling"] in lit and ["light.lr_floor_lamp"] in lit

    # a human switches a light (own context, no parent) → per-entity hold.
    # The lamp reported a real state first — a device merely announcing
    # itself is not a hand (D-2026-53)
    hass.states.async_set("light.lr_ceiling", "on", {"brightness": 200})
    await hass.async_block_till_done()
    hass.states.async_set("light.lr_ceiling", "off")
    await hass.async_block_till_done()
    assert coord.areas["living_room"].held.keys() == {"light.lr_ceiling"}
    await coord.force_recompute()  # refresh entity states
    state = hass.states.get(
        "binary_sensor.dynamic_environment_living_room_manual_override"
    )
    assert state is not None and state.state == "on"

    # the held lamp is untouched; the rest of the room keeps being driven
    # (the floor lamp already sits at its look value — dedup stays quiet)
    on_calls.clear()
    await coord.force_recompute()
    touched = [c.data.get("entity_id") for c in on_calls]
    assert ["light.lr_ceiling"] not in touched

    # releasing the hold gives the lamp back to the automation
    on_calls.clear()
    coord.release_holds(["light.lr_ceiling"], None)
    await coord.force_recompute()
    lit_now = [c.data.get("entity_id") for c in on_calls]
    assert ["light.lr_ceiling"] in lit_now, "released lamp must follow the look"


async def test_outlet_role_names_the_socket_under_the_switch(
    hass: HomeAssistant,
) -> None:
    """D-2026-109: the truth label for a switch HA cannot know is a plug.

    Some sockets never report their outlet class — the role *outlet*
    states the truth the household knows: the thing is driven by no
    controller and senses nothing, and above all it never masquerades
    as a lamp, not even when a hand-written config lets a zone ride
    along.
    """
    async_mock_service(hass, "homeassistant", "turn_on")
    from homeassistant.helpers import entity_registry as er

    reg = er.async_get(hass)
    entry = reg.async_get_or_create(
        "switch", "test", "kitchen_socket", suggested_object_id="kitchen_socket"
    )
    reg.async_update_entity(entry.entity_id, area_id="kitchen")
    hass.states.async_set("switch.kitchen_socket", "off")
    raw = raw_for_test_house()
    raw["global"]["zones"] = {
        "sofa": {"presence": [], "rooms": ["kitchen"], "sleep": False}
    }
    raw["areas"]["kitchen"]["entities"] = {
        # a hand-edited config may pair the truth with a zone — the
        # outlet still rides no zone light
        "switch.kitchen_socket": {"role": "outlet", "zone": "sofa"},
    }
    await setup_de(hass, raw)
    coord = coord_of(hass)
    kit = coord.config.areas["kitchen"]
    assert "switch.kitchen_socket" not in kit.role("main_light")
    assert "switch.kitchen_socket" in kit.role("outlet"), "the label survives"
    assert not kit.controlled_by("switch.kitchen_socket")
    zone = kit.zones["sofa"]
    assert [light.entity for light in zone.lights] == [], "a socket is no lamp"


async def test_switch_can_say_it_only_senses(hass: HomeAssistant) -> None:
    """D-2026-110: a mislabelled sensor behind a switch state.

    Relay modules and Zigbee relays in sensor mode reach Home
    Assistant as switches although they report doors, openings and
    people — the reading roles ask nothing an on/off state cannot
    tell. An explicit reading role joins the role's readers, while
    the switch stays what it is to the house: informed about, never
    commanded, never held as a hand.
    """
    from homeassistant.helpers import entity_registry as er

    reg = er.async_get(hass)
    for name in ("kitchen_reed", "kitchen_button"):
        entry = reg.async_get_or_create(
            "switch", "test", name, suggested_object_id=name
        )
        reg.async_update_entity(entry.entity_id, area_id="kitchen")
    hass.states.async_set("switch.kitchen_reed", "off")
    hass.states.async_set("switch.kitchen_button", "off")
    raw = raw_for_test_house()
    raw["areas"]["kitchen"]["entities"] = {
        "switch.kitchen_reed": {"role": "window_contact"},
        "switch.kitchen_button": {"role": "presence"},
    }
    await setup_de(hass, raw)
    coord = coord_of(hass)
    kit = coord.config.areas["kitchen"]
    assert "switch.kitchen_reed" in kit.role("window_contact")
    assert "switch.kitchen_button" in kit.role("presence")
    # the reading roles steer nothing — the switch is no lamp
    assert "switch.kitchen_button" not in kit.role("main_light")
    # and a flip is the sensor speaking, not a hand against the house
    hass.states.async_set("switch.kitchen_button", "on")
    await coord.force_recompute()
    assert "switch.kitchen_button" not in coord.areas["kitchen"].held


async def test_empty_room_ends_override(hass: HomeAssistant) -> None:
    """Legacy parity: an empty room is a fresh start (deaktivierte_lampe)."""
    async_mock_service(hass, "light", "turn_on")
    off_calls = async_mock_service(hass, "light", "turn_off")
    await setup_de(hass)
    coord = coord_of(hass)

    hass.states.async_set("person.rene", "home")
    hass.states.async_set("sensor.lux_lr", "30")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    await coord.force_recompute()

    coord.open_override("living_room", 90.0)
    coord.areas["living_room"].held["light.lr_ceiling"] = dt_util.now()
    await coord.force_recompute()

    # the room empties while the window is open: lights off, window ends
    off_calls.clear()
    hass.states.async_set("binary_sensor.presence_lr", "off")
    await coord.force_recompute()
    assert not coord.areas["living_room"].override_active(dt_util.now())
    assert off_calls, "empty room must switch off the lights even during an override"


async def test_manual_hold_lifecycle_cover_and_climate(hass: HomeAssistant) -> None:
    """D-2026-32: a hand on a device holds it until release or an empty room."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    moves = async_mock_service(hass, "cover", "set_cover_position")
    temps = async_mock_service(hass, "climate", "set_temperature")
    await setup_de(hass)
    coord = coord_of(hass)

    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("sensor.lux_kitchen", "30000", {"unit_of_measurement": "lx"})
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 275.0, "elevation": 30.0}
    )
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.2},
    )
    await coord.force_recompute()

    # --- cover: the human pulls the west blind down → only it is held.
    # The blind sits at a real (reported) position first — announcing a
    # state is not a hand, moving it is (D-2026-53)
    hass.states.async_set("binary_sensor.kitchen_motion", "on")
    await coord.force_recompute()
    hass.states.async_set("cover.kitchen_west", "open", {"current_position": 0})
    await hass.async_block_till_done()
    hass.states.async_set("cover.kitchen_west", "closed", {"current_position": 100})
    await hass.async_block_till_done()
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}

    # the room's Manual Override sensor tells a dashboard who steers and
    # names exactly what is held (D-2026-52) — it catches up on the tick
    # the hold itself schedules
    await coord.force_recompute()
    bs = hass.states.get("binary_sensor.dynamic_environment_kitchen_manual_override")
    assert bs is not None and bs.state == "on"
    assert bs.attributes["held_entities"] == ["cover.kitchen_west"]

    # sun moves to the east: automation would open the west window again —
    # but the held cover stays where the human left it
    moves.clear()
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 90.0, "elevation": 30.0}
    )
    await coord.force_recompute()
    moved = {e for c in moves for e in _cover_targets(c)}
    assert "cover.kitchen_west" not in moved

    # the release service gives it back — and "back" is the automatic
    # rhythm (D-2026-82): the sun sits in the east, so the blind's
    # baseline is open and the next tick re-asserts it
    await hass.services.async_call(
        DOMAIN, "release_override", {"entity_id": "cover.kitchen_west"}, blocking=True
    )
    assert coord.areas["kitchen"].held.keys() == set()
    moves.clear()
    await coord.force_recompute()
    bs = hass.states.get("binary_sensor.dynamic_environment_kitchen_manual_override")
    assert bs.attributes["held_entities"] == []
    assert "cover.kitchen_west" in {e for c in moves for e in _cover_targets(c)}

    # --- climate: a hand turns the thermostat up → held, eco must wait
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 24.0, "current_temperature": 23.5},
    )
    await hass.async_block_till_done()
    assert coord.areas["living_room"].held.keys() == {"climate.lr_thermostat"}

    # the room empties → the hold is released with the last person gone…
    hass.states.async_set("binary_sensor.presence_lr", "off")
    await coord.force_recompute()
    assert coord.areas["living_room"].held.keys() == set()

    # …and the setback ladder runs again (empty since 45 min ≥ eco_delay 30;
    # the release tick just wrote comfort, so jump past the preset hold time)
    coord._flip_times["living_room"] = dt_util.now() - timedelta(minutes=45)
    heating = coord._controller_for("heating")
    # release cleared the preset stamp (D-2026-32) — stamp it 31 min ago
    # (the anti-thrash clock counts minutes of day)
    now_min = dt_util.now().hour * 60 + dt_util.now().minute
    heating._last_write_at["living_room"] = now_min - 31
    temps.clear()
    await coord.force_recompute()
    assert any(
        c.data.get("temperature") == 22.0  # learned comfort 24 - eco delta 2
        and "climate.lr_thermostat" in c.data.get("entity_id", [])
        for c in temps
    ), [c.data for c in temps]


async def test_manual_hold_auto_release_window(hass: HomeAssistant) -> None:
    """D-2026-62: a hand that stays away gives the device back.

    The kitchen's presence sensor stays unreported here, so its rooms are
    never *seen* empty — without the global window a manual hold there
    would be eternal. The hold now expires ``manual_release_h`` hours
    after the last hand on the device, the ``release_override`` service
    still gives it back sooner, and 0 switches the auto-release off.
    """
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    await setup_de(hass, raw)
    coord = coord_of(hass)
    assert coord.config.global_.manual_release_h == 6
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 90.0, "elevation": 30.0}
    )
    await coord.force_recompute()

    # a human pulls the west blind down (a reported state is not a hand)
    hass.states.async_set("cover.kitchen_west", "open", {"current_position": 0})
    await hass.async_block_till_done()
    hass.states.async_set("cover.kitchen_west", "closed", {"current_position": 100})
    await hass.async_block_till_done()
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}

    # inside the window the house keeps its hands off
    moves.clear()
    await coord.force_recompute()
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}
    assert "cover.kitchen_west" not in {e for c in moves for e in _cover_targets(c)}

    # past the horizon the next tick takes the blind back: hold gone and
    # the automatic rhythm re-asserted — the sun sits in the east, so
    # the blind opens (D-2026-82)
    coord.areas["kitchen"].held["cover.kitchen_west"] = dt_util.now() - timedelta(
        hours=7
    )
    await coord.force_recompute()
    assert coord.areas["kitchen"].held.keys() == set()
    assert "cover.kitchen_west" in {e for c in moves for e in _cover_targets(c)}
    bs = hass.states.get("binary_sensor.dynamic_environment_kitchen_manual_override")
    assert bs is not None and bs.state == "off"

    # a new hand holds again — and release_override still works the old
    # way, well inside the window
    hass.states.async_set("cover.kitchen_west", "open", {"current_position": 0})
    await hass.async_block_till_done()
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}
    await hass.services.async_call(
        DOMAIN, "release_override", {"entity_id": "cover.kitchen_west"}, blocking=True
    )
    assert coord.areas["kitchen"].held.keys() == set()

    # 0 disables the auto-release: the hold stands until given back
    coord.config.global_.manual_release_h = 0
    hass.states.async_set("cover.kitchen_west", "closed", {"current_position": 100})
    await hass.async_block_till_done()
    coord.areas["kitchen"].held["cover.kitchen_west"] = dt_util.now() - timedelta(
        hours=100
    )
    await coord.force_recompute()
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}


async def test_a_hand_that_agrees_with_the_house_is_over(hass: HomeAssistant) -> None:
    """D-2026-115: a device standing where the house wants it is back.

    Two blinds get a hand at night: one is closed to the exact night
    position — the very thing the room's rhythm is about to command —
    the other parks half way, against the room's wish. The agreeing
    blind hands itself back silently (no push, no timer); the
    disagreeing one stays held as long as it does disagree.
    """
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["weather_entity"] = "weather.test_sky"
    with frozen_clock("2026-12-21 22:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        assert coord.config.global_.manual_release_h == 8, (
            "the backstop window shrank to 8 h — agreement and the mode"
            " turn are the usual exits now (D-2026-115)"
        )
        hass.states.async_set("weather.test_sky", "clear")
        hass.states.async_set("sun.sun", "below_horizon", {"elevation": -12.0})
        hass.states.async_set("binary_sensor.kitchen_window", "off")
        hass.states.async_set("cover.kitchen_south", "open", {"current_position": 90})
        hass.states.async_set("cover.kitchen_west", "open", {"current_position": 60})
        await coord.force_recompute()

        # two hands: south closes to the night position (device counts
        # from the closed end — fully shut is 0), west parks at 55
        hass.states.async_set("cover.kitchen_south", "closed", {"current_position": 0})
        await hass.async_block_till_done()
        hass.states.async_set("cover.kitchen_west", "open", {"current_position": 55})
        await hass.async_block_till_done()
        assert coord.areas["kitchen"].held.keys() == {
            "cover.kitchen_south",
            "cover.kitchen_west",
        }

        moves.clear()
        await coord.force_recompute()
        assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}, (
            "the blind that agrees is over — the one that disagrees is not"
        )
        assert "cover.kitchen_south" not in {
            e for c in moves for e in _cover_targets(c)
        }, "the hand-back moved nothing (D-2026-115)"
        bs = hass.states.get(
            "binary_sensor.dynamic_environment_kitchen_manual_override"
        )
        assert bs.attributes["held_entities"] == ["cover.kitchen_west"]

        # and it stays back: the rhythm re-asserts its own wish at the
        # very spot the hand left the blind — still no push
        moves.clear()
        await coord.force_recompute()
        assert "cover.kitchen_south" not in {
            e for c in moves for e in _cover_targets(c)
        }
        assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}


async def test_a_lamp_switched_off_in_a_bright_room_gives_itself_back(
    hass: HomeAssistant,
) -> None:
    """D-2026-115: an off lamp in a bright room is the house's own wish —
    the hand that made it happens to be over already."""
    on = async_mock_service(hass, "light", "turn_on")
    off = async_mock_service(hass, "light", "turn_off")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.kitchen_motion", "on")
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("sensor.lux_kitchen", "30000", {"unit_of_measurement": "lx"})
    coord.areas["kitchen"].smoother.value = 30000.0  # skip the slow EMA
    hass.states.async_set("light.kitchen_ceiling", "on", {"brightness": 255})
    await coord.force_recompute()  # bright enough — the house wants it off
    assert coord.areas["kitchen"].held.keys() == set()

    # the human reaches for the very same switch
    hass.states.async_set("light.kitchen_ceiling", "off")
    await hass.async_block_till_done()
    assert coord.areas["kitchen"].held.keys() == {"light.kitchen_ceiling"}

    on.clear()
    off.clear()
    await coord.force_recompute()
    assert coord.areas["kitchen"].held.keys() == set(), (
        "hand and house agree — the hold is over unseen"
    )
    assert not on and not off, "and the hand-back moved nothing"


async def test_a_dialled_to_the_house_temperature_agrees(hass: HomeAssistant) -> None:
    """D-2026-115: a valve the hand left on the ladder's own temperature
    comes back without a single write."""
    temps = async_mock_service(hass, "climate", "set_temperature")
    presets = async_mock_service(hass, "climate", "set_preset_mode")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.2},
    )
    await coord.force_recompute()
    heating = coord._controller_for("heating")
    view = coord.area_view("living_room", dt_util.now())
    want = heating._target(view, heating._ladder(view))

    # a hand turns the dial — and lands exactly on the house's number
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": want, "current_temperature": 20.4},
    )
    await hass.async_block_till_done()
    assert coord.areas["living_room"].held.keys() == {"climate.lr_thermostat"}

    temps.clear()
    presets.clear()
    await coord.force_recompute()
    assert coord.areas["living_room"].held.keys() == set(), (
        "the ladder wants exactly this degree — the hold is over unseen"
    )
    assert not temps and not presets, "and the hand-back wrote nothing"


async def test_a_mode_page_turn_hands_the_room_back(hass: HomeAssistant) -> None:
    """D-2026-115: an automatic mode transition hands the following room
    back to the house — the hand belonged to the old mode. A room with a
    word of its own was carried nowhere, so it keeps its holds."""
    async_mock_service(hass, "cover", "set_cover_position")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 90.0, "elevation": 30.0}
    )
    await coord.force_recompute()

    # a hand on the west blind; the kitchen's motion is never reported,
    # so presence is not what will ever take this hold back
    hass.states.async_set("cover.kitchen_west", "open", {"current_position": 0})
    await hass.async_block_till_done()
    hass.states.async_set("cover.kitchen_west", "closed", {"current_position": 100})
    await hass.async_block_till_done()
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}
    assert coord.areas["kitchen"].mode == "Auto"

    # the household leaves the house — the following room is carried into
    # *Away*, and the page turn hands its held blind back
    hass.states.async_set("person.rene", "not_home")
    await coord.force_recompute()
    assert coord.areas["kitchen"].mode == "Away"
    assert coord.areas["kitchen"].held.keys() == set()

    # a room that spoke its own word keeps holding across the same turn:
    # it chose *Eco*, the house leaving for *Away* never moves it (D-2026-113)
    coord.async_set_select("kitchen", "Eco")
    await coord.force_recompute()
    hass.states.async_set("cover.kitchen_west", "open", {"current_position": 0})
    await hass.async_block_till_done()
    hass.states.async_set("cover.kitchen_west", "closed", {"current_position": 100})
    await hass.async_block_till_done()
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}
    hass.states.async_set("person.rene", "home")
    await coord.force_recompute()
    assert coord.areas["kitchen"].mode == "Eco"
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}, (
        "an own-will room hands itself back — its own select is the one"
    )


async def test_hold_survives_a_presence_blind_corner(hass: HomeAssistant) -> None:
    """D-2026-81: an operator the sensors never saw keeps the device.

    The reported bug: a hand on the blinds in a room whose presence
    sensor does not notice the operator — the empty-release fired on
    the next tick and the shading engine immediately opened the blinds
    the human had just closed, over and over. An "empty" reading says
    nothing about someone the sensors never saw; only a hold presence
    confirmed since the hand may end that way. Presence sensorry stays
    entirely optional — unconfirmed holds still end with the
    auto-release horizon, sensorless rooms included.
    """
    moves = async_mock_service(hass, "cover", "set_cover_position")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("binary_sensor.kitchen_motion", "off")
    hass.states.async_set("sensor.lux_kitchen", "30000", {"unit_of_measurement": "lx"})
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 275.0, "elevation": 30.0}
    )
    await coord.force_recompute()

    # the hand on the blind — presence never notices its operator
    hass.states.async_set("cover.kitchen_west", "open", {"current_position": 0})
    await hass.async_block_till_done()
    hass.states.async_set("cover.kitchen_west", "closed", {"current_position": 100})
    await hass.async_block_till_done()
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}

    # the room reads empty — yet the hold stands: the sensors never saw
    # the operator, so nothing proves they left, and no shading engine
    # may move the blind a human just set
    moves.clear()
    await coord.force_recompute()
    await coord.force_recompute()
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}
    assert "cover.kitchen_west" not in {e for c in moves for e in _cover_targets(c)}

    # presence finally spots the operator …
    hass.states.async_set("binary_sensor.kitchen_motion", "on")
    await coord.force_recompute()
    # … so going empty now legitimately ends the hold
    hass.states.async_set("binary_sensor.kitchen_motion", "off")
    await coord.force_recompute()
    assert coord.areas["kitchen"].held.keys() == set()


async def test_mode_switch_hands_holds_back(hass: HomeAssistant) -> None:
    """D-2026-82: picking a mode means "house, take over again".

    A resident lowers the blind by hand, then switches the house mode —
    the hold must not survive that pick: the blind returns to the
    automatic rhythm without a separate ``release_override``. ``Manual``
    is the exception: entering it the house is told to keep its hands
    off, so the holds stand.
    """
    moves = async_mock_service(hass, "cover", "set_cover_position")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("sensor.lux_kitchen", "30000", {"unit_of_measurement": "lx"})
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 90.0, "elevation": 30.0}
    )
    await coord.force_recompute()

    # the hand on the blind
    hass.states.async_set("cover.kitchen_west", "open", {"current_position": 0})
    await hass.async_block_till_done()
    hass.states.async_set("cover.kitchen_west", "closed", {"current_position": 100})
    await hass.async_block_till_done()
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}

    # entering Manual keeps the respect — the house stays its hands off
    coord.async_set_select(None, "Manual")
    await hass.async_block_till_done()
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}

    # switching back to Auto is the hand-back: hold gone, and the next
    # tick re-asserts the automatic position — the sun sits in the east,
    # so the blind opens
    coord.async_set_select(None, "Auto")
    await hass.async_block_till_done()
    await coord.force_recompute()
    assert coord.areas["kitchen"].held.keys() == set()
    assert "cover.kitchen_west" in {e for c in moves for e in _cover_targets(c)}


async def test_room_mode_pick_hands_the_room_back(hass: HomeAssistant) -> None:
    """D-2026-82 at room level: the room's own Manual keeps its holds —
    and the same select moved to any other mode is the room's hand-back.
    Every pick lands: the chosen value becomes the room's resolved mode."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("sensor.lux_kitchen", "30000", {"unit_of_measurement": "lx"})
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 90.0, "elevation": 30.0}
    )
    await coord.force_recompute()

    # the hand on the blind
    hass.states.async_set("cover.kitchen_west", "open", {"current_position": 0})
    await hass.async_block_till_done()
    hass.states.async_set("cover.kitchen_west", "closed", {"current_position": 100})
    await hass.async_block_till_done()
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}

    # the room picks its own Manual — the pick lands, the hold stands
    coord.async_set_select("kitchen", "Manual")
    await coord.force_recompute()
    assert coord.areas["kitchen"].select_value == "Manual"
    assert coord.areas["kitchen"].mode == "Manual"
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}

    # moved to another mode — the pick lands again and the hand is given
    # back; the sun in the east re-asserts the open blind on the next tick
    coord.async_set_select("kitchen", "Auto")
    moves.clear()
    await coord.force_recompute()
    assert coord.areas["kitchen"].select_value == "Auto"
    assert coord.areas["kitchen"].mode == "Auto"
    assert coord.areas["kitchen"].held.keys() == set()
    assert "cover.kitchen_west" in {e for c in moves for e in _cover_targets(c)}


async def test_house_mode_pick_hands_back_only_following_rooms(
    hass: HomeAssistant,
) -> None:
    """D-2026-113: the house select rules the rooms that follow it.

    A house pick off ``Manual`` hands back every following room — but a
    room that spoke its own word (its own ``Manual``) keeps its holds;
    releasing them behind its back is not the house's to decide. Its
    own select is the only thing that gives it back, and every pick
    lands as the room's resolved mode.
    """
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    async_mock_service(hass, "cover", "set_cover_position")
    temps = async_mock_service(hass, "climate", "set_temperature")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.2},
    )
    await coord.force_recompute()

    # two hands: the kitchen's blind, the living room's thermostat
    hass.states.async_set("cover.kitchen_west", "open", {"current_position": 0})
    await hass.async_block_till_done()
    hass.states.async_set("cover.kitchen_west", "closed", {"current_position": 100})
    await hass.async_block_till_done()
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 24.0, "current_temperature": 23.5},
    )
    await hass.async_block_till_done()
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}
    assert coord.areas["living_room"].held.keys() == {"climate.lr_thermostat"}

    # the living room speaks its own word — its own Manual
    coord.async_set_select("living_room", "Manual")
    await coord.force_recompute()
    assert coord.areas["living_room"].mode == "Manual"

    # the house goes to Manual too: both rooms keep their hands
    coord.async_set_select(None, "Manual")
    await coord.force_recompute()
    assert coord.house.mode == "Manual"
    assert coord.areas["kitchen"].mode == "Manual"  # follows the house
    assert coord.areas["kitchen"].held.keys() == {"cover.kitchen_west"}
    assert coord.areas["living_room"].held.keys() == {"climate.lr_thermostat"}

    # the hand-back on the house select: the following room gives its
    # device back — the room on its own Manual keeps its thermostat
    temps.clear()
    coord.async_set_select(None, "Auto")
    await coord.force_recompute()
    assert coord.areas["kitchen"].mode == "Auto"
    assert coord.areas["kitchen"].held.keys() == set()
    assert coord.areas["living_room"].mode == "Manual"
    assert coord.areas["living_room"].held.keys() == {"climate.lr_thermostat"}

    # only the living room's own select hands it back
    coord.async_set_select("living_room", "Follow house")
    await coord.force_recompute()
    assert coord.areas["living_room"].mode == "Auto"
    assert coord.areas["living_room"].held.keys() == set()

    # an explicit mode is its own word too — and the room's own pick is
    # itself a hand-back (D-2026-82). Picking Sleep first and *then*
    # touching the thermostat shows the difference: the next house pick
    # may not release what the living room's own scope is holding.
    coord.async_set_select("living_room", "Sleep")
    await coord.force_recompute()
    assert coord.areas["living_room"].mode == "Sleep"
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 22.0, "current_temperature": 21.4},
    )
    await hass.async_block_till_done()
    assert coord.areas["living_room"].held.keys() == {"climate.lr_thermostat"}
    coord.async_set_select(None, "Eco")
    await coord.force_recompute()
    assert coord.areas["kitchen"].mode == "Eco"
    assert coord.areas["living_room"].mode == "Sleep"
    assert coord.areas["living_room"].held.keys() == {"climate.lr_thermostat"}


async def test_heating_setback_and_bounds_roundtrip(hass: HomeAssistant) -> None:
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    calls = async_mock_service(hass, "climate", "set_temperature")
    hass.states.async_set("binary_sensor.presence_lr", "off")  # measured empty
    await setup_de(hass)
    coord = coord_of(hass)

    hass.states.async_set("person.rene", "home")
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.2},
    )
    # simulate "empty since 45 min" (eco_delay_min default is 30) —
    # a witness says so; ignorance never sets back (D-2026-128)
    coord._flip_times["living_room"] = dt_util.now() - timedelta(minutes=45)
    await coord.force_recompute()

    assert any(c.data.get("temperature") == 19.0 for c in calls), [
        c.data for c in calls
    ]  # comfort 21.0 - eco_delta 2.0
    assert coord.config.areas["living_room"].learned.get("comfort_temp") == 21.0

    # anti-thrash: an identical preset is not re-issued
    count = len(calls)
    await coord.force_recompute()
    assert len(calls) == count

    # bound edits persist through the store and fan out
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.dynamic_environment_living_room_eco_delta", "value": 3.0},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert coord.config.areas["living_room"].bound("eco_delta") == 3.0
    assert coord.entry.data["areas"]["living_room"]["bounds"]["eco_delta"] == 3.0


async def test_absence_ladder_holds_then_ecools_then_deepens(
    hass: HomeAssistant,
) -> None:
    """D-2026-87: the absence ladder — a quick trip leaves the
    temperature alone, past quick_trip_min it ecools, and only past
    eco_deep_min the house really cools down."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    calls = async_mock_service(hass, "climate", "set_temperature")
    raw = raw_for_test_house()
    # the ladder is what this tests — the anti-thrash hold is out of scope
    raw["areas"]["living_room"]["bounds"]["preset_hold_min"] = 0
    await setup_de(hass, raw)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.2},
    )
    await coord.force_recompute()
    calls.clear()

    # leaving the front door: mode Away, but inside the quick-trip
    # window (30 min default) the setpoint stays exactly where it is
    hass.states.async_set("person.rene", "not_home")
    await coord.force_recompute()
    assert coord.house.mode == "Away"
    assert coord.house.away_since is not None
    assert not calls, [c.data for c in calls]  # nobody wants a cold house

    # past quick_trip_min → eco (comfort 21.0 - eco_delta 2.0)
    coord.house.away_since = dt_util.now() - timedelta(minutes=45)
    await coord.force_recompute()
    temps = [c.data.get("temperature") for c in calls]
    assert temps == [19.0], temps

    # past eco_deep_min (60) → the real cool-down (21.0 - 5.0)
    calls.clear()
    coord.house.away_since = dt_util.now() - timedelta(minutes=90)
    await coord.force_recompute()
    temps = [c.data.get("temperature") for c in calls]
    assert temps == [16.0], temps


async def test_heating_window_buffers(hass: HomeAssistant) -> None:
    """Venting buffers (D-2026-36).

    A window that is only briefly open never touches the setpoint; a long
    venting steps back to eco and the heat resumes a buffer after closing.
    """
    raw = raw_for_test_house()
    raw["areas"]["living_room"]["roles"]["window_contact"] = ["binary_sensor.lr_window"]
    raw["areas"]["living_room"]["bounds"].update(
        {
            "window_open_wait_min": 5,
            "window_resume_wait_min": 5,
            "preset_hold_min": 0,  # test the buffers, not the ladder hold
        }
    )
    # states exist *before* setup — touching the thermostat afterwards
    # would raise a D-2026-32 manual hold and mask the buffers
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.2},
    )
    hass.states.async_set("binary_sensor.lr_window", "off")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    heating_ctrl = next(c for c in coord.controllers if c.domain == "heating")
    calls = async_mock_service(hass, "climate", "set_temperature")
    await coord.force_recompute()  # let the baseline comfort write land
    calls.clear()

    # window opens — inside the open buffer nothing happens at all
    hass.states.async_set("binary_sensor.lr_window", "on")
    await coord.force_recompute()
    assert calls == []

    # …and after the buffer the heating steps back to eco (21.0 - 2.0)
    heating_ctrl._vent_states["living_room"]["since"] -= timedelta(minutes=10)
    await coord.force_recompute()
    assert [c.data.get("temperature") for c in calls] == [19.0]
    calls.clear()

    # closed — the setback holds through the resume buffer…
    hass.states.async_set("binary_sensor.lr_window", "off")
    await coord.force_recompute()
    assert calls == []

    # …then the ladder re-asserts comfort
    heating_ctrl._vent_states["living_room"]["since"] -= timedelta(minutes=10)
    await coord.force_recompute()
    assert [c.data.get("temperature") for c in calls] == [21.0]


async def test_missing_target_is_not_marked_delivered(hass: HomeAssistant) -> None:
    """Unpaired entities: the call is skipped and nothing is remembered."""
    off = async_mock_service(hass, "light", "turn_off")
    raw = raw_for_test_house()
    entry = MockConfigEntry(domain=DOMAIN, title="Dynamic Environment", data=raw)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert not off  # no lamp paired at setup → skipped, cache stays clean

    hass.states.async_set("light.lr_ceiling", "on")
    hass.states.async_set("light.lr_floor_lamp", "on")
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
    hass.states.async_set("sensor.lux_lr", "30")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    await coord.force_recompute()
    first = len(on)
    assert first > 0
    await coord.force_recompute()
    assert len(on) == first  # identical look is held, no spam

    hass.states.async_set("binary_sensor.presence_lr", "off")
    await coord.force_recompute()
    hass.states.async_set("binary_sensor.presence_lr", "on")
    await coord.force_recompute()
    assert len(on) > first, "the second presence must re-issue turn_on"


async def test_heating_intent_hold_change_lapse(hass: HomeAssistant) -> None:
    """Changed heating intents punch through anti-thrash; identical ones hold."""
    import yaml

    from custom_components.dynamic_environment.const import (
        DATA_DIR,
        RULESETS_USER_DIR,
    )

    calls = async_mock_service(hass, "climate", "set_temperature")
    hass.states.async_set("binary_sensor.presence_lr", "off")  # measured empty
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.2},
    )
    coord._flip_times["living_room"] = dt_util.now() - timedelta(minutes=45)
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
                        "domain": "heating",
                        "scope": "area",
                        "when": {"area.class": "inhabited"},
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


async def test_manual_hold_blocks_rule_intent(hass: HomeAssistant) -> None:
    """A held thermostat ignores even rule intents until it is released.

    D-2026-32 is explicit about this: a hand on the device outranks the
    automation — rules included — until release or an empty room.
    """
    import yaml

    from custom_components.dynamic_environment.const import (
        DATA_DIR,
        RULESETS_USER_DIR,
    )

    temps = async_mock_service(hass, "climate", "set_temperature")
    # the thermostat exists before the entry loads — the coordinator must
    # not mistake the setup snapshot for a hand at the dial
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.2},
    )
    await setup_de(hass)
    coord = coord_of(hass)
    user = Path(hass.config.path(DATA_DIR)) / RULESETS_USER_DIR
    user.mkdir(parents=True, exist_ok=True)
    rule = user / "sparen.yaml"
    try:
        rule.write_text(
            yaml.safe_dump(
                [
                    {
                        "id": "sparen",
                        "domain": "heating",
                        "scope": "area",
                        "when": {"area.class": "inhabited"},
                        "then": {"preset": "eco"},
                    }
                ],
                allow_unicode=True,
            ),
            "utf-8",
        )
        assert await coord.async_reload_rules() == []
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "on")
        hass.states.async_set(
            "climate.lr_thermostat",
            "heat",
            {"temperature": 21.0, "current_temperature": 20.2},
        )
        await coord.force_recompute()
        assert temps, "the eco intent must reach the thermostat unheld"

        # a hand turns it up while the rule still says eco → held
        hass.states.async_set(
            "climate.lr_thermostat",
            "heat",
            {"temperature": 24.0, "current_temperature": 20.2},
        )
        await hass.async_block_till_done()
        assert coord.areas["living_room"].held.keys() == {"climate.lr_thermostat"}

        # a *changed* intent (would normally punch through anti-thrash)…
        rule.write_text(
            yaml.safe_dump(
                [
                    {
                        "id": "sparen",
                        "domain": "heating",
                        "scope": "area",
                        "when": {"area.class": "inhabited"},
                        "then": {"preset": "eco_deep"},
                    }
                ],
                allow_unicode=True,
            ),
            "utf-8",
        )
        assert await coord.async_reload_rules() == []
        n = len(temps)
        await coord.force_recompute()
        await coord.force_recompute()
        assert len(temps) == n, "the held thermostat must ignore the rule"

        # released → the rule gets its way again
        await hass.services.async_call(
            DOMAIN,
            "release_override",
            {"entity_id": "climate.lr_thermostat"},
            blocking=True,
        )
        await coord.force_recompute()
        assert len(temps) > n, "after release the rule intent must apply again"
    finally:
        rule.unlink(missing_ok=True)
        assert await coord.async_reload_rules() == []


async def test_security_bridge_forces_away(hass: HomeAssistant) -> None:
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
    assert coord.house.mode == "Away"
    assert coord.house.source == "alarm"

    hass.states.async_set("input_text.alarm", "armed_home")
    await coord.force_recompute()
    assert coord.house.mode == "Sleep"

    hass.states.async_set("input_text.alarm", "disarmed")
    await coord.force_recompute()
    assert coord.house.mode == "Auto"


async def test_reheat_rate_learning_window_filter(hass: HomeAssistant) -> None:
    """Open windows must poison the reheat-rate sample (plan §13 point 3)."""
    from custom_components.dynamic_environment.domains.heating import _Ramp

    raw = raw_for_test_house()
    raw["areas"]["living_room"]["roles"]["window_contact"] = [
        "binary_sensor.fenster_lr"
    ]
    entry = MockConfigEntry(domain=DOMAIN, title="Dynamic Environment", data=raw)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coord = coord_of(hass)
    heating_ctrl = next(c for c in coord.controllers if c.domain == "heating")
    now_min = dt_util.now().hour * 60 + dt_util.now().minute
    ramp = lambda: _Ramp(  # noqa: E731 - seeded observation helper
        start_temperature=16.0, start_min=now_min - 60, target=21.0
    )

    # clean ramp finishing now: 5 K in 1 h → 5.0 K/h persisted
    heating_ctrl._last_applied["living_room"] = ("comfort", 21.0)
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 21.0},
    )
    heating_ctrl._ramps["living_room"] = ramp()
    await coord.force_recompute()
    assert coord.config.areas["living_room"].learned.get("reheat_rate") == 5.0

    # same ramp, but the window is venting → sample dropped, value unchanged
    heating_ctrl._ramps["living_room"] = ramp()
    hass.states.async_set("binary_sensor.fenster_lr", "on")
    await coord.force_recompute()
    assert "living_room" not in heating_ctrl._ramps
    assert coord.config.areas["living_room"].learned.get("reheat_rate") == 5.0


async def test_notify_service_respects_mode_grants(hass: HomeAssistant) -> None:
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    calls = async_mock_service(hass, "notify", "mobile_app_rene")
    speaker = async_mock_service(hass, "notify", "alexa_media")
    await setup_de(hass)

    # house starts in Away: speaker grant is "off" — even critical
    # must never reach a closed channel
    await hass.services.async_call(
        DOMAIN,
        "notify",
        {"message": "Alarm", "urgency": "critical"},
        blocking=True,
    )
    assert len(speaker) == 0, "nie must close the channel for every urgency"

    # Auto grants speaker at info; critical also passes the Night rest guard
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    await coord_of(hass).force_recompute()
    await hass.services.async_call(
        DOMAIN,
        "notify",
        {"message": "Alarm", "urgency": "critical"},
        blocking=True,
    )
    assert len(speaker) == 1
    assert "media_player.living_room" in speaker[0].data["target"]

    # Auto grants push at info
    calls.clear()
    await hass.services.async_call(
        DOMAIN,
        "notify",
        {"message": "Test", "urgency": "info"},
        blocking=True,
    )
    assert len(calls) == 1

    # Manual only grants "warning" and above
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.dynamic_environment_house_mode", "option": "Manual"},
        blocking=True,
    )
    await coord_of(hass).force_recompute()
    calls.clear()
    await hass.services.async_call(
        DOMAIN,
        "notify",
        {"message": "Leise", "urgency": "info"},
        blocking=True,
    )
    assert len(calls) == 0
    await hass.services.async_call(
        DOMAIN,
        "notify",
        {"message": "Wasser!", "urgency": "critical"},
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
    broken = user / "broken.yaml"
    try:
        broken.write_text("- id: broken\n  domain: lighting\n   then: [\n", "utf-8")
        errors = await coord.async_reload_rules()
        assert errors
        registry = ir.async_get(hass)
        issue = registry.async_get_issue(DOMAIN, "ruleset_errors")
        assert issue is not None
        assert "broken" in issue.translation_placeholders["errors"]

        broken.unlink()
        assert await coord.async_reload_rules() == []
        assert registry.async_get_issue(DOMAIN, "ruleset_errors") is None
    finally:
        broken.unlink(missing_ok=True)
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
    assert "living_room" in data["areas"]
    assert data["rules"]["errors"] == []
    assert data["rules"]["loaded"] == []  # D-2026-21: the integration ships no rules
    assert data["house"]["at_home"] is True
    assert data["runtime"]["living_room"]["mode"] == "Auto"


async def test_unload_and_setup_entry_again(hass: HomeAssistant) -> None:
    """Unload must drop entities and services; setup must work again."""
    from homeassistant.config_entries import ConfigEntryState

    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    entry = await setup_de(hass)
    assert hass.states.get("select.dynamic_environment_house_mode") is not None

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    st = hass.states.get("select.dynamic_environment_house_mode")
    assert st is None or st.state == "unavailable"  # restored placeholder only
    assert not hass.services.has_service(DOMAIN, "recompute")

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert hass.services.has_service(DOMAIN, "recompute")
    hass.states.async_set("person.rene", "home")
    await hass.async_block_till_done()
    assert hass.states.get("select.dynamic_environment_house_mode").state == "Auto"


async def test_export_import_roundtrip(hass: HomeAssistant) -> None:
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    await setup_de(hass)
    coord = coord_of(hass)

    export_dir = Path(hass.config.path("dynamic_environment"))
    for stale in export_dir.glob("export_*.yaml"):
        stale.unlink()  # the round trip must see exactly its own export
    await hass.services.async_call(DOMAIN, "export", {}, blocking=True)
    await hass.async_block_till_done()
    exports = sorted(export_dir.glob("export_*.yaml"))
    assert exports, "no export file written"

    def _tune(cfg) -> None:
        cfg.areas["living_room"].bounds["eco_delta"] = 4.5

    coord.store.mutate(_tune)
    assert coord.config.areas["living_room"].bound("eco_delta") == 4.5

    await hass.services.async_call(
        DOMAIN, "import", {"file": str(exports[0])}, blocking=True
    )
    await hass.async_block_till_done()
    assert coord.config.areas["living_room"].bound("eco_delta") == 2.0


async def test_config_flow_end_to_end(hass: HomeAssistant) -> None:
    """Confirm the one step (D-2026-83) → the empty house loads.

    The flow only creates the entry now; auto-materialisation
    (D-2026-77) still turns every HA area into a managed room, so the
    house works before the panel has been opened even once.
    """
    area_registry = ar.async_get(hass)
    for name in ("living_room", "kitchen", "hallway"):
        area_registry.async_create(name)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry"

    await hass.async_block_till_done()
    assert hass.states.get("select.dynamic_environment_house_mode") is not None
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.data["areas"] == {}  # empty by design — the panel fills it
    # every HA area is managed from the first tick (D-2026-77)
    assert hass.states.get("select.dynamic_environment_living_room_mode") is not None

    # single entry: a second flow aborts
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] == "abort"
    assert result["reason"] == "single_entry_allowed"


async def test_tasks_cleaning_schedule(hass: HomeAssistant) -> None:
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    start = async_mock_service(hass, "vacuum", "start")
    home = async_mock_service(hass, "vacuum", "return_to_base")
    with frozen_clock("2026-06-22 12:00:00") as clock:
        raw = raw_for_test_house()
        # the five lived hours of this scenario cannot refill a room to
        # the full threshold since D-2026-187 slowed the curve — the
        # test follows the schedule, not the dirt gauge
        raw["areas"]["living_room"]["bounds"]["dirt_min"] = 15.0
        await setup_de(hass, raw)
        coord = coord_of(hass)

        hass.states.async_set("person.rene", "home")
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("calendar.lr_cleaning", "off")
        await coord.force_recompute()
        assert not start, "a room whose calendar shows no event is never cleaned"

        # the setup tick sees an empty room inside the calendar event and
        # starts a run
        hass.states.async_set("calendar.lr_cleaning", "on")
        await coord.force_recompute()
        assert start, "empty area inside a calendar event must be cleaned"
        start.clear()

        # running: single lane, nothing re-issued — and the run shows the
        # span of observed cleaning that earns an honest end (D-2026-98)
        hass.states.async_set("vacuum.cleaner", "cleaning")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        await coord.force_recompute()
        assert not start and not home

        # docked again → the landing is only the honest end once the
        # robot stayed through its dock chore (D-2026-189: the floor's
        # landing rest plus the settle beat) — then the day mark
        # blocks an immediate retry
        hass.states.async_set("vacuum.cleaner", "docked")
        clock.tick(timedelta(minutes=1))
        await coord.force_recompute()
        assert not start
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()
        assert not start

        # occupied → not cleaned even with the day mark erased
        controller = coord._controller_for("tasks")
        assert controller is not None
        hass.states.async_set("binary_sensor.presence_lr", "on")
        await coord.force_recompute()
        controller._last_sent.clear()
        coord.store.mutate(  # the persisted mark goes with the memory one
            lambda cfg: cfg.areas["living_room"].learned.__setitem__("vacuum_end", 0.0)
        )
        await coord.force_recompute()
        assert not start, "occupied area must not be cleaned"

        # empty again → the queue picks it up — after the robot has
        # landed and rested (D-2026-127, standard floor: three minutes)
        # and after the hours lived in made the freshly swept room
        # dirty again (D-2026-174: the mark alone never sends the
        # robot back into a room at peace)
        clock.tick(timedelta(hours=5, minutes=3))
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()
        assert start, "empty area must be cleaned again after the mark cleared"


async def test_restart_mid_run_never_cleans_twice(hass: HomeAssistant) -> None:
    """D-2026-85: the day mark is earned at the dispatch, not at the dock.

    The double-cleaned kitchen: Home Assistant restarted while the robot
    was out — the in-memory run bookkeeping was gone and the calendar,
    still showing its event, sent it out a second time the same day.
    Since the mark goes in when the robot leaves the dock, a reboot
    cannot make one room clean twice: only the persisted mark matters.
    """
    with frozen_clock("2026-06-22 10:00:00"):
        async_mock_service(hass, "light", "turn_on")
        async_mock_service(hass, "light", "turn_off")
        start = async_mock_service(hass, "vacuum", "start")
        await setup_de(hass)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("calendar.lr_cleaning", "on")
        await coord.force_recompute()
        assert start, "booked empty room starts the run"
        start.clear()

        tasks = next(c for c in coord.controllers if c.domain == DOMAIN_TASKS)
        assert "living_room" in tasks._runs, "the run is tracked"

        # HA restarts mid-run: every memory is gone and the robot happened
        # to dock while the server was down — the calendar still says "now"
        tasks._runs.clear()
        tasks._last_sent.clear()
        tasks._last_commands.clear()
        hass.states.async_set("vacuum.cleaner", "idle")
        await coord.force_recompute()
        assert not start, "the dispatch-time day mark blocks the retry"

        # an explicit dispatch still lifts the mark (D-2026-70 unchanged)
        await tasks.async_schedule_rooms(["living_room"])
        await coord.force_recompute()
        assert start, "an explicit re-queue must still get through"


async def test_cleaning_calendar_owns_the_run_window(hass: HomeAssistant) -> None:
    """D-2026-35/70: the cleaning_calendar entity owns the run window."""
    with frozen_clock("2026-06-22 10:00:00") as clock:
        from sample_config import raw_for_test_house

        async_mock_service(hass, "light", "turn_on")
        async_mock_service(hass, "light", "turn_off")
        start = async_mock_service(hass, "vacuum", "start")
        home = async_mock_service(hass, "vacuum", "return_to_base")
        raw = raw_for_test_house()
        raw["areas"]["living_room"]["roles"]["cleaning_calendar"] = [
            "calendar.reinigung"
        ]
        raw["areas"]["living_room"]["membership"].append("calendar.reinigung")
        await setup_de(hass, raw)
        coord = coord_of(hass)

        hass.states.async_set("person.rene", "home")
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("calendar.reinigung", "off")
        await coord.force_recompute()
        assert not start, "no event → no run, whatever the hour"

        # event active → the scheduler may run
        hass.states.async_set("calendar.reinigung", "on")
        await coord.force_recompute()
        assert start, "active calendar event must open the window"

        # event ends mid-run → the run is NOT interrupted (D-2026-59): the
        # robot finishes what it started
        hass.states.async_set("vacuum.cleaner", "cleaning")
        await coord.force_recompute()
        home.clear()
        hass.states.async_set("calendar.reinigung", "off")
        await coord.force_recompute()
        assert not home, "a closing calendar must not interrupt a run"
        tasks = next(c for c in coord.controllers if c.domain == "tasks")
        assert "living_room" in tasks._runs

        # the robot's own report ends the run — a robot stopped on the
        # floor only pauses (D-2026-145), coming home ends it — and nothing
        # restarts while the calendar stays off (start gate, not interrupt)
        hass.states.async_set("vacuum.cleaner", "idle")
        await coord.force_recompute()
        assert tasks._runs, "a stopped robot is the hand's pause (D-2026-145)"
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord.force_recompute()
        # a silent robot's landing ends the run only when it stayed
        # through the dock chore (D-2026-189)
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()
        assert tasks._runs == {}
        start.clear()
        await coord.force_recompute()
        assert not start


async def test_cleaning_dispatches_the_room_a_capable_robot_serves(
    hass: HomeAssistant,
) -> None:
    """D-2026-70/71: a CLEAN_AREA robot is steered room by room.

    The user's robot cleans on request per room (their legacy automation
    used ``vacuum.clean_area``) — the scheduler must command the booked
    room itself instead of letting the robot roam, mark only that room
    for the day so the next booked room still gets its pass, and light
    exactly that room's "cleaning" sensor while it happens (D-2026-97:
    it also carries "paused").
    """
    with frozen_clock("2026-06-22 10:00:00") as clock:
        from sample_config import raw_for_test_house

        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        start = async_mock_service(hass, "vacuum", "start")
        raw = raw_for_test_house()
        kitchen = raw["areas"]["kitchen"]
        kitchen["domains"][DOMAIN_TASKS] = True
        kitchen["membership"] += ["vacuum.cleaner", "calendar.kueche_reinigung"]
        kitchen["roles"]["cleaner"] = ["vacuum.cleaner"]
        kitchen["roles"]["cleaning_calendar"] = ["calendar.kueche_reinigung"]
        lr = raw["areas"]["living_room"]
        lr["roles"]["cleaning_calendar"] = ["calendar.lr_reinigung"]
        lr["membership"].append("calendar.lr_reinigung")
        # the living room is dirty by use on a dust clock a day old — it
        # may not order itself (D-2026-176) while this test follows the
        # kitchen (D-2026-187: a day old, no floor fills sooner)
        lr.setdefault("learned", {}).update(
            {"dirt_clean_at": dt_util.now().timestamp() - 86400, "dirt_occ_min": 300.0}
        )

        # the robot reports per-room support (CLEAN_AREA, bit 14) *and* has
        # HA's registry area mapping — without either, ``clean_area`` would
        # only reject the order and the whole-house lane is the right call.
        # The registry entry must exist before the entity first reports a
        # state: a state without a registry entry reserves the entity_id.
        from homeassistant.helpers import entity_registry as entity_registry

        registry = entity_registry.async_get(hass)
        registry.async_get_or_create(
            "vacuum", "demo", "cleaner-bot", suggested_object_id="cleaner"
        )
        registry.async_update_entity_options(
            "vacuum.cleaner",
            "vacuum",
            {"area_mapping": {"kitchen": ["zone_k"], "living_room": ["zone_lr"]}},
        )
        await setup_de(hass, raw)
        coord = coord_of(hass)
        tasks = next(c for c in coord.controllers if c.domain == "tasks")

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.lr_reinigung", "off")
        hass.states.async_set("calendar.kueche_reinigung", "on")

        assert (
            hass.states.get("sensor.dynamic_environment_kitchen_cleaning").state
            == "idle"
        )

        await coord.force_recompute()
        assert clean_area, "a CLEAN_AREA robot must be sent to the booked room"
        assert not start, "vacuum.start would let the robot clean at whim"
        call = clean_area[-1]
        assert call.data["entity_id"] == ["vacuum.cleaner"]
        assert call.data["cleaning_area_id"] == ["kitchen"]

        # the robot reports cleaning → that room's sensor says so, the rest
        # of the house reads idle (per-room run)
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        await coord.force_recompute()
        assert (
            hass.states.get("sensor.dynamic_environment_kitchen_cleaning").state
            == "cleaning"
        )
        assert (
            hass.states.get("sensor.dynamic_environment_living_room_cleaning").state
            == "idle"
        )

        # done → only the kitchen is marked for the day; the living room's
        # calendar opening now still earns its own pass. The landing is
        # held through the dock chore before it ends the run (D-2026-189)
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        await coord.force_recompute()
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()
        assert tasks._runs == {}
        assert (
            hass.states.get("sensor.dynamic_environment_kitchen_cleaning").state
            == "idle"
        )
        clean_area.clear()
        # the robot that just docked gets its landing rest (D-2026-127) —
        # this test is about which rooms a per-room pass marks
        tasks._ready_at.clear()
        hass.states.async_set("calendar.lr_reinigung", "on")
        await coord.force_recompute()
        assert clean_area, "a per-room pass marks only its own room (D-2026-70)"
        assert clean_area[-1].data["cleaning_area_id"] == ["living_room"]


async def test_every_room_travels_in_its_own_order(
    hass: HomeAssistant,
) -> None:
    """D-2026-177: one order carries one room — status and dirt lie
    for no one.

    Batched orders made two rooms read \"cleaning\" while the robot
    walked only one of them, and the finished room stayed at full dirt
    until the last one ended. Since D-2026-177 every room that orders
    itself travels alone: the first is swept, settles and rests — then
    the next room's own order goes out.
    """
    with frozen_clock("2026-06-22 10:00:00") as clock:
        from homeassistant.helpers import device_registry as device_registry
        from homeassistant.helpers import entity_registry as entity_registry

        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        start = async_mock_service(hass, "vacuum", "start")
        raw = raw_for_test_house()
        kitchen = raw["areas"]["kitchen"]
        kitchen["domains"][DOMAIN_TASKS] = True
        kitchen["membership"] += ["vacuum.cleaner", "calendar.kueche_reinigung"]
        kitchen["roles"]["cleaner"] = ["vacuum.cleaner"]
        kitchen["roles"]["cleaning_calendar"] = ["calendar.kueche_reinigung"]
        lr = raw["areas"]["living_room"]
        lr["roles"]["cleaning_calendar"] = ["calendar.lr_reinigung"]
        lr["membership"].append("calendar.lr_reinigung")

        # the robot speaks its progress (D-2026-140) — a journey must
        # end honestly, or its marks would be handed back by design
        hub = MockConfigEntry(domain="test", data={})
        hub.add_to_hass(hass)
        device = device_registry.async_get(hass).async_get_or_create(
            config_entry_id=hub.entry_id, identifiers={("test", "cleaner-bot")}
        )
        registry = entity_registry.async_get(hass)
        registry.async_get_or_create(
            "vacuum",
            "demo",
            "cleaner-bot",
            suggested_object_id="cleaner",
            device_id=device.id,
        )
        registry.async_get_or_create(
            "sensor",
            "demo",
            "cleaner-progress",
            suggested_object_id="cleaner_cleaning_progress",
            device_id=device.id,
        )
        registry.async_update_entity_options(
            "vacuum.cleaner",
            "vacuum",
            {"area_mapping": {"kitchen": ["zone_k"], "living_room": ["zone_lr"]}},
        )
        await setup_de(hass, raw)
        coord = coord_of(hass)
        tasks = next(c for c in coord.controllers if c.domain == "tasks")

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set(
            "sensor.cleaner_cleaning_progress", "0", {"device_class": "progress"}
        )
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        # both bookings are open at once — and still two journeys
        hass.states.async_set("calendar.kueche_reinigung", "on")
        hass.states.async_set("calendar.lr_reinigung", "on")
        await coord.force_recompute()

        assert clean_area, "a booked queue must send the robot out"
        assert not start, "vacuum.start would let the robot clean at whim"
        assert len(clean_area) == 1
        first = clean_area[-1].data["cleaning_area_id"]
        assert len(first) == 1, "an order carries its own room alone (D-2026-177)"
        first_room = first[0]
        other_room = "living_room" if first_room == "kitchen" else "kitchen"
        assert tasks._runs.keys() == {first_room}
        assert tasks._runs[first_room]["rooms"] == [first_room]
        # the waiting room is not \"cleaning\" — it never joined the order
        assert not tasks.is_cleaning(other_room), (
            "a room nobody dispatched never reads as cleaned-on"
        )
        waiting_dirt = coord.areas[other_room].dirt

        # the first journey, honestly ended
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set(
            "sensor.cleaner_cleaning_progress", "40", {"device_class": "progress"}
        )
        await coord.force_recompute()
        hass.states.async_set(
            "sensor.cleaner_cleaning_progress", "100", {"device_class": "progress"}
        )
        await coord.force_recompute()
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        await coord.force_recompute()
        # a silent robot ends its run on a landing it stayed through
        # (D-2026-189) — and the rest is measured from the landing,
        # so the second booked room's own order travels with it
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()
        assert tasks._runs.keys() == {other_room}, (
            "the swept run is over — the next room travels now"
        )
        assert coord.areas[first_room].dirt == 0, "the swept room settles"
        assert coord.areas[other_room].dirt == waiting_dirt, (
            "the room the robot never served keeps its dirt"
        )
        assert len(clean_area) == 2
        assert set(clean_area[-1].data["cleaning_area_id"]) == {other_room}, (
            "and its own order carries its own room alone (D-2026-177)"
        )


def _wire_touring_robot(hass: HomeAssistant) -> dict:
    """A CLEAN_AREA robot that says where it stands and how far it is:
    the ``current_room`` and ``clean_percent`` sensors, its zone names
    joined to the rooms."""
    from homeassistant.helpers import device_registry as device_registry
    from homeassistant.helpers import entity_registry as entity_registry

    hub = MockConfigEntry(domain="test", data={})
    hub.add_to_hass(hass)
    device = device_registry.async_get(hass).async_get_or_create(
        config_entry_id=hub.entry_id, identifiers={("test", "tour-bot")}
    )
    registry = entity_registry.async_get(hass)
    registry.async_get_or_create(
        "vacuum",
        "demo",
        "tour-bot",
        suggested_object_id="cleaner",
        device_id=device.id,
    )
    registry.async_get_or_create(
        "sensor",
        "demo",
        "tour-room",
        suggested_object_id="cleaner_current_room",
        device_id=device.id,
        translation_key="current_room",
    )
    registry.async_get_or_create(
        "sensor",
        "demo",
        "tour-pct",
        suggested_object_id="cleaner_clean_percent",
        device_id=device.id,
        translation_key="clean_percent",
    )
    registry.async_get_or_create(
        "sensor",
        "demo",
        "tour-status",
        suggested_object_id="cleaner_status",
        device_id=device.id,
        translation_key="status",
    )
    registry.async_get_or_create(
        "sensor",
        "demo",
        "tour-battery",
        suggested_object_id="cleaner_battery",
        device_id=device.id,
    )
    registry.async_update_entity_options(
        "vacuum.cleaner",
        "vacuum",
        {
            "area_mapping": {"kitchen": ["zone_k"], "living_room": ["zone_lr"]},
            "last_seen_segments": [
                {"id": "zone_k", "name": "Kueche"},
                {"id": "zone_lr", "name": "Wohnzimmer"},
            ],
        },
    )
    return raw_for_test_house()


def _book_both_rooms(raw: dict) -> dict:
    """Give the sample house its robot and open bookings on kitchen and
    living room."""
    kitchen = raw["areas"]["kitchen"]
    kitchen["domains"][DOMAIN_TASKS] = True
    kitchen["membership"] += ["vacuum.cleaner", "calendar.kueche_reinigung"]
    kitchen["roles"]["cleaner"] = ["vacuum.cleaner"]
    kitchen["roles"]["cleaning_calendar"] = ["calendar.kueche_reinigung"]
    lr = raw["areas"]["living_room"]
    lr["roles"]["cleaning_calendar"] = ["calendar.lr_reinigung"]
    lr["membership"].append("calendar.lr_reinigung")
    return raw


async def test_bookings_travel_one_by_one_even_when_the_robot_speaks(
    hass: HomeAssistant,
) -> None:
    """D-2026-181: a speaking robot does not get to route its own day.

    Its zone order is its own and not the house's plan — so bookings
    still travel one order per room, and DE sequences them; only the
    hand's multi-room call shares a journey."""
    with frozen_clock("2026-06-22 10:00:00"):
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _book_both_rooms(_wire_touring_robot(hass))
        await setup_de(hass, raw)
        coord = coord_of(hass)

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "unknown")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.kueche_reinigung", "on")
        hass.states.async_set("calendar.lr_reinigung", "on")
        await coord.force_recompute()

        assert clean_area, "the open bookings send the robot out"
        assert len(clean_area) == 1, "one order per booked room (D-2026-178)"
        assert len(clean_area[-1].data["cleaning_area_id"]) == 1, (
            "a speaking robot does not carry a tour of bookings"
        )


async def _hand_send_both_rooms(hass: HomeAssistant, coord) -> None:
    """The hand's own multi-room call — the one journey that remains."""
    await hass.services.async_call(
        DOMAIN,
        "schedule_clean",
        {"area_id": ["kitchen", "living_room"]},
        blocking=True,
    )
    await coord.force_recompute()


async def test_a_hand_tour_settles_rooms_as_the_robot_leaves_them(
    hass: HomeAssistant,
) -> None:
    """D-2026-180: a hand's tour — every room tells the truth.

    The human sent both rooms in one call, and the robot says where it
    stands: each room settles the moment the robot has honestly worked
    (in the room, cleaning, percentage rising) and been seen in the
    next order room. A dash to the dock for a mop wash crosses unnamed
    ground and comes back — it settles nothing."""
    with frozen_clock("2026-06-22 10:00:00") as clock:
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _book_both_rooms(_wire_touring_robot(hass))
        await setup_de(hass, raw)
        coord = coord_of(hass)
        tasks = next(c for c in coord.controllers if c.domain == "tasks")

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "unknown")
        hass.states.async_set("sensor.cleaner_clean_percent", "0")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await _hand_send_both_rooms(hass, coord)

        assert len(clean_area) == 1, "the hand chose one journey for both"
        assert set(clean_area[-1].data["cleaning_area_id"]) == {
            "kitchen",
            "living_room",
        }

        # the robot works the kitchen — standing inside, cleaning, and
        # the task's own percentage rising
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "Kueche")
        hass.states.async_set("sensor.cleaner_clean_percent", "10")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        hass.states.async_set("sensor.cleaner_clean_percent", "35")
        await coord.force_recompute()
        assert coord.areas["kitchen"].dirt == 100, "worked — but still inside"

        # a dash home to wash the mop: unnamed ground in between, and
        # the robot comes back — nothing may settle on such an errand
        hass.states.async_set("sensor.cleaner_current_room", "unknown")
        await coord.force_recompute()
        assert coord.areas["kitchen"].dirt == 100, "a dock dash settles nothing"

        # on the way to the next order room — the kitchen is swept now
        hass.states.async_set("sensor.cleaner_current_room", "Wohnzimmer")
        hass.states.async_set("sensor.cleaner_clean_percent", "40")
        await coord.force_recompute()
        assert coord.areas["kitchen"].dirt == 0, "the robot moved on, it settled"
        assert not tasks.is_cleaning("kitchen"), "the swept room leaves the display"
        assert tasks.is_cleaning("living_room"), "the living room is the tour now"

        # the living room works, the honest end settles the last stop
        clock.tick(timedelta(minutes=3))
        hass.states.async_set("sensor.cleaner_clean_percent", "70")
        await coord.force_recompute()
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_clean_percent", "100")
        # the way home named itself — this landing stays (D-2026-189)
        hass.states.async_set("sensor.cleaner_status", "returning_home")
        await coord.force_recompute()
        assert tasks._runs == {}
        assert coord.areas["living_room"].dirt == 0, "the honest end settles the rest"


async def test_a_walkthrough_earns_nothing(hass: HomeAssistant) -> None:
    """D-2026-180: driving across a room is not cleaning it.

    The route to the living room crosses the kitchen — thirty seconds
    of passing through must not work the kitchen; it keeps its dirt
    and its status until the honest end of the order that carried it."""
    with frozen_clock("2026-06-22 10:00:00") as clock:
        async_mock_service(hass, "vacuum", "clean_area")
        raw = _book_both_rooms(_wire_touring_robot(hass))
        await setup_de(hass, raw)
        coord = coord_of(hass)

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "unknown")
        hass.states.async_set("sensor.cleaner_clean_percent", "0")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await _hand_send_both_rooms(hass, coord)

        # thirty seconds crossing the kitchen, then away — the stay
        # restarts with every passage and never reaches work
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "Kueche")
        hass.states.async_set("sensor.cleaner_clean_percent", "10")
        await coord.force_recompute()
        clock.tick(timedelta(seconds=30))
        hass.states.async_set("sensor.cleaner_current_room", "Wohnzimmer")
        hass.states.async_set("sensor.cleaner_clean_percent", "20")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        hass.states.async_set("sensor.cleaner_clean_percent", "55")
        await coord.force_recompute()
        assert coord.areas["kitchen"].dirt == 100, (
            "a walk-through is not work — the kitchen keeps its dirt"
        )

        # the honest end still settles the whole carried order (D-2026-159)
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_clean_percent", "100")
        hass.states.async_set("sensor.cleaner_status", "returning_home")
        await coord.force_recompute()
        assert coord.areas["kitchen"].dirt == 0, "the honest end settles the tour"


async def test_a_stuck_door_never_earns_the_room(hass: HomeAssistant) -> None:
    """D-2026-180: two desperate minutes against a door work nothing.

    The robot stands in the kitchen, reports cleaning, and fights a
    closed door — the task's percentage stands still while it rams.
    Progress is the work's own witness: without its rise the room was
    never worked and settles on none of its own; only the robot's
    final word still trusts the order (D-2026-140)."""
    with frozen_clock("2026-06-22 10:00:00") as clock:
        async_mock_service(hass, "vacuum", "clean_area")
        raw = _book_both_rooms(_wire_touring_robot(hass))
        await setup_de(hass, raw)
        coord = coord_of(hass)

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "unknown")
        hass.states.async_set("sensor.cleaner_clean_percent", "0")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await _hand_send_both_rooms(hass, coord)

        # three minutes in the kitchen, the percentage frozen at 10
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "Kueche")
        hass.states.async_set("sensor.cleaner_clean_percent", "10")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        await coord.force_recompute()
        assert coord.areas["kitchen"].dirt == 100, "a frozen percentage is no work"

        # it gives up and moves to the living room, where work resumes
        hass.states.async_set("sensor.cleaner_current_room", "Wohnzimmer")
        hass.states.async_set("sensor.cleaner_clean_percent", "30")
        await coord.force_recompute()
        assert coord.areas["kitchen"].dirt == 100, (
            "the kitchen was never worked — it keeps its dirt"
        )
        clock.tick(timedelta(minutes=3))
        hass.states.async_set("sensor.cleaner_clean_percent", "60")
        await coord.force_recompute()
        assert coord.areas["kitchen"].dirt == 100, "and stays dirty next door"

        # the robot's own 100 % closes the order — its word still
        # settles what the tour carried (D-2026-140)
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_clean_percent", "100")
        hass.states.async_set("sensor.cleaner_status", "returning_home")
        await coord.force_recompute()
        assert coord.areas["kitchen"].dirt == 0, "the robot's final word decides"


async def test_a_finished_room_hands_the_robot_to_the_next_order(
    hass: HomeAssistant,
) -> None:
    """D-2026-182: the room is cleaned whole — only the drive home is saved.

    The robot works the booked room to its own end and turns for the
    dock: the waiting order catches it on the road and it diverts to
    the next room instead. It never rolls home between two rooms the
    house asked for — and the finished room settles as honestly as if
    it had docked."""
    with frozen_clock("2026-06-22 10:00:00") as clock:
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _book_both_rooms(_wire_touring_robot(hass))
        await setup_de(hass, raw)
        coord = coord_of(hass)
        tasks = next(c for c in coord.controllers if c.domain == "tasks")

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "unknown")
        hass.states.async_set("sensor.cleaner_clean_percent", "0")
        hass.states.async_set("sensor.cleaner_status", "charging")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.kueche_reinigung", "on")
        hass.states.async_set("calendar.lr_reinigung", "on")
        await coord.force_recompute()

        assert clean_area, "the open bookings send the robot out"
        first_room = clean_area[-1].data["cleaning_area_id"][0]
        other_room = "living_room" if first_room == "kitchen" else "kitchen"
        here = "Kueche" if first_room == "kitchen" else "Wohnzimmer"
        there = "Wohnzimmer" if first_room == "kitchen" else "Kueche"

        # the robot works the room honestly — and the queue waits
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", here)
        hass.states.async_set("sensor.cleaner_status", "segment_cleaning")
        hass.states.async_set("sensor.cleaner_clean_percent", "10")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        hass.states.async_set("sensor.cleaner_clean_percent", "40")
        await coord.force_recompute()
        assert tasks._runs.keys() == {first_room}
        assert len(clean_area) == 1, "a room still under work is never diverted"

        # the work is done as the robot itself sees it: it turns for
        # the dock, and the device says the real way home — not a
        # chore errand (Home Assistant calls both of them returning)
        hass.states.async_set(
            "vacuum.cleaner", "returning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_status", "returning_home")
        await coord.force_recompute()

        assert len(clean_area) == 2, "the waiting order catches it on the road"
        assert set(clean_area[-1].data["cleaning_area_id"]) == {other_room}
        assert tasks._runs.keys() == {other_room}
        assert tasks._runs[other_room]["divert_in"], "a catch on the road"
        assert hass.states.get("vacuum.cleaner").state == "returning", (
            "the robot never rolled home between the rooms"
        )
        assert coord.areas[first_room].dirt == 0, "the finished room settles whole"

        # and the second room travels its own honest end
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_status", "segment_cleaning")
        hass.states.async_set("sensor.cleaner_current_room", there)
        hass.states.async_set("sensor.cleaner_clean_percent", "5")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        hass.states.async_set("sensor.cleaner_clean_percent", "60")
        await coord.force_recompute()
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_clean_percent", "100")
        hass.states.async_set("sensor.cleaner_status", "returning_home")
        await coord.force_recompute()
        assert tasks._runs == {}
        assert coord.areas[other_room].dirt == 0, "the honest end settles it"


async def test_a_mop_wash_trip_earns_no_handoff(hass: HomeAssistant) -> None:
    """D-2026-182 keeps the mop its wash: not every way home is the way.

    Halfway through the room the robot turns for the dock — and the
    device's own word says why: going_to_wash_the_mop, an errand, not
    an end. Home Assistant folds the errand and the real way home
    into one returning state; the queue listens to the device and
    stays silent until the room is truly finished."""
    with frozen_clock("2026-06-22 10:00:00") as clock:
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _book_both_rooms(_wire_touring_robot(hass))
        await setup_de(hass, raw)
        coord = coord_of(hass)
        tasks = next(c for c in coord.controllers if c.domain == "tasks")

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "unknown")
        hass.states.async_set("sensor.cleaner_clean_percent", "0")
        hass.states.async_set("sensor.cleaner_status", "charging")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.kueche_reinigung", "on")
        hass.states.async_set("calendar.lr_reinigung", "on")
        await coord.force_recompute()

        first_room = clean_area[-1].data["cleaning_area_id"][0]
        other_room = "living_room" if first_room == "kitchen" else "kitchen"
        here = "Kueche" if first_room == "kitchen" else "Wohnzimmer"

        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", here)
        hass.states.async_set("sensor.cleaner_status", "segment_cleaning")
        hass.states.async_set("sensor.cleaner_clean_percent", "10")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        hass.states.async_set("sensor.cleaner_clean_percent", "40")
        await coord.force_recompute()

        # the mop wants its wash: returning state, chore errand word
        hass.states.async_set(
            "vacuum.cleaner", "returning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_status", "going_to_wash_the_mop")
        await coord.force_recompute()
        assert len(clean_area) == 1, "a wash trip diverts nothing"
        assert tasks._runs.keys() == {first_room}, "the room stays under work"

        # washed, the robot goes back into the same room and works on
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_status", "segment_cleaning")
        hass.states.async_set("sensor.cleaner_clean_percent", "55")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=4))
        hass.states.async_set("sensor.cleaner_clean_percent", "90")
        await coord.force_recompute()
        assert len(clean_area) == 1, "still cleaning, still no divert"

        # now the room is done as the robot sees it — the real way home
        hass.states.async_set(
            "vacuum.cleaner", "returning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_status", "returning_home")
        await coord.force_recompute()
        assert len(clean_area) == 2, "the real way home diverts"
        assert set(clean_area[-1].data["cleaning_area_id"]) == {other_room}
        assert coord.areas[first_room].dirt == 0, "the finished room settles"


async def test_a_battery_run_home_gets_no_new_order(hass: HomeAssistant) -> None:
    """D-2026-182 bows to the battery: empty is not finished.

    A robot its charge called home reports the real way home too —
    but it wants to charge, not to clean another room. The queue
    lets it reach the dock; only a robot with breath left diverts."""
    with frozen_clock("2026-06-22 10:00:00") as clock:
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _book_both_rooms(_wire_touring_robot(hass))
        await setup_de(hass, raw)
        coord = coord_of(hass)

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "unknown")
        hass.states.async_set("sensor.cleaner_clean_percent", "0")
        hass.states.async_set("sensor.cleaner_status", "charging")
        hass.states.async_set(
            "sensor.cleaner_battery", "20", {"device_class": "battery"}
        )
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.kueche_reinigung", "on")
        hass.states.async_set("calendar.lr_reinigung", "on")
        await coord.force_recompute()

        first_room = clean_area[-1].data["cleaning_area_id"][0]
        other_room = "living_room" if first_room == "kitchen" else "kitchen"
        here = "Kueche" if first_room == "kitchen" else "Wohnzimmer"

        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", here)
        hass.states.async_set("sensor.cleaner_status", "segment_cleaning")
        hass.states.async_set("sensor.cleaner_clean_percent", "10")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        hass.states.async_set("sensor.cleaner_clean_percent", "40")
        await coord.force_recompute()

        # the battery calls it home mid-room: the way says home,
        # the charge says rest
        hass.states.async_set(
            "vacuum.cleaner", "returning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_status", "returning_home")
        await coord.force_recompute()
        assert len(clean_area) == 1, "a low battery may reach its dock"

        # charged enough for the house's plan, the same way diverts
        hass.states.async_set(
            "sensor.cleaner_battery", "80", {"device_class": "battery"}
        )
        await coord.force_recompute()
        assert len(clean_area) == 2, "with breath left, the road is free"
        assert set(clean_area[-1].data["cleaning_area_id"]) == {other_room}


async def test_an_unworked_room_still_ends_at_the_dock(
    hass: HomeAssistant,
) -> None:
    """D-2026-182 bows to the old honesty rule: an unworked room.

    The robot turns home — the real way — without ever being
    witnessed at work. The dock stays the one judge that can call
    this drive-by what it is, and no handoff may bury a failed
    attempt under a fake settle."""
    with frozen_clock("2026-06-22 10:00:00") as clock:
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _book_both_rooms(_wire_touring_robot(hass))
        await setup_de(hass, raw)
        coord = coord_of(hass)
        tasks = next(c for c in coord.controllers if c.domain == "tasks")

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "unknown")
        hass.states.async_set("sensor.cleaner_clean_percent", "0")
        hass.states.async_set("sensor.cleaner_status", "charging")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.kueche_reinigung", "on")
        hass.states.async_set("calendar.lr_reinigung", "on")
        await coord.force_recompute()

        first_room = clean_area[-1].data["cleaning_area_id"][0]

        # a minute of nameless cleaning, then the real way home —
        # seen nowhere, worked nowhere
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_clean_percent", "5")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=1))
        hass.states.async_set("vacuum.cleaner", "returning")
        hass.states.async_set("sensor.cleaner_status", "returning_home")
        await coord.force_recompute()
        assert len(clean_area) == 1, "nothing was worked — nothing diverts"

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        await coord.force_recompute()
        assert tasks._runs == {}, "the dock still ends the unworked run"
        assert coord.areas[first_room].dirt == 100, "a drive-by settles nothing"
        assert tasks._retry_due.get(first_room) is not None, (
            "and stays the failed attempt it was"
        )


async def test_the_last_room_of_the_day_drives_home_in_peace(
    hass: HomeAssistant,
) -> None:
    """D-2026-182 diverts nothing without a waiting order.

    The finished room sends its robot home the old way when the day
    has no further ask: the real way home passes by unused, the dock
    ends the run, and the room settles as honestly as ever."""
    with frozen_clock("2026-06-22 10:00:00") as clock:
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _wire_touring_robot(hass)
        kitchen = raw["areas"]["kitchen"]
        kitchen["domains"][DOMAIN_TASKS] = True
        kitchen["membership"] += ["vacuum.cleaner", "calendar.kueche_reinigung"]
        kitchen["roles"]["cleaner"] = ["vacuum.cleaner"]
        kitchen["roles"]["cleaning_calendar"] = ["calendar.kueche_reinigung"]
        await setup_de(hass, raw)
        coord = coord_of(hass)
        tasks = next(c for c in coord.controllers if c.domain == "tasks")

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "unknown")
        hass.states.async_set("sensor.cleaner_clean_percent", "0")
        hass.states.async_set("sensor.cleaner_status", "charging")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.kueche_reinigung", "on")
        await coord.force_recompute()

        assert len(clean_area) == 1
        assert clean_area[-1].data["cleaning_area_id"] == ["kitchen"]

        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "Kueche")
        hass.states.async_set("sensor.cleaner_status", "segment_cleaning")
        hass.states.async_set("sensor.cleaner_clean_percent", "10")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        hass.states.async_set("sensor.cleaner_clean_percent", "60")
        await coord.force_recompute()

        # finished and on the real way home — and nobody waits
        hass.states.async_set(
            "vacuum.cleaner", "returning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_status", "returning_home")
        await coord.force_recompute()
        assert tasks._runs.keys() == {"kitchen"}, "no order — no diversion"
        assert len(clean_area) == 1

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_clean_percent", "100")
        await coord.force_recompute()
        assert tasks._runs == {}
        assert coord.areas["kitchen"].dirt == 0


async def test_a_mop_wash_errand_keeps_the_run_alive(hass: HomeAssistant) -> None:
    """D-2026-189: the station's own words say what a landing is.

    The live robot goes home mid-task to wash its mop — the vacuum
    says ``docked``, the device word says ``going_to_wash_the_mop``,
    then ``washing_the_mop`` — and drives back into its room to
    finish. The run and its lane live through the errand however long
    the station takes: a promised errand is believed past the timer.
    Only the trip that promises to stay (``returning_home``) ends the
    run — and it ends on its landing even when the final wash starts
    the second the robot touches the dock."""
    with frozen_clock("2026-06-22 10:00:00") as clock:
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _book_both_rooms(_wire_touring_robot(hass))
        await setup_de(hass, raw)
        coord = coord_of(hass)
        tasks = next(c for c in coord.controllers if c.domain == "tasks")

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "unknown")
        hass.states.async_set("sensor.cleaner_clean_percent", "0")
        hass.states.async_set("sensor.cleaner_status", "charging")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.kueche_reinigung", "on")
        await coord.force_recompute()
        first_room = clean_area[-1].data["cleaning_area_id"][0]
        there = "Kueche" if first_room == "kitchen" else "Wohnzimmer"

        # honest work, under the robot's own word
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", there)
        hass.states.async_set("sensor.cleaner_status", "segment_cleaning")
        hass.states.async_set("sensor.cleaner_clean_percent", "10")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        hass.states.async_set("sensor.cleaner_clean_percent", "40")
        await coord.force_recompute()

        # the errand announces itself — and the station takes its
        # time: ten minutes, far past the floor's landing rest
        hass.states.async_set(
            "vacuum.cleaner", "returning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_status", "going_to_wash_the_mop")
        await coord.force_recompute()
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_status", "washing_the_mop")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=10))
        await coord.force_recompute()
        assert tasks._runs.keys() == {first_room}, "the errand kept the run"
        assert len(clean_area) == 1, "the lane stayed with the errand"

        # back into the room — the same run, and no second order
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_status", "segment_cleaning")
        hass.states.async_set("sensor.cleaner_clean_percent", "60")
        await coord.force_recompute()
        assert tasks._runs.keys() == {first_room}, "the run drove back out"
        assert len(clean_area) == 1, "nobody re-dispatched an errand"

        # the real way home — and the final wash may start the second
        # it lands: the promise of the trip says which landing stays
        clock.tick(timedelta(minutes=3))
        hass.states.async_set(
            "vacuum.cleaner", "returning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_status", "returning_home")
        await coord.force_recompute()
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_clean_percent", "100")
        hass.states.async_set("sensor.cleaner_status", "washing_the_mop")
        await coord.force_recompute()
        assert tasks._runs == {}, "the promised way ended on its landing"
        assert coord.areas[first_room].dirt == 0, "and the room settles"


async def test_a_silent_robots_mid_run_landing_holds(hass: HomeAssistant) -> None:
    """D-2026-189: when the robot names nothing, the patience judges.

    A robot whose integration offers no status word still visits its
    station mid-task — the landing is held through the floor's
    landing rest (the sample floor's three minutes plus the settle
    beat): leaving again continues the run, staying through the
    patience ends it as honestly as any promised way."""
    with frozen_clock("2026-06-22 10:00:00") as clock:
        start = async_mock_service(hass, "vacuum", "start")
        await setup_de(hass)
        coord = coord_of(hass)
        tasks = next(c for c in coord.controllers if c.domain == "tasks")
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("calendar.lr_cleaning", "on")
        await coord.force_recompute()
        assert start, "the booked room sends the robot"

        # working — then a landing mid-run: held, not buried
        hass.states.async_set("vacuum.cleaner", "cleaning")
        clock.tick(timedelta(minutes=3))
        await coord.force_recompute()
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        assert tasks._runs.get("living_room"), "the landing is only held"
        assert (
            hass.states.get("sensor.dynamic_environment_living_room_cleaning").state
            == "cleaning"
        ), "the room still shows the run"

        # back out — the same run drives on with its work
        hass.states.async_set("vacuum.cleaner", "cleaning")
        clock.tick(timedelta(minutes=3))
        await coord.force_recompute()
        assert tasks._runs.get("living_room"), "the errand was not an end"

        # and now it stays: past the rest and the beat the patience
        # ends the run
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()
        assert tasks._runs == {}, "a landing stayed through ends the run"
        assert (
            hass.states.get("sensor.dynamic_environment_living_room_last_clean").state
            != "unknown"
        ), "the stayed-through landing settled the day"


async def test_a_swallowed_retask_fails_instead_of_lying(
    hass: HomeAssistant,
) -> None:
    """D-2026-182's own honesty guard: a re-task the robot swallowed.

    The queue catches the robot on the road and the order is
    swallowed — minutes of cleaning from the old task's errand, the
    carried room never entered. The witness and the robot's own 100 %
    are the only words that may call this end honest; the room keeps
    its dirt and owes its retry."""
    with frozen_clock("2026-06-22 10:00:00") as clock:
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _book_both_rooms(_wire_touring_robot(hass))
        await setup_de(hass, raw)
        coord = coord_of(hass)
        tasks = next(c for c in coord.controllers if c.domain == "tasks")

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", "unknown")
        hass.states.async_set("sensor.cleaner_clean_percent", "0")
        hass.states.async_set("sensor.cleaner_status", "charging")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.kueche_reinigung", "on")
        hass.states.async_set("calendar.lr_reinigung", "on")
        await coord.force_recompute()

        first_room = clean_area[-1].data["cleaning_area_id"][0]
        other_room = "living_room" if first_room == "kitchen" else "kitchen"
        here = "Kueche" if first_room == "kitchen" else "Wohnzimmer"

        # the first room is honestly worked — and handed off on the road
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_current_room", here)
        hass.states.async_set("sensor.cleaner_status", "segment_cleaning")
        hass.states.async_set("sensor.cleaner_clean_percent", "10")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        hass.states.async_set("sensor.cleaner_clean_percent", "40")
        await coord.force_recompute()
        hass.states.async_set(
            "vacuum.cleaner", "returning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_status", "returning_home")
        await coord.force_recompute()
        assert len(clean_area) == 2, "the handoff happened"
        assert tasks._runs.keys() == {other_room}

        # the robot swallows the order: the old task's errand keeps
        # cleaning — seen only in the room it just finished, then home
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        hass.states.async_set("sensor.cleaner_status", "emptying_the_bin")
        hass.states.async_set("sensor.cleaner_clean_percent", "5")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        await coord.force_recompute()
        # the bin word says chore, no trip was promised — the timer
        # remains the judge (D-2026-189)
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()

        assert tasks._runs == {}
        assert coord.areas[other_room].dirt == 100, (
            "never worked — the swallowed order settles nothing"
        )
        assert tasks._retry_due.get(other_room) is not None, "and owes its retry"


def _wire_kitchen_cleaning(raw: dict) -> dict:
    """Give the sample kitchen its robot and a calendar (D-2026-176 tests)."""
    kitchen = raw["areas"]["kitchen"]
    kitchen["domains"][DOMAIN_TASKS] = True
    kitchen["membership"] += ["vacuum.cleaner", "calendar.kueche_reinigung"]
    kitchen["roles"]["cleaner"] = ["vacuum.cleaner"]
    kitchen["roles"]["cleaning_calendar"] = ["calendar.kueche_reinigung"]
    lr = raw["areas"]["living_room"]
    lr["roles"]["cleaning_calendar"] = ["calendar.lr_reinigung"]
    lr["membership"].append("calendar.lr_reinigung")
    return raw


def _map_cleaner_areas(hass: HomeAssistant) -> None:
    """A CLEAN_AREA robot with per-room mappings (D-2026-176 tests)."""
    from homeassistant.helpers import entity_registry as entity_registry

    registry = entity_registry.async_get(hass)
    registry.async_get_or_create(
        "vacuum", "demo", "cleaner-bot", suggested_object_id="cleaner"
    )
    registry.async_update_entity_options(
        "vacuum.cleaner",
        "vacuum",
        {"area_mapping": {"kitchen": ["zone_k"], "living_room": ["zone_lr"]}},
    )


async def test_dirt_past_the_maximum_orders_its_own_pass(hass: HomeAssistant) -> None:
    """D-2026-177: dirt past its maximum is an order, appointment or none.

    A room nobody booked and nobody used has no reason to stay dirty:
    its dirt says enough is enough and the robot goes — the appointment
    permits, it never gates. And when the journey honestly ends, the
    room's accumulation starts anew: the witness that orders must also
    be the witness that rests.
    """
    with frozen_clock("2026-06-22 10:00:00") as clock:
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        start = async_mock_service(hass, "vacuum", "start")
        raw = _wire_kitchen_cleaning(raw_for_test_house())
        raw["areas"]["kitchen"]["bounds"] = {"dirt_max": 90.0, "clean_use_min": 0.0}
        # the kitchen has been standing dirty for thirteen of the fourteen
        # settling days — over the 90 % maximum
        now = datetime(2026, 6, 22, 10, 0, tzinfo=ZoneInfo("UTC")).timestamp()
        raw["areas"]["kitchen"].setdefault("learned", {})["dirt_clean_at"] = (
            now - 13 * 86400
        )
        _map_cleaner_areas(hass)
        await setup_de(hass, raw)
        coord = coord_of(hass)

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.kueche_reinigung", "off")  # unbooked!
        hass.states.async_set("calendar.lr_reinigung", "off")  # no window either
        await coord.force_recompute()

        assert coord.areas["kitchen"].dirt >= coord.bound("kitchen", "dirt_max")
        assert clean_area, "the maximum sends the robot without any appointment"
        assert not start, "a mapped robot is steered, not loosed"
        assert set(clean_area[-1].data["cleaning_area_id"]) == {"kitchen"}

        # the honest end settles the accumulation (D-2026-174) — the
        # ordered room rests, the robot does not crawl back daily
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        await coord.force_recompute()
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        await coord.force_recompute()
        # the honest end is a landing the robot stayed through
        # (D-2026-189)
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()
        assert coord.areas["kitchen"].dirt == 0, "the accumulation starts anew"
        clean_area.clear()
        await coord.force_recompute()
        assert not clean_area and not start, "a settled room stays at peace"


async def test_dirt_under_the_maximum_waits_unbooked(hass: HomeAssistant) -> None:
    """D-2026-177: below its maximum an unbooked room never moves.

    Dirt decides *whether*, the appointment decides when — with neither
    an order nor an event the robot stays docked and the note says why.
    """
    with frozen_clock("2026-06-22 10:00:00"):
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        start = async_mock_service(hass, "vacuum", "start")
        raw = _wire_kitchen_cleaning(raw_for_test_house())
        raw["areas"]["kitchen"]["bounds"] = {"dirt_max": 90.0, "clean_use_min": 0.0}
        now = datetime(2026, 6, 22, 10, 0, tzinfo=ZoneInfo("UTC")).timestamp()
        raw["areas"]["kitchen"].setdefault("learned", {})["dirt_clean_at"] = (
            now - 5 * 86400
        )
        _map_cleaner_areas(hass)
        await setup_de(hass, raw)
        coord = coord_of(hass)

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("calendar.kueche_reinigung", "off")
        hass.states.async_set("calendar.lr_reinigung", "off")
        await coord.force_recompute()
        assert coord.areas["kitchen"].dirt < coord.bound("kitchen", "dirt_max")
        assert not start and not clean_area, "under the maximum nothing orders"
        verdict = coord.areas["kitchen"].debug["tasks"]["verdict"]
        assert "no cleaning event" in verdict


async def test_dirt_past_the_maximum_waits_for_the_days_appointment(
    hass: HomeAssistant,
) -> None:
    """D-2026-187: a day that already plans the pass is waited out.

    Dirt past its maximum orders a journey of its own — unless the
    room's calendar still awaits its event *today*: the appointment
    will find the room dirty, and the robot does not run a room twice
    in one day. When the event opens, the waiting room goes out."""
    with frozen_clock("2026-06-22 10:00:00"):
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _wire_kitchen_cleaning(raw_for_test_house())
        raw["areas"]["kitchen"]["bounds"] = {"dirt_max": 90.0, "clean_use_min": 0.0}
        now = datetime(2026, 6, 22, 10, 0, tzinfo=ZoneInfo("UTC"))
        raw["areas"]["kitchen"].setdefault("learned", {})["dirt_clean_at"] = (
            now.timestamp() - 13 * 86400
        )
        _map_cleaner_areas(hass)
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.lr_reinigung", "off")
        evening = now.replace(hour=18, minute=0)
        hass.states.async_set(
            "calendar.kueche_reinigung", "off", {"start_time": evening}
        )
        await coord.force_recompute()
        assert coord.areas["kitchen"].dirt >= coord.bound("kitchen", "dirt_max")
        assert not clean_area, "today's appointment is still owed the room"
        verdict = coord.areas["kitchen"].debug["tasks"]["verdict"]
        assert "calendar is still waited" in verdict

        # the appointment opens — and the waiting room goes out at once
        hass.states.async_set("calendar.kueche_reinigung", "on")
        await coord.force_recompute()
        assert clean_area, "the opened event takes the dirty room"
        assert set(clean_area[-1].data["cleaning_area_id"]) == {"kitchen"}


async def test_dirt_past_the_maximum_orders_when_the_day_says_nothing(
    hass: HomeAssistant,
) -> None:
    """D-2026-187: the patience ends where the day falls silent.

    An event that only *tomorrow* wants the room is no reason to stay
    dirty today — the maximum keeps its old immediate word."""
    with frozen_clock("2026-06-22 10:00:00"):
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _wire_kitchen_cleaning(raw_for_test_house())
        raw["areas"]["kitchen"]["bounds"] = {"dirt_max": 90.0, "clean_use_min": 0.0}
        now = datetime(2026, 6, 22, 10, 0, tzinfo=ZoneInfo("UTC"))
        raw["areas"]["kitchen"].setdefault("learned", {})["dirt_clean_at"] = (
            now.timestamp() - 13 * 86400
        )
        _map_cleaner_areas(hass)
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.lr_reinigung", "off")
        tomorrow = (now + timedelta(days=1)).replace(hour=9)
        hass.states.async_set(
            "calendar.kueche_reinigung", "off", {"start_time": tomorrow}
        )
        await coord.force_recompute()
        assert clean_area, "no event today — the maximum orders at once"


async def test_full_dirt_needs_no_proof_of_use(hass: HomeAssistant) -> None:
    """D-2026-188: full dirt waives the use gate's proof of presence.

    A hallway that never sees a ten-minute stay still goes out at its
    maximum — a room at 100 % does not wait for somebody to move in."""
    with frozen_clock("2026-06-22 10:00:00"):
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _wire_kitchen_cleaning(raw_for_test_house())
        # the use gate stands at its default ten minutes — only the
        # maximum's order may speak past it
        raw["areas"]["kitchen"]["bounds"] = {"dirt_max": 90.0}
        now = datetime(2026, 6, 22, 10, 0, tzinfo=ZoneInfo("UTC"))
        raw["areas"]["kitchen"].setdefault("learned", {})["dirt_clean_at"] = (
            now.timestamp() - 13 * 86400
        )
        # no use_at ever — the gate alone would say "never used for long"
        _map_cleaner_areas(hass)
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.lr_reinigung", "off")
        hass.states.async_set("calendar.kueche_reinigung", "off")
        await coord.force_recompute()
        assert coord.areas["kitchen"].dirt >= coord.bound("kitchen", "dirt_max")
        assert clean_area, "full dirt orders without any proof of use"
        verdict = coord.areas["kitchen"].debug["tasks"]["verdict"]
        assert "sending" in verdict


async def test_full_dirt_still_keeps_the_calm(hass: HomeAssistant) -> None:
    """D-2026-188: the maximum waives the proof of use — never the calm.

    The room's people have only just left: whatever the dirt says, the
    robot waits out ``clean_calm_min`` minutes since the last real use
    before it drives in."""
    with frozen_clock("2026-06-22 10:00:00") as clock:
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _wire_kitchen_cleaning(raw_for_test_house())
        raw["areas"]["kitchen"]["bounds"] = {"dirt_max": 90.0}
        now = datetime(2026, 6, 22, 10, 0, tzinfo=ZoneInfo("UTC"))
        raw["areas"]["kitchen"].setdefault("learned", {}).update(
            {
                "dirt_clean_at": now.timestamp() - 13 * 86400,
                "use_at": now.timestamp() - 120,  # a real use, two minutes back
            }
        )
        _map_cleaner_areas(hass)
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.lr_reinigung", "off")
        hass.states.async_set("calendar.kueche_reinigung", "off")
        await coord.force_recompute()
        assert not clean_area, "the calm outrules even the maximum"
        verdict = coord.areas["kitchen"].debug["tasks"]["verdict"]
        assert "calm waits" in verdict

        # the calm has passed — the ordered room goes out
        clock.tick(timedelta(minutes=4))
        await coord.force_recompute()
        assert clean_area, "past the calm the maximum has its way"


async def test_full_dirt_without_use_waits_for_the_days_appointment(
    hass: HomeAssistant,
) -> None:
    """D-2026-187/188: the waiver proves use, not patience.

    Full dirt and no use evidence — the room may go at once, yet a
    booking that still awaits it today stays first; the maximum does
    not race an appointment of the same day, waiver or none."""
    with frozen_clock("2026-06-22 10:00:00"):
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _wire_kitchen_cleaning(raw_for_test_house())
        raw["areas"]["kitchen"]["bounds"] = {"dirt_max": 90.0}
        now = datetime(2026, 6, 22, 10, 0, tzinfo=ZoneInfo("UTC"))
        raw["areas"]["kitchen"].setdefault("learned", {})["dirt_clean_at"] = (
            now.timestamp() - 13 * 86400
        )
        _map_cleaner_areas(hass)
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("calendar.lr_reinigung", "off")
        evening = now.replace(hour=18, minute=0)
        hass.states.async_set(
            "calendar.kueche_reinigung", "off", {"start_time": evening}
        )
        await coord.force_recompute()
        assert not clean_area, "today's appointment stays first, waiver or none"
        verdict = coord.areas["kitchen"].debug["tasks"]["verdict"]
        assert "calendar is still waited" in verdict

        hass.states.async_set("calendar.kueche_reinigung", "on")
        await coord.force_recompute()
        assert clean_area, "the opened event takes the dirty, unused room"


async def test_dirt_max_respects_the_day_that_travelled(
    hass: HomeAssistant,
) -> None:
    """D-2026-177: the maximum never adds a second journey a day.

    An honest pass swept every room the robot serves — the day is done,
    however dirty the sensors still read; the maximum waits for the
    next day like every other order (D-2026-70).
    """
    with frozen_clock("2026-06-22 10:00:00"):
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _wire_kitchen_cleaning(raw_for_test_house())
        raw["areas"]["kitchen"]["bounds"] = {"dirt_max": 90.0, "clean_use_min": 0.0}
        now = datetime(2026, 6, 22, 10, 0, tzinfo=ZoneInfo("UTC")).timestamp()
        thirteen = now - 13 * 86400
        raw["areas"]["kitchen"].setdefault("learned", {})["dirt_clean_at"] = thirteen
        _map_cleaner_areas(hass)
        await setup_de(hass, raw)
        coord = coord_of(hass)

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("calendar.kueche_reinigung", "off")
        hass.states.async_set("calendar.lr_reinigung", "off")
        await coord.force_recompute()

        assert clean_area, "thirteen days of standing send the robot"
        standing_dirt = coord.areas["kitchen"].dirt
        assert standing_dirt >= coord.bound("kitchen", "dirt_max")
        # run it honestly to its end — the day marks every served room
        clean_area.clear()
        hass.states.async_set(
            "vacuum.cleaner", "cleaning", {"supported_features": 1 << 14}
        )
        await coord.force_recompute()
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        await coord.force_recompute()
        await coord.force_recompute()
        assert not clean_area, "a day that travelled never travels twice"


async def test_the_dirt_clock_arrives_seeded(hass: HomeAssistant) -> None:
    """D-2026-177: the update must not flood the robot on day one.

    A room the robot was sent to before starts its accumulation at that
    dispatch — unproven, but recent. A room the robot has never seen
    starts at full dirt: nobody has ever cleaned it.
    """
    with frozen_clock("2026-06-22 10:00:00"):
        raw = _wire_kitchen_cleaning(raw_for_test_house())
        raw["areas"]["kitchen"]["bounds"] = {"dirt_max": 90.0, "clean_use_min": 0.0}
        raw["areas"]["living_room"]["bounds"]["dirt_max"] = 90.0
        two_days = datetime(2026, 6, 20, 10, 0, tzinfo=ZoneInfo("UTC")).timestamp()
        raw["areas"]["kitchen"].setdefault("learned", {})["vacuum_end"] = two_days
        _map_cleaner_areas(hass)
        await setup_de(hass, raw)
        coord = coord_of(hass)

        assert coord.config.areas["kitchen"].learned["dirt_clean_at"] == two_days
        assert coord.areas["kitchen"].dirt < coord.bound("kitchen", "dirt_max"), (
            "a recent dispatch seeds the clock"
        )
        assert coord.areas["living_room"].dirt == 100, (
            "never sent — full dirt, nobody proved it clean"
        )


async def test_dirt_is_dust_plus_weighed_use(hass: HomeAssistant) -> None:
    """D-2026-177: one accumulation, two contributors.

    Untouched rooms settle to full in two weeks; stays add on top,
    weighed by what the room is — and a room where the household cooks
    soils twice as deep as it stands. A room no presence sensor
    measures lives the simulated average instead of standing empty.
    """
    with frozen_clock("2026-06-22 10:00:00"):
        raw = raw_for_test_house()
        raw["areas"]["kitchen"]["domains"][DOMAIN_TASKS] = True
        kitchen = raw["areas"]["kitchen"]
        # kitchen has a presence sensor — simulated life must NOT apply
        now = datetime(2026, 6, 22, 10, 0, tzinfo=ZoneInfo("UTC")).timestamp()
        kitchen.setdefault("learned", {})["dirt_clean_at"] = now - 5 * 86400
        kitchen["learned"]["dirt_occ_min"] = 60.0  # one measured hour
        _map_cleaner_areas(hass)
        await setup_de(hass, raw)
        coord = coord_of(hass)

        # dust: five of fourteen days = 35.7; use: 60 min of MIXED (x2)
        # = 60*2*100/480 = 25 — together 60
        assert coord.areas["kitchen"].dirt == 60
        # the kitchen becomes a cooking area: use weighs twice again
        coord.config.areas["kitchen"].cook_area = True
        assert coord._dirt_percent("kitchen", 0.0, dt_util.utcnow()) == 85
        # a dining table still soils, just not that deeply
        coord.config.areas["kitchen"].cook_area = False
        coord.config.areas["kitchen"].eat_area = True
        assert coord._dirt_percent("kitchen", 0.0, dt_util.utcnow()) == 70
        # and a dining kitchen carries both witnesses at once (D-2026-187) —
        # 60 min, MIXED x 2 x cook x 2 x eat x 1.4, reads at the ceiling
        coord.config.areas["kitchen"].cook_area = True
        assert coord._dirt_percent("kitchen", 0.0, dt_util.utcnow()) == 100
        # and neither cooking nor dining is the plain 60 again
        coord.config.areas["kitchen"].cook_area = False
        coord.config.areas["kitchen"].eat_area = False
        assert coord._dirt_percent("kitchen", 0.0, dt_util.utcnow()) == 60
        # and two full untouched weeks read exactly full
        coord.config.areas["kitchen"].learned["dirt_clean_at"] = now - 14 * 86400
        coord.config.areas["kitchen"].learned["dirt_occ_min"] = 0.0
        assert coord._dirt_percent("kitchen", 0.0, dt_util.utcnow()) == 100
        # an unmeasured room (no presence entities at all) lives the
        # simulated 45 min a day — here one week: 50 + 315 min of
        # MIXED traffic = 50 + 315*2*100/1200 -> capped well above bare
        # dust, and strictly more than the same room measured empty
        coord.config.areas["kitchen"].roles["presence"] = []
        coord.config.areas["kitchen"].membership.remove("binary_sensor.kitchen_motion")
        simmed = coord._dirt_percent("kitchen", 0.0, dt_util.utcnow())
        coord.config.areas["kitchen"].roles["presence"] = [
            "binary_sensor.kitchen_motion"
        ]
        coord.config.areas["kitchen"].membership.append("binary_sensor.kitchen_motion")
        coord.config.areas["kitchen"].learned["dirt_clean_at"] = now - 7 * 86400
        coord.config.areas["kitchen"].learned["dirt_occ_min"] = 0.0
        empty = coord._dirt_percent("kitchen", 0.0, dt_util.utcnow())
        assert empty == 50, "a measured, empty room only settles"
        assert simmed > 50, "the simulated life dirties beyond bare settling"


async def test_the_fullest_floor_still_needs_its_day(hass: HomeAssistant) -> None:
    """D-2026-187: no accumulation is faster than an honest day.

    A dining kitchen with carpet, the pet's corner and a whole day of
    measured life stacks its witnesses without mercy — and the floor
    still reaches full dirt no sooner than the day of its own: the
    curve tops out at a hundred points a day, calendar of witnesses
    or none."""
    with frozen_clock("2026-06-22 10:00:00"):
        raw = raw_for_test_house()
        kitchen = raw["areas"]["kitchen"]
        kitchen["domains"][DOMAIN_TASKS] = True
        kitchen["cook_area"] = True
        kitchen["eat_area"] = True
        kitchen["carpet"] = True
        kitchen["pet_area"] = True
        now = datetime(2026, 6, 22, 10, 0, tzinfo=ZoneInfo("UTC")).timestamp()
        kitchen.setdefault("learned", {})["dirt_clean_at"] = now - 64800  # 18 h
        kitchen["learned"]["dirt_occ_min"] = 24 * 60  # a whole day of life
        _map_cleaner_areas(hass)
        await setup_de(hass, raw)
        coord = coord_of(hass)

        # the stack would fill the room many times over in one day —
        # the bound makes the day itself the whole verdict: three
        # quarters of it at three quarters of a day, full at a day,
        # never sooner
        assert coord._dirt_percent("kitchen", 0.0, dt_util.utcnow()) == 75
        learned = coord.config.areas["kitchen"].learned
        learned["dirt_clean_at"] = now - 82800  # 23 hours
        assert coord._dirt_percent("kitchen", 0.0, dt_util.utcnow()) == 95
        learned["dirt_clean_at"] = now - 86400
        assert coord._dirt_percent("kitchen", 0.0, dt_util.utcnow()) == 100


async def test_the_use_gate_waits_for_a_real_stay(hass: HomeAssistant) -> None:
    """D-2026-177: booked and dirty is still not *used*.

    A room whose presence is measured goes out only after an episode of
    ``clean_use_min`` minutes and ``clean_calm_min`` of calm — a
    walk-through is not use, and the robot does not mop after every
    trip to the fridge.
    """
    with frozen_clock("2026-06-22 10:00:00") as clock:
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _wire_kitchen_cleaning(raw_for_test_house())
        now = datetime(2026, 6, 22, 10, 0, tzinfo=ZoneInfo("UTC")).timestamp()
        raw["areas"]["kitchen"].setdefault("learned", {})["dirt_clean_at"] = (
            now - 12 * 86400
        )
        raw["areas"]["kitchen"]["bounds"] = {
            "clean_use_min": 10.0,
            "clean_calm_min": 5.0,
            "dirt_max": 0.0,
        }
        _map_cleaner_areas(hass)
        await setup_de(hass, raw)
        coord = coord_of(hass)

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("calendar.kueche_reinigung", "on")  # booked!
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()

        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        await coord.force_recompute()
        assert not clean_area, "never used for long — the robot stays"
        verdict = coord.areas["kitchen"].debug["tasks"]["verdict"]
        assert "D-2026-177" in verdict

        # a walk-through: motion on and off again — 2 minutes, no use
        hass.states.async_set("binary_sensor.kitchen_motion", "on")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        await coord.force_recompute()
        assert not clean_area, "walking through is not use"

        # a real stay: twenty minutes, then the calm
        clock.tick(timedelta(minutes=10))
        await coord.force_recompute()
        hass.states.async_set("binary_sensor.kitchen_motion", "on")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=20))
        await coord.force_recompute()
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        await coord.force_recompute()
        assert not clean_area, "the calm after use waits too"
        clock.tick(timedelta(minutes=6))
        await coord.force_recompute()
        assert clean_area, "used, emptied, calm passed — the robot may"


async def test_the_use_gate_spares_unmeasured_rooms(hass: HomeAssistant) -> None:
    """D-2026-177: a room no sensor measures has nothing to answer.

    Its dirt lives simulated anyway (D-2026-177) — the gate would only
    punish what the household chose not to measure, so it does not ask.
    """
    with frozen_clock("2026-06-22 10:00:00"):
        clean_area = async_mock_service(hass, "vacuum", "clean_area")
        raw = _wire_kitchen_cleaning(raw_for_test_house())
        now = datetime(2026, 6, 22, 10, 0, tzinfo=ZoneInfo("UTC")).timestamp()
        raw["areas"]["kitchen"].setdefault("learned", {})["dirt_clean_at"] = (
            now - 12 * 86400
        )
        raw["areas"]["kitchen"]["bounds"] = {
            "clean_use_min": 10.0,
            "dirt_max": 0.0,
        }
        raw["areas"]["kitchen"]["roles"] = {
            k: v for k, v in raw["areas"]["kitchen"]["roles"].items() if k != "presence"
        }
        _map_cleaner_areas(hass)
        await setup_de(hass, raw)
        coord = coord_of(hass)

        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        hass.states.async_set("calendar.kueche_reinigung", "on")
        await coord.force_recompute()
        assert clean_area, "an unmeasured room never fails a gate it cannot read"


async def test_explicit_dispatch_outranks_calendar_and_day(
    hass: HomeAssistant,
) -> None:
    """D-2026-70: ``an: true`` is the "send it out now" the gates bow to.

    A booked-and-cleaned room with its calendar long closed: only the
    explicit dispatch sends the robot again — once, not on a loop.
    """
    with frozen_clock("2026-06-22 10:00:00") as clock:
        import yaml

        from custom_components.dynamic_environment.const import (
            DATA_DIR,
            RULESETS_USER_DIR,
        )

        async_mock_service(hass, "light", "turn_on")
        async_mock_service(hass, "light", "turn_off")
        start = async_mock_service(hass, "vacuum", "start")
        async_mock_service(hass, "vacuum", "return_to_base")
        await setup_de(hass)
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")
        assert tasks is not None

        hass.states.async_set("person.rene", "home")
        hass.states.async_set("calendar.lr_cleaning", "on")
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord.force_recompute()  # booked run
        hass.states.async_set("vacuum.cleaner", "cleaning")
        await coord.force_recompute()
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord.force_recompute()
        # the landing is held through the dock chore (D-2026-189)
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()  # finished — day mark set
        start.clear()
        # the landing rest (D-2026-127) has its own test — here it would
        # only delay the very dispatch this test is about
        tasks._ready_at.clear()

        # calendar closes, day mark stands → the auto lane stays shut
        hass.states.async_set("calendar.lr_cleaning", "off")
        await coord.force_recompute()
        assert not start, "neither calendar nor day mark may be ignored alone"

        # the explicit dispatch outranks both
        user = Path(hass.config.path(DATA_DIR)) / RULESETS_USER_DIR
        user.mkdir(parents=True, exist_ok=True)
        rule_file = user / "now_vacuum.yaml"
        try:
            rule_file.write_text(
                yaml.safe_dump(
                    [
                        {
                            "id": "now_vacuum",
                            "domain": "tasks",
                            "scope": "area",
                            "when": {"area.class": "inhabited"},
                            "then": {"on": True, "reason": "now"},
                        }
                    ],
                )
            )
            await coord.async_reload_rules()
            await coord.force_recompute()
            assert start, "an explicit dispatch must send the robot (D-2026-70)"
            start.clear()
            # a held intent means one run — after it, the robot stays put
            hass.states.async_set("vacuum.cleaner", "cleaning")
            await coord.force_recompute()
            hass.states.async_set("vacuum.cleaner", "docked")
            await coord.force_recompute()
            await coord.force_recompute()
            assert not start, "a held an:true is one dispatch, not a loop"
        finally:
            rule_file.unlink(missing_ok=True)
            await coord.async_reload_rules()


async def test_cleaning_lock_lives_on_the_robot(hass: HomeAssistant) -> None:
    """D-2026-59/70: parallel calendars must not multiply whole-house passes.

    Both rooms share one vacuum and a booking that is on while the robot
    is out rides along on the pass: the robot runs exactly once — its
    day mark mirrors to every room the pass speaks for (this demo robot
    takes no per-room orders, so one pass is whole-house). A room whose
    own calendar is off is never a candidate.
    """
    with frozen_clock("2026-06-22 10:00:00"):
        start = async_mock_service(hass, "vacuum", "start")
        raw = raw_for_test_house()
        kitchen = raw["areas"]["kitchen"]
        kitchen["domains"][DOMAIN_TASKS] = True
        kitchen["membership"] += ["vacuum.cleaner", "calendar.kueche_reinigung"]
        kitchen["roles"]["cleaner"] = ["vacuum.cleaner"]
        kitchen["roles"]["cleaning_calendar"] = ["calendar.kueche_reinigung"]
        lr = raw["areas"]["living_room"]
        lr["roles"]["cleaning_calendar"] = ["calendar.lr_reinigung"]
        lr["membership"].append("calendar.lr_reinigung")
        await setup_de(hass, raw)
        coord = coord_of(hass)
        tasks = next(c for c in coord.controllers if c.domain == "tasks")

        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.hallway_motion", "off")
        hass.states.async_set("binary_sensor.door_hallway_kitchen", "on")
        hass.states.async_set("binary_sensor.door_hallway_lr", "on")
        hass.states.async_set("calendar.lr_reinigung", "off")
        hass.states.async_set("calendar.kueche_reinigung", "on")
        await coord.force_recompute()
        assert start, "the room whose calendar is on is cleanable"
        assert set(tasks._runs) == {"kitchen"}, "only the calendar-on room runs"

        # the run is out — and the living room's booking opens mid-pass.
        # The robot is physically through the whole house right now, so the
        # pass speaks for the new booking too (D-2026-116). Finishing with a
        # real span of cleaning (D-2026-98), both rooms are marked for the
        # day — the living room cannot trigger a second pass (a pass that
        # never cleaned would hand the room its turn back — that is
        # D-2026-114, tested separately)
        with frozen_clock("2026-06-22 10:00:00") as clock:
            hass.states.async_set("vacuum.cleaner", "cleaning")
            await coord.force_recompute()
            clock.tick(timedelta(minutes=3))
            hass.states.async_set("calendar.lr_reinigung", "on")
            await coord.force_recompute()
            hass.states.async_set("vacuum.cleaner", "docked")
            await coord.force_recompute()
            # the landing waits out the dock chore (D-2026-189)
            clock.tick(timedelta(minutes=5))
            await coord.force_recompute()
            assert tasks._runs == {}
            start.clear()
            await coord.force_recompute()
            await coord.force_recompute()
            assert not start, "a whole-house pass is done for the day (D-2026-70)"


async def test_a_room_booked_after_a_swept_pass_has_its_day_done(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-146 (amends D-2026-116): a whole-house pass that cleaned
    has swept every room its robot serves — the kitchen physically
    cleaned at five does not need the robot again at seven. One clean
    a day, and the robot physically drove through every room. (A pass
    that did not clean hands its marks back — D-2026-114, pinned
    separately — and a hand-sent room always runs regardless. The
    honest pass also settles the rooms' dirt, D-2026-174: the day
    after it nobody is dirty yet, and the dust clock alone calls the
    robot back.)"""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(
                floor.floor_id, retry_min=30, attempts=3, rooms={"study": _STUDY}
            ),
        )
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")
        hass.states.async_set("calendar.cellar_cleaning", "on")
        hass.states.async_set("calendar.study_cleaning", "off")
        await coord.force_recompute()
        assert start, "the booked cellar gets the pass"
        start.clear()

        # the pass sweeps the whole house, thoroughly, and comes home
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        await coord.force_recompute()
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        # a silent robot's landing ends the run only when it stayed
        # through the dock chore (D-2026-189)
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        assert tasks._runs == {}
        assert tasks._last_sent.get("study") is not None, (
            "the pass physically cleaned the study — its day is done"
        )

        # the study's booking opens the same day — the robot stays
        hass.states.async_set("calendar.study_cleaning", "on")
        await coord.force_recompute()
        assert not start, "one clean a day — the swept room keeps its day"

        # days later the dust clock fills, the booking opens a fresh
        # day — and the swept day's mark never leaked (D-2026-174: the
        # honest pass reset the room's dirt, so the day right after it
        # is *not* worth the robot — dust alone brings it back)
        hass.states.async_set("calendar.cellar_cleaning", "off")
        clock.tick(timedelta(days=4))
        await coord.force_recompute()
        assert start and set(tasks._runs) == {"study"}, "a dirty day earns a new pass"


async def test_a_silent_robot_is_never_dispatched_into(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-146: an order into silence waits — it never burns.

    The household queued rooms while the robot was powered off; every
    such dispatch used to end as a failed attempt: day mark stamped,
    attempt spent, ``clean_failed`` lit. Now the order simply waits —
    queue place kept, nothing failed — until the robot answers again."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    await setup_de(hass, _raw_cellar_floor(floor.floor_id))
    coord = coord_of(hass)
    tasks = next(c for c in coord.controllers if c.domain == "tasks")
    hass.states.async_set("binary_sensor.presence_cellar", "off")
    await coord.force_recompute()

    with frozen_clock("2026-06-22 10:00:00") as clock:
        # the robot sits unpowered — its entity answers nothing
        hass.states.async_set("vacuum.roomba", "unavailable")
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar"]}, blocking=True
        )
        await coord.force_recompute()
        assert not start, "no order is shouted into a silent robot"
        assert "cellar" in tasks._forced, "the queue place is kept"
        assert not tasks._runs and not tasks._retry_due.get("cellar")
        assert not tasks.is_clean_failed("cellar"), "nothing failed"
        assert tasks._last_sent.get("cellar") is None, "no day mark was stamped"

        # an hour of silence changes nothing — then the robot comes back
        clock.tick(timedelta(hours=1))
        await coord.force_recompute()
        assert not start and "cellar" in tasks._forced
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        assert start, "the waiting order goes out the moment it can"
        assert tasks._runs.get("cellar")


async def test_a_queued_room_that_fails_is_owed_its_retries(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-146: the hand's retry outlives the closed booking window.

    A failed attempt always scheduled a retry — which the booking
    window rule then killed a tick later, because the hand had queued
    the room outside any booking. Now the floor's attempts and retry
    wait are honoured for hand cycles too; and when they do run out,
    the failed hand hands the day back: the room's own booking must
    still get its robot."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    await setup_de(hass, _raw_cellar_floor(floor.floor_id, retry_min=15, attempts=2))
    coord = coord_of(hass)
    tasks = next(c for c in coord.controllers if c.domain == "tasks")
    hass.states.async_set("vacuum.roomba", "docked")
    hass.states.async_set("binary_sensor.presence_cellar", "off")
    await coord.force_recompute()

    with frozen_clock("2026-06-22 10:00:00") as clock:
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar"]}, blocking=True
        )
        assert start, "the queued room is dispatched"
        start.clear()

        # the robot answers — but never starts cleaning: the attempt
        # dies at the grace deadline and the hand stays owed its retry
        clock.tick(timedelta(minutes=11))
        await coord.force_recompute()
        assert not tasks._runs
        assert tasks.next_attempt_for("cellar") == dt_util.now() + timedelta(
            minutes=15
        ), "the retry is owed even with no booking open (D-2026-146)"

        # the retry goes out past the closed calendar — attempt two of two
        clock.tick(timedelta(minutes=15))
        await coord.force_recompute()
        assert start, "the hand's retry outranks the closed window"
        assert tasks._runs["cellar"]["attempt"] == 2
        start.clear()

        # the last attempt fails too: given up — and the day is handed
        # back, so the room's own booking still gets its robot today
        clock.tick(timedelta(minutes=11))
        await coord.force_recompute()
        assert not tasks._runs
        assert not tasks.next_attempt_for("cellar"), "attempts are spent"
        assert tasks._last_sent.get("cellar") is None, (
            "a failed hand must not cost the room its own booking"
        )
        hass.states.async_set("calendar.cellar_cleaning", "on")
        start.clear()
        await coord.force_recompute()
        assert start, "the booking still gets its robot the same day"


async def test_unscheduling_a_carried_room_stops_its_pass(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-146: unscheduling a room that is being cleaned as part of
    a whole-house pass ends that pass — one robot is one body, and the
    household named the cleaning it wanted off. A merely queued room
    only loses its place (pinned by the unschedule test of D-2026-97)."""
    start = async_mock_service(hass, "vacuum", "start")
    returning = async_mock_service(hass, "vacuum", "return_to_base")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    await setup_de(hass, _raw_cellar_floor(floor.floor_id, rooms={"study": _STUDY}))
    coord = coord_of(hass)
    tasks = next(c for c in coord.controllers if c.domain == "tasks")
    hass.states.async_set("vacuum.roomba", "docked")
    hass.states.async_set("binary_sensor.presence_cellar", "off")
    hass.states.async_set("binary_sensor.presence_study", "off")
    await coord.force_recompute()

    with frozen_clock("2026-06-22 10:00:00"):
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        assert start, "the cellar's pass leaves"
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        assert tasks._runs.get("cellar")

        # the study is being swept along — unscheduling it ends the pass
        await hass.services.async_call(
            DOMAIN, "unschedule_clean", {"area_id": ["study"]}, blocking=True
        )
        assert returning, "the pass that carried the study came home"
        assert tasks._runs == {}, "the run is over — a decision, not a failure"
        assert not tasks.next_attempt_for("cellar"), "no retry rides a hand's end"


async def test_a_retry_from_yesterday_is_stale(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-146: an attempt cycle does not outlive its day's right.

    The persisted retry rehydrated raw — yesterday's spent attempts
    could send a fresh booking straight into "attempt 3 of 3". A retry
    that slept far past its due time dissolves; the booking starts its
    own cycle."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    await setup_de(hass, _raw_cellar_floor(floor.floor_id, attempts=3))
    coord = coord_of(hass)
    tasks = next(c for c in coord.controllers if c.domain == "tasks")
    hass.states.async_set("vacuum.roomba", "docked")
    hass.states.async_set("binary_sensor.presence_cellar", "off")
    await coord.force_recompute()

    with frozen_clock("2026-06-22 10:00:00"):
        # the cellar comes back with yesterday's half-spent cycle
        yesterday = dt_util.now() - timedelta(hours=30)
        tasks._attempts.pop("cellar", None)
        tasks._retry_due.pop("cellar", None)
        coord.config.areas["cellar"].learned["clean_try"] = 2.0
        coord.config.areas["cellar"].learned["clean_retry_at"] = yesterday.timestamp()
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        assert start, "the booking is dispatched, not frozen by an old cycle"
        assert tasks._runs["cellar"]["attempt"] == 1, "a fresh cycle, not 3 of 3"


async def test_a_hand_stopped_run_is_given_up_not_retried(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-116: pause on the robot, then stop — the household ended
    this run, so the scheduler bows: no automatic second dispatch on
    the booking, the ``clean_failed`` sensor carries it, and the rooms
    the pass carried keep their marks. Nobody sends the robot back out
    behind a stop; the next calendar event opens a fresh cycle."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    failed = "binary_sensor.dynamic_environment_cellar_clean_failed"
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(
                floor.floor_id, retry_min=2, attempts=3, rooms={"study": _STUDY}
            ),
        )
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")
        hass.states.async_set("calendar.cellar_cleaning", "on")
        hass.states.async_set("calendar.study_cleaning", "on")
        await coord.force_recompute()
        assert start, "the booked cellar gets the pass"
        start.clear()

        # a minute of cleaning — below thorough — then the household
        # presses pause and takes the robot out of service
        hass.states.async_set("vacuum.roomba", "cleaning")
        clock.tick(timedelta(seconds=60))
        await coord.force_recompute()
        hass.states.async_set("vacuum.roomba", "paused")
        await coord.force_recompute()
        assert tasks._runs.get("cellar"), "the pause holds the run"
        hass.states.async_set("vacuum.roomba", "idle")
        await coord.force_recompute()
        assert tasks._runs.get("cellar"), "a stopped robot stays paused (D-2026-145)"
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        # even a hand-stopped run is carried home through the dock
        # chore before the patience lets it rest (D-2026-189)
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert tasks._runs == {}, "carried home — the stopped run is over"
        assert tasks.next_attempt_for("cellar") is None, (
            "a stop is a decision, not a failure — no retry (D-2026-116)"
        )
        assert hass.states.get(failed).state == "on", (
            "the booking ended unresolved — the sensor carries that"
        )
        assert tasks._last_sent.get("study"), (
            "the room the pass carried keeps its mark — the stop stands"
        )

        # the calendars stay on and the retry wait passes — nothing moves
        clock.tick(timedelta(minutes=30))
        await coord.force_recompute()
        assert not start, "nobody restarts a robot behind a stop"

        # tomorrow's bookings open a fresh cycle
        clock.tick(timedelta(days=1))
        await coord.force_recompute()
        assert start, "the next booking gets its robot again"


async def test_cleaning_respects_room_transitions(hass: HomeAssistant) -> None:
    """D-2026-48: the robot never drives through people or closed passages.

    The test house hangs ``living_room`` on ``hallway`` alone — an
    occupied hallway or a blocked passage sensor must keep the run away,
    and must even send a running one home.
    """
    with frozen_clock("2026-06-22 10:00:00"):
        hass.states.async_set("binary_sensor.hallway_motion", "on")
        start = async_mock_service(hass, "vacuum", "start")
        home = async_mock_service(hass, "vacuum", "return_to_base")
        await setup_de(hass)
        coord = coord_of(hass)

        hass.states.async_set("person.rene", "home")
        hass.states.async_set("calendar.lr_cleaning", "on")
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord.force_recompute()
        assert not start, "a surrounded room must wait"

        # blocked passage → even an empty hallway does not help
        hass.states.async_set("binary_sensor.hallway_motion", "off")
        hass.states.async_set("binary_sensor.door_hallway_lr", "off")  # blocked
        await coord.force_recompute()
        assert not start, "a closed passage must keep the robot in its dock"

        # free passage → the run starts
        hass.states.async_set("binary_sensor.door_hallway_lr", "on")
        await coord.force_recompute()
        assert start, "a free passage must let the run go"

        # and a passage that fills up mid-run sends it home
        hass.states.async_set("vacuum.cleaner", "cleaning")
        await coord.force_recompute()
        start.clear()
        home.clear()
        hass.states.async_set("binary_sensor.hallway_motion", "on")
        await coord.force_recompute()
        assert home, "the closing passage must end the run"


async def test_cleaning_unconnected_rooms_ignore_the_graph(
    hass: HomeAssistant,
) -> None:
    """D-2026-48: rooms with no edges at all stay freely reachable."""
    with frozen_clock("2026-06-22 10:00:00"):
        from sample_config import raw_for_test_house

        start = async_mock_service(hass, "vacuum", "start")
        raw = raw_for_test_house()
        raw["graph"]["edges"] = []
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("calendar.lr_cleaning", "on")
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord.force_recompute()
        assert start, "no graph knowledge must not block cleaning"


async def test_external_cleaning_run_is_never_fought(hass: HomeAssistant) -> None:
    """D-2026-49: a dashboard-started run (custom_map) is left alone.

    The scheduler must neither join in nor send the foreign robot home —
    it only defers its own starts until the robot is docked again.
    """
    with frozen_clock("2026-06-22 10:00:00"):
        hass.states.async_set("vacuum.cleaner", "cleaning")  # started elsewhere
        start = async_mock_service(hass, "vacuum", "start")
        home = async_mock_service(hass, "vacuum", "return_to_base")
        await setup_de(hass)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("calendar.lr_cleaning", "on")
        await coord.force_recompute()
        assert not start, "the scheduler must not start while another run is out"
        assert not home, "a foreign run must not be sent home"
        tasks = coord._controller_for("tasks")
        assert tasks is not None and not tasks._runs

        # the robot returns on its own → the scheduler waits for it to land
        # and rest (D-2026-127), then resumes
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord.force_recompute()
        assert not start, "a foreign run lands like our own before orders land"
        tasks._ready_at.clear()
        await coord.force_recompute()
        assert start, "the scheduler resumes after the external run"


async def test_announcements_duck_speakers_and_are_rate_limited(
    hass: HomeAssistant,
) -> None:
    """D-2026-34: volume duck/cap plus the per-hour announce budget."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    speaker = async_mock_service(hass, "notify", "alexa_media")
    volumes = async_mock_service(hass, "media_player", "set_volume_level")
    entry = await setup_de(hass)
    coord = coord_of(hass)

    # info announcements are muted during the global night-rest window —
    # pin it to a window that never contains the wall clock (D-2026-34)
    now_min = dt_util.now().hour * 60 + dt_util.now().minute
    quiet = (now_min + 720) % 1440
    q_end = (quiet + 1) % 1440
    coord.store.mutate(
        lambda cfg: setattr(
            cfg.global_,
            "night_rest",
            (
                f"{quiet // 60:02d}:{quiet % 60:02d}",
                f"{q_end // 60:02d}:{q_end % 60:02d}",
            ),
        )
    )

    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    hass.states.async_set("media_player.living_room", "playing", {"volume_level": 0.8})
    await coord.force_recompute()

    await hass.services.async_call(
        DOMAIN,
        "notify",
        {"message": "Dinner is ready", "urgency": "info"},
        blocking=True,
    )
    assert len(speaker) == 1
    ducked = [c for c in volumes if c.data.get("volume_level") == 0.25]
    assert ducked, [c.data for c in volumes]  # ducking_level default 25 %

    # the cap: 10 % ducking is limited by notify_volume_max_pct (60 %) —
    # duck to 10 stays below the cap, so raise ducking above it instead
    coord.store.mutate(
        lambda cfg: cfg.areas["living_room"].bounds.__setitem__("ducking_level", 90.0)
    )
    await coord.force_recompute()
    volumes.clear()
    speaker.clear()
    # volume currently 0.8 (mock does not apply ducking) → target = min(90,60)=60 %
    await hass.services.async_call(
        DOMAIN, "notify", {"message": "Nochwas", "urgency": "info"}, blocking=True
    )
    capped = [c for c in volumes if c.data.get("volume_level") == 0.6]
    assert capped, [c.data for c in volumes]

    # rate limit: max_announce_per_hour (default 6) — the 7th info is dropped
    controller = coord._controller_for("notifications")
    assert controller is not None
    controller._announce_times.clear()
    for i in range(6):
        await hass.services.async_call(
            DOMAIN,
            "notify",
            {"message": f"Meldung {i}", "urgency": "info"},
            blocking=True,
        )
    speaker.clear()
    await hass.services.async_call(
        DOMAIN, "notify", {"message": "Zu viel", "urgency": "info"}, blocking=True
    )
    assert not speaker, "budget exhausted — info announcements are dropped"

    # critical is exempt from the budget
    await hass.services.async_call(
        DOMAIN,
        "notify",
        {"message": "Water is running!", "urgency": "critical"},
        blocking=True,
    )
    assert speaker, "critical must always get through"

    # pending volume-restore timers must die with the entry (D-2026-34)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_announcement_ducks_membership_media_players(
    hass: HomeAssistant,
) -> None:
    """D-2026-39: a room without an explicit speaker role still ducks.

    Legacy ducked whatever media player the room contained — an empty
    role may not silently remove ducking from the notifications.
    """
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    async_mock_service(hass, "notify", "alexa_media")
    volumes = async_mock_service(hass, "media_player", "set_volume_level")
    raw = raw_for_test_house()
    del raw["areas"]["living_room"]["roles"]["speaker"]
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    hass.states.async_set("media_player.living_room", "playing", {"volume_level": 0.8})
    entry = await setup_de(hass, raw)
    coord = coord_of(hass)
    # pin the night-rest window so it never contains the wall clock
    now_min = dt_util.now().hour * 60 + dt_util.now().minute
    quiet = (now_min + 720) % 1440
    q_end = (quiet + 1) % 1440
    coord.store.mutate(
        lambda cfg: setattr(
            cfg.global_,
            "night_rest",
            (
                f"{quiet // 60:02d}:{quiet % 60:02d}",
                f"{q_end // 60:02d}:{q_end % 60:02d}",
            ),
        )
    )
    await hass.services.async_call(
        DOMAIN,
        "notify",
        {"message": "Dinner is ready", "urgency": "info"},
        blocking=True,
    )
    ducked = [c for c in volumes if c.data.get("volume_level") == 0.25]
    assert ducked, [c.data for c in volumes]  # membership media player, no role
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_mode_scripts_fire_on_entering_a_mode(hass: HomeAssistant) -> None:
    """D-2026-41: a bound script runs when the house *enters* the mode —

    including the modes Auto walks into on its own — and only on entering.
    """
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    goodnight = async_mock_service(hass, "script", "goodnight")
    raw = raw_for_test_house()
    raw["global"]["mode_scripts"] = [{"mode": "Away", "entity": "script.goodnight"}]
    hass.states.async_set("person.rene", "home")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    await coord.force_recompute()
    assert goodnight == []  # the boot baseline never fires scripts

    # presence walks the house into Away — Auto counts as entering
    hass.states.async_set("person.rene", "not_home")
    await coord.force_recompute()
    assert coord.house.mode == "Away"
    assert len(goodnight) == 1

    await coord.force_recompute()
    assert len(goodnight) == 1  # staying in Away does not re-run

    hass.states.async_set("person.rene", "home")
    await coord.force_recompute()
    assert coord.house.mode == "Auto"
    assert len(goodnight) == 1  # leaving Away fires nothing new


async def test_sleep_gate_delays_sleep_until_media_stops(
    hass: HomeAssistant,
) -> None:
    """D-2026-42: a gate condition (media still playing) defers Sleep —

    time and alarm may not fall asleep into a blasting speaker; manual
    Sleep ignores the gate.
    """
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    goodnight = async_mock_service(hass, "script", "goodnight")
    now_min = dt_util.now().hour * 60 + dt_util.now().minute
    lo, hi = (now_min - 60) % 1440, (now_min + 60) % 1440
    raw = raw_for_test_house()
    raw["global"]["time_profiles"] = [
        {
            "start": f"{lo // 60:02d}:{lo % 60:02d}",
            "end": f"{hi // 60:02d}:{hi % 60:02d}",
            "mode": "Sleep",
        }
    ]
    raw["global"]["sleep_gate"] = [
        {"entity": "media_player.living_room", "state": "playing"}
    ]
    raw["global"]["mode_scripts"] = [{"mode": "Sleep", "entity": "script.goodnight"}]
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("media_player.living_room", "playing")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    await coord.force_recompute()
    assert coord.house.mode == "Auto"  # the gate holds the house awake
    assert coord.house.source == "gate"
    assert goodnight == []

    # manual Sleep outranks the gate — and entering by hand runs the script too
    coord.async_set_select(None, "Sleep")
    await coord.force_recompute()
    assert coord.house.mode == "Sleep"
    assert coord.house.source == "manual"
    await hass.async_block_till_done()
    assert len(goodnight) == 1

    # back to auto — the gate blocks again until the media player idles
    coord.async_set_select(None, "Auto")
    await coord.force_recompute()
    assert coord.house.mode == "Auto"
    hass.states.async_set("media_player.living_room", "idle")
    await coord.force_recompute()
    assert coord.house.mode == "Sleep"
    assert coord.house.source == "time"
    await hass.async_block_till_done()  # the entering-script task was spawned
    assert len(goodnight) == 2  # once by hand, once through the opened gate


async def test_hypothetical_mode_quotes_what_auto_would_decide(
    hass: HomeAssistant,
) -> None:
    """D-2026-120: house and every room carry a sensor that speaks the
    theory of Auto — alarm, time and presence alone, every select unheard.
    Reality (manual picks, room overrides) may deviate; the theory does
    not care. The sleep gate belongs to Auto's decision, so it defers
    the theory too."""
    now_min = dt_util.now().hour * 60 + dt_util.now().minute
    lo, hi = (now_min - 60) % 1440, (now_min + 60) % 1440
    raw = raw_for_test_house()
    raw["global"]["time_profiles"] = [
        {
            "start": f"{lo // 60:02d}:{lo % 60:02d}",
            "end": f"{hi // 60:02d}:{hi % 60:02d}",
            "mode": "Sleep",
        }
    ]
    raw["global"]["sleep_gate"] = [
        {"entity": "media_player.living_room", "state": "playing"}
    ]
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("media_player.living_room", "playing")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    house_sensor = "sensor.dynamic_environment_house_mode_hypothetical"
    room_sensor = "sensor.dynamic_environment_living_room_hypothetical"
    hall_sensor = "sensor.dynamic_environment_hallway_hypothetical"

    # select Auto, gate holding: reality and theory both stand at Auto
    # — which the sensor renders as the day's face (D-2026-121), and
    # both say *why*: base Auto, source gate
    faces = {"Morning", "Active", "Evening", "Ambience"}
    held = hass.states.get(house_sensor)
    assert held.state in faces
    assert held.attributes["base"] == "Auto"
    assert held.attributes["source"] == "gate"
    assert hass.states.get(room_sensor).state == held.state

    # manual Sleep outranks the gate in reality — the theory lets the
    # gate have its way, because the gate is Auto's own decision
    coord.async_set_select(None, "Sleep")
    await coord.force_recompute()
    assert coord.house.mode == "Sleep"
    held = hass.states.get(house_sensor)
    assert held.state in faces
    assert held.attributes["base"] == "Auto"
    assert held.attributes["source"] == "gate"

    # a room that speaks its own word still hears the same theory
    coord.async_set_select("living_room", "Focus")
    await coord.force_recompute()
    assert coord.areas["living_room"].mode == "Focus"
    assert hass.states.get(room_sensor).state == held.state

    # the gate clears — Auto's theory becomes Sleep, transit rooms
    # carry the sensor too, and the retired twins are gone
    hass.states.async_set("media_player.living_room", "idle")
    await coord.force_recompute()
    assert hass.states.get(house_sensor).state == "Sleep"
    assert hass.states.get(house_sensor).attributes["source"] == "time"
    assert hass.states.get(hall_sensor).state == "Sleep"
    assert hass.states.get("sensor.dynamic_environment_hallway_derived_mode") is None
    assert (
        hass.states.get("binary_sensor.dynamic_environment_living_room_sleeping")
        is None
    )


async def test_hypothetical_mode_shows_the_day_face(hass: HomeAssistant) -> None:
    """D-2026-121: where Auto's theory says Auto, the sensor names the
    day's face — the wake band's Morgen, the bright plateau's Aktiv, the
    warm descent's Abend, the curve's floor as Ambiente. A room long
    empty and actually running its setback honestly shows Energiespar,
    and the bare machine word only stands behind the face as ``base``.
    """
    raw = raw_for_test_house()  # rene's band: Mon-Fri 06:30-07:30
    house_sensor = "sensor.dynamic_environment_house_mode_hypothetical"
    room_sensor = "sensor.dynamic_environment_living_room_hypothetical"
    hall_sensor = "sensor.dynamic_environment_hallway_hypothetical"
    # 2026-06-15 is a Monday
    hass.states.async_set("binary_sensor.hallway_motion", "off")
    with frozen_clock("2026-06-15 06:15:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "on")
        await coord.force_recompute()
        # before the band, at the curve's floor — the rising hours wear
        # the ambient face, never the descent's
        assert hass.states.get(house_sensor).state == "Ambience"

        clock.tick(timedelta(minutes=45))  # 07:00 — inside the wake band
        await coord.force_recompute()
        # the day begins with its ramp
        assert hass.states.get(house_sensor).state == "Morning"
        assert hass.states.get(house_sensor).attributes["base"] == "Auto"
        assert hass.states.get(room_sensor).state == "Morning"

        # the bright plateau; an hour past the band's end is still
        # Morgen's coffee time, five hours past it is not
        clock.tick(timedelta(hours=1, minutes=30))  # 08:30 — band end + 60
        await coord.force_recompute()
        assert hass.states.get(house_sensor).state == "Morning"
        clock.tick(timedelta(hours=3, minutes=30))  # 12:00 — full daylight
        await coord.force_recompute()
        assert hass.states.get(house_sensor).state == "Active"
        assert hass.states.get(room_sensor).state == "Active"

        # the hallway has run its setback for four hours — it is Eco
        # (a witness has been reading empty all along — D-2026-128:
        # ignorance earns nothing)
        coord._flip_times["hallway"] = dt_util.now() - timedelta(minutes=240)
        await coord.force_recompute()
        assert hass.states.get(hall_sensor).state == "Eco"

        # the warm descent (factor ≈ 0.16 — below Aktiv, above dark)
        clock.tick(timedelta(hours=8))  # 20:00
        await coord.force_recompute()
        assert hass.states.get(house_sensor).state == "Evening"

        # past the curve's floor — the ambient hours
        clock.tick(timedelta(hours=2, minutes=30))  # 22:30
        await coord.force_recompute()
        assert hass.states.get(house_sensor).state == "Ambience"

        # the theory only hears the sources Auto itself would hear:
        # the person leaving turns it to Away — a select's word, which
        # reality obeys, would not move it at all
        hass.states.async_set("person.rene", "not_home")
        await coord.force_recompute()
        assert hass.states.get(house_sensor).state == "Away"


async def test_a_sleeping_room_quotes_its_own_night(hass: HomeAssistant) -> None:
    """D-2026-124: a room where somebody actually sleeps simply *is*
    Schlafen — even while the day outside has already put on Morgen."""
    from homeassistant.helpers import entity_registry as entity_registry

    raw = raw_for_test_house()  # rene's band: Mon-Fri 06:30-07:30
    person = raw["global"]["persons"][0]
    person["bedroom"] = "living_room"
    person["bed_sides"] = [
        {"name": "left", "side": "left", "entity": "binary_sensor.bed_left"}
    ]
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "binary_sensor",
        "template",
        "bed-left-uid",
        suggested_object_id="bed_left",
    )
    reg.async_update_entity("binary_sensor.bed_left", area_id="living_room")
    seed_entity_states(hass, raw)
    house_sensor = "sensor.dynamic_environment_house_mode_hypothetical"
    room_sensor = "sensor.dynamic_environment_living_room_hypothetical"
    with frozen_clock("2026-06-15 07:00:00"):  # Monday, inside the band
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "on")
        hass.states.async_set("binary_sensor.bed_left", "on")
        await coord.force_recompute()
        # the day has begun…
        assert hass.states.get(house_sensor).state == "Morning"
        # …but this room is still night
        assert hass.states.get(room_sensor).state == "Sleep"

        # the bed empties — the room joins the morning
        hass.states.async_set("binary_sensor.bed_left", "off")
        await coord.force_recompute()
        assert hass.states.get(room_sensor).state == "Morning"


async def test_conditional_time_profiles_bite_only_when_told(
    hass: HomeAssistant,
) -> None:
    """D-2026-122: a profile may carry ``when`` and ``unless`` stacks.

    The work-hours *Konzentriert* speaks only while the desk sensor has
    been present for a while — and not at all during the holiday flag.
    The condition doctrine is the sleep gate's: every stack is
    evaluated every pass, so a ``when`` matures on while an ``unless``
    still blocks and bites the instant the blocker clears. The
    hypothetical theory hears the same gating — one reading rules.
    """
    raw = raw_for_test_house()
    raw["global"]["time_profiles"] = [
        {
            "start": "09:00",
            "end": "17:00",
            "mode": "Focus",
            "when": [
                {"entity": "binary_sensor.studio_desk", "is": "on", "for_min": 30}
            ],
            "unless": [{"entity": "binary_sensor.holiday", "is": "on"}],
        }
    ]
    house_sensor = "sensor.dynamic_environment_house_mode_hypothetical"
    with frozen_clock("2026-06-15 12:00:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.studio_desk", "off")
        hass.states.async_set("binary_sensor.holiday", "off")
        await coord.force_recompute()
        assert coord.house.mode == "Auto"
        assert hass.states.get(house_sensor).state == "Active"

        # the desk speaks — but the profile wants thirty minutes of it
        hass.states.async_set("binary_sensor.studio_desk", "on")
        await coord.force_recompute()
        assert coord.house.mode == "Auto"
        clock.tick(timedelta(minutes=31))
        await coord.force_recompute()
        assert coord.house.mode == "Focus"
        assert coord.house.source == "time"
        assert hass.states.get(house_sensor).state == "Focus"

        # the unless stack silences the profile — presence decides again
        hass.states.async_set("binary_sensor.holiday", "on")
        await coord.force_recompute()
        assert coord.house.mode == "Auto"
        assert hass.states.get(house_sensor).state == "Active"

        # the when matured on while the unless blocked (D-2026-44
        # doctrine) — clearing the flag lets the profile bite at once
        hass.states.async_set("binary_sensor.holiday", "off")
        await coord.force_recompute()
        assert coord.house.mode == "Focus"

        # and a leaving desk ends the stretch — the clock goes with it
        hass.states.async_set("binary_sensor.studio_desk", "off")
        await coord.force_recompute()
        assert coord.house.mode == "Auto"


async def test_holiday_rules_the_house_on_long_absence(
    hass: HomeAssistant,
) -> None:
    """D-2026-123: Ferien on the house select — reality wears it, the
    theory never learns it (selects are unheard), and announcements
    reach push but stay off the speakers, like Away."""
    pushes = async_mock_service(hass, "notify", "mobile_app_rene")
    speaker = async_mock_service(hass, "notify", "alexa_media")
    await setup_de(hass)
    coord = coord_of(hass)
    coord.async_set_select(None, "Holiday")
    await coord.force_recompute()
    assert coord.house.mode == "Holiday"
    assert coord.house.source == "manual"
    assert coord.areas["living_room"].mode == "Holiday"
    assert coord.areas["hallway"].mode == "Holiday"  # transit follows along
    house_sensor = "sensor.dynamic_environment_house_mode_hypothetical"
    assert hass.states.get(house_sensor).state != "Holiday"

    await hass.services.async_call(
        DOMAIN, "notify", {"message": "Wasser", "urgency": "critical"}, blocking=True
    )
    assert len(pushes) == 1
    assert len(speaker) == 0  # Ferien grants the speaker off, like Away


async def test_film_room_keeps_its_speaker_quiet(hass: HomeAssistant) -> None:
    """D-2026-123: Kino is considerate — the room that picked the film
    keeps its speaker silent while push still arrives and the rest of
    the house would still hear."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    pushes = async_mock_service(hass, "notify", "mobile_app_rene")
    speaker = async_mock_service(hass, "notify", "alexa_media")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    await coord.force_recompute()
    await hass.services.async_call(
        DOMAIN, "notify", {"message": "Pizza", "urgency": "critical"}, blocking=True
    )
    assert len(speaker) == 1  # the Auto living room is a fair target
    assert "media_player.living_room" in speaker[0].data["target"]

    coord.async_set_select("living_room", "Film")
    await coord.force_recompute()
    assert coord.areas["living_room"].mode == "Film"
    await hass.services.async_call(
        DOMAIN, "notify", {"message": "Kino!", "urgency": "critical"}, blocking=True
    )
    assert len(speaker) == 1  # the film room's speaker stayed silent
    assert len(pushes) == 2  # pushes are untouched


async def test_held_on_true_intent_settles(hass: HomeAssistant) -> None:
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
    # the run below only happens by day (D-2026-172), so its clock is
    # pinned — but the storm waits on real asyncio time, which a frozen
    # monotonic clock would stop dead: only the run rides the freeze
    with frozen_clock("2026-06-22 10:00:00"):
        entry = await setup_de(hass)
        coord = coord_of(hass)

        # finish a real run so a persisted mark exists to clear
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("calendar.lr_cleaning", "on")
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord.force_recompute()  # setup tick started a run
        hass.states.async_set("vacuum.cleaner", "cleaning")
        await coord.force_recompute()
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord.force_recompute()  # run ends, mark persists
        assert entry.data["areas"]["living_room"]["learned"].get("vacuum_end", 0) > 0
        # the day is done — the storm below must see no booking writes
        hass.states.async_set("calendar.lr_cleaning", "off")

    notifies: list[bool] = []
    orig = coord.store.mutate

    def counting(cb, *, notify: bool = True):  # type: ignore[no-untyped-def]
        notifies.append(notify)
        return orig(cb, notify=notify)

    coord.store.mutate = counting  # type: ignore[method-assign]
    user = Path(hass.config.path(DATA_DIR)) / RULESETS_USER_DIR
    user.mkdir(parents=True, exist_ok=True)
    rule_file = user / "endless_duck.yaml"
    try:
        rule_file.write_text(
            yaml.safe_dump(
                [
                    {
                        "id": "dauer_saufen",
                        "domain": "tasks",
                        "scope": "area",
                        "when": {"area.class": "inhabited"},
                        "then": {"on": True, "reason": "test"},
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
        assert entry.data["areas"]["living_room"]["learned"].get("vacuum_end") == 0.0
    finally:
        rule_file.unlink(missing_ok=True)
        coord.store.mutate = orig  # type: ignore[method-assign]
        await coord.async_reload_rules()


async def test_tasks_interval_survives_restart(hass: HomeAssistant) -> None:
    """The finished-run day mark is persisted, not just memory (legacy parity)."""
    with frozen_clock("2026-06-22 10:00:00"):
        async_mock_service(hass, "light", "turn_on")
        async_mock_service(hass, "light", "turn_off")
        start = async_mock_service(hass, "vacuum", "start")
        async_mock_service(hass, "vacuum", "return_to_base")
        entry = await setup_de(hass)
        coord = coord_of(hass)

        hass.states.async_set("person.rene", "home")
        hass.states.async_set("calendar.lr_cleaning", "on")
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord.force_recompute()  # setup tick started a run
        assert start
        hass.states.async_set("vacuum.cleaner", "cleaning")
        await coord.force_recompute()
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord.force_recompute()  # run ends and flushes the learned mark
        learned = entry.data["areas"]["living_room"]["learned"]
        assert learned.get("vacuum_end", 0) > 0, "finish must persist"

        # "restart": fresh coordinators and controllers, same entry.data
        start.clear()
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord_of(hass).force_recompute()
        await coord_of(hass).force_recompute()
        assert not start, "the day mark must survive the restart (D-2026-70)"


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
    hass.states.async_set("sensor.lux_lr", "30")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    await coord.force_recompute()
    assert on, "auto path lights the occupied room"

    user = Path(hass.config.path(DATA_DIR)) / RULESETS_USER_DIR
    user.mkdir(parents=True, exist_ok=True)
    dark = user / "dark.yaml"
    # NOTE: PHCC shares one testing_config dir across tests — never leave
    # files behind or every later test inherits the ruleset
    try:
        dark.write_text(
            yaml.safe_dump(
                [
                    {
                        "id": "dark",
                        "domain": "lighting",
                        "scope": "area",
                        "when": {"area.occupied": True},
                        "then": {"on": False},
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


async def test_auto_shading_window_sectors(hass: HomeAssistant) -> None:
    """Config-driven shading (D-2026-20): sun sector x lux coupling."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["areas"]["kitchen"]["roles"]["door_contact"] = ["binary_sensor.kitchen_door"]
    raw["global"]["weather_entity"] = "weather.test_sky"
    await setup_de(hass, raw)
    coord = coord_of(hass)
    hass.states.async_set("weather.test_sky", "sunny")

    def moved_map() -> dict[str, int]:
        out: dict[str, int] = {}
        for c in moves:
            eids = c.data["entity_id"]
            for eid in eids if isinstance(eids, list) else [eids]:
                out[eid] = c.data["position"]
        return out

    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("sensor.lux_kitchen", "30000", {"unit_of_measurement": "lx"})

    def sun(azimuth: float, elevation: float = 30.0) -> None:
        hass.states.async_set(
            "sun.sun",
            "above_horizon",
            {"azimuth": azimuth, "elevation": elevation},
        )

    # west window (270°±45) gets the 275° sun at full brightness demand:
    # shade_position bound 40 closing degrees → 60 on the wire (the cover
    # is unknown, so the Home Assistant standard counts here, D-2026-66).
    # The night rhythm opens every free cover first — a due up trigger is
    # the permission (D-2026-91) — and south, whose pos_min 10 says "never
    # more open than that" (D-2026-84), stops at 90 on the wire. The sun
    # path still shades nothing it is not asked to.
    sun(275.0)
    await coord.force_recompute()
    moved = moved_map()
    assert moved.get("cover.kitchen_west") == 60, moved
    assert moved.get("cover.kitchen_south") == 90, moved

    # sun in the east → west releases to open; south is already open and
    # an unchanged position is never re-sent (dedup)
    moves.clear()
    sun(90.0)
    await coord.force_recompute()
    moved = moved_map()
    assert moved.get("cover.kitchen_west") == 100, moved

    # bright again but dark room (≤ shade_lux_min) → nothing to shade
    # (west is already open — dedup may or may not carry the command)
    moves.clear()
    sun(275.0)
    hass.states.async_set("sensor.lux_kitchen", "10")
    coord.areas["kitchen"].smoother.value = 10.0  # skip the slow EMA
    await coord.force_recompute()
    moved = moved_map()
    assert moved.get("cover.kitchen_west", 100) == 100, moved

    # half brightness (between min 2000 and max 20000) → half the target,
    # south window: its own 60 % target, clamped by pos_min 10 when rounding
    moves.clear()
    hass.states.async_set("sensor.lux_kitchen", "11000")
    coord.areas["kitchen"].smoother.value = 11000.0
    await coord.force_recompute()
    moved = moved_map()
    assert moved.get("cover.kitchen_west") == 80, moved

    # vented room: every shade cover pins at the ventilation position
    # instead of grinding against the open window (D-2026-37)
    moves.clear()
    hass.states.async_set("sensor.lux_kitchen", "30000")
    hass.states.async_set("binary_sensor.kitchen_window", "on")
    await coord.force_recompute()
    vented = [c for c in moves if "cover." in str(c.data["entity_id"])]
    assert vented and all(c.data["position"] == 80 for c in vented), moves

    # an open door outranks the window: pin fully open — the automation
    # never traps anyone (D-2026-37). Travel limits still hold: south's
    # pos_min 10 keeps it one notch off fully open (D-2026-84)
    moves.clear()
    hass.states.async_set("binary_sensor.kitchen_door", "on")
    await coord.force_recompute()
    vented = [c for c in moves if "cover." in str(c.data["entity_id"])]
    for c in vented:
        targets = c.data["entity_id"]
        targets = targets if isinstance(targets, list) else [targets]
        want = 90 if "cover.kitchen_south" in targets else 100
        assert c.data["position"] == want, (c, moves)
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("binary_sensor.kitchen_door", "off")

    # Manual house mode freezes auto shading
    moves.clear()
    coord.async_set_select(None, "Manual")
    await coord.force_recompute()
    assert not [c for c in moves if c.data["entity_id"].startswith("cover.")], moves


async def test_manual_holds_survive_unmeasured_room(hass: HomeAssistant) -> None:
    """D-2026-53: holds stand until presence is *seen* or a hand releases.

    The user's living room has no sensorry at all. A hand on the lamp,
    the thermostat or a window blind must register and survive ticks
    and restarts — while sensors are unknown (restart warm-up) as well
    as when absent; only a room *seen* empty — after presence confirmed
    the holder (D-2026-81) — releases automatically, and
    ``release_override`` always gives devices back. Manually selected
    modes persist the same way.
    """
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    async_mock_service(hass, "climate", "set_temperature")
    async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    lr = raw["areas"]["living_room"]
    lr["domains"][DOMAIN_SHADING] = True
    # a shading cover configured purely through the window — never in
    # membership, which used to hide it from the hold bookkeeping
    lr["windows"] = [{"id": "west", "cover": "cover.lr_west", "azimuth": 270.0}]
    await setup_de(hass, raw)
    coord = coord_of(hass)
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    # presence_lr deliberately has no state yet — the warm-up case
    # the devices exist before any hand touches them
    hass.states.async_set("light.lr_floor_lamp", "off")
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.5},
    )
    hass.states.async_set("cover.lr_west", "closed", {"current_position": 100})
    await hass.async_block_till_done()

    # a hand switches on the floor lamp and turns the thermostat up
    hass.states.async_set("light.lr_floor_lamp", "on", {"brightness": 200})
    await hass.async_block_till_done()
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 23.0, "current_temperature": 21.0},
    )
    await hass.async_block_till_done()
    # and raises a window blind nobody had ever seen in a role
    hass.states.async_set("cover.lr_west", "open", {"current_position": 0})
    await hass.async_block_till_done()
    assert coord.areas["living_room"].held.keys() == {
        "light.lr_floor_lamp",
        "climate.lr_thermostat",
        "cover.lr_west",
    }

    # ticks cannot end the hold — an unmeasured room is never *seen* empty
    for _ in range(3):
        await coord.force_recompute()
    assert coord.areas["living_room"].held.keys() == {
        "light.lr_floor_lamp",
        "climate.lr_thermostat",
        "cover.lr_west",
    }

    # a manually selected mode is stated the same: kept until changed
    coord.async_set_select(None, "Manual")
    await hass.async_block_till_done()

    # and both survive a restart
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    coord2 = coord_of(hass)
    assert coord2.areas["living_room"].held.keys() == {
        "light.lr_floor_lamp",
        "climate.lr_thermostat",
        "cover.lr_west",
    }
    assert coord2.house.select_value == "Manual"
    sensor_id = "binary_sensor.dynamic_environment_living_room_manual_override"
    bs = hass.states.get(sensor_id)
    assert bs.state == "on"
    assert bs.attributes["held_entities"] == [
        "climate.lr_thermostat",
        "cover.lr_west",
        "light.lr_floor_lamp",
    ]

    # the human gives the devices back — and the list is empty again
    await hass.services.async_call(
        DOMAIN,
        "release_override",
        {"area": "living_room"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert coord2.areas["living_room"].held.keys() == set()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert coord_of(hass).areas["living_room"].held.keys() == set()

    # and a hold ends when presence saw the operator and then saw them
    # go — a lone "off" reading says nothing about someone the sensors
    # never noticed (D-2026-81; it used to release instantly, which is
    # exactly what yanked the blinds back up seconds after a touch)
    hass.states.async_set("binary_sensor.presence_lr", "off")
    await hass.async_block_till_done()
    coord3 = coord_of(hass)
    hass.states.async_set("light.lr_floor_lamp", "on", {"brightness": 180})
    await hass.async_block_till_done()
    assert "light.lr_floor_lamp" in coord3.areas["living_room"].held
    await coord3.force_recompute()
    assert coord3.areas["living_room"].held.keys() == {"light.lr_floor_lamp"}
    # presence finally spots the operator …
    hass.states.async_set("binary_sensor.presence_lr", "on")
    await coord3.force_recompute()
    # … and the room seen empty after that gives the lamp back
    hass.states.async_set("binary_sensor.presence_lr", "off")
    await coord3.force_recompute()
    assert coord3.areas["living_room"].held.keys() == set()


async def test_shading_requires_positive_sun_evidence(hass: HomeAssistant) -> None:
    """D-2026-50: unknown or grey sky never shades; hedged sky needs lux.

    A user's living room closed its blinds on a cloudy afternoon with no
    illuminance sensor in the room — shading used to read missing evidence
    as consent. Since D-2026-50 it needs the sun positively reported, and
    a hedged ``partlycloudy`` only counts while a sensor can see the room.
    """
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["weather_entity"] = "weather.test_sky"
    await setup_de(hass, raw)
    coord = coord_of(hass)
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("sensor.lux_kitchen", "30000", {"unit_of_measurement": "lx"})
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 275.0, "elevation": 30.0}
    )

    def west_position() -> int | None:
        out = None
        for c in moves:
            eids = c.data["entity_id"]
            for eid in eids if isinstance(eids, list) else [eids]:
                if eid == "cover.kitchen_west":
                    out = c.data["position"]
        return out

    # the weather entity never reported → unknown → nothing ever closes;
    # the not-hit path only opens (which is right on a grey day)
    await coord.force_recompute()
    assert west_position() in (None, 100), "an unknown sky must never shade"

    # cloudy → still nothing
    hass.states.async_set("weather.test_sky", "cloudy")
    await coord.force_recompute()
    assert west_position() in (None, 100), "a grey sky must not shade"

    # partlycloudy is sun-friendly while a lux sensor can see the room
    hass.states.async_set("weather.test_sky", "partlycloudy")
    await coord.force_recompute()
    assert west_position() == 60, "measured brightness + partlycloudy may shade"

    # same sky, but no room brightness to prove the need → open again
    moves.clear()
    hass.states.async_set("sensor.lux_kitchen", "unavailable")
    coord.areas["kitchen"].lux = None
    await coord.force_recompute()
    assert west_position() == 100, "partlycloudy without any lux must not shade"

    # a plain sunny sky may still shade on the sun alone — but only at
    # half demand when nothing measures the room (D-2026-54)
    moves.clear()
    hass.states.async_set("weather.test_sky", "sunny")
    await coord.force_recompute()
    assert west_position() == 80, "sunny without lux shades moderately, not fully"


async def test_shading_partlycloudy_witness_is_a_room_decision(
    hass: HomeAssistant,
) -> None:
    """D-2026-160: the room may trust a partly cloudy sky itself.

    D-2026-50's hedge says a hedged sky without a measuring sensor is no
    witness. A household whose sun keeps breaking through the clouds can
    lift that hedge for a room — ``shade_partlycloudy`` — and then the
    hedged sky bears witness at the same hedged strength a bare sunny
    report carries without lux. A grey sky stays no witness either way.
    """
    from custom_components.dynamic_environment.domains.shading import (
        SHADE_OPEN_SETTLE,
    )

    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["weather_entity"] = "weather.test_sky"
    raw["areas"]["kitchen"]["shade_partlycloudy"] = True
    await setup_de(hass, raw)
    coord = coord_of(hass)
    shading = next(c for c in coord.controllers if c.domain == DOMAIN_SHADING)
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("sensor.lux_kitchen", "unavailable")
    coord.areas["kitchen"].lux = None
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 275.0, "elevation": 30.0}
    )

    def west_position() -> int | None:
        out = None
        for c in moves:
            eids = c.data["entity_id"]
            for eid in eids if isinstance(eids, list) else [eids]:
                if eid == "cover.kitchen_west":
                    out = c.data["position"]
        return out

    # the opt-in room: hedged sky, no lux — witness at hedged strength
    hass.states.async_set("weather.test_sky", "partlycloudy")
    await coord.force_recompute()
    assert west_position() == 80, "the opted-in room shades on a hedged sky"

    # a grey sky is no witness — but the anti-thrash settle (D-2026-58)
    # keeps a passing cloud from lifting the blind right away
    moves.clear()
    hass.states.async_set("weather.test_sky", "cloudy")
    await coord.force_recompute()
    assert west_position() is None, "a passing cloud never yanks the blind up"

    # a grey sky that really stays opens it again — the witness is gone
    moves.clear()
    mem = shading._shade["cover.kitchen_west"]
    mem.dark_since -= SHADE_OPEN_SETTLE + timedelta(minutes=1)
    await coord.force_recompute()
    assert west_position() == 100, "a grey sky that stays never keeps shading"


async def test_sun_path_anti_thrash(hass: HomeAssistant) -> None:
    """D-2026-58: the sun path must never jerk a blind up and down.

    A cloud minute keeps the blind exactly where it is; only a lasting
    release opens it. Lux wiggles inside the dead band never move
    hardware, and at dusk the night rest closes without the sun path
    fighting it open in the same or any later tick.
    """
    from custom_components.dynamic_environment.domains.shading import (
        SHADE_OPEN_SETTLE,
    )

    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["weather_entity"] = "weather.test_sky"
    await setup_de(hass, raw)
    coord = coord_of(hass)
    shading = next(c for c in coord.controllers if c.domain == DOMAIN_SHADING)
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("sensor.lux_kitchen", "30000", {"unit_of_measurement": "lx"})
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 275.0, "elevation": 30.0}
    )

    def west_moves() -> list[int]:
        return [
            c.data["position"]
            for c in moves
            if "cover.kitchen_west" in _cover_targets(c)
        ]

    # full sun demand → the rhythm opens the free blind first (a due up
    # trigger is the permission, D-2026-91), then one close follows
    hass.states.async_set("weather.test_sky", "sunny")
    await coord.force_recompute()
    assert west_moves() == [100, 60]

    # a cloud minute must not lift the blind — the release has to persist
    moves.clear()
    hass.states.async_set("weather.test_sky", "cloudy")
    await coord.force_recompute()
    assert west_moves() == []

    # a cloud cover that really stays (memory backdated past the settle)
    # does open it …
    moves.clear()
    mem = shading._shade["cover.kitchen_west"]
    mem.dark_since -= SHADE_OPEN_SETTLE + timedelta(minutes=1)
    await coord.force_recompute()
    assert west_moves() == [100]

    # … and the returning sun closes it again — one command each way
    moves.clear()
    hass.states.async_set("weather.test_sky", "sunny")
    await coord.force_recompute()
    assert west_moves() == [60]

    # a brightness wiggle inside the dead band never moves hardware
    moves.clear()
    coord.areas["kitchen"].smoother.value = 17300.0  # factor 0.85 → target 34
    await coord.force_recompute()
    assert west_moves() == []

    # dusk: the night rest closes once and the sun path never fights it
    moves.clear()
    hass.states.async_set(
        "sun.sun", "below_horizon", {"azimuth": 275.0, "elevation": -10.0}
    )
    await coord.force_recompute()
    assert west_moves() == [0]
    moves.clear()
    await coord.force_recompute()
    await coord.force_recompute()
    assert west_moves() == [], "no up/down/up churn around the blackout"


async def test_editor_save_reapplies_the_saved_positions(hass: HomeAssistant) -> None:
    """D-2026-99: saving in the editor shows its effect at once.

    A plain config change respects what stands (the latch holds its
    decision, nothing re-commands); the editor save additionally asks
    for the re-assert — the blackout repositions the closed blind to
    the freshly saved night position without waiting for an event."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    lr = raw["areas"]["living_room"]
    lr["domains"][DOMAIN_SHADING] = True
    lr["roles"]["blinds"] = ["cover.lr_west"]
    lr["bounds"]["night_blind_position"] = 80
    await setup_de(hass, raw)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.presence_lr", "off")
    hass.states.async_set("cover.lr_west", "open", {"current_position": 100})

    def lr_moves() -> list[int]:
        return [
            c.data["position"]
            for c in moves
            if c.data["entity_id"] == ["cover.lr_west"]
        ]

    # night falls — the blind closes to the configured 80 % (HA counts
    # the open end: 20)
    hass.states.async_set(
        "sun.sun", "below_horizon", {"azimuth": 180.0, "elevation": -10.0}
    )
    await coord.force_recompute()
    assert lr_moves() == [20]

    # the number alone changes (no editor save): the latch owns the
    # decision and the blind stands where it is — respect stays
    moves.clear()
    coord.store.mutate(
        lambda cfg: cfg.areas["living_room"].bounds.__setitem__(
            "night_blind_position", 60
        )
    )
    await hass.async_block_till_done()
    assert lr_moves() == [], "a tick never re-positions a latched decision"

    # the editor save's re-assert pass: what the config asks for now
    # goes out immediately — 60 % closed is HA's 40
    coord.request_reapply()
    await coord.force_recompute()
    assert lr_moves() == [40]

    # and the pass was a one-shot: after it, respect holds again
    moves.clear()
    await coord.force_recompute()
    assert lr_moves() == []


def _winter_kitchen(raw: dict) -> None:
    """Kitchen with the heating domain and a weather witness (D-2026-158)."""
    kit = raw["areas"]["kitchen"]
    kit["domains"][DOMAIN_HEATING] = True
    kit["membership"].append("climate.kitchen_thermostat")
    kit["roles"]["thermostats"] = ["climate.kitchen_thermostat"]
    raw["global"]["weather_entity"] = "weather.test_sky"


async def test_the_winter_sun_softens_the_shade_instead_of_canceling_it(
    hass: HomeAssistant,
) -> None:
    """D-2026-161: winter shades, only half as eager as summer.

    D-2026-158 had the heating room stand down from shading entirely —
    in practice the household wanted its shade against a bright winter
    noon too, just a softer one. The same bright low sun that closes a
    summer room halfway now closes a heating one to half the demand;
    when the weather turns mild the very same scene shades at full
    strength again: the valve, not the calendar, decides the season."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    _winter_kitchen(raw)

    def moved_map() -> dict[str, int]:
        out: dict[str, int] = {}
        for c in moves:
            eids = c.data["entity_id"]
            for eid in eids if isinstance(eids, list) else [eids]:
                out[eid] = c.data["position"]
        return out

    with frozen_clock("2026-01-15 12:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.kitchen_window", "off")
        hass.states.async_set("sensor.lux_kitchen", "30000")
        coord.areas["kitchen"].smoother.value = 30000.0
        hass.states.async_set(
            "climate.kitchen_thermostat",
            "heat",
            {"temperature": 21.0, "current_temperature": 18.0},
        )
        hass.states.async_set(
            "weather.test_sky", "sunny", {"temperature": 5.0}
        )  # heating season
        hass.states.async_set(
            "sun.sun", "above_horizon", {"azimuth": 275.0, "elevation": 15.0}
        )
        moves.clear()
        await coord.force_recompute()
        moved = moved_map()
        assert moved.get("cover.kitchen_west") == 80, (
            "the cold room keeps half the shade — winter softens, it does "
            "not cancel (D-2026-161)"
        )
        facts = coord.areas["kitchen"].debug["shading"]["sun"]["cover.kitchen_west"]
        assert facts == {"want": 20, "hit": True, "geo": True}, (
            "the sun honestly hits — the winter wish speaks softly"
        )

        # mild outdoors — the same low sun is a burden again: summer path
        hass.states.async_set("weather.test_sky", "sunny", {"temperature": 22.0})
        await coord.force_recompute()
        moved = moved_map()
        assert moved.get("cover.kitchen_west") == 60, (
            "no heating season, no mercy: the sun path shades as ever"
        )


async def test_a_blinding_winter_sun_shades_anyway(hass: HomeAssistant) -> None:
    """D-2026-158: a person beats the economy — where the sun hits is
    where it blinds.

    Low sun on a sunny winter noon sits at eye level. While someone
    stands in the room, the hit sector shades despite the heating
    economy — sector-local, because only the window the sun enters
    blinds; through the rest of the house the sun keeps heating. When
    the person leaves, nobody is blinded anymore and the economy
    stands the shade back down to its softened winter half
    (D-2026-161)."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    _winter_kitchen(raw)

    def moved_map() -> dict[str, int]:
        out: dict[str, int] = {}
        for c in moves:
            eids = c.data["entity_id"]
            for eid in eids if isinstance(eids, list) else [eids]:
                out[eid] = c.data["position"]
        return out

    with frozen_clock("2026-01-15 12:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.kitchen_window", "off")
        hass.states.async_set("sensor.lux_kitchen", "30000")
        coord.areas["kitchen"].smoother.value = 30000.0
        hass.states.async_set(
            "climate.kitchen_thermostat",
            "heat",
            {"temperature": 21.0, "current_temperature": 18.0},
        )
        hass.states.async_set("weather.test_sky", "sunny", {"temperature": 5.0})
        hass.states.async_set(
            "sun.sun", "above_horizon", {"azimuth": 275.0, "elevation": 15.0}
        )
        hass.states.async_set("binary_sensor.kitchen_motion", "on")
        moves.clear()
        await coord.force_recompute()
        moved = moved_map()
        assert moved.get("cover.kitchen_west") == 60, (
            "the occupied room is blinded — the hit sector shades in winter"
        )
        # the person leaves — nobody to blind, the heat wins again:
        # the shade stands attenuated, not cancelled (D-2026-161)
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        moves.clear()
        await coord.force_recompute()
        moved = moved_map()
        assert moved.get("cover.kitchen_west") == 80, (
            "an empty room heats itself — the shade softens back to half"
        )


async def test_an_overheated_room_shades_in_winter(hass: HomeAssistant) -> None:
    """D-2026-158's self-regulation: past the target by the margin the
    sun is a burden even in January.

    The winter economy reads the room, not the season alone — a room
    that has climbed clearly above what its heating ladder wants earns
    nothing from more sun, and the shading path returns inside the
    winter day."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    _winter_kitchen(raw)

    def moved_map() -> dict[str, int]:
        out: dict[str, int] = {}
        for c in moves:
            eids = c.data["entity_id"]
            for eid in eids if isinstance(eids, list) else [eids]:
                out[eid] = c.data["position"]
        return out

    with frozen_clock("2026-01-15 12:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.kitchen_window", "off")
        hass.states.async_set("sensor.lux_kitchen", "30000")
        coord.areas["kitchen"].smoother.value = 30000.0
        # the room radiates 24° against a 21° comfort target
        hass.states.async_set(
            "climate.kitchen_thermostat",
            "heat",
            {"temperature": 21.0, "current_temperature": 24.0},
        )
        hass.states.async_set("weather.test_sky", "sunny", {"temperature": 5.0})
        hass.states.async_set(
            "sun.sun", "above_horizon", {"azimuth": 275.0, "elevation": 15.0}
        )
        moves.clear()
        await coord.force_recompute()
        moved = moved_map()
        assert moved.get("cover.kitchen_west") == 60, (
            "overheated — the winter sun is a burden here and gets shaded"
        )


async def test_winter_economy_needs_the_weather_witness(hass: HomeAssistant) -> None:
    """D-2026-158 stays honest without proof: a sky that reports no
    outdoor temperature knows no winter.

    Without the season witness the house shades as it always did —
    unknown may not mean carelessly letting a hot summer room bake."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    _winter_kitchen(raw)

    def moved_map() -> dict[str, int]:
        out: dict[str, int] = {}
        for c in moves:
            eids = c.data["entity_id"]
            for eid in eids if isinstance(eids, list) else [eids]:
                out[eid] = c.data["position"]
        return out

    with frozen_clock("2026-01-15 12:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.kitchen_window", "off")
        hass.states.async_set("sensor.lux_kitchen", "30000")
        coord.areas["kitchen"].smoother.value = 30000.0
        hass.states.async_set(
            "climate.kitchen_thermostat",
            "heat",
            {"temperature": 21.0, "current_temperature": 18.0},
        )
        hass.states.async_set("weather.test_sky", "sunny")  # no temperature
        hass.states.async_set(
            "sun.sun", "above_horizon", {"azimuth": 275.0, "elevation": 15.0}
        )
        moves.clear()
        await coord.force_recompute()
        moved = moved_map()
        assert moved.get("cover.kitchen_west") == 60, (
            "no season witness — the shading path keeps its old habits"
        )


async def test_shading_bounds_mirror_the_dashboard_count(hass: HomeAssistant) -> None:
    """D-2026-100: shading percents show as the cover card counts them.

    The configuration keeps closing degrees (D-2026-66); the number
    entity mirrors them exactly when the room's own covers will display
    the complement on the dashboard — and leaves them untouched for
    devices that already count from the open end."""
    raw = raw_for_test_house()
    lr = raw["areas"]["living_room"]
    lr["domains"][DOMAIN_SHADING] = True
    lr["bounds"]["night_blind_position"] = 80
    lr["windows"] = [{"id": "west", "cover": "cover.lr_west", "azimuth": 270.0}]
    await setup_de(hass, raw)
    coord = coord_of(hass)
    entity = "number.dynamic_environment_living_room_night_blind_position"

    # an HA-conventioned cover (0 % = closed) shows the complement on
    # its card — so does the entity: stored 80 reads as 20
    hass.states.async_set("cover.lr_west", "closed", {"current_position": 0})
    await coord.force_recompute()
    await hass.async_block_till_done()
    assert float(hass.states.get(entity).state) == 20

    # writing from the dashboard mirrors back: typed 30 stores 70
    await hass.services.async_call(
        "number", "set_value", {"entity_id": entity, "value": 30}, blocking=True
    )
    assert coord.config.areas["living_room"].bounds["night_blind_position"] == 70, (
        "the dashboard number is what the household meant"
    )

    # a legacy device that counts from the open end already shows the
    # stored number untouched — no mirroring, the number simply matches
    coord.store.mutate(
        lambda cfg: setattr(
            cfg.areas["living_room"].windows[0], "cover_position_mode", "open_zero"
        )
    )
    await hass.async_block_till_done()
    assert float(hass.states.get(entity).state) == 70


async def test_temperature_bounds_speak_the_instance_unit(hass: HomeAssistant) -> None:
    """D-2026-101: configured Celsius, shown in the instance's unit.

    On a Fahrenheit instance the number entities carry °F values —
    absolute temperatures shift and scale, deltas only scale (2 °C of
    setback are 3.6 °F, never 35.6) — and typed figures land back in
    the store as Celsius."""
    from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

    hass.config.units = US_CUSTOMARY_SYSTEM
    raw = raw_for_test_house()
    lr = raw["areas"]["living_room"]
    lr["domains"]["heating"] = True
    lr["bounds"]["comfort_temp"] = 21.0
    lr["bounds"]["eco_delta"] = 2.0
    await setup_de(hass, raw)
    coord = coord_of(hass)
    comfort = "number.dynamic_environment_living_room_comfort_temp"
    eco = "number.dynamic_environment_living_room_eco_delta"

    state = hass.states.get(comfort)
    assert float(state.state) == pytest.approx(69.8)
    assert state.attributes["unit_of_measurement"] == "°F"
    assert float(state.attributes["min"]) == pytest.approx(41)  # 5 °C
    assert float(state.attributes["max"]) == pytest.approx(86)  # 30 °C

    eco_state = hass.states.get(eco)
    assert float(eco_state.state) == pytest.approx(3.6), "a delta scales, never shifts"
    assert float(eco_state.attributes["max"]) == pytest.approx(18)  # 10 °C

    # typing 72.5 °F stores 22.5 °C — the canon stays Celsius
    await hass.services.async_call(
        "number", "set_value", {"entity_id": comfort, "value": 72.5}, blocking=True
    )
    stored = coord.config.areas["living_room"].bounds["comfort_temp"]
    assert stored == pytest.approx(22.5)


async def test_bedroom_morning_follows_wake_up(hass: HomeAssistant) -> None:
    """D-2026-60/61: the bedroom morning is governed by waking up.

    An opening with the night-rest down trigger and the dawn up trigger
    stays closed while an alarm could still ring — even after the house
    mode left Sleep — and the heating night setback holds with it. The
    alarm's silence opens the opening and counts as coming home; while
    it speaks, the blinds hold (D-2026-186).
    """
    moves = async_mock_service(hass, "cover", "set_cover_position")
    temps = async_mock_service(hass, "climate", "set_temperature")
    raw = raw_for_test_house()
    person = raw["global"]["persons"][0]
    person["bedroom"] = "living_room"
    person["wake_times"] = [
        {"days": [0, 1, 2, 3, 4], "start": "07:00", "end": "08:00"}
    ]  # one weekday band (D-2026-90)
    person["alarm"] = "binary_sensor.rene_alarm"
    lr = raw["areas"]["living_room"]
    lr["domains"][DOMAIN_SHADING] = True
    lr["windows"] = [
        {
            "id": "west",
            "cover": "cover.lr_west",
            "azimuth": 270.0,
            "down_at": "night_rest",
            "up_at": "dawn",
        }
    ]
    await setup_de(hass, raw)
    coord = coord_of(hass)
    heating_ctrl = next(c for c in coord.controllers if c.domain == "heating")
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.presence_lr", "off")
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("binary_sensor.rene_alarm", "off")
    # the blind stands open — the night rest's closing still has to happen
    hass.states.async_set("cover.lr_west", "open", {"current_position": 0})
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 100.0, "elevation": 5.0}
    )
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.5},
    )
    sleep_target = 21.0 - BOUNDS["sleep_delta"].default

    def west_moves() -> list[int]:
        return [
            c.data["position"] for c in moves if "cover.lr_west" in _cover_targets(c)
        ]

    with frozen_clock("2026-06-22 06:35:00"):  # Monday, past the night
        # rest's end (22:30-06:30) and before the 07:00 from (D-2026-90):
        # this test follows the wake gate alone — D-2026-185 keeps the
        # bedroom shut through the window itself
        # the global night rest closes the opening
        coord.async_set_select(None, "Sleep")
        await coord.force_recompute()
        assert west_moves() == [100]
        assert coord.areas["living_room"].wake_held
        # setback active while the house sleeps
        assert sleep_target in [c.data.get("temperature") for c in temps]
        # the blind travels and reports its arrival (D-2026-107: reports
        # decide whether a later re-assert needs to move anything)
        from homeassistant.core import Context

        hass.states.async_set(
            "cover.lr_west",
            "closed",
            {"current_position": 100},
            context=Context(parent_id="device-update"),
        )

        # the night rest ends before the wake-up window does — the dawn
        # up trigger must NOT open the opening, and the setback holds
        moves.clear()
        temps.clear()
        coord.async_set_select(None, "Auto")
        await coord.force_recompute()
        assert west_moves() == [], "the alarm could still ring — stay closed"
        assert not temps, "the setback holds while the wake gate holds"

        # the alarm rings — and the blinds hold (D-2026-186): no blind
        # rises against a ringing alarm, the morning begins with silence
        hass.states.async_set("binary_sensor.rene_alarm", "on")
        await coord.force_recompute()
        assert west_moves() == [], "no morning against a ringing alarm"
        assert coord.areas["living_room"].wake_held
        # silenced — the answered alarm is the morning: opening up,
        # heating warms — waking up counts as coming home
        heating_ctrl._last_write_at.clear()  # let the release punch anti-thrash
        hass.states.async_set("binary_sensor.rene_alarm", "off")
        await coord.force_recompute()
        assert west_moves() == [0]
        assert 21.0 in [c.data.get("temperature") for c in temps]
        assert not coord.areas["living_room"].wake_held


async def test_the_night_rest_holds_the_bedroom_past_dawn(
    hass: HomeAssistant,
) -> None:
    """D-2026-185: while the night rest is open, the bedroom stays
    night — whatever the sun says.

    The band has long run out, nobody holds the morning — and the dawn
    line stands far behind. The old rhythm opened the bedroom with the
    morning anyway. Now the night rest's own window is the bedroom's
    boundary: its covers close and hold until the window ends. The
    kitchen is no bedroom and keeps rising through the night rest."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    person = raw["global"]["persons"][0]
    person["bedroom"] = "living_room"
    person["wake_times"] = [
        {"days": [0, 1, 2, 3, 4], "start": "04:00", "end": "04:30"}
    ]  # a band long run out — the wake gate itself has let go
    lr = raw["areas"]["living_room"]
    lr["domains"][DOMAIN_SHADING] = True
    lr["windows"] = [
        {
            "id": "west",
            "cover": "cover.lr_west",
            "azimuth": 270.0,
            "down_at": "dusk",
            "up_at": "dawn",
        }
    ]
    with frozen_clock("2026-06-22 05:00:00") as clock:  # night rest 22:30-06:30
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("binary_sensor.kitchen_window", "off")
        hass.states.async_set(
            "sun.sun", "above_horizon", {"azimuth": 100.0, "elevation": 15.0}
        )
        hass.states.async_set("cover.lr_west", "open", {"current_position": 0})
        await coord.force_recompute()
        assert not coord.areas["living_room"].wake_held, (
            "the wake gate has long let go — the rest must hold alone"
        )
        bedroom = [
            c.data["position"] for c in moves if "cover.lr_west" in _cover_targets(c)
        ]
        assert bedroom == [100], (
            "the night rest holds the bedroom — closed past the dawn line"
        )
        # this cover counts from the open end: 100 is its closed (D-2026-66)
        kitchen = [
            c.data["position"]
            for c in moves
            if "cover.kitchen_blind" in _cover_targets(c)
        ]
        assert kitchen == [100], (
            "the kitchen is no bedroom — it rises through the night rest "
            "(and counts its positions the other way, 100 = open)"
        )

        # the blind travels and reports its arrival (D-2026-107)
        from homeassistant.core import Context

        hass.states.async_set(
            "cover.lr_west",
            "closed",
            {"current_position": 100},
            context=Context(parent_id="device-update"),
        )

        # the window's end is the hold's end: the bedroom opens at once
        moves.clear()
        clock.tick(timedelta(hours=1, minutes=31))  # 06:31, past the end
        await coord.force_recompute()
        bedroom = [
            c.data["position"] for c in moves if "cover.lr_west" in _cover_targets(c)
        ]
        assert bedroom == [0], "the window's own end lets the morning in"


async def test_window_shading_and_night_flags(hass: HomeAssistant) -> None:
    """D-2026-51: per-cover opt-in — sun shading and night rest decided."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["weather_entity"] = "weather.test_sky"
    west = raw["areas"]["kitchen"]["windows"][0]
    west["shading"] = False
    west["night"] = False
    await setup_de(hass, raw)
    coord = coord_of(hass)
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("weather.test_sky", "sunny")
    hass.states.async_set("sensor.lux_kitchen", "30000", {"unit_of_measurement": "lx"})
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 275.0, "elevation": 30.0}
    )
    await coord.force_recompute()
    west_moves = [c for c in moves if "cover.kitchen_west" in str(c.data["entity_id"])]
    assert not west_moves, "a shading=False cover must not follow the sun"

    # night rest: the opted-out cover stays untouched at deep dusk, while
    # the south window (flags default on) still blacks out
    moves.clear()
    hass.states.async_set(
        "sun.sun", "below_horizon", {"azimuth": 275.0, "elevation": -10.0}
    )
    await coord.force_recompute()
    positions: dict[str, int] = {}
    for c in moves:
        eids = c.data["entity_id"]
        for eid in eids if isinstance(eids, list) else [eids]:
            if eid.startswith("cover."):
                positions[eid] = c.data["position"]
    assert positions.get("cover.kitchen_west") is None, positions
    assert positions.get("cover.kitchen_south") == 0, positions


def _cover_targets(call) -> list[str]:
    eids = call.data["entity_id"]
    return eids if isinstance(eids, list) else [eids]


async def test_night_rest_blinds_baseline(hass: HomeAssistant) -> None:
    """D-2026-21 baseline: blinds-role covers close at the dusk line and
    open again at the dawn line while the sun climbs (D-2026-91) — the
    direction decides which line means what, no rule involved."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("binary_sensor.kitchen_window", "off")

    def blind_moves() -> list[int]:
        return [
            c.data["position"]
            for c in moves
            if "cover.kitchen_blind" in _cover_targets(c)
        ]

    def sun(elevation: float) -> None:
        hass.states.async_set(
            "sun.sun",
            "above_horizon" if elevation > 0 else "below_horizon",
            {"azimuth": 180.0, "elevation": elevation},
        )

    # deep dusk → close
    sun(-10.0)
    await coord.force_recompute()
    assert blind_moves() == [0]

    # identical situation → nothing is re-sent
    moves.clear()
    await coord.force_recompute()
    assert blind_moves() == []

    # still deep night, far below the dawn line: the close rules,
    # nothing moves
    moves.clear()
    sun(-8.0)
    await coord.force_recompute()
    assert blind_moves() == []

    # nautical dawn (D-2026-72) while climbing (D-2026-91): the morning
    # twilight alone lifts them — the evening dusk line (-1°) would
    # technically still hold, but the rising sun gives the up trigger
    # the say
    moves.clear()
    sun(-5.0)
    await coord.force_recompute()
    assert blind_moves() == [100]

    # past the dusk line with the sun still climbing: stays up, the
    # down trigger no longer recloses a rising morning
    moves.clear()
    sun(-1.0)
    await coord.force_recompute()
    assert blind_moves() == []

    # and sinking again past the dusk line: the down trigger takes over
    moves.clear()
    sun(-2.0)
    await coord.force_recompute()
    assert blind_moves() == [0]

    # the next morning (D-2026-72): the morning twilight alone lifts them
    moves.clear()
    sun(-0.5)
    await coord.force_recompute()
    assert blind_moves() == [100]

    # fully up — nothing re-sent
    moves.clear()
    sun(5.0)
    await coord.force_recompute()
    assert blind_moves() == []

    # a vented room pins the blind at the ventilation position instead of
    # driving it shut (D-2026-37)…
    moves.clear()
    hass.states.async_set("binary_sensor.kitchen_window", "on")
    sun(-10.0)
    await coord.force_recompute()
    assert blind_moves() == [80]

    # …and the blackout re-asserts once the window closes
    moves.clear()
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    await coord.force_recompute()
    assert blind_moves() == [0]

    # Manual house mode freezes night rest too
    moves.clear()
    sun(-12.0)
    coord.async_set_select(None, "Manual")
    await coord.force_recompute()
    assert blind_moves() == []


async def test_room_manual_freezes_just_the_rooms_rhythm(
    hass: HomeAssistant,
) -> None:
    """manual.md: ``Manual`` on the *room* select silences that room's
    controllers — the morning line finds the blinds standing still even
    while the house stays on Auto; handing the room back resumes."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("binary_sensor.kitchen_window", "off")

    def blind_moves() -> list[int]:
        return [
            c.data["position"]
            for c in moves
            if "cover.kitchen_blind" in _cover_targets(c)
        ]

    def sun(elevation: float) -> None:
        hass.states.async_set(
            "sun.sun",
            "above_horizon" if elevation > 0 else "below_horizon",
            {"azimuth": 180.0, "elevation": elevation},
        )

    sun(-10.0)
    await coord.force_recompute()
    assert blind_moves() == [0]  # the evening close still ran

    # the hand on the room's select lands just before the morning line
    coord.async_set_select("kitchen", "Manual")
    await coord.force_recompute()
    assert coord.areas["kitchen"].mode == "Manual"
    moves.clear()
    sun(-5.0)  # rising past the dawn line — the opening demand is due
    await coord.force_recompute()
    assert blind_moves() == []  # but the room keeps its hands off itself

    # handing the room back returns the rhythm at once
    coord.async_set_select("kitchen", "Follow house")
    await coord.force_recompute()
    assert blind_moves() == [100]


async def test_action_log_one_line_per_executed_action(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """D-2026-86: every command that really leaves the house gets exactly
    one INFO line — command, targets, values, deciding domain and area,
    and the domain's own verdict as the why. Quiet ticks stay quiet."""
    with frozen_clock("2026-06-22 10:00:00"):
        import logging

        async_mock_service(hass, "light", "turn_on")
        async_mock_service(hass, "light", "turn_off")
        start = async_mock_service(hass, "vacuum", "start")
        await setup_de(hass)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("calendar.lr_cleaning", "off")
        await coord.force_recompute()

        logger = "custom_components.dynamic_environment.coordinator"

        def action_lines() -> list[str]:
            return [
                r.getMessage() for r in caplog.records if "action:" in r.getMessage()
            ]

        caplog.clear()
        with caplog.at_level(logging.INFO, logger=logger):
            hass.states.async_set("calendar.lr_cleaning", "on")
            await coord.force_recompute()
        lines = action_lines()
        assert start and len(lines) == 1, lines
        assert "vacuum.start" in lines[0]
        assert "vacuum.cleaner" in lines[0]
        assert "tasks/living_room" in lines[0]
        assert "sending vacuum.cleaner" in lines[0]

        # a run in flight commands nothing → the tick stays silent
        start.clear()
        caplog.clear()
        with caplog.at_level(logging.INFO, logger=logger):
            hass.states.async_set("vacuum.cleaner", "cleaning")
            await coord.force_recompute()
        assert action_lines() == []


async def test_travel_limits_hold_every_shading_command(hass: HomeAssistant) -> None:
    """D-2026-84: pos_min/pos_max are hard bounds on every commanded
    position — night rest, vent pin and rule intents included, not only
    the sun pass that used to be the one place they held."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    south = next(w for w in raw["areas"]["kitchen"]["windows"] if w["id"] == "south")
    south["pos_min"] = 30.0
    south["pos_max"] = 70.0
    await setup_de(hass, raw)
    coord = coord_of(hass)
    hass.states.async_set("binary_sensor.kitchen_window", "off")

    def south_moves() -> list[int]:
        return [
            c.data["position"]
            for c in moves
            if "cover.kitchen_south" in _cover_targets(c)
        ]

    def sun(elevation: float) -> None:
        hass.states.async_set(
            "sun.sun",
            "above_horizon" if elevation > 0 else "below_horizon",
            {"azimuth": 180.0, "elevation": elevation},
        )

    # deep dusk — the night schedule closes south at the area's night
    # position (100 closing degrees), but pos_max 70 is the hard ceiling:
    # the wire stops at 30 (Home Assistant counts 0 = closed)
    sun(-10.0)
    await coord.force_recompute()
    assert south_moves() == [30]

    # dawn commands fully open (closing 0) — pos_min 30 keeps it down
    moves.clear()
    sun(5.0)
    await coord.force_recompute()
    assert south_moves() == [70]

    # every other path takes the same clamp, because they all leave
    # through one door: a rule intent at 90 closes to 70 at most …
    shading = coord._controller_for(DOMAIN_SHADING)
    assert shading is not None
    moves.clear()
    await shading._positions(["cover.kitchen_south"], 90)
    assert south_moves() == [30]
    # … and at 5 opens to 30 at most
    moves.clear()
    await shading._positions(["cover.kitchen_south"], 5)
    assert south_moves() == [70]

    # an unconfigured cover has no bounds — the clamp is per opening
    moves.clear()
    await shading._positions(["cover.kitchen_blind"], 90)
    assert [
        c.data["position"] for c in moves if "cover.kitchen_blind" in _cover_targets(c)
    ] == [10]


async def test_a_quiet_release_hands_the_cover_back_as_it_stands(
    hass: HomeAssistant,
) -> None:
    """D-2026-151: the waiting release moves nothing — it hands back.

    Kamin, 2026-12-21: a hand closed a pos_max 50 shutter fully, the
    due release waited through the sleeping night, and every hand-back
    rode home with a re-assert — commanding the clamped 50 against the
    closed cover, which reads as an opening and lifts the blind into
    the dark. Riding along with the household's wave means the
    hand-back makes no sound of its own: the device returns where the
    hand left it and only the next plan moves it.
    """
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    south = next(w for w in raw["areas"]["kitchen"]["windows"] if w["id"] == "south")
    south["pos_max"] = 50.0
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        kitchen = coord.areas["kitchen"]
        hass.states.async_set("binary_sensor.kitchen_window", "off")
        # a hand closes the shutter deep below the closing ceiling
        hass.states.async_set("cover.kitchen_south", "closed", {"current_position": 0})
        kitchen.held["cover.kitchen_south"] = dt_util.now() - timedelta(hours=7)
        await coord.force_recompute()
        assert kitchen.held_pending == {"cover.kitchen_south"}

        # a window opens in the sleeping kitchen: the room's other blinds
        # travel to their vent pin — a blinds wave — and the waiting
        # cover rides home with it
        moves.clear()
        hass.states.async_set("binary_sensor.kitchen_window", "on")
        await coord.force_recompute()
        assert any("kitchen_blind" in str(c.data) for c in moves), "the wave moved"
        assert kitchen.held.keys() == set() and kitchen.held_pending == set(), (
            "the waiting cover went back with the blinds wave"
        )
        assert all("cover.kitchen_south" not in _cover_targets(c) for c in moves), (
            "the hand-back itself commands nothing"
        )

        # the window closes and the rest of the night stays quiet: the
        # hand-back armed nothing, so nothing sneaks it up to the ceiling
        hass.states.async_set("binary_sensor.kitchen_window", "off")
        clock.tick(timedelta(minutes=20))
        moves.clear()
        await coord.force_recompute()
        assert all("cover.kitchen_south" not in _cover_targets(c) for c in moves)

        # the morning is the plan that moves it: the risen sun opens
        clock.tick(timedelta(hours=8, minutes=30))
        coord.async_set_select("living_room", "Follow house")
        hass.states.async_set("binary_sensor.kitchen_window", "off")
        hass.states.async_set(
            "sun.sun", "above_horizon", {"azimuth": 100.0, "elevation": 10.0}
        )
        moves.clear()
        await coord.force_recompute()
        assert any("cover.kitchen_south" in _cover_targets(c) for c in moves), (
            "the next plan — the morning — takes the cover back"
        )


async def test_a_quiet_valve_returns_where_nobody_sleeps(hass: HomeAssistant) -> None:
    """D-2026-152: valves are quiet — they go back through the night in
    rooms that keep no night.

    The kitchen is mixed, nobody lives there: the valve the hand froze
    in the evening returns at its due moment even while the house
    sleeps, and the automation takes it over — a valve click in an
    empty kitchen belongs to nobody's sleep."""
    temps = async_mock_service(hass, "climate", "set_temperature")
    from custom_components.dynamic_environment.const import DOMAIN_HEATING

    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    _house_night(raw)
    kitchen = raw["areas"]["kitchen"]
    kitchen["domains"][DOMAIN_HEATING] = True
    kitchen["membership"].append("climate.kitchen_valve")
    kitchen["roles"]["thermostats"] = ["climate.kitchen_valve"]
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set(
            "climate.kitchen_valve",
            "heat",
            {"temperature": 21.0, "current_temperature": 20.2},
        )
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        kit = coord.areas["kitchen"]
        kit.held["climate.kitchen_valve"] = dt_util.now() - timedelta(hours=7)
        temps.clear()
        await coord.force_recompute()
        assert kit.held.keys() == set() and kit.held_pending == set(), (
            "nobody sleeps here — the valve went back without a wave"
        )
        assert temps, "and the automation heats the room by its rule again"


async def test_a_cold_sleeping_room_fetches_its_valve_back(
    hass: HomeAssistant,
) -> None:
    """D-2026-152: room health outranks the night's quiet.

    The inhabited room keeps the night, so its waiting valve would
    normally hold until a wave or the morning. But 15 °C lies under
    the house's night floor while the ladder wants 18.5 — the mould
    risk of a cold room is the one noise the household outranks, and
    the hold comes back on its own."""
    temps = async_mock_service(hass, "climate", "set_temperature")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set(
            "climate.lr_thermostat",
            "heat",
            {"temperature": 21.0, "current_temperature": 15.0},
        )
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        living = coord.areas["living_room"]
        living.held["climate.lr_thermostat"] = dt_util.now() - timedelta(hours=7)
        temps.clear()
        await coord.force_recompute()
        assert living.held.keys() == set() and living.held_pending == set(), (
            "cold, and the ladder would heat — the house fetched its valve back"
        )
        assert temps, "and the room is heated again"


async def test_a_cold_room_the_ladder_would_not_heat_stays_in_hand(
    hass: HomeAssistant,
) -> None:
    """D-2026-152: the fetch must warm the room, not merely wake a valve.

    With the night floor raised to 19.5 °C the room lies below it —
    but the automation's own word is 18.5, below the measured 19.2:
    handing the valve back would let it click for nothing, so the
    night stays the hand's."""
    temps = async_mock_service(hass, "climate", "set_temperature")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    raw["global"]["night_floor"] = 19.5
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set(
            "climate.lr_thermostat",
            "heat",
            {"temperature": 21.0, "current_temperature": 19.2},
        )
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        living = coord.areas["living_room"]
        living.held["climate.lr_thermostat"] = dt_util.now() - timedelta(hours=7)
        temps.clear()
        await coord.force_recompute()
        assert living.held_pending == {"climate.lr_thermostat"}, (
            "below the floor, yet the automation would not heat — it waits"
        )
        assert not temps


async def test_calm_release_off_returns_everything_at_its_due_moment(
    hass: HomeAssistant,
) -> None:
    """D-2026-152: the switch is the household's — off, nothing waits.

    Without the calm release even the loudest blind goes back the
    moment its window ran out, day and night: the quiet of
    D-2026-149 was always a choice, never a trap."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    raw["global"]["calm_release"] = False
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("cover.kitchen_west", "open", {"current_position": 50})
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        kit = coord.areas["kitchen"]
        kit.held["cover.kitchen_west"] = dt_util.now() - timedelta(hours=7)
        moves.clear()
        await coord.force_recompute()
        assert kit.held.keys() == set() and kit.held_pending == set(), (
            "with the calm release off even a blind returns alone at night"
        )


async def test_a_silent_blind_motor_goes_back_without_the_wave(
    hass: HomeAssistant,
) -> None:
    """D-2026-152: the sheet's word outranks the kind — a blind on a
    silent motor earns the lamp's rule.

    Kind defaults are a guess about hardware; the household knows its
    own devices. Declared silent, the blind goes straight back through
    the sleeping house — where its kind would have waited (the ride
    test above)."""
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    raw["areas"]["kitchen"]["entities"] = {"cover.kitchen_west": {"noise": "silent"}}
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        kit = coord.areas["kitchen"]
        kit.held["cover.kitchen_west"] = dt_util.now() - timedelta(hours=7)
        await coord.force_recompute()
        assert kit.held.keys() == set() and kit.held_pending == set(), (
            "silent is silent — no wave needed, night or not"
        )


async def test_vent_position_per_opening(hass: HomeAssistant) -> None:
    """D-2026-88: one window may ventilate on its own pin; the room's
    ``vent_position`` stays the fallback for all the others."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    west = next(w for w in raw["areas"]["kitchen"]["windows"] if w["id"] == "west")
    west["vent_position"] = 50.0
    await setup_de(hass, raw)
    coord = coord_of(hass)
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    await coord.force_recompute()
    moves.clear()

    hass.states.async_set("binary_sensor.kitchen_window", "on")
    await coord.force_recompute()
    pinned: dict[str, int] = {}
    for c in moves:
        targets = c.data["entity_id"]
        targets = targets if isinstance(targets, list) else [targets]
        for t in targets:
            pinned[t] = c.data["position"]
    # west owns its pin: closing 50 → 50 on the HA wire …
    assert pinned.get("cover.kitchen_west") == 50, pinned
    # … the rest follows the room's bound 20 → 80 on the wire
    assert pinned.get("cover.kitchen_south") == 80, pinned
    assert pinned.get("cover.kitchen_blind") == 80, pinned


async def test_morning_boot_in_twilight_opens(hass: HomeAssistant) -> None:
    """D-2026-91: booting inside the overlap band (dusk closes at -1°,
    dawn opens from -6°) asks the sun entity which way it travels — a
    morning boot opens on the very first tick, no trend waiting."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set(
        "sun.sun",
        "below_horizon",
        {
            "azimuth": 180.0,
            "elevation": -3.0,
            "next_rising": "2026-12-05T08:05:00+01:00",
            "next_setting": "2026-12-05T16:05:00+01:00",
        },
    )
    await coord.force_recompute()
    blind = [
        c.data["position"] for c in moves if "cover.kitchen_blind" in _cover_targets(c)
    ]
    assert blind == [100]


async def test_evening_boot_in_twilight_closes(hass: HomeAssistant) -> None:
    """The mirror case: the sun heading down closes at the first tick."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set(
        "sun.sun",
        "below_horizon",
        {
            "azimuth": 180.0,
            "elevation": -3.0,
            "next_rising": "2026-12-06T08:05:00+01:00",
            "next_setting": "2026-12-05T16:05:00+01:00",
        },
    )
    await coord.force_recompute()
    blind = [
        c.data["position"] for c in moves if "cover.kitchen_blind" in _cover_targets(c)
    ]
    assert blind == [0]


async def test_deep_night_boot_holds_the_blackout(hass: HomeAssistant) -> None:
    """D-2026-106: night is no "sunrise". After sunset the next sunrise
    still lies before the next sunset — the old boot comparison read
    that as *climbing*, and a reload at nightfall (an update, or an
    editor save with its D-2026-99 re-assert) reopened freshly latched
    blackouts for minutes until the real trend corrected it. At the
    -6° boundary, where the close and open lines touch, the blackout
    must simply hold."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    now = dt_util.now()
    hass.states.async_set(
        "sun.sun",
        "below_horizon",
        {
            "azimuth": 240.0,
            "elevation": -6.0,  # the user's live case: both lines true
            "next_rising": (now + timedelta(hours=15)).isoformat(),
            "next_setting": (now + timedelta(hours=23)).isoformat(),
        },
    )
    await coord.force_recompute()
    blind = [
        c.data["position"] for c in moves if "cover.kitchen_blind" in _cover_targets(c)
    ]
    assert blind == [0], "a night boot must close — never re-open the blackout"


async def test_night_rhythm_room_default_and_window_override(
    hass: HomeAssistant,
) -> None:
    """D-2026-89: the room picks its night rhythm; openings follow it
    (default) or override it with a trigger of their own."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["areas"]["kitchen"]["night_down_at"] = "dark"
    west = next(w for w in raw["areas"]["kitchen"]["windows"] if w["id"] == "west")
    west["down_at"] = "dusk"  # this one closes early on its own
    await setup_de(hass, raw)
    coord = coord_of(hass)
    hass.states.async_set("binary_sensor.kitchen_window", "off")

    def sun(elevation: float) -> None:
        hass.states.async_set(
            "sun.sun", "below_horizon", {"azimuth": 180.0, "elevation": elevation}
        )

    def moved() -> set[str]:
        out: set[str] = set()
        for c in moves:
            targets = c.data["entity_id"]
            out.update(targets if isinstance(targets, list) else [targets])
        return out

    # civil twilight (-2°, between dusk -1° and dark -6°): the overriding
    # west closes on its own dusk line; the room's rhythm ("dark") does
    # not demand night yet, so its dawn line rules and the freshly booted
    # baseline and follower open — up-only means day (D-2026-91), south
    # only as far as its pos_min allows
    sun(-2.0)
    await coord.force_recompute()
    assert moved() == {
        "cover.kitchen_west",
        "cover.kitchen_blind",
        "cover.kitchen_south",
    }

    # past dark: the room rhythm closes the baseline and the following
    # south window too
    moves.clear()
    sun(-7.0)
    await coord.force_recompute()
    assert {"cover.kitchen_blind", "cover.kitchen_south"} <= moved()


async def test_night_latch_survives_restart(hass: HomeAssistant) -> None:
    """D-2026-73: a restart mid-morning resumes the opening.

    The "closed for the night" latch used to live only in memory, so a
    restart erased it and "never open blindly" held the blinds down
    until the next dusk — the user's bedroom sat closed all day after
    the update's restart. The latch is persisted now.
    """
    moves = async_mock_service(hass, "cover", "set_cover_position")
    entry = await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("binary_sensor.kitchen_window", "off")

    def blind_moves() -> list[int]:
        return [
            c.data["position"]
            for c in moves
            if "cover.kitchen_blind" in _cover_targets(c)
        ]

    def sun(elevation: float) -> None:
        hass.states.async_set(
            "sun.sun",
            "above_horizon" if elevation > 0 else "below_horizon",
            {"azimuth": 180.0, "elevation": elevation},
        )

    sun(-10.0)
    await coord.force_recompute()
    await hass.async_block_till_done()  # flush the latch store
    assert blind_moves() == [0]  # closed for the night

    # "restart" before dawn, then the morning twilight lifts
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    moves.clear()
    sun(-0.5)
    await coord_of(hass).force_recompute()
    assert blind_moves() == [100], "restored latch must open at dawn"


async def test_cover_position_direction_counts_from_the_closed_end(
    hass: HomeAssistant,
) -> None:
    """D-2026-66: covers count position their own way — command each in it.

    The integration decides in closing degrees (100 = fully shut) and
    converts per cover at the service boundary: an explicit setting
    outranks what the cover reports, reported end stops are learned, and
    an unreported cover gets the Home Assistant standard (0 % = closed).
    """
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    south = raw["areas"]["kitchen"]["windows"][1]
    assert south["cover"] == "cover.kitchen_south"
    south["cover_position_mode"] = "open_zero"  # stated legacy, despite reports
    await setup_de(hass, raw)
    coord = coord_of(hass)
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    # end stops: west reads itself legacy (open sits at 0); south reports
    # mid-travel — its declared open_zero must outrank any reading of it
    hass.states.async_set("cover.kitchen_west", "open", {"current_position": 0})
    hass.states.async_set("cover.kitchen_south", "opening", {"current_position": 50})

    def positions_of(entity_id: str) -> list[int]:
        return [c.data["position"] for c in moves if entity_id in _cover_targets(c)]

    def sun(elevation: float) -> None:
        hass.states.async_set(
            "sun.sun",
            "above_horizon" if elevation > 0 else "below_horizon",
            {"azimuth": 180.0, "elevation": elevation},
        )

    # deep dusk → night rest demands fully shut (closing degree 100)
    sun(-10.0)
    await coord.force_recompute()
    # never reported → the documented standard: fully shut is 0
    assert positions_of("cover.kitchen_blind") == [0]
    # auto mode learned the legacy end stops → the demand passes through
    assert positions_of("cover.kitchen_west") == [100]
    # declared open_zero outranks the standard-looking report
    assert positions_of("cover.kitchen_south") == [100]

    # the devices travel and report where they now stand — a device's own
    # report inherits its command's context, so it is not a hand (D-2026-53)
    from homeassistant.core import Context

    device_report = Context(parent_id="device-update")
    hass.states.async_set(
        "cover.kitchen_west", "closed", {"current_position": 100}, context=device_report
    )
    hass.states.async_set(
        "cover.kitchen_south", "closed", {"current_position": 10}, context=device_report
    )

    # civil dawn → fully open (closing degree 0) mirrored the same ways —
    # south only opens to its pos_min 10, the hard travel limit (D-2026-84)
    moves.clear()
    sun(5.0)
    await coord.force_recompute()
    assert positions_of("cover.kitchen_blind") == [100]
    assert positions_of("cover.kitchen_west") == [0]
    assert positions_of("cover.kitchen_south") == [10]

    # and a cover whose report already sits at the demanded position is
    # never pushed a second time (D-2026-107) — re-asserts respect the
    # world, and a world standing open where open is wanted stays put
    hass.states.async_set(
        "cover.kitchen_west", "open", {"current_position": 0}, context=device_report
    )
    moves.clear()
    await coord.force_recompute()
    assert positions_of("cover.kitchen_west") == []


async def test_global_exceptions_take_entities_out_of_play(
    hass: HomeAssistant,
) -> None:
    """D-2026-26: globally excluded entities take part in nothing."""
    raw = raw_for_test_house()
    raw["global"]["excluded_entities"] = ["light.lr_floor_lamp", "person.rene"]
    seed_entity_states(hass, raw)
    hass.states.async_set("person.rene", "home")
    await setup_de(hass, raw)
    coord = coord_of(hass)

    # runtime view drops them, raw entry keeps them (un-excluding is lossless)
    area = coord.config.areas["living_room"]
    assert area.role("main_light") == ["light.lr_ceiling"]
    assert "light.lr_floor_lamp" in area.membership
    # no subscription interest, no house facts
    assert "light.lr_floor_lamp" not in coord._watched
    assert "person.rene" not in coord._watched
    assert coord.house.people_home == 0


async def test_transit_presence_light_baseline(hass: HomeAssistant) -> None:
    """D-2026-21 baseline: a passing-through presence lights transit rooms
    regardless of lux — slightly below the circadian profile."""
    ons = async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    raw = raw_for_test_house()
    hall = raw["areas"]["hallway"]
    hall["roles"]["main_light"] = ["light.hallway_strip"]
    hall["roles"]["illuminance"] = ["sensor.lux_hallway"]
    hall["membership"] += ["light.hallway_strip", "sensor.lux_hallway"]
    await setup_de(hass, raw)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("sensor.lux_hallway", "5000")  # far above lux_max

    await coord.force_recompute()
    assert not [c for c in ons if "light.hallway_strip" in c.data["entity_id"]]

    hass.states.async_set("binary_sensor.hallway_motion", "on")
    await coord.force_recompute()
    lit = [c for c in ons if "light.hallway_strip" in c.data["entity_id"]]
    assert lit, "the passage stayed dark despite presence"
    assert lit[-1].data["brightness_pct"] <= 95  # transit_dim_frac 0.9 applied


async def test_window_model_roundtrip_and_validation() -> None:
    from custom_components.dynamic_environment.models import (
        ConfigError,
        dump,
        parse,
    )

    raw = raw_for_test_house()
    config = parse(raw)
    west = config.areas["kitchen"].windows[0]
    assert west.id == "west" and west.cover == "cover.kitchen_west"
    assert west.sector == 90.0 and west.position is None
    dumped = dump(config)["areas"]["kitchen"]["windows"]
    assert dumped[0] == {
        "id": "west",
        "cover": "cover.kitchen_west",
        "kind": "window",
        "shading": True,
        "night": True,
        "down_at": "follow",
        "down_time": "22:00",
        "up_at": "follow",
        "up_time": "07:00",
        "cover_position_mode": "auto",
        "contact": None,
        "sun_sensor": None,
        "azimuth": 270.0,
        "sector": 90.0,
        "position": None,
        "pos_min": 0.0,
        "pos_max": 100.0,
        "vent_position": None,
        "elev_min": None,
        "elev_max": None,
    }
    assert (
        parse(dump(config)).areas["kitchen"].windows == config.areas["kitchen"].windows
    )

    raw2 = raw_for_test_house()
    raw2["areas"]["kitchen"]["windows"].append(
        {"id": "west", "cover": "cover.x", "azimuth": 90}
    )
    with pytest.raises(ConfigError, match="duplicate window"):
        parse(raw2)

    raw3 = raw_for_test_house()
    raw3["areas"]["kitchen"]["windows"][0]["azimuth"] = 400
    with pytest.raises(ConfigError):
        parse(raw3)

    raw4 = raw_for_test_house()
    raw4["areas"]["kitchen"]["windows"][0]["cover"] = "cover.kitchen_blind"
    with pytest.raises(ConfigError, match="manual shading role"):
        parse(raw4)


async def test_sleep_gate_for_min_needs_the_state_to_settle(
    hass: HomeAssistant,
) -> None:
    """D-2026-44: "playing for five minutes" — the gate only bites once the
    state has actually held; a brief interruption resets the clock."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    now_min = dt_util.now().hour * 60 + dt_util.now().minute
    lo, hi = (now_min - 60) % 1440, (now_min + 60) % 1440
    raw = raw_for_test_house()
    raw["global"]["time_profiles"] = [
        {
            "start": f"{lo // 60:02d}:{lo % 60:02d}",
            "end": f"{hi // 60:02d}:{hi % 60:02d}",
            "mode": "Sleep",
        }
    ]
    raw["global"]["sleep_gate"] = [
        {"entity": "media_player.living_room", "state": "playing", "for_min": 5}
    ]
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("media_player.living_room", "playing")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    await coord.force_recompute()
    # the player just started — the five minutes have not settled yet
    assert coord.house.mode == "Sleep"
    assert coord.house.source == "time"

    # the stretch passes — now the gate holds the house awake
    gate_key = "$house[0]"
    coord._cond_clocks["house"][gate_key] -= timedelta(minutes=10)
    await coord.force_recompute()
    assert coord.house.mode == "Auto"
    assert coord.house.source == "gate"

    # a brief interruption resets the clock
    hass.states.async_set("media_player.living_room", "idle")
    await coord.force_recompute()
    assert coord.house.mode == "Sleep"
    assert not coord._cond_clocks["house"]
    hass.states.async_set("media_player.living_room", "playing")
    await coord.force_recompute()
    assert coord.house.mode == "Sleep"  # fresh clock, not five minutes again


def test_opening_without_cover_parses_and_dumps() -> None:
    """D-2026-45: openings are windows *or* doors — a contact without a
    shading cover is a first-class entry now (heating-only rooms)."""
    from custom_components.dynamic_environment.models import dump, parse

    raw = raw_for_test_house()
    raw["areas"]["kitchen"]["windows"].append(
        {"id": "balcony", "kind": "door", "contact": "binary_sensor.kitchen_balcony"}
    )
    config = parse(raw)
    door = config.areas["kitchen"].windows[-1]
    assert door.cover is None and door.kind == "door"
    assert door.azimuth == 180.0  # direction is a shading concern, defaulted
    dumped = dump(config)["areas"]["kitchen"]["windows"][-1]
    assert dumped["kind"] == "door"
    assert dumped["contact"] == "binary_sensor.kitchen_balcony"
    assert parse(dump(config)) == config


async def test_per_opening_contacts_drive_shading_and_heating(
    hass: HomeAssistant,
) -> None:
    """D-2026-45: a contact assigned to its opening replaces the flat role:
    shading pins on its window contact, heating vents on a door contact
    even though the room has no shading domain at all."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    kitchen = raw["areas"]["kitchen"]
    kitchen["roles"].pop("window_contact", None)
    kitchen["windows"][0]["contact"] = "binary_sensor.kitchen_window"
    raw["areas"]["living_room"].setdefault("windows", []).append(
        {"id": "balcony", "kind": "door", "contact": "binary_sensor.lr_balcony"}
    )
    raw["areas"]["living_room"]["bounds"].update(
        {"window_open_wait_min": 5, "window_resume_wait_min": 5, "preset_hold_min": 0}
    )
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.2},
    )
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("binary_sensor.lr_balcony", "off")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    heating_ctrl = next(c for c in coord.controllers if c.domain == "heating")
    eco = async_mock_service(hass, "climate", "set_temperature")
    await coord.force_recompute()
    moves.clear()
    eco.clear()

    # the kitchen's assigned window contact pins its covers vented
    hass.states.async_set("binary_sensor.kitchen_window", "on")
    await coord.force_recompute()
    vented = [c for c in moves if "cover.kitchen" in str(c.data["entity_id"])]
    assert vented and all(c.data["position"] == 80 for c in vented), moves
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    await coord.force_recompute()
    moves.clear()
    eco.clear()

    # the balcony door is assigned although the room has no shading: the
    # heating vents on its contact anyway — buffer still applies
    hass.states.async_set("binary_sensor.lr_balcony", "on")
    await coord.force_recompute()
    assert eco == []
    heating_ctrl._vent_states["living_room"]["since"] -= timedelta(minutes=10)
    await coord.force_recompute()
    assert [c.data.get("temperature") for c in eco] == [19.0]


async def test_diagnostics_sensors_expose_the_live_state(hass: HomeAssistant) -> None:
    """D-2026-65: the state the user can quote when something looks wrong.

    One house sensor carries the raw sun/sky/mode facts the automation
    believes; one per-room sensor carries every controller's latest
    verdict plus the held devices with their auto-release deadline.
    """
    raw = raw_for_test_house()
    await setup_de(hass, raw)
    coord = coord_of(hass)
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 220.0, "elevation": 30.0}
    )
    await coord.force_recompute()

    house = hass.states.get("sensor.dynamic_environment_house_diagnostics")
    assert house is not None
    assert "sun +30.0" in house.state and "az 220" in house.state
    assert house.attributes["elevation"] == 30.0
    assert house.attributes["manual_release_h"] == DEFAULT_MANUAL_RELEASE_H

    kitchen = hass.states.get("sensor.dynamic_environment_kitchen_diagnostics")
    assert kitchen is not None
    assert kitchen.state  # newest verdict is a non-empty string
    decisions = kitchen.attributes["decisions"]
    assert "shading" in decisions
    assert decisions["shading"]["night"]["elevation"] == 30.0
    assert decisions["shading"]["night"]["down"] == "dusk"  # the room's rhythm
    world = kitchen.attributes["world"]
    assert world["mode"] and "occupied" in world and "wake_held" in world
    assert kitchen.attributes["held"] == {}
    assert kitchen.attributes["house"]["elevation"] == 30.0

    # a hand on the west blind shows up with its auto-release deadline
    hass.states.async_set("cover.kitchen_west", "open", {"current_position": 0})
    await hass.async_block_till_done()
    hass.states.async_set("cover.kitchen_west", "closed", {"current_position": 100})
    await hass.async_block_till_done()
    await coord.force_recompute()
    kitchen = hass.states.get("sensor.dynamic_environment_kitchen_diagnostics")
    held = kitchen.attributes["held"]
    assert set(held) == {"cover.kitchen_west"}
    horizon = datetime.fromisoformat(held["cover.kitchen_west"]["releases_at"])
    assert horizon - dt_util.now() > timedelta(hours=DEFAULT_MANUAL_RELEASE_H - 1)
    assert "cover.kitchen_west" in kitchen.attributes["decisions"]["shading"]["held"]

    # D-2026-68: target meets actual. Deep dusk demands the blind fully shut;
    # the ledger names the demand in the integration's own closing degrees
    # next to what the device physically reports.
    async_mock_service(hass, "cover", "set_cover_position")
    hass.states.async_set("cover.kitchen_blind", "open", {"current_position": 100})
    await hass.async_block_till_done()
    hass.states.async_set(
        "sun.sun", "below_horizon", {"azimuth": 220.0, "elevation": -10.0}
    )
    await coord.force_recompute()
    kitchen = hass.states.get("sensor.dynamic_environment_kitchen_diagnostics")
    assert "covers down" in kitchen.state  # the state line speaks the target
    blind = kitchen.attributes["should"]["cover.kitchen_blind"]
    assert blind["want"] == {"position": 0}  # HA standard: shut is 0 on the wire
    assert blind["closing"] == 100 and blind["dir"] == "0=closed"
    assert blind["is"] == "open" and blind["position"] == 100  # reality lags
    rooms = hass.states.get("sensor.dynamic_environment_house_diagnostics").attributes[
        "rooms"
    ]
    assert "cover" in rooms["kitchen"]["should"]
    assert rooms["kitchen"]["mode"]

    # a hand on the device voids the demand — until the house gets it back
    hass.states.async_set("cover.kitchen_blind", "closed", {"current_position": 0})
    await hass.async_block_till_done()
    await coord.force_recompute()
    kitchen = hass.states.get("sensor.dynamic_environment_kitchen_diagnostics")
    assert "cover.kitchen_blind" not in kitchen.attributes["should"]


# ------------------------------------------------- opt-out world (D-2026-74/75/76)
def _seed_attic(hass: HomeAssistant, area_registry: ar.AreaRegistry) -> None:
    """An HA area holding a blind, a motion sensor and a lamp — with
    nothing configured beyond the room itself."""
    from homeassistant.helpers import entity_registry as entity_registry

    area = area_registry.async_create("Attic")
    registry = entity_registry.async_get(hass)
    for domain, uid, devclass in [
        ("cover", "attic-blind", None),
        ("binary_sensor", "attic-motion", "motion"),
        ("light", "attic-lamp", None),
    ]:
        entry = registry.async_get_or_create(
            domain, "demo", uid, suggested_object_id=uid.replace("-", "_")
        )
        registry.async_update_entity(
            entry.entity_id, area_id=area.id, device_class=devclass
        )
    hass.states.async_set("cover.attic_blind", "open")
    hass.states.async_set("binary_sensor.attic_motion", "off")
    hass.states.async_set("light.attic_lamp", "off")


async def test_auto_entities_take_part_without_any_config(
    hass: HomeAssistant, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-75: a room needs no roles and no ticks — whatever HA places
    in the area takes part: auto presence lights the auto lamp, an auto
    cover joins the night rest without ever being switched on."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    on = async_mock_service(hass, "light", "turn_on")
    _seed_attic(hass, area_registry)
    raw = raw_for_test_house()
    raw["areas"]["attic"] = {
        "class": "inhabited",
        "domains": {DOMAIN_LIGHTING: True, DOMAIN_SHADING: True},
    }
    await setup_de(hass, raw)
    coord = coord_of(hass)

    area = coord.config.areas["attic"]
    assert "light.attic_lamp" in area.role("main_light")
    assert "binary_sensor.attic_motion" in area.role("presence")
    assert [w.cover for w in area.all_windows()] == ["cover.attic_blind"]

    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.attic_motion", "on")
    hass.states.async_set(
        "sun.sun", "below_horizon", {"azimuth": 180.0, "elevation": -10.0}
    )
    await coord.force_recompute()
    assert on, "the auto lamp follows the auto presence"
    assert any("cover.attic_blind" in _cover_targets(c) for c in moves), (
        "the auto cover joins the night blackout"
    )
    occupied = hass.states.get("binary_sensor.dynamic_environment_attic_occupied")
    assert occupied is not None and occupied.state == "on"


async def test_facts_are_perceived_wherever_a_sensor_lives(
    hass: HomeAssistant, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-153: perception is unconditional, action is a choice.

    A room that armed only its blinds still perceives everything that
    reports from it: motion becomes occupied, a bare thermometer
    becomes the room temperature, the light level lands on the room's
    fact — dashboards and rules get the whole room. The impostors stay
    out twice over: a motion sensor's self-reported chip temperature
    sits in the settings category, and a thermometer the owner filed
    under “no role” keeps its reading for itself."""
    async_mock_service(hass, "cover", "set_cover_position")
    from homeassistant.helpers import entity_registry as entity_registry
    from homeassistant.helpers.entity import EntityCategory

    area = area_registry.async_create("Garage")
    registry = entity_registry.async_get(hass)
    for domain, uid, devclass, category in [
        ("binary_sensor", "garage-motion", "motion", None),
        ("sensor", "garage-lux", "illuminance", None),
        ("sensor", "garage-temp", "temperature", None),
        ("sensor", "garage-temp-2", "temperature", None),
        ("sensor", "garage-chip-temp", "temperature", EntityCategory.CONFIG),
        ("cover", "garage-blind", None, None),
    ]:
        entry = registry.async_get_or_create(
            domain, "demo", uid, suggested_object_id=uid.replace("-", "_")
        )
        registry.async_update_entity(
            entry.entity_id,
            area_id=area.id,
            device_class=devclass,
            entity_category=category,
        )
    hass.states.async_set("binary_sensor.garage_motion", "on")
    hass.states.async_set("sensor.garage_lux", "220")
    hass.states.async_set("sensor.garage_temp", "19.3")
    hass.states.async_set("sensor.garage_temp_2", "25.0")
    hass.states.async_set("sensor.garage_chip_temp", "44.0")
    hass.states.async_set("cover.garage_blind", "closed", {"current_position": 0})
    raw = raw_for_test_house()
    # presence, illuminance and temperature are consumed by none of
    # what this room switched on — that is the whole point
    raw["areas"]["garage"] = {
        "class": "mixed",
        "domains": {DOMAIN_SHADING: True},
        # “no role” outranks even unconditional perception (D-2026-132
        # carries over: what the owner excluded stays excluded)
        "entities": {"sensor.garage_temp_2": {"role": "none"}},
    }
    await setup_de(hass, raw)
    coord = coord_of(hass)
    garage = coord.areas["garage"]
    await coord.force_recompute()
    assert "binary_sensor.garage_motion" in coord.config.areas["garage"].role(
        "presence"
    ), "presence joins a room no light or task serves"
    assert garage.occupied
    assert garage.lux == 220.0
    assert "sensor.garage_temp" in coord.config.areas["garage"].role("temperature")
    assert "sensor.garage_temp_2" not in coord.config.areas["garage"].role(
        "temperature"
    )
    assert garage.temperature == 19.3, "the chip and the excluded stay out"
    fact = hass.states.get("sensor.dynamic_environment_garage_temperature")
    assert fact is not None and fact.state == "19.3"


async def test_the_valve_out_ranks_the_thermometer(
    hass: HomeAssistant, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-153: where a valve answers for the room, it says the number.

    The thermometer fallback only speaks when no thermostat reports —
    the value the heating ladder throttles by must stay the one the
    valve itself measures, sensors may decorate but not contradict."""
    from homeassistant.helpers import entity_registry as entity_registry

    area = area_registry.async_create("living room")
    registry = entity_registry.async_get(hass)
    entry = registry.async_get_or_create(
        "sensor", "demo", "lr-wall-temp", suggested_object_id="lr_wall_temp"
    )
    registry.async_update_entity(
        entry.entity_id, area_id=area.id, device_class="temperature"
    )
    hass.states.async_set("sensor.lr_wall_temp", "17.0")
    async_mock_service(hass, "climate", "set_temperature")
    await setup_de(hass)
    coord = coord_of(hass)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"temperature": 21.0, "current_temperature": 20.2},
    )
    await coord.force_recompute()
    assert "sensor.lr_wall_temp" in coord.config.areas["living_room"].role(
        "temperature"
    )
    assert coord.areas["living_room"].temperature == 20.2, (
        "the valve the heating answers for outranks the wall's wish"
    )


async def test_opt_out_keeps_the_house_hands_off(
    hass: HomeAssistant, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-75: unchecking an entity is the only switch — the opted-out
    lamp stays dark and the opted-out blind stays out of the blackout."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    on = async_mock_service(hass, "light", "turn_on")
    _seed_attic(hass, area_registry)
    raw = raw_for_test_house()
    raw["areas"]["attic"] = {
        "class": "inhabited",
        "domains": {DOMAIN_LIGHTING: True, DOMAIN_SHADING: True},
        "opt_out": ["cover.attic_blind", "light.attic_lamp"],
    }
    await setup_de(hass, raw)
    coord = coord_of(hass)

    area = coord.config.areas["attic"]
    assert "light.attic_lamp" not in area.role("main_light")
    assert area.all_windows() == []
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.attic_motion", "on")
    hass.states.async_set(
        "sun.sun", "below_horizon", {"azimuth": 180.0, "elevation": -10.0}
    )
    await coord.force_recompute()
    attic_light = [c for c in on if "attic" in str(c.data.get("entity_id"))]
    attic_cover = [c for c in moves if any("attic" in t for t in _cover_targets(c))]
    assert not attic_light and not attic_cover, "opted-out entities stay untouched"


async def test_floor_robot_serves_its_floor(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-76: one robot per floor — the room never names a cleaner,
    the floor does, and the scheduler sends it."""
    with frozen_clock("2026-06-22 10:00:00"):
        from homeassistant.helpers import entity_registry as entity_registry

        start = async_mock_service(hass, "vacuum", "start")
        floor = floor_registry.async_create("Ground")
        area = area_registry.async_create("Cellar", floor_id=floor.floor_id)
        registry = entity_registry.async_get(hass)
        cal = registry.async_get_or_create(
            "calendar", "demo", "cellar-cal", suggested_object_id="cellar_cleaning"
        )
        registry.async_update_entity(cal.entity_id, area_id=area.id)
        hass.states.async_set("vacuum.roomba", "docked")
        raw = {
            "version": 1,
            "global": {"floors": {floor.floor_id: {"cleaner": "vacuum.roomba"}}},
            "areas": {
                "cellar": {
                    "class": "inhabited",
                    "domains": {DOMAIN_TASKS: True},
                    "roles": {"cleaning_calendar": ["calendar.cellar_cleaning"]},
                }
            },
            "graph": {"edges": []},
        }
        await setup_de(hass, raw)
        coord = coord_of(hass)
        assert coord.config.areas["cellar"].role("cleaner") == ["vacuum.roomba"]
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        started = [
            c
            for c in start
            if "vacuum.roomba"
            in (
                c.data["entity_id"]
                if isinstance(c.data.get("entity_id"), list)
                else [c.data.get("entity_id")]
            )
        ]
        assert started, "the floor's robot starts while its calendar is on"


async def test_floorless_rooms_share_the_standard_floor(
    hass: HomeAssistant, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-178: rooms without a floor are a floor of their own.

    Nobody should have to invent a floor just so the robot may serve a
    room — the floorless rooms form the standard floor and share its
    first vacuum exactly like a floor's rooms share theirs."""
    with frozen_clock("2026-06-22 10:00:00"):
        from homeassistant.helpers import entity_registry as entity_registry

        start = async_mock_service(hass, "vacuum", "start")
        attic = area_registry.async_create("Attic")
        study = area_registry.async_create("Study")
        registry = entity_registry.async_get(hass)
        robot = registry.async_get_or_create(
            "vacuum", "demo", "attic-bot", suggested_object_id="roomba"
        )
        registry.async_update_entity(robot.entity_id, area_id=attic.id)
        cal = registry.async_get_or_create(
            "calendar", "demo", "study-cal", suggested_object_id="study_cleaning"
        )
        registry.async_update_entity(cal.entity_id, area_id=study.id)
        hass.states.async_set("vacuum.roomba", "docked")
        raw = {
            "version": 1,
            "global": {},
            "areas": {
                # the robot lives in the attic, the booking in the
                # study — both floorless, one standard floor
                "attic": {
                    "class": "inhabited",
                    "domains": {DOMAIN_TASKS: True},
                    "bounds": {"dirt_max": 0.0},
                },
                "study": {
                    "class": "inhabited",
                    "domains": {DOMAIN_TASKS: True},
                    "roles": {"cleaning_calendar": ["calendar.study_cleaning"]},
                },
            },
            "graph": {"edges": []},
        }
        await setup_de(hass, raw)
        coord = coord_of(hass)
        assert coord.config.areas["attic"].role("cleaner") == ["vacuum.roomba"]
        assert coord.config.areas["study"].role("cleaner") == ["vacuum.roomba"], (
            "a floorless room gets the standard floor's robot"
        )
        hass.states.async_set("calendar.study_cleaning", "on")
        await coord.force_recompute()
        assert start, "the standard floor's robot rides for its floorless room"


async def test_a_localised_progress_speaker_is_understood(
    hass: HomeAssistant,
) -> None:
    """D-2026-140: the robot's percentage is found by its registry key.

    A live Roborock names its progress in the household's language
    (\"Reinigungsfortschritt\") — a name is no handle, the translation
    key is: a sensor the user cannot even find under its English name
    still speaks to the scheduler."""
    from homeassistant.helpers import device_registry as device_registry
    from homeassistant.helpers import entity_registry as entity_registry

    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    hub = MockConfigEntry(domain="test", data={})
    hub.add_to_hass(hass)
    device = device_registry.async_get(hass).async_get_or_create(
        config_entry_id=hub.entry_id, identifiers={("test", "loc-bot")}
    )
    registry = entity_registry.async_get(hass)
    registry.async_get_or_create(
        "vacuum",
        "demo",
        "loc-bot",
        suggested_object_id="cleaner",
        device_id=device.id,
    )
    registry.async_get_or_create(
        "sensor",
        "demo",
        "loc-percent",
        suggested_object_id="cleaner_clean_percent",
        device_id=device.id,
        translation_key="clean_percent",
    )
    await setup_de(hass, raw_for_test_house())
    coord = coord_of(hass)
    tasks = next(c for c in coord.controllers if c.domain == "tasks")
    hass.states.async_set("vacuum.cleaner", "cleaning")
    hass.states.async_set(
        "sensor.cleaner_clean_percent", "73", {"unit_of_measurement": "%"}
    )
    assert tasks._progress_for("vacuum.cleaner") == 73


# ------------------------------------------------ cleaning attempts (D-2026-94)


#: a second booked room for the multi-room attempt tests (D-2026-114) —
#: booked by its own calendar, no announcements, same floor as the cellar
_STUDY = {
    "class": "inhabited",
    "domains": {DOMAIN_TASKS: True},
    "roles": {"cleaning_calendar": ["calendar.study_cleaning"]},
}


def _raw_cellar_floor(
    floor_id: str,
    cellar: dict | None = None,
    edges: list | None = None,
    rooms: dict | None = None,
    **floor_settings,
) -> dict:
    """A one-room-on-a-floor house to exercise the attempt machinery:
    the cellar is booked, empty, and nothing but the floor steers it.
    *cellar* adds raw per-area settings (the announcement of D-2026-94);
    *edges* wires the cellar to a bare hall through graph doors
    (D-2026-95) — with edges given, the hall joins as a transit area;
    *rooms* adds further raw areas (D-2026-96)."""
    areas = {
        "cellar": {
            "class": "inhabited",
            "domains": {DOMAIN_TASKS: True, DOMAIN_NOTIFICATIONS: True},
            "roles": {
                "cleaning_calendar": ["calendar.cellar_cleaning"],
                "push_target": ["notify.cellar_phone"],
            },
            **(cellar or {}),
        }
    }
    if edges is not None:
        areas["hall"] = {"class": "transit"}
    if rooms:
        areas.update(rooms)
    # this fixture exercises the attempt machinery, not the dirt trigger
    # (D-2026-177) — rooms that were never cleaned would read full dirt
    for area in areas.values():
        area.setdefault("bounds", {})["dirt_max"] = 0.0
    settings = {"ready_min": 0, **floor_settings}  # D-2026-127 has its own test
    return {
        "version": 1,
        "global": {"floors": {floor_id: {"cleaner": "vacuum.roomba", **settings}}},
        "areas": areas,
        "graph": {"edges": edges or []},
    }


_STUDY = {
    "class": "inhabited",
    "domains": {DOMAIN_TASKS: True, DOMAIN_NOTIFICATIONS: True},
    "roles": {"cleaning_calendar": ["calendar.study_cleaning"]},
}


async def test_failed_attempt_retries_past_the_day_mark(hass: HomeAssistant) -> None:
    """D-2026-94: an attempt where the robot never got cleaning comes back
    after the floor's delay — day mark notwithstanding — and a run that
    cleaned closes the cycle."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    start = async_mock_service(hass, "vacuum", "start")
    push = async_mock_service(hass, "notify", "mobile_app_rene")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(hass)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("calendar.lr_cleaning", "on")
        await coord.force_recompute()
        assert start, "attempt 1 goes out"
        start.clear()
        push.clear()

        # the robot never leaves the dock — START_GRACE passes, failed attempt
        clock.tick(timedelta(minutes=11))
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert not start, "the failed attempt is not re-sent immediately"
        tasks = coord._controller_for("tasks")
        assert tasks.next_attempt_for("living_room") is not None
        assert not push, "a failed attempt sends nothing on its own (D-2026-95)"
        assert (
            hass.states.get("sensor.dynamic_environment_living_room_next_attempt").state
            == "2026-06-22T10:26:00+00:00"
        ), "the retry is visible on the sensors"

        # the next attempt passes the day mark — the room is booked, and dirty
        start.clear()
        clock.tick(timedelta(minutes=15))
        await coord.force_recompute()
        assert start, "the retry goes out despite the day mark"

        # and this time it cleans: the cycle closes
        hass.states.async_set("vacuum.cleaner", "cleaning")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        await coord.force_recompute()  # still cleaning — a real span (D-2026-98)
        hass.states.async_set("vacuum.cleaner", "docked")
        await coord.force_recompute()
        # the honest end waits out the dock chore (D-2026-189)
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()
        assert tasks.next_attempt_for("living_room") is None
        assert (
            hass.states.get("sensor.dynamic_environment_living_room_last_clean").state
            == "2026-06-22T10:34:00+00:00"
        ), "the run stamps the room — earned dispatch and honest end (D-2026-85)"
        start.clear()
        clock.tick(timedelta(minutes=30))
        await coord.force_recompute()
        assert not start, "a cleaned room rests until tomorrow's booking"


async def test_cleaning_attempts_are_capped_and_given_up(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-94: the floor's attempts count per booking — then the room
    is given up on until the next calendar event."""
    start = async_mock_service(hass, "vacuum", "start")
    push = async_mock_service(hass, "notify", "cellar_phone")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(hass, _raw_cellar_floor(floor.floor_id, retry_min=2, attempts=2))
        coord = coord_of(hass)
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        assert start, "the booked room gets its first attempt"
        start.clear()

        # attempt 1 never cleans (START_GRACE), retries after 2 minutes
        clock.tick(timedelta(minutes=11))
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert not start, "the failed attempt waits for its retry"
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        assert start, "the second attempt goes out"
        start.clear()

        # attempt 2 fails as well — that was the last one the floor allows
        clock.tick(timedelta(minutes=11))
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert not start, "attempts are used up"
        tasks = coord._controller_for("tasks")
        assert tasks.next_attempt_for("cellar") is None
        assert not push, (
            "giving up stays quiet — the robot only ever sends "
            "the room's own texts (D-2026-95)"
        )

        # the calendar still shows its event — and still nothing happens today
        clock.tick(timedelta(hours=1))
        await coord.force_recompute()
        assert not start, "a given-up booking waits for its next event"

        # tomorrow's booking starts a fresh cycle
        clock.tick(timedelta(days=1))
        await coord.force_recompute()
        assert start, "the next booking gets fresh attempts"


async def test_run_that_never_reached_its_target_owes_a_retry(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-98: a robot that gives up on an unreachable target drives
    home silently — Roborock says "target unreachable" in its app only.
    The state machine reads that drive-by as finished, so the scheduler
    trusts the span of real cleaning instead."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(hass, _raw_cellar_floor(floor.floor_id, retry_min=2, attempts=2))
        coord = coord_of(hass)
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        assert start, "the booked room gets its attempt"
        tasks = coord._controller_for("tasks")

        # the robot drives off, never gets there, comes straight back —
        # one minute of driving that the state machine cannot tell from
        # a finished clean
        hass.states.async_set("vacuum.roomba", "cleaning")
        clock.tick(timedelta(seconds=60))
        await coord.force_recompute()
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        # the landing must be held through the chore (D-2026-189)
        clock.tick(timedelta(seconds=90))
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert tasks._runs == {}, "the run is over either way"
        assert tasks.next_attempt_for("cellar") is not None, (
            "the drive-by burned an attempt — a retry is owed (D-2026-94)"
        )
        assert (
            hass.states.get("sensor.dynamic_environment_cellar_next_attempt").state
            != "unknown"
        ), "the household sees when it tries again"
        assert (
            hass.states.get(
                "binary_sensor.dynamic_environment_cellar_clean_failed"
            ).state
            == "off"
        ), "with a retry pending the booking is not yet unresolved (D-2026-96)"

        # attempt 2 gives up the same way — that was the floor's last one
        start.clear()
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        assert start, "the retry goes out while the booking lives"
        hass.states.async_set("vacuum.roomba", "cleaning")
        clock.tick(timedelta(seconds=45))
        await coord.force_recompute()
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        # the landing must be held through the chore (D-2026-189)
        clock.tick(timedelta(seconds=90))
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert tasks.next_attempt_for("cellar") is None, "attempts are used up"
        assert (
            hass.states.get(
                "binary_sensor.dynamic_environment_cellar_clean_failed"
            ).state
            == "on"
        ), "the unresolved booking marks the room (D-2026-96)"

        # tomorrow's booking: a robot that really cleans ends cleanly
        start.clear()
        clock.tick(timedelta(days=1))
        await coord.force_recompute()
        assert start, "the next booking gets a fresh cycle"
        hass.states.async_set("vacuum.roomba", "cleaning")
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()  # still cleaning — a real span shows
        hass.states.async_set("vacuum.roomba", "docked")
        clock.tick(timedelta(minutes=25))
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert tasks.next_attempt_for("cellar") is None, "a clean owes nothing"
        assert (
            hass.states.get(
                "binary_sensor.dynamic_environment_cellar_clean_failed"
            ).state
            == "off"
        ), "the dispatch cleared the mark; the clean keeps it clear (D-2026-96)"


async def test_failed_whole_house_pass_gives_the_other_rooms_their_turn(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-114: a whole-house pass marks every room it sweeps along
    the way — when the pass fails, the rooms it never cleaned get that
    mark, and their turn, back: the next booked room drives out at once
    instead of standing by while the first room's retry sleeps."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(
                floor.floor_id, retry_min=30, attempts=3, rooms={"study": _STUDY}
            ),
        )
        coord = coord_of(hass)
        hass.states.async_set("calendar.cellar_cleaning", "on")
        hass.states.async_set("calendar.study_cleaning", "on")
        await coord.force_recompute()
        assert start, "the first booked room gets the pass"
        tasks = coord._controller_for("tasks")
        start.clear()

        # the pass drives off, reaches nothing and comes straight back —
        # its day mark, stamped at dispatch, had covered both rooms
        hass.states.async_set("vacuum.roomba", "cleaning")
        clock.tick(timedelta(seconds=60))
        await coord.force_recompute()
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        # the landing must be held through the chore (D-2026-189)
        clock.tick(timedelta(seconds=90))
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert tasks.next_attempt_for("cellar") is not None, (
            "the tried room owes itself a retry"
        )
        assert start and set(tasks._runs) == {"study"}, (
            "the room that was never cleaned takes the free lane now — "
            "not at 10:31, when the other room's retry wakes"
        )


async def test_blocked_preparation_frees_the_lane_for_the_next_room(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-114: a booked room whose way shuts during its preparation
    delays its own dispatch — the household is asked, the attempt
    stands — but a free robot must not stand idle: the next booked room
    is served while the shut one waits."""
    start = async_mock_service(hass, "vacuum", "start")
    push = async_mock_service(hass, "notify", "cellar_phone")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    door = "binary_sensor.door_cellar_hall"
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(
                floor.floor_id,
                cellar={
                    "prep_message": "Robot into {room}, please clear the way",
                    "prep_lead_min": 5,
                    "blocked_message": "Robot stands before {room} — open the door",
                },
                edges=[{"sensor": door, "between": ["cellar", "hall"]}],
                rooms={"study": _STUDY},
            ),
        )
        coord = coord_of(hass)
        hass.states.async_set(door, "open")
        hass.states.async_set("calendar.cellar_cleaning", "on")
        hass.states.async_set("calendar.study_cleaning", "on")
        await coord.force_recompute()
        tasks = coord._controller_for("tasks")
        assert "cellar" in tasks._preparations, "the ask opened the lead"
        assert not start, "the robot waits the lead out for its room"

        # the way shuts during the lead — the cellar's own dispatch is
        # delayed and the household asked...
        hass.states.async_set(door, "closed")
        await coord.force_recompute()
        await hass.async_block_till_done()
        asks = [c for c in push if "open the door" in str(c.data)]
        assert len(asks) == 1, "the shut room still asks its household (D-2026-95)"
        # ...but the lane goes free: the study's booking is served now
        assert start and set(tasks._runs) == {"study"}, (
            "a room that waits must not hold the robot for every other"
        )
        assert "cellar" in tasks._preparations, "the preparation stands"
        clock.tick(timedelta(minutes=4))
        await coord.force_recompute()
        asks = [c for c in push if "open the door" in str(c.data)]
        assert len(asks) == 1, "and it asks once per episode while the study runs"


async def test_a_closed_window_ends_the_attempt_cycle_quietly(
    hass: HomeAssistant,
) -> None:
    """D-2026-184 (amends D-2026-172): a retry is a start, and a start
    belongs inside the window. When the window closes with a retry
    pending, the attempt cycle ends — quietly, in the diagnostics alone
    — and only the next event, or a journey the room can ride, serves
    the room again."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    start = async_mock_service(hass, "vacuum", "start")
    async_mock_service(hass, "vacuum", "return_to_base")
    push = async_mock_service(hass, "notify", "mobile_app_rene")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(hass)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("calendar.lr_cleaning", "on")
        await coord.force_recompute()
        assert start, "attempt 1"
        clock.tick(timedelta(minutes=11))
        await coord.force_recompute()
        await hass.async_block_till_done()
        tasks = coord._controller_for("tasks")
        assert tasks.next_attempt_for("living_room") is not None

        # the booking window closes with the retry still owed — the
        # cycle ends with it (D-2026-184), quietly
        hass.states.async_set("calendar.lr_cleaning", "off")
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert tasks.next_attempt_for("living_room") is None, (
            "a retry is a start — the closed window ends its cycle"
        )
        assert not push, "an ended cycle is bookkeeping, not news (D-2026-95)"

        # the due retry time passes — nothing goes out past the window
        start.clear()
        clock.tick(timedelta(minutes=15))
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert not start, "past its window the room starts nothing alone"

        # night rest keeps the robot home too (D-2026-172 stays law)
        start.clear()
        clock.tick(timedelta(hours=12, minutes=9))
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert not start, "from the night's rest there is no autonomous way out"
        assert not push, "an unservable day ends in the diagnostics alone"

        # tomorrow's event is a fresh booking: fresh attempts
        start.clear()
        hass.states.async_set("calendar.lr_cleaning", "on")
        clock.tick(timedelta(days=1, hours=10))
        await coord.force_recompute()
        assert start, "tomorrow's event sends the robot again"
        assert tasks._attempts_for("living_room") == 1, "attempt 1, not attempt 2"


async def test_a_closed_window_starts_nothing_anymore(
    hass: HomeAssistant,
) -> None:
    """D-2026-184: the window bounds the start to its final second.

    The room spent its whole event occupied and the calendar closed
    over it uncleaned — the gates turn green again afterwards, yet
    the room never begins a journey on its own: the window's last
    second was its last. Its dirt stays; only a journey that happens
    anyway may still take it along."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    start = async_mock_service(hass, "vacuum", "start")
    with frozen_clock("2026-06-22 10:00:00"):
        await setup_de(hass)
        coord = coord_of(hass)
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("binary_sensor.presence_lr", "on")
        hass.states.async_set("calendar.lr_cleaning", "on")
        await coord.force_recompute()
        assert not start, "the booked room waits its people out"
        # the event closes with the room uncleaned — the day lets go
        hass.states.async_set("calendar.lr_cleaning", "off")
        await coord.force_recompute()
        assert not start, "while it is occupied nothing may start"
        # the people leave — the window stays the boundary all the same
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()
        assert not start, "past its closing the room starts nothing alone"
        assert coord.areas["living_room"].dirt == 100, (
            "its dirt waits for a journey it can ride"
        )


async def test_a_late_room_rides_the_next_journey(hass: HomeAssistant) -> None:
    """D-2026-184: a room whose window passed unserved rides along.

    The living room's event closed while it stood occupied; when the
    kitchen's own booked journey goes out later, the robot takes the
    living room with it — riding was never bound by a window. Alone
    the closed room would sit; aboard, it is swept in the journey the
    house pays for anyway."""
    from homeassistant.helpers import entity_registry as entity_registry
    from sample_config import raw_for_test_house

    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    clean_area = async_mock_service(hass, "vacuum", "clean_area")
    raw = raw_for_test_house()
    kitchen = raw["areas"]["kitchen"]
    kitchen["domains"][DOMAIN_TASKS] = True
    kitchen["membership"] += ["vacuum.cleaner", "calendar.kueche_reinigung"]
    kitchen["roles"]["cleaner"] = ["vacuum.cleaner"]
    kitchen["roles"]["cleaning_calendar"] = ["calendar.kueche_reinigung"]
    with frozen_clock("2026-06-22 10:00:00"):
        registry = entity_registry.async_get(hass)
        registry.async_get_or_create(
            "vacuum", "demo", "cleaner", suggested_object_id="cleaner"
        )
        registry.async_update_entity_options(
            "vacuum.cleaner",
            "vacuum",
            {"area_mapping": {"kitchen": ["zone_k"], "living_room": ["zone_lr"]}},
        )
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.door_hallway_kitchen", "on")
        hass.states.async_set("binary_sensor.door_hallway_lr", "on")
        # the living room is booked — and occupied while the event runs
        hass.states.async_set("binary_sensor.presence_lr", "on")
        hass.states.async_set("calendar.lr_cleaning", "on")
        await coord.force_recompute()
        assert not clean_area, "the occupied booking waits"

        # the window closes over it uncleaned; then the people leave
        hass.states.async_set("calendar.lr_cleaning", "off")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()
        assert not clean_area, "a closed window starts nothing alone"

        # the kitchen's own booking opens — and its journey takes the
        # late living room aboard (D-2026-184)
        hass.states.async_set("calendar.kueche_reinigung", "on")
        await coord.force_recompute()
        assert clean_area, "the booked kitchen travels — and carries"
        assert len(clean_area) == 1, "one journey, both rooms aboard"
        order = [a for call in clean_area for a in call.data["cleaning_area_id"]]
        assert set(order) == {"kitchen", "living_room"}


async def test_dirt_past_the_maximum_starts_past_the_window(
    hass: HomeAssistant,
) -> None:
    """D-2026-184 keeps the maximum its word: dirt past ``dirt_max``
    orders a journey of its own even while no window stands open —
    the appointment permits a clean, the dirt commands one
    (D-2026-177; the window only ever bounded starts)."""
    from sample_config import raw_for_test_house

    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    start = async_mock_service(hass, "vacuum", "start")
    raw = raw_for_test_house()
    raw["areas"]["living_room"]["bounds"]["dirt_max"] = 40.0
    with frozen_clock("2026-06-22 10:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("binary_sensor.door_hallway_lr", "on")
        hass.states.async_set("calendar.lr_cleaning", "off")
        await coord.force_recompute()
        assert start, "dirt past the maximum sends without any window"


async def test_night_rest_keeps_the_robot_at_home(hass: HomeAssistant) -> None:
    """D-2026-172: from the night's rest there is no autonomous start —
    not even while a calendar stands open. The hand may still send."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    start = async_mock_service(hass, "vacuum", "start")
    with frozen_clock("2026-06-22 23:00:00"):
        await setup_de(hass)
        coord = coord_of(hass)
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("calendar.lr_cleaning", "on")
        await coord.force_recompute()
        assert not start, "night rest — the robot rests (D-2026-172)"


async def test_prep_lead_asks_before_sending(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-94: a room with an announcement of its own sends it first,
    {room} filled in, and the robot only when the lead has passed — one
    message per attempt."""
    start = async_mock_service(hass, "vacuum", "start")
    push = async_mock_service(hass, "notify", "cellar_phone")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(
                floor.floor_id,
                cellar={
                    "prep_message": "Robot into {room}, please clear the way",
                    "prep_lead_min": 5,
                },
            ),
        )
        coord = coord_of(hass)
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        assert not start, "the robot waits out the lead"
        assert any(
            "Robot into Cellar, please clear the way" in str(c.data) for c in push
        ), "the room's own message, {room} naming the room"

        clock.tick(timedelta(minutes=4))
        await coord.force_recompute()
        assert not start, "not yet"
        assert len(push) == 1, "waiting does not re-notify"

        clock.tick(timedelta(minutes=1, seconds=1))
        await coord.force_recompute()
        assert start, "the robot leaves when the lead has passed"
        assert len(push) == 1, "one message per attempt"


async def test_room_without_announcement_leaves_silently(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-94: no message configured means no message — the robot
    leaves at once without asking, and nothing else ever announces
    itself either (D-2026-95)."""
    start = async_mock_service(hass, "vacuum", "start")
    push = async_mock_service(hass, "notify", "cellar_phone")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00"):
        await setup_de(hass, _raw_cellar_floor(floor.floor_id))
        coord = coord_of(hass)
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        assert start, "the booked room is cleaned without a word"
        assert not push, "nothing was announced"


async def test_shut_door_keeps_the_robot_home_and_asks_once(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-95: a booked room behind a shut door is never driven into
    — the room's own blocked text is asked once per episode, and the
    robot goes when the way frees itself while the booking is on."""
    start = async_mock_service(hass, "vacuum", "start")
    push = async_mock_service(hass, "notify", "cellar_phone")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    door = "binary_sensor.door_cellar_hall"
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(
                floor.floor_id,
                cellar={
                    "blocked_message": "Robot stands before {room} — open the door"
                },
                edges=[{"sensor": door, "between": ["cellar", "hall"]}],
            ),
        )
        coord = coord_of(hass)
        hass.states.async_set(door, "closed")
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert not start, "the robot never drives into a shut door"
        asks = [c for c in push if "open the door" in str(c.data)]
        assert len(asks) == 1, "the room's own ask, once"
        assert "Robot stands before Cellar" in str(asks[0].data), "{room} filled in"

        # waiting does not spam
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()
        asks = [c for c in push if "open the door" in str(c.data)]
        assert len(asks) == 1, "one ask per waiting episode"

        # the way opens while the booking is on — it goes
        hass.states.async_set(door, "open")
        await coord.force_recompute()
        assert start, "the robot goes when the way frees itself"


async def test_a_booking_that_never_got_in_passes_quietly(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-95: a room without a blocked text waits in silence — the
    child in the well needs no announcement. And since no attempt was
    ever spent, the next event starts with the room's very first one."""
    start = async_mock_service(hass, "vacuum", "start")
    push = async_mock_service(hass, "notify", "cellar_phone")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    door = "binary_sensor.door_cellar_hall"
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(
                floor.floor_id,
                edges=[{"sensor": door, "between": ["cellar", "hall"]}],
            ),
        )
        coord = coord_of(hass)
        hass.states.async_set(door, "closed")
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert not start, "the robot waits"
        assert not push, "without a blocked text nothing is ever announced"

        # the booking passes while the door stays shut — still silence
        hass.states.async_set("calendar.cellar_cleaning", "off")
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert not push, "a passed booking sends nothing on its own"

        # the next event is a fresh booking — the day mark was never
        # earned, so the robot goes the moment the way is free
        clock.tick(timedelta(days=1))
        hass.states.async_set("calendar.cellar_cleaning", "on")
        hass.states.async_set(door, "open")
        await coord.force_recompute()
        assert start, "tomorrow's booking sends the robot"
        assert not push


async def test_dashboard_dispatches_keep_their_order(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-96: schedule_clean queues rooms in the order they were
    sent — ahead of the calendar's bookings. D-2026-146 adds: a room
    the plan already holds — driving or queued — is never planned
    twice; naming it again changes nothing."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(hass, _raw_cellar_floor(floor.floor_id, rooms={"study": _STUDY}))
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")
        # the calendar books the cellar, the dashboard sends the study
        # — the hand goes first
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["study"]}, blocking=True
        )
        assert start, "the hand-sent room leaves at once"
        assert tasks._runs.get("study"), "the study runs"
        assert not tasks._runs.get("cellar"), "the booked room waits its turn"

        # the robot is out and a room whose run is driving is not
        # planned a second time — while a fresh name queues, and a
        # second press of a queued room neither doubles nor reorders it
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["study"]}, blocking=True
        )
        assert not tasks._forced, "the driving room already IS the plan (D-2026-146)"
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar"]}, blocking=True
        )
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar"]}, blocking=True
        )
        assert list(tasks._forced) == ["cellar"], "a queued room is not doubled"

        # the study's run ends — the queued cellar takes the lane
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        # the landing is held through the dock chore (D-2026-189)
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        assert tasks._runs.get("cellar"), "the queue drives on"
        assert not tasks._runs.get("study")


async def test_dashboard_stop_hands_the_lane_to_the_next_room(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-96: unschedule_clean sends the robot home, and the queued
    room takes over as soon as it is back."""
    start = async_mock_service(hass, "vacuum", "start")
    returning = async_mock_service(hass, "vacuum", "return_to_base")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00"):
        await setup_de(hass, _raw_cellar_floor(floor.floor_id, rooms={"study": _STUDY}))
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar"]}, blocking=True
        )
        assert start, "cellar runs"
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["study"]}, blocking=True
        )
        assert list(tasks._forced) == ["study"], "study waits in the queue"

        await hass.services.async_call(DOMAIN, "unschedule_clean", {}, blocking=True)
        assert returning, "the robot is sent home"
        assert not tasks._runs.get("cellar"), "its run is ended"
        # the robot is physically back — the queued room goes
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        assert tasks._runs.get("study"), "the queued room took over"


async def test_schedule_clean_runs_several_rooms_in_one_call(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-97: one schedule_clean call may name several rooms — they
    queue in the order given, and the queue sensor shows that order."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(hass, _raw_cellar_floor(floor.floor_id, rooms={"study": _STUDY}))
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")
        queue = hass.states.get("sensor.dynamic_environment_cleaning_queue")
        assert queue.state == "idle", "nothing planned, nothing queued"

        await hass.services.async_call(
            DOMAIN,
            "schedule_clean",
            {"area_id": ["study", "cellar"]},
            blocking=True,
        )
        assert start, "the first named room leaves at once"
        queue = hass.states.get("sensor.dynamic_environment_cleaning_queue")
        assert queue.state == "Study → Cellar", "the plan reads in order"
        assert [z["state"] for z in queue.attributes["queue"]] == [
            "running",
            "queued",
        ]

        # the study's pass ends — the cellar takes the lane, the plan shrinks
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        # the landing waits out the dock chore (D-2026-189)
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        assert tasks._runs.get("cellar"), "the second named room runs next"
        queue = hass.states.get("sensor.dynamic_environment_cleaning_queue")
        assert queue.state == "Cellar"

        # and when it is through, the plan is empty again
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        # the last landing waits out its chore too (D-2026-189)
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        queue = hass.states.get("sensor.dynamic_environment_cleaning_queue")
        assert queue.state == "idle"
        assert tasks._runs == {}


async def test_unschedule_clean_removes_and_aborts(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-97: unschedule_clean takes a named room off the plan and
    stops a running one; without the field it only stops the run and
    the queue keeps its rooms."""
    start = async_mock_service(hass, "vacuum", "start")
    returning = async_mock_service(hass, "vacuum", "return_to_base")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00"):
        await setup_de(hass, _raw_cellar_floor(floor.floor_id, rooms={"study": _STUDY}))
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")
        await hass.services.async_call(
            DOMAIN,
            "schedule_clean",
            {"area_id": ["cellar", "study"]},
            blocking=True,
        )
        assert start, "cellar runs"
        assert "study" in tasks._forced, "study waits behind it"
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()

        # just the queued room drops — the run stays untouched
        await hass.services.async_call(
            DOMAIN, "unschedule_clean", {"area_id": ["study"]}, blocking=True
        )
        assert "study" not in tasks._forced, "off the queue"
        assert not returning, "the run is nobody's business here"
        assert tasks._runs.get("cellar")

        # without the field only the run stops — the queue keeps its rooms
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["study"]}, blocking=True
        )
        await hass.services.async_call(DOMAIN, "unschedule_clean", {}, blocking=True)
        assert returning, "the running robot is sent home"
        assert tasks._runs == {} and "study" in tasks._forced, "queue stays"
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        assert tasks._runs.get("study"), "the kept room takes over"
        queue = hass.states.get("sensor.dynamic_environment_cleaning_queue")
        assert queue.state == "Study"


async def test_pause_clean_holds_the_run_and_shows_paused(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-97: a paused run waits instead of ending — the lane stays
    taken, the run's clocks stand still, the sensors say ``paused`` —
    and resume_clean sends the robot on again."""
    start = async_mock_service(hass, "vacuum", "start")
    pause = async_mock_service(hass, "vacuum", "pause")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    cleaning = "sensor.dynamic_environment_cellar_cleaning"
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(hass, _raw_cellar_floor(floor.floor_id))
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar"]}, blocking=True
        )
        assert start, "cellar runs"
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        assert hass.states.get(cleaning).state == "cleaning"

        await hass.services.async_call(DOMAIN, "pause_clean", {}, blocking=True)
        assert pause, "the robot is told to pause"
        hass.states.async_set("vacuum.roomba", "paused")
        await coord.force_recompute()
        assert tasks._runs.get("cellar"), "a pause holds the run, it does not end it"
        assert hass.states.get(cleaning).state == "paused"
        queue = hass.states.get("sensor.dynamic_environment_cleaning_queue")
        assert [z["state"] for z in queue.attributes["queue"]] == ["paused"]

        # the clocks stand still: past the runtime cap the run waits on
        clock.tick(timedelta(hours=3))
        start.clear()
        await coord.force_recompute()
        assert tasks._runs.get("cellar"), "pause time is not run time"
        assert not start, "the paused robot is not sent out a second time"

        # resume — the same run continues where it stood
        start.clear()
        await hass.services.async_call(DOMAIN, "resume_clean", {}, blocking=True)
        assert start, "the robot is sent on"
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        assert hass.states.get(cleaning).state == "cleaning"

        # docking ends it like any normal run — once the chore is over
        # (D-2026-189)
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        assert tasks._runs == {}
        assert hass.states.get(cleaning).state == "idle"


async def test_clean_failed_sensor_marks_an_unfinished_booking(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-96: exhausted attempts light the room's problem sensor —
    without a message (D-2026-95) — and the next dispatch clears it."""
    start = async_mock_service(hass, "vacuum", "start")
    push = async_mock_service(hass, "notify", "cellar_phone")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    failed = "binary_sensor.dynamic_environment_cellar_clean_failed"
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(hass, _raw_cellar_floor(floor.floor_id, attempts=1))
        coord = coord_of(hass)
        assert hass.states.get(failed).state == "off"
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        assert start, "the booked room gets its one attempt"

        # the robot never leaves — one attempt allowed, booking done
        clock.tick(timedelta(minutes=11))
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert hass.states.get(failed).state == "on", "the sensor remembers"
        assert not push, "and no message comes with it (D-2026-95)"

        # the next booking clears the mark as soon as it dispatches
        hass.states.async_set("calendar.cellar_cleaning", "off")
        await coord.force_recompute()
        hass.states.async_set("calendar.cellar_cleaning", "on")
        start.clear()
        clock.tick(timedelta(days=1))
        await coord.force_recompute()
        assert start, "a fresh attempt on the new booking"
        assert hass.states.get(failed).state == "off"


async def test_floor_robot_outranks_the_legacy_room_role(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-94: the robot belongs to the floor — a per-room ``cleaner``
    role from pre-floor configs is only the fallback when the floor (or
    the missing one) resolves nothing else. Every other tasks test in
    this file proves the fallback by running on it."""
    with frozen_clock("2026-06-22 10:00:00"):
        async_mock_service(hass, "light", "turn_on")
        async_mock_service(hass, "light", "turn_off")
        start = async_mock_service(hass, "vacuum", "start")
        floor = floor_registry.async_create("Up")
        area = area_registry.async_create("Living Room", floor_id=floor.floor_id)
        assert area.id == "living_room"
        raw = raw_for_test_house()
        raw["global"]["floors"] = {floor.floor_id: {"cleaner": "vacuum.floor_bot"}}
        hass.states.async_set("vacuum.floor_bot", "docked")
        await setup_de(hass, raw)
        coord = coord_of(hass)
        assert coord.config.areas["living_room"].role("cleaner") == [
            "vacuum.floor_bot"
        ], "the leftover room role leaves the role view to the floor robot"
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("calendar.lr_cleaning", "on")
        await coord.force_recompute()
        assert start, "the booked room is cleaned"
        sent = start[0].data["entity_id"]
        assert "vacuum.floor_bot" in (sent if isinstance(sent, list) else [sent])


async def test_global_zones_follow_their_rooms(hass: HomeAssistant) -> None:
    """D-2026-74: zones are defined once for the house; a room sees a zone
    as soon as the zone says the room belongs to it — its presence sensors
    drive occupancy, its lamps carry type and zone in the entity settings."""
    on = async_mock_service(hass, "light", "turn_on")
    raw = raw_for_test_house()
    raw["global"]["zones"] = {
        "sofa": {
            "presence": ["binary_sensor.zone_sofa"],
            "rooms": ["living_room"],
            "sleep": False,
        }
    }
    raw["areas"]["living_room"]["entities"] = {
        "light.lr_floor_lamp": {"light_type": "main", "zone": "sofa"},
    }
    await setup_de(hass, raw)
    coord = coord_of(hass)
    zone = coord.config.areas["living_room"].zones["sofa"]
    assert [light.entity for light in zone.lights] == ["light.lr_floor_lamp"]
    assert zone.lights[0].type == "main"
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.zone_sofa", "on")
    await coord.force_recompute()
    occupied = hass.states.get("binary_sensor.dynamic_environment_living_room_occupied")
    assert occupied.state == "on", "the zone's presence sensor counts"
    assert on


# -------------------------------------- room scenes & condition stacks (D-2026-111)


async def test_room_mode_scripts_fire_when_the_room_enters(
    hass: HomeAssistant,
) -> None:
    """D-2026-111: a room may override the house mode — its own scripts
    fire when *the room* enters a mode, even while the house never does."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    nightlight = async_mock_service(hass, "scene", "kids_night")
    raw = raw_for_test_house()
    raw["areas"]["living_room"]["mode_scripts"] = [
        {"mode": "Sleep", "entity": "scene.kids_night"}
    ]
    hass.states.async_set("person.rene", "home")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    await coord.force_recompute()
    assert nightlight == []  # the boot baseline never fires scripts

    # the room picks Sleep on its own — the house stays Auto
    coord.async_set_select("living_room", "Sleep")
    await coord.force_recompute()
    await hass.async_block_till_done()
    assert coord.areas["living_room"].mode == "Sleep"
    assert coord.house.mode == "Auto"
    assert len(nightlight) == 1

    await coord.force_recompute()
    assert len(nightlight) == 1  # staying in Sleep does not re-run

    # leaving and re-entering fires once again
    coord.async_set_select("living_room", "Auto")
    await coord.force_recompute()
    coord.async_set_select("living_room", "Sleep")
    await coord.force_recompute()
    await hass.async_block_till_done()
    assert len(nightlight) == 2


async def test_mode_scripts_are_told_where_the_mode_was_entered(
    hass: HomeAssistant,
    area_registry: ar.AreaRegistry,
) -> None:
    """D-2026-111: a script reads the mode and its origin as call data —
    one script may serve the house and every room and still know whose
    night it is lighting. Scenes take no data and stay called bare."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    goodnight = async_mock_service(hass, "script", "goodnight")
    area_registry.async_create("Living Room")
    raw = raw_for_test_house()
    raw["global"]["mode_scripts"] = [{"mode": "Sleep", "entity": "script.goodnight"}]
    raw["areas"]["living_room"]["mode_scripts"] = [
        {"mode": "Sleep", "entity": "script.goodnight"}
    ]
    hass.states.async_set("person.rene", "home")
    await setup_de(hass, raw)
    coord = coord_of(hass)

    coord.async_set_select(None, "Sleep")
    coord.async_set_select("living_room", "Sleep")
    await coord.force_recompute()
    await hass.async_block_till_done()
    assert len(goodnight) == 2
    house, room = goodnight
    assert house.data == {"mode": "Sleep", "area_id": "", "area_name": "house"}
    assert room.data["mode"] == "Sleep"
    assert room.data["area_id"] == "living_room"
    assert room.data["area_name"] == "Living Room"


async def test_room_night_gate_defers_the_rooms_night(hass: HomeAssistant) -> None:
    """D-2026-111: lying in bed is not sleeping yet — the room's own gate
    holds its night rest, so every night_rest trigger waits with it."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    raw = raw_for_test_house()
    raw["areas"]["kitchen"]["sleep_gate"] = [
        {"entity": "media_player.living_room", "is": "playing"}
    ]
    hass.states.async_set("person.rene", "home")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    coord.async_set_select("kitchen", "Sleep")
    hass.states.async_set("media_player.living_room", "playing")
    await coord.force_recompute()
    assert coord.areas["kitchen"].mode == "Sleep"
    assert not coord.area_view("kitchen", dt_util.now()).night_rest, (
        "music still running — the room's night has not begun"
    )

    # the music ends — now the room truly sleeps
    hass.states.async_set("media_player.living_room", "idle")
    await coord.force_recompute()
    assert coord.area_view("kitchen", dt_util.now()).night_rest


async def test_mode_scripts_fire_plain_and_one_per_mode(hass: HomeAssistant) -> None:
    """D-2026-118: conditions left the mode scripts — entering the mode
    is the whole trigger and the script decides the rest. A stored
    config that still carries a ``when`` loads (and forgets it), and a
    mode listed twice keeps its newest row."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    goodnight = async_mock_service(hass, "script", "goodnight")
    earlier = async_mock_service(hass, "script", "superseded")
    from custom_components.dynamic_environment.models import dump

    raw = raw_for_test_house()
    raw["global"]["mode_scripts"] = [
        {
            "mode": "Sleep",
            "entity": "script.superseded",
            "when": {"entity": "media_player.living_room", "is": "idle"},
        },
        {
            "mode": "Sleep",
            "entity": "script.goodnight",
            "when": {"entity": "media_player.living_room", "is": "idle"},
        },
    ]
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("media_player.living_room", "playing")
    await setup_de(hass, raw)
    coord = coord_of(hass)

    # the folded model knows one Sleep script, condition-free
    scripts = coord.config.global_.mode_scripts
    assert [s.entity for s in scripts] == ["script.goodnight"]
    assert not any(getattr(s, "when", None) for s in scripts)

    # entering Sleep fires it now, whatever the speaker is doing —
    # the retired condition held nothing back any more
    coord.async_set_select(None, "Sleep")
    await coord.force_recompute()
    await hass.async_block_till_done()
    assert coord.house.mode == "Sleep"
    assert len(goodnight) == 1, "the mode's script rides the entry itself"
    assert earlier == [], "the superseded row is gone, not queued"

    # and a save round-trips without the condition
    assert dump(coord.config)["global"]["mode_scripts"] == [
        {"mode": "Sleep", "entity": "script.goodnight"}
    ]


async def test_nested_sleep_gate_holds_the_house(hass: HomeAssistant) -> None:
    """D-2026-111: the gate list speaks the full automation stack — a
    nested And/Not gate bites exactly as written and clears on its terms."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    now_min = dt_util.now().hour * 60 + dt_util.now().minute
    lo, hi = (now_min - 60) % 1440, (now_min + 60) % 1440
    raw = raw_for_test_house()
    raw["global"]["time_profiles"] = [
        {
            "start": f"{lo // 60:02d}:{lo % 60:02d}",
            "end": f"{hi // 60:02d}:{hi % 60:02d}",
            "mode": "Sleep",
        }
    ]
    # the house only waits while the speaker plays AND the mute is off
    raw["global"]["sleep_gate"] = [
        {
            "and": [
                {"entity": "media_player.living_room", "is": "playing"},
                {"not": [{"entity": "switch.mute", "is": "on"}]},
            ]
        }
    ]
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("media_player.living_room", "playing")
    hass.states.async_set("switch.mute", "off")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    await coord.force_recompute()
    assert coord.house.mode == "Auto"  # the nested gate holds the house awake
    assert coord.house.source == "gate"

    # the mute speaks — the Not turns false and the gate lets go
    hass.states.async_set("switch.mute", "on")
    await coord.force_recompute()
    assert coord.house.mode == "Sleep"
    assert coord.house.source == "time"


def test_condition_stack_config_round_trip() -> None:
    """D-2026-111/118: legacy rows load as sugar, gate stacks store as
    written — house and room alike. A mode script's retired ``when`` is
    the one thing that does not survive the trip: it loads and leaves."""
    from custom_components.dynamic_environment.models import dump, parse

    raw = raw_for_test_house()
    raw["global"]["mode_scripts"] = [
        {
            "mode": "Sleep",
            "entity": "script.goodnight",
            "when": {
                "and": [
                    {"entity": "media_player.living_room", "is": "idle"},
                    {"time": {"from": "21:00", "to": "23:00"}},
                ]
            },
        }
    ]
    raw["global"]["sleep_gate"] = [
        {"entity": "media_player.living_room", "state": "playing", "for_min": 5},
        {
            "or": [
                {"entity": "person.rene", "is": "home"},
                {"entity": "switch.tv", "is": "on"},
            ]
        },
    ]
    raw["areas"]["kitchen"]["mode_scripts"] = [
        {"mode": "Sleep", "entity": "scene.kitchen_night"}
    ]
    raw["areas"]["kitchen"]["sleep_gate"] = [
        {"entity": "media_player.living_room", "is": "playing"}
    ]
    config = parse(raw)
    gate = config.global_.sleep_gate
    assert gate[0]["is"] == ["playing"] and "state" not in gate[0]  # legacy sugar
    assert gate[0]["for_min"] == 5
    assert len(gate[1]["or"]) == 2
    script = config.global_.mode_scripts[0]
    # the retired when-condition loads without complaint and is gone
    assert not getattr(script, "when", None)
    assert config.areas["kitchen"].mode_scripts[0].entity == "scene.kitchen_night"
    assert config.areas["kitchen"].sleep_gate[0]["is"] == ["playing"]
    assert parse(dump(config)) == config  # every node survives the trip
    # a stored condition never comes back — script rows store bare
    assert dump(config)["global"]["mode_scripts"][0] == {
        "mode": "Sleep",
        "entity": "script.goodnight",
    }
    assert dump(config)["areas"]["kitchen"]["mode_scripts"][0] == {
        "mode": "Sleep",
        "entity": "scene.kitchen_night",
    }


# ----------------------------------------------- dashboard groups (D-2026-125)


async def test_dashboard_groups_bloom_around_the_house(hass: HomeAssistant) -> None:
    """D-2026-125: rooms with two or more lamps or blinds get a helper
    group, the whole house gets its aggregates - and a group lights up
    with its members."""
    ar.async_get(hass).async_get_or_create("Living Room")
    await setup_de(hass)
    entries = hass.config_entries.async_entries("group")
    titles = sorted(e.options["name"] for e in entries)
    assert titles == sorted(
        [
            "Living Room Lights",
            "Kitchen Lights",  # one lamp is enough (D-2026-125 revision)
            "Kitchen Blinds",
            "All Lights",
            "All Blinds",
        ]
    )
    # a lampless room gets nothing — an empty aggregate has nothing to aggregate
    assert "Hallway Lights" not in titles
    assert hass.states.get("light.kitchen_lights").attributes["entity_id"] == [
        "light.kitchen_ceiling"
    ]
    # everything carries our mark, so a later sync recognizes its own
    assert all((e.unique_id or "").startswith(f"{DOMAIN}:") for e in entries)

    group = hass.states.get("light.living_room_lights")
    assert group is not None
    assert sorted(group.attributes["entity_id"]) == [
        "light.lr_ceiling",
        "light.lr_floor_lamp",
    ]
    # members at rest - the group reads off (its seed state was unknown)
    hass.states.async_set("light.lr_ceiling", "off")
    hass.states.async_set("light.lr_floor_lamp", "off")
    await hass.async_block_till_done()
    assert hass.states.get("light.living_room_lights").state == "off"
    hass.states.async_set("light.lr_ceiling", "on")
    await hass.async_block_till_done()
    assert hass.states.get("light.living_room_lights").state == "on"

    # the room's group found the room's dashboard on its own
    from homeassistant.helpers import entity_registry as er

    reg = er.async_get(hass)
    assert reg.async_get("light.living_room_lights").area_id == "living_room"
    assert reg.async_get("light.all_lights").area_id is None

    # ...yet the house never adopts its own aggregates: the group sits
    # in the room, but no role claims it (D-2026-125)
    coord = coord_of(hass)
    coord._apply_auto()
    assert coord.config.areas["living_room"].role("main_light") == [
        "light.lr_ceiling",
        "light.lr_floor_lamp",
    ]


async def test_groups_follow_a_config_change(hass: HomeAssistant) -> None:
    """D-2026-125: membership moves when the configuration moves — a
    group that thins to one member stays (the dashboard anchor), one
    that empties retires."""
    await setup_de(hass)
    coord = coord_of(hass)
    coord.config.areas["living_room"].roles["main_light"] = ["light.lr_ceiling"]
    await async_sync_groups(hass, coord)
    await hass.async_block_till_done()
    # one lamp left — the group stands and holds its single member
    assert hass.states.get("light.living_room_lights") is not None
    living = next(
        e
        for e in hass.config_entries.async_entries("group")
        if (e.unique_id or "").endswith("group:living_room|light")
    )
    assert living.options["entities"] == ["light.lr_ceiling"]

    # emptied entirely — only now does the group retire
    coord.config.areas["living_room"].roles["main_light"] = []
    await async_sync_groups(hass, coord)
    await hass.async_block_till_done()
    assert hass.states.get("light.living_room_lights") is None
    keys = {
        (e.unique_id or "").rsplit(":", 1)[-1]
        for e in hass.config_entries.async_entries("group")
    }
    assert "living_room|light" not in keys
    # All Lights shrank to the one lamp the house still has — and stays
    aggregate = next(
        e
        for e in hass.config_entries.async_entries("group")
        if (e.unique_id or "").endswith("group:house|light")
    )
    assert aggregate.options["entities"] == ["light.kitchen_ceiling"]


async def test_groups_can_be_switched_off(hass: HomeAssistant) -> None:
    """D-2026-125: ``auto_groups: false`` creates nothing; switching it
    back on blooms the groups, switching it off sweeps them away."""
    raw = raw_for_test_house()
    raw["global"]["auto_groups"] = False
    await setup_de(hass, raw)
    assert hass.config_entries.async_entries("group") == []

    coord = coord_of(hass)
    coord.config.global_.auto_groups = True
    await async_sync_groups(hass, coord)
    await hass.async_block_till_done()
    assert hass.states.get("light.all_lights") is not None

    coord.config.global_.auto_groups = False
    await async_sync_groups(hass, coord)
    await hass.async_block_till_done()
    assert hass.config_entries.async_entries("group") == []


async def test_groups_never_touch_someones_own_group(hass: HomeAssistant) -> None:
    """D-2026-125: a helper the user made by hand carries no mark of
    ours - the sync leaves it alone."""
    await setup_de(hass)
    flow = await hass.config_entries.flow.async_init(
        "group", context={"source": "user"}
    )
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"next_step_id": "light"}
    )
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"name": "Reading Nook", "entities": ["light.lr_floor_lamp"]}
    )
    await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    foreign = result["result"].entry_id
    await async_sync_groups(hass, coord_of(hass))
    await hass.async_block_till_done()
    assert hass.config_entries.async_get_entry(foreign) is not None


async def test_groups_outlive_their_controllers(
    hass: HomeAssistant, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-154: groups follow the room, not the armament.

    A room whose owner armed no lighting and no shading still shows its
    devices — the group is the dashboard's handle for cards, not a
    controller, and perception of the room is unconditional since
    D-2026-153. What the room withholds by name stays withheld: an
    opted-out cover and a lamp retired to a fact join no group — and
    nothing here is lit by the house: no controller was armed, and none
    arrived with the group."""
    from homeassistant.helpers import entity_registry as entity_registry

    area = area_registry.async_create("Attic")
    registry = entity_registry.async_get(hass)
    for domain, uid in [
        ("light", "attic-lamp-a"),
        ("light", "attic-lamp-b"),
        ("light", "attic-retired"),
        ("cover", "attic-blind"),
    ]:
        entry = registry.async_get_or_create(
            domain, "demo", uid, suggested_object_id=uid.replace("-", "_")
        )
        registry.async_update_entity(entry.entity_id, area_id=area.id)
    hass.states.async_set("light.attic_lamp_a", "off")
    hass.states.async_set("light.attic_lamp_b", "off")
    hass.states.async_set("light.attic_retired", "off")
    hass.states.async_set("cover.attic_blind", "closed", {"current_position": 100})
    raw = raw_for_test_house()
    raw["areas"]["attic"] = {
        "class": "mixed",
        "domains": {DOMAIN_TASKS: True},
        # two devices the owner named for the room by hand — no registry
        # entry, no state, Home Assistant never placed them anywhere.
        # Configured is configured: the dashboard may still reach them
        # (D-2026-155)
        "entities": {
            "light.attic_retired": {"role": "none"},
            "light.attic_stored": {"role": "ambient_light"},
            "cover.attic_stored": {},
        },
        "opt_out": ["cover.attic_blind"],
    }
    await setup_de(hass, raw)
    titles = sorted(
        e.options["name"] for e in hass.config_entries.async_entries("group")
    )
    assert "Attic Lights" in titles, "a room with no lighting still owns its lamps"
    members = hass.states.get("light.attic_lights").attributes["entity_id"]
    assert sorted(members) == [
        "light.attic_lamp_a",
        "light.attic_lamp_b",
        "light.attic_stored",
    ]
    assert "light.attic_retired" not in members, "retired to a fact — stays out"
    # membership is authoritative on the helper entry (a configured
    # device that is not yet clamped leaves the cover group unavailable,
    # so the live state is not the place to read membership)
    cover_entry = next(
        e
        for e in hass.config_entries.async_entries("group")
        if (e.unique_id or "").endswith("group:attic|cover")
    )
    assert cover_entry.options["entities"] == ["cover.attic_stored"], (
        "configured, only the opt-out stays out"
    )
    # the aggregates count the unarmed rooms along
    house = next(
        e
        for e in hass.config_entries.async_entries("group")
        if (e.unique_id or "").endswith("group:house|light")
    )
    assert "light.attic_lamp_a" in house.options["entities"]
    assert "light.attic_stored" in house.options["entities"]
    # and no controller snuck in with the group: the house drives nothing here
    coord = coord_of(hass)
    assert not coord.config.areas["attic"].auto.get("main_light")
    assert not coord.config.areas["attic"].controlled_by("light.attic_lamp_a")


async def test_floors_group_their_rooms_too(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-155: floors get their own aggregates above the rooms.

    Every floor carrying live rooms with devices of a kind gets one
    group of that kind — the whole storey at one grip — and the
    house-wide aggregates stay what they were. A room without a floor
    belongs to no floor group; a disabled room (D-2026-77) groups
    nothing anywhere."""
    ground = floor_registry.async_create("Erdgeschoss")
    upper = floor_registry.async_create("Obergeschoss")
    area_registry.async_create("Kitchen", floor_id=ground.floor_id)
    area_registry.async_create("Hallway", floor_id=ground.floor_id)
    area_registry.async_create("Living Room", floor_id=upper.floor_id)
    await setup_de(hass)
    entries = {
        e.options["name"]: e.options["entities"]
        for e in hass.config_entries.async_entries("group")
    }
    assert entries["Erdgeschoss Lights"] == ["light.kitchen_ceiling"]
    assert sorted(entries["Erdgeschoss Blinds"]) == [
        "cover.kitchen_blind",
        "cover.kitchen_south",
        "cover.kitchen_west",
    ]
    assert sorted(entries["Obergeschoss Lights"]) == [
        "light.lr_ceiling",
        "light.lr_floor_lamp",
    ]
    assert "Obergeschoss Blinds" not in entries, "the floor has no cover to group"
    # the floor rides the house, it does not replace it
    assert sorted(entries["All Lights"]) == [
        "light.kitchen_ceiling",
        "light.lr_ceiling",
        "light.lr_floor_lamp",
    ]
    # the groups carry our mark — the next sync keeps or retires them
    assert all(
        (e.unique_id or "").startswith(f"{DOMAIN}:")
        for e in hass.config_entries.async_entries("group")
        if (e.options["name"] or "").startswith(("Erdgeschoss", "Obergeschoss"))
    )


async def test_groups_arrive_with_their_devices(
    hass: HomeAssistant, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-156: groups follow the house live, not per reload.

    A lamp whose integration brings its first state only after setup —
    the normal boot order whenever MQTT is slower than the house —
    reshapes the auto views on the next tick, and since D-2026-156 the
    groups reshape with them: the group arrives with the lamp, no
    reload needed. And when the device leaves the room again, its
    group retires just as live."""
    raw = raw_for_test_house()
    raw["areas"]["attic"] = {"class": "mixed", "domains": {DOMAIN_TASKS: True}}
    area = area_registry.async_create("Attic")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    assert hass.states.get("light.attic_lights") is None, "nothing to group yet"

    # the late integration: entity born, placed into the room, first
    # state — the very boot case the live house lived through
    from homeassistant.helpers import entity_registry as entity_registry

    registry = entity_registry.async_get(hass)
    entry = registry.async_get_or_create(
        "light", "mqtt", "late-lamp", suggested_object_id="late_lamp"
    )
    registry.async_update_entity(entry.entity_id, area_id=area.id)
    hass.states.async_set(entry.entity_id, "off")
    await hass.async_block_till_done()
    await coord.force_recompute()
    group = hass.states.get("light.attic_lights")
    assert group is not None, "the group arrives with the lamp"
    assert entry.entity_id in group.attributes["entity_id"]

    # and away again: the device leaves the room, the group follows
    registry.async_update_entity(entry.entity_id, area_id=None)
    await hass.async_block_till_done()
    await coord.force_recompute()
    assert hass.states.get("light.attic_lights") is None
    assert not any(
        (e.unique_id or "").endswith("group:attic|light")
        for e in hass.config_entries.async_entries("group")
    ), "the retired helper is swept away, not orphaned"


# ------------------------------------------- the facts the house knows (D-2026-126)


async def test_the_facts_the_house_knows_get_their_own_sensors(
    hass: HomeAssistant,
) -> None:
    """D-2026-126: temperature, effective mode, heating demand and the
    away mirror — facts the world model already held, now voiced."""
    async_mock_service(hass, "climate", "set_temperature")
    async_mock_service(hass, "climate", "set_preset_mode")
    await setup_de(hass)
    coord = coord_of(hass)
    temp = "sensor.dynamic_environment_living_room_temperature"
    mode = "sensor.dynamic_environment_living_room_mode"
    heat = "sensor.dynamic_environment_living_room_heating_preset"
    away = "sensor.dynamic_environment_living_room_away_for"
    occupied_for = "sensor.dynamic_environment_living_room_occupied_for"
    # no temperature read yet — the sensor stays unknown, never zero
    assert hass.states.get(temp).state == "unknown"

    hass.states.async_set(
        "climate.lr_thermostat",
        "heat",
        {"current_temperature": 21.5, "preset_mode": "eco"},
    )
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.presence_lr", "on")
    await coord.force_recompute()
    assert float(hass.states.get(temp).state) == 21.5
    assert hass.states.get(mode).state == "Auto"
    # occupied — the away mirror rests, and comfort is demanded
    assert hass.states.get(away).state == "unknown"
    assert hass.states.get(heat).state == "comfort"

    # the effective mode is reality: the room picks Focus, the sensor
    # says Focus — while the hypothetical one keeps quoting the theory
    coord.async_set_select("living_room", "Focus")
    await coord.force_recompute()
    assert hass.states.get(mode).state == "Focus"
    hypothetical = "sensor.dynamic_environment_living_room_hypothetical"
    assert hass.states.get(hypothetical).state != "Focus"

    # empty room — the away clock starts, the occupied one rests
    coord.async_set_select("living_room", "Follow house")
    hass.states.async_set("person.rene", "not_home")
    hass.states.async_set("binary_sensor.presence_lr", "off")
    await coord.force_recompute()
    assert float(hass.states.get(away).state) <= 1.0
    assert hass.states.get(occupied_for).state == "unknown"

    # Manual — the house demands nothing, and says so with an empty state
    coord.async_set_select("living_room", "Manual")
    await coord.force_recompute()
    assert hass.states.get(mode).state == "Manual"
    assert hass.states.get(heat).state == "unknown"


# ------------------------------------- the robot lands before it is sent (D-2026-127)


async def test_a_queued_room_waits_for_the_robot_to_land_and_rest(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-127: the live swallowed order. A room is re-queued while
    the robot cleans another — and the queue entry was handed over the
    second the robot reported docked, mid-landing, where the robot
    swallowed it and cleaned some other room. The order now survives in
    the queue through the floor's rest; only the handover waits."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(floor.floor_id, ready_min=3, rooms={"study": _STUDY}),
        )
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")

        def queued() -> str:
            return hass.states.get("sensor.dynamic_environment_cleaning_queue").state

        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar"]}, blocking=True
        )
        assert start, "the cellar leaves"
        start.clear()
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["study"]}, blocking=True
        )
        assert queued() == "Cellar → Study", "the hand's order waits in the queue"

        # the robot docks — and is not shouted at while it lands. And
        # the landing is not yet the run's end either: a silent robot's
        # patience waits out the dock chore (D-2026-189), so the cellar
        # still rides in the queue
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        assert not start, "a freshly docked robot gets no order"
        assert queued() == "Cellar → Study", "the order itself survives the landing"

        # held through the chore — and the rest measured from the
        # landing has passed with it, so the order arrives at the room
        # it named
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()
        assert start, "after the rest the queued room gets its robot"
        assert tasks._runs.get("study"), "the order survived intact"


# ------------------------------ the robot's own word outranks the timer (D-2026-137)


async def test_a_running_robot_gets_no_next_order(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-137: the dock chore after a run — dust emptying, mop
    washing — keeps a real robot from hearing its next order, and the
    robot's own device says so: a ``running`` binary sensor stays on
    for minutes after the vacuum deigned to report docked. The timer
    rest alone was 34 seconds too short on the live device; the queue
    now holds the order until the robot's word goes quiet."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    from homeassistant.helpers import device_registry as device_registry
    from homeassistant.helpers import entity_registry as entity_registry

    hub = MockConfigEntry(domain="test", data={})
    hub.add_to_hass(hass)
    device = device_registry.async_get(hass).async_get_or_create(
        config_entry_id=hub.entry_id, identifiers={("test", "roomba")}
    )
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "vacuum",
        "test",
        "roomba-uid",
        suggested_object_id="roomba",
        device_id=device.id,
    )
    reg.async_get_or_create(
        "binary_sensor",
        "test",
        "roomba-running-uid",
        suggested_object_id="roomba_running",
        device_id=device.id,
    )
    running = "binary_sensor.roomba_running"
    running_attrs = {"device_class": "running"}
    hass.states.async_set("vacuum.roomba", "docked")
    hass.states.async_set(running, "off", running_attrs)
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(floor.floor_id, ready_min=3, rooms={"study": _STUDY}),
        )
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")

        def queued() -> str:
            return hass.states.get("sensor.dynamic_environment_cleaning_queue").state

        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar"]}, blocking=True
        )
        assert start, "the cellar leaves"
        start.clear()
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["study"]}, blocking=True
        )
        assert queued() == "Cellar → Study", "the hand's order waits in the queue"

        # the robot reports docked — but its device is still at work
        # (the dock chore): the timer rest alone would hand over now
        hass.states.async_set("vacuum.roomba", "docked")
        hass.states.async_set(running, "on", running_attrs)
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))  # the landing rest has passed
        await coord.force_recompute()
        assert not start, "a working robot hears no order — its own word rules"
        assert queued() == "Cellar → Study", (
            "the run itself survives the chore (D-2026-189)"
        )

        # the chore is done — the quiet word hands the order over
        hass.states.async_set(running, "off", running_attrs)
        await coord.force_recompute()
        assert start, "the robot's quiet word delivers the queued room"
        assert tasks._runs.get("study"), "the order arrived intact"


# --------------------- the ready word hands over without the rest (D-2026-140)


async def test_a_ready_robot_ignores_the_rest_timer(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-140: ``ready_min`` is the silent robot's fallback — a
    robot that reports its busy state takes the next queued room the
    moment its word goes quiet, however long the timer still says."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    from homeassistant.helpers import device_registry as device_registry
    from homeassistant.helpers import entity_registry as entity_registry

    hub = MockConfigEntry(domain="test", data={})
    hub.add_to_hass(hass)
    device = device_registry.async_get(hass).async_get_or_create(
        config_entry_id=hub.entry_id, identifiers={("test", "roomba")}
    )
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "vacuum",
        "test",
        "roomba-uid",
        suggested_object_id="roomba",
        device_id=device.id,
    )
    reg.async_get_or_create(
        "binary_sensor",
        "test",
        "roomba-running-uid",
        suggested_object_id="roomba_running",
        device_id=device.id,
    )
    running = "binary_sensor.roomba_running"
    running_attrs = {"device_class": "running"}
    hass.states.async_set("vacuum.roomba", "docked")
    hass.states.async_set(running, "off", running_attrs)
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(floor.floor_id, ready_min=30, rooms={"study": _STUDY}),
        )
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")

        def queued() -> str:
            return hass.states.get("sensor.dynamic_environment_cleaning_queue").state

        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar"]}, blocking=True
        )
        assert start, "the cellar leaves"
        start.clear()
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))  # a cleaning worth its name
        await coord.force_recompute()
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["study"]}, blocking=True
        )
        assert queued() == "Cellar → Study", "the hand's order waits in the queue"

        # home, and the dock chore has its word — the queue holds
        hass.states.async_set("vacuum.roomba", "docked")
        hass.states.async_set(running, "on", running_attrs)
        await coord.force_recompute()
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        assert not start, "while the word says work, no order goes out"

        # the word goes quiet two minutes after landing — the timer
        # would still hold the order for 25 more, but the robot speaks
        hass.states.async_set(running, "off", running_attrs)
        await coord.force_recompute()
        assert start, "the quiet word hands the queued room over at once"
        assert tasks._runs.get("study"), "the order arrived intact"


# ------------------------- the landing settle guards the silent beat (D-2026-140)


async def test_a_freshly_landed_robot_settles_before_its_silence_counts(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-140: some robots first notice their own dock chore half
    a minute after reporting home — a dispatch into that beat is
    swallowed, so a just-landed robot's silence counts as ready only
    after the short landing settle, not after the floor's rest."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    from homeassistant.helpers import device_registry as device_registry
    from homeassistant.helpers import entity_registry as entity_registry

    hub = MockConfigEntry(domain="test", data={})
    hub.add_to_hass(hass)
    device = device_registry.async_get(hass).async_get_or_create(
        config_entry_id=hub.entry_id, identifiers={("test", "roomba")}
    )
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "vacuum",
        "test",
        "roomba-uid",
        suggested_object_id="roomba",
        device_id=device.id,
    )
    reg.async_get_or_create(
        "binary_sensor",
        "test",
        "roomba-running-uid",
        suggested_object_id="roomba_running",
        device_id=device.id,
    )
    running = "binary_sensor.roomba_running"
    running_attrs = {"device_class": "running"}
    hass.states.async_set("vacuum.roomba", "docked")
    hass.states.async_set(running, "off", running_attrs)
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(floor.floor_id, ready_min=0, rooms={"study": _STUDY}),
        )
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")

        def queued() -> str:
            return hass.states.get("sensor.dynamic_environment_cleaning_queue").state

        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar"]}, blocking=True
        )
        assert start
        start.clear()
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        await coord.force_recompute()
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["study"]}, blocking=True
        )

        # home — and the chore has not started yet: the sensor is
        # still quiet. This silence is not the robot's word (D-2026-140)
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        assert not start, "a silence spoken in the landing beat hands nothing over"
        assert queued() == "Cellar → Study", (
            "the order survives the beat — the run too (D-2026-189)"
        )

        # half a minute late, the chore announces itself — the word
        # takes the gate from here
        clock.tick(timedelta(seconds=30))
        hass.states.async_set(running, "on", running_attrs)
        await coord.force_recompute()
        assert not start, "the late chore closes the gate as its own word"

        # the chore ends past the settle — the quiet word delivers
        clock.tick(timedelta(seconds=90))
        hass.states.async_set(running, "off", running_attrs)
        await coord.force_recompute()
        assert start, "the settle spent, the quiet word hands the order over"
        assert tasks._runs.get("study"), "the order arrived intact"


# ------------------- the percentage proves the finished clean (D-2026-140)


async def test_the_cleaning_percentage_proves_the_finished_clean(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-140: a small room can honestly be clean in under two
    minutes — where the robot's device meters the task, 100 % is its
    own proof, and the plan sensors carry the live percentage."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    from homeassistant.helpers import device_registry as device_registry
    from homeassistant.helpers import entity_registry as entity_registry

    hub = MockConfigEntry(domain="test", data={})
    hub.add_to_hass(hass)
    device = device_registry.async_get(hass).async_get_or_create(
        config_entry_id=hub.entry_id, identifiers={("test", "roomba")}
    )
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "vacuum",
        "test",
        "roomba-uid",
        suggested_object_id="roomba",
        device_id=device.id,
    )
    reg.async_get_or_create(
        "sensor",
        "test",
        "roomba-progress-uid",
        suggested_object_id="roomba_cleaning_progress",
        device_id=device.id,
    )
    progress = "sensor.roomba_cleaning_progress"
    progress_attrs = {"device_class": "progress"}
    hass.states.async_set("vacuum.roomba", "docked")
    hass.states.async_set(progress, "0", progress_attrs)
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(floor.floor_id, ready_min=0),
        )
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")

        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar"]}, blocking=True
        )
        assert start
        hass.states.async_set("vacuum.roomba", "cleaning")
        hass.states.async_set(progress, "40", progress_attrs)
        await coord.force_recompute()
        rows = hass.states.get("sensor.dynamic_environment_cleaning_queue").attributes[
            "queue"
        ]
        assert {
            "area_id": "cellar",
            "room": "Cellar",
            "state": "running",
            "progress": 40,
        } in rows

        # one honest minute — below the two-minute span the stopwatch
        # alone would call a drive-by, but the robot says it is done
        clock.tick(timedelta(minutes=1))
        hass.states.async_set(progress, "100", progress_attrs)
        await coord.force_recompute()
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        # the landing waits out the dock chore (D-2026-189)
        clock.tick(timedelta(seconds=90))
        await coord.force_recompute()
        assert tasks._runs == {}, "the run ended"
        assert tasks.next_attempt_for("cellar") is None, [
            "100 % is the robot's own proof — no failure, no retry"
        ]
        assert not tasks.is_clean_failed("cellar"), "nothing unresolved remains"
        assert (
            hass.states.get("sensor.dynamic_environment_cleaning_queue").state == "idle"
        ), "the plan is through"


async def test_a_carry_over_percentage_blesses_no_new_run(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-140: the progress sensor belongs to the robot, not to the
    run — while the queue hands the next room over, it may still carry
    the finished task's 100. That carry-over must neither ride on the
    plan nor certify the new run: a drive-by that follows stays a
    drive-by and keeps its retry."""
    async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    from homeassistant.helpers import device_registry as device_registry
    from homeassistant.helpers import entity_registry as entity_registry

    hub = MockConfigEntry(domain="test", data={})
    hub.add_to_hass(hass)
    device = device_registry.async_get(hass).async_get_or_create(
        config_entry_id=hub.entry_id, identifiers={("test", "roomba")}
    )
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "vacuum",
        "test",
        "roomba-uid",
        suggested_object_id="roomba",
        device_id=device.id,
    )
    reg.async_get_or_create(
        "sensor",
        "test",
        "roomba-progress-uid",
        suggested_object_id="roomba_cleaning_progress",
        device_id=device.id,
    )
    progress = "sensor.roomba_cleaning_progress"
    progress_attrs = {"device_class": "progress"}
    hass.states.async_set("vacuum.roomba", "docked")
    hass.states.async_set(progress, "0", progress_attrs)
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(floor.floor_id, ready_min=0, rooms={"study": _STUDY}),
        )
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")

        # the first run finishes honestly at 100 % — and the sensor
        # just stays there, as integrations do between tasks
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar"]}, blocking=True
        )
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=1))
        hass.states.async_set(progress, "100", progress_attrs)
        await coord.force_recompute()
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        # the landing must be held through the chore (D-2026-189)
        clock.tick(timedelta(seconds=90))
        await coord.force_recompute()
        assert tasks.next_attempt_for("cellar") is None, "run one is earned"

        # run two leaves while the sensor still reads 100 — the carry-
        # over is not the new run's word: the plan shows no percentage
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["study"]}, blocking=True
        )
        # the study's booking is on — the owed retry stays its business
        # (D-2026-94: a retry outlives nothing but its own calendar event)
        hass.states.async_set("calendar.study_cleaning", "on")
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        rows = hass.states.get("sensor.dynamic_environment_cleaning_queue").attributes[
            "queue"
        ]
        study = next(row for row in rows if row["area_id"] == "study")
        assert "progress" not in study, "a 100 from the last task proves nothing"

        # the drive-by comes back as itself: no blessing, its retry owed
        clock.tick(timedelta(seconds=60))
        await coord.force_recompute()
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        # the landing must be held through the chore (D-2026-189)
        clock.tick(timedelta(seconds=90))
        await coord.force_recompute()
        assert tasks.next_attempt_for("study") is not None, (
            "the carry-over blessed nothing — the drive-by owes its retry"
        )


# ------------- the room's cleaning as the household lives it (D-2026-141)


async def test_a_preparation_window_survives_its_lead(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry, caplog
) -> None:
    """D-2026-94's window must tick through quietly.

    A rename scar once made every tick during the lead crash on a stale
    key — swallowed by the house guard, invisible, but it starved the
    window's own verdicts. The window opens, holds without error and
    dispatches when due: the household hears about the ask, not about
    the integration hurting itself."""
    import logging

    start = async_mock_service(hass, "vacuum", "start")
    push = async_mock_service(hass, "notify", "study_phone")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    study = {
        **_STUDY,
        "roles": {
            "cleaning_calendar": ["calendar.study_cleaning"],
            "push_target": ["notify.study_phone"],
        },
        "prep_message": "Robot into {room}, please clear the way",
        "prep_lead_min": 2,
    }
    study_logger = "custom_components.dynamic_environment.coordinator"
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(hass, _raw_cellar_floor(floor.floor_id, rooms={"study": study}))
        coord = coord_of(hass)
        tasks = next(c for c in coord.controllers if c.domain == "tasks")
        hass.states.async_set("vacuum.roomba", "docked")
        hass.states.async_set("binary_sensor.presence_cellar", "off")
        hass.states.async_set("binary_sensor.presence_study", "off")
        await coord.force_recompute()

        with caplog.at_level(logging.ERROR, logger=study_logger):
            hass.states.async_set("calendar.study_cleaning", "on")
            await coord.force_recompute()
        assert "study" in tasks._preparations, "the ask opened the lead"
        assert push, "the household was asked"
        assert not start, "the robot waits the lead out"

        # ticks inside the lead — the window speaks, it does not stumble
        with caplog.at_level(logging.ERROR, logger=study_logger):
            caplog.clear()
            await coord.force_recompute()
            await coord.force_recompute()
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR], (
            "the lead ticked through without an error"
        )

        # due — the robot goes
        clock.tick(timedelta(minutes=3))
        await coord.force_recompute()
        assert start, "the window ran out and the order went out"
        assert not tasks._preparations


async def test_the_room_reads_cleaning_from_the_dispatch(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-141: the room's sensor follows the household's view.

    Preparing while the way is asked free, cleaning from the dispatch —
    the robot still on its dock reporting idle is on its way, and the
    first metre belongs to the run rather than preceding it — paused
    while its robot stands still mid-run, idle only once the run is
    over."""
    async_mock_service(hass, "vacuum", "start")
    async_mock_service(hass, "vacuum", "return_to_base")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    study = {
        **_STUDY,
        "prep_message": "Robot into {room}, please clear the way",
        "prep_lead_min": 2,
    }
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(hass, _raw_cellar_floor(floor.floor_id, rooms={"study": study}))
        coord = coord_of(hass)
        hass.states.async_set("vacuum.roomba", "docked")
        hass.states.async_set("binary_sensor.presence_cellar", "off")
        hass.states.async_set("binary_sensor.presence_study", "off")
        await coord.force_recompute()

        sensor = "sensor.dynamic_environment_study_cleaning"
        assert hass.states.get(sensor).state == "idle"

        # the booking opens and the household is asked — the robot has
        # not been sent, and the room is preparing
        hass.states.async_set("calendar.study_cleaning", "on")
        await coord.force_recompute()
        assert hass.states.get(sensor).state == "preparing"

        # the window ran out, the order is out — the robot still sits on
        # its dock and has not said a word, and the room is cleaning
        # already: the run began with its dispatch, not with its metre
        clock.tick(timedelta(minutes=3))
        await coord.force_recompute()
        assert hass.states.get(sensor).state == "cleaning"

        # the robot finds its way
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        assert hass.states.get(sensor).state == "cleaning"

        # a hand stops it mid-room — the run waits, it did not end
        hass.states.async_set("vacuum.roomba", "paused")
        await coord.force_recompute()
        assert hass.states.get(sensor).state == "paused"

        # home, done — once the dock chore is over the room is idle
        # again (D-2026-189)
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        # the chore is waited out (D-2026-189)
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        assert hass.states.get(sensor).state == "idle"


async def test_a_stopped_robot_is_read_as_paused(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-145: a robot paused at its own button is a paused run.

    Many integrations spell the hand's pause as plain ``idle`` — and a
    scheduler that ends the run then reads the pause as a failed
    attempt: the retry sends the robot out again straight over the
    household's hand. So a robot that stops mid-run away from its dock
    *is* paused: the run waits, its clocks stand, the room reads
    ``paused`` — and nothing sends the robot out until it moves by
    itself or the household ends the plan."""
    start = async_mock_service(hass, "vacuum", "start")
    docks = async_mock_service(hass, "vacuum", "return_to_base")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    await setup_de(hass, _raw_cellar_floor(floor.floor_id))
    coord = coord_of(hass)
    tasks = next(c for c in coord.controllers if c.domain == "tasks")
    hass.states.async_set("vacuum.roomba", "docked")
    hass.states.async_set("binary_sensor.presence_cellar", "off")
    await coord.force_recompute()

    with frozen_clock("2026-06-22 10:00:00") as clock:
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        assert start, "the booked cellar is dispatched"
        start.clear()
        docks.clear()

        # the run lives — the robot's own word says so
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()

        # a hand pauses it at the device: the integration spells that
        # idle — the run pauses, it does not fail
        hass.states.async_set("vacuum.roomba", "idle")
        await coord.force_recompute()
        assert tasks._runs, "the hand's pause holds the run"
        assert (
            hass.states.get("sensor.dynamic_environment_cellar_cleaning").state
            == "paused"
        ), "the room reads the pause, not a failure"
        assert not docks, "a paused robot is not pushed anywhere"

        # it waits as long as the hand keeps it — no retry rides,
        # nothing ever sends it out again on its own
        clock.tick(timedelta(minutes=45))
        await coord.force_recompute()
        assert tasks._runs, "the pause is respected for as long as it lasts"
        assert not tasks.next_attempt_for("cellar")
        assert not start, "the scheduler does not fight the hand"

        # the household (or the app) lets it go on — the run continues
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        assert (
            hass.states.get("sensor.dynamic_environment_cellar_cleaning").state
            == "cleaning"
        )

        # home the normal way — the run ends and is judged as ever
        clock.tick(timedelta(minutes=4))
        await coord.force_recompute()
        hass.states.async_set("vacuum.roomba", "docked")
        await coord.force_recompute()
        # the landing waits out the dock chore (D-2026-189)
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        assert not tasks._runs
        assert not docks, "a robot that came home by itself needs no order"


async def test_a_standing_error_waits_as_a_pause_too(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-145: a stopped robot is the hand, whatever it spells.

    A run whose robot stands still with an ``error`` — the way several
    integrations spell the pause pressed at the device itself — waits
    exactly like one that stops as ``idle``: no failed attempt, no
    retry ride, no second dispatch over the household's hand. What
    keeps failing is what never left its dock: a dispatch the robot
    never moved on stays a failed attempt the room is owed again."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    await setup_de(hass, _raw_cellar_floor(floor.floor_id))
    coord = coord_of(hass)
    tasks = next(c for c in coord.controllers if c.domain == "tasks")
    hass.states.async_set("vacuum.roomba", "docked")
    hass.states.async_set("binary_sensor.presence_cellar", "off")
    await coord.force_recompute()

    with frozen_clock("2026-06-22 10:00:00") as clock:
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        assert start
        start.clear()

        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()

        # the hand pauses at the device and the integration answers
        # with an error — the run reads the pause it is, and waits
        hass.states.async_set("vacuum.roomba", "error")
        await coord.force_recompute()
        await coord.force_recompute()
        assert tasks._runs, "a standing error is the hand's pause"
        assert (
            hass.states.get("sensor.dynamic_environment_cellar_cleaning").state
            == "paused"
        ), "the room reads the pause, not a failure"
        clock.tick(timedelta(minutes=30))
        await coord.force_recompute()
        assert tasks._runs, "the pause is honoured for as long as it stands"
        assert not tasks.next_attempt_for("cellar")
        assert not start, "the scheduler does not fight the hand"

        # freed — it drives on as if nothing had happened
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        assert (
            hass.states.get("sensor.dynamic_environment_cellar_cleaning").state
            == "cleaning"
        )


async def test_a_robot_that_never_left_its_dock_is_still_a_failed_attempt(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-145 keeps the real failure failing.

    A pause is a hand on a *moving* robot. A dispatch the robot never
    moved on — it never reported a single cleaning metre — is a failed
    start, not a household's hand: the grace ends the attempt and the
    room is owed its retry."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    await setup_de(hass, _raw_cellar_floor(floor.floor_id))
    coord = coord_of(hass)
    tasks = next(c for c in coord.controllers if c.domain == "tasks")
    hass.states.async_set("vacuum.roomba", "docked")
    hass.states.async_set("binary_sensor.presence_cellar", "off")
    await coord.force_recompute()

    with frozen_clock("2026-06-22 10:00:00") as clock:
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        assert start
        start.clear()

        # the order went out and the robot never moved
        clock.tick(timedelta(minutes=11))
        await coord.force_recompute()
        assert not tasks._runs, "a dispatch that never started ends"
        assert tasks.next_attempt_for("cellar") == dt_util.now() + timedelta(
            minutes=15
        ), "a failed start is retried — a paused run never"
        assert not start


async def test_the_queue_walks_past_a_room_it_cannot_reach(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-140 asks it plainly: several rooms queued, one of them
    shut off. The robot serves the reachable ones one by one, the shut
    one stays in the queue with its one ask, and when the way opens it
    gets its turn — the robot home meanwhile, waiting its rest out."""
    start = async_mock_service(hass, "vacuum", "start")
    push = async_mock_service(hass, "notify", "cellar_phone")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    door = "binary_sensor.door_cellar_hall"
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00") as clock:
        await setup_de(
            hass,
            _raw_cellar_floor(
                floor.floor_id,
                cellar={
                    "blocked_message": ("Robot stands before {room} — open the door")
                },
                edges=[{"sensor": door, "between": ["cellar", "hall"]}],
                rooms={"study": _STUDY},
                ready_min=0,
            ),
        )
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")
        hass.states.async_set(door, "closed")

        def queued() -> str:
            return hass.states.get("sensor.dynamic_environment_cleaning_queue").state

        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar", "study"]}, blocking=True
        )
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert start and set(tasks._runs) == {"study"}, (
            "the shut room is skipped, the reachable one served"
        )
        assert queued() == "Study → Cellar", "the shut room keeps its place"
        asks = [c for c in push if "open the door" in str(c.data)]
        assert len(asks) == 1, (
            "the hand-queued room shut off asks its household too (D-2026-142)"
        )
        push.clear()

        # the study is cleaned properly — the robot comes home, the
        # cellar is still shut, so nothing leaves
        start.clear()
        hass.states.async_set("vacuum.roomba", "cleaning")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        await coord.force_recompute()
        hass.states.async_set("vacuum.roomba", "docked")
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        assert not start, "an unreachable room earns no dispatch"
        # the landing waits out the dock chore (D-2026-189) — only the
        # held landing frees the queue's view
        clock.tick(timedelta(minutes=2))
        await coord.force_recompute()
        assert queued() == "Cellar", "it waits in the queue, not in the dock's way"
        assert not [c for c in push if "open the door" in str(c.data)], (
            "one ask per episode — the wait repeats, the message does not"
        )

        # the household opens the door — the queue hands it over
        start.clear()
        hass.states.async_set(door, "open")
        await coord.force_recompute()
        assert start and set(tasks._runs) == {"cellar"}, (
            "the opened way takes the next turn, in queue order"
        )


# --------------------------- the robot's device shows its own plan (D-2026-138)


async def test_the_robot_carries_its_own_plan(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-138: whoever stands at the robot's card sees which rooms
    wait for it — the household's plan, filtered to this one machine,
    lives as its own "cleaning planned" sensor on the robot's device."""
    start = async_mock_service(hass, "vacuum", "start")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    area_registry.async_create("Study", floor_id=floor.floor_id)
    from homeassistant.helpers import device_registry as device_registry
    from homeassistant.helpers import entity_registry as entity_registry

    hub = MockConfigEntry(domain="test", data={})
    hub.add_to_hass(hass)
    device = device_registry.async_get(hass).async_get_or_create(
        config_entry_id=hub.entry_id, identifiers={("test", "roomba")}
    )
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "vacuum",
        "test",
        "roomba-uid",
        suggested_object_id="roomba",
        device_id=device.id,
    )
    hass.states.async_set("vacuum.roomba", "docked")
    planned = "sensor.dynamic_environment_cleaning_plan_roomba"
    with frozen_clock("2026-06-22 10:00:00"):
        await setup_de(
            hass,
            _raw_cellar_floor(floor.floor_id, ready_min=0, rooms={"study": _STUDY}),
        )
        coord = coord_of(hass)
        entry = reg.async_get(planned)
        assert entry is not None and entry.device_id == device.id, [
            "the robot's plan lives on the robot's device"
        ]
        assert hass.states.get(planned).state == "idle"

        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["cellar"]}, blocking=True
        )
        await coord.force_recompute()
        assert start, "the cellar leaves"
        await hass.services.async_call(
            DOMAIN, "schedule_clean", {"area_id": ["study"]}, blocking=True
        )
        await coord.force_recompute()
        assert hass.states.get(planned).state == "Cellar → Study", [
            "the plan this robot is told to run shows on its own card"
        ]
        assert [
            row["state"] for row in hass.states.get(planned).attributes["plan"]
        ] == [
            "running",
            "queued",
        ]


# ------------------------------------------- unknown is not absence (D-2026-128)


async def test_unknown_presence_is_not_absence(hass: HomeAssistant) -> None:
    """D-2026-128: a room whose presence sensors are all unavailable is
    ignorant, not empty. It must not settle into the Eco setback — no
    absence clock runs on nobody's word; Auto keeps the schedule's face.
    When a witness comes back and reads empty, the clock restarts and
    the setback may finally walk in."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    room_sensor = "sensor.dynamic_environment_living_room_hypothetical"
    away_sensor = "sensor.dynamic_environment_living_room_away_for"
    with frozen_clock("2026-06-15 12:00:00") as clock:
        await setup_de(hass)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()

        # the witness goes dark — the room knows nothing now
        hass.states.async_set("binary_sensor.presence_lr", "unavailable")
        await coord.force_recompute()
        face = hass.states.get(room_sensor).state

        # four hours of ignorance — longer than eco_delay_min (30)
        clock.tick(timedelta(hours=4))
        await coord.force_recompute()
        assert hass.states.get(room_sensor).state == face, [
            "ignorance never earns the Eco setback"
        ]
        assert hass.states.get(away_sensor).state == "unknown", [
            "no absence clock runs in ignorance"
        ]

        # a witness returns and reads empty — the clock restarts, so the
        # setback still needs its full delay from now on
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()
        assert hass.states.get(away_sensor).state in ("0.0", "0")
        assert hass.states.get(room_sensor).state == face
        clock.tick(timedelta(minutes=45))  # past eco_delay_min
        await coord.force_recompute()
        assert hass.states.get(room_sensor).state == "Eco", [
            "a measured-empty room earns its setback"
        ]


# -------------------------------------- a dark bed is still night (D-2026-129)


async def test_a_dark_bed_is_still_night(hass: HomeAssistant) -> None:
    """D-2026-129: an unavailable bed sensor is not an empty bed. While
    the wake band runs and nobody's night is *measurably* over, the
    bedroom keeps living its night — the hypothetical says Schlafen —
    until a reading says empty or the band itself ends."""
    from homeassistant.helpers import entity_registry as entity_registry

    raw = raw_for_test_house()  # rene's band: Mon-Fri 06:30-07:30
    person = raw["global"]["persons"][0]
    person["bedroom"] = "living_room"
    person["bed_sides"] = [
        {"name": "left", "side": "left", "entity": "binary_sensor.bed_left"}
    ]
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "binary_sensor",
        "template",
        "bed-left-uid",
        suggested_object_id="bed_left",
    )
    reg.async_update_entity("binary_sensor.bed_left", area_id="living_room")
    seed_entity_states(hass, raw)
    house_sensor = "sensor.dynamic_environment_house_mode_hypothetical"
    room_sensor = "sensor.dynamic_environment_living_room_hypothetical"
    with frozen_clock("2026-06-15 07:00:00"):  # Monday, inside the band
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("binary_sensor.bed_left", "unavailable")
        await coord.force_recompute()
        # the day outside has its face — but nobody measured this night
        # to be over, so the room is still sleeping
        assert hass.states.get(house_sensor).state == "Morning"
        assert hass.states.get(room_sensor).state == "Sleep", [
            "a dark bed is not an empty bed"
        ]
        assert coord.areas["living_room"].wake_held

        # a reading comes back and says empty — the night is over now
        hass.states.async_set("binary_sensor.bed_left", "off")
        await coord.force_recompute()
        assert hass.states.get(room_sensor).state == "Morning"


async def test_a_wake_band_alone_carries_the_night(hass: HomeAssistant) -> None:
    """D-2026-129: with no bed sensor at all, the wake band alone carries
    the night — inside it the bedroom's face is Schlafen, and at its end
    the morning releases whatever still sleeps there."""
    raw = raw_for_test_house()  # rene's band: Mon-Fri 06:30-07:30
    raw["global"]["persons"][0]["bedroom"] = "living_room"
    room_sensor = "sensor.dynamic_environment_living_room_hypothetical"
    with frozen_clock("2026-06-15 07:00:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()
        assert hass.states.get(room_sensor).state == "Sleep"

        clock.tick(timedelta(minutes=45))  # past 07:30 — the band's end
        coord._flip_times["living_room"] = dt_util.now()  # ignore the Eco ladder
        await coord.force_recompute()
        assert hass.states.get(room_sensor).state == "Morning"


# --------------------------------- consideration is the room's own night (D-2026-136)


async def test_a_solo_sleeper_is_taken_consideration_for(
    hass: HomeAssistant,
) -> None:
    """D-2026-136: consideration needs neither two people nor a bed
    sensor — the room's night is the whole reason. Inside the wake band
    the room takes care of its sleeper; the band's end releases it just
    like it releases the room itself. The old two-person window could
    never have seen this night at all."""
    raw = raw_for_test_house()  # rene's band: Mon-Fri 06:30-07:30
    raw["global"]["persons"][0]["bedroom"] = "living_room"
    with frozen_clock("2026-06-15 07:00:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        room = coord.areas["living_room"]
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()
        assert room.consideration

        clock.tick(timedelta(minutes=45))  # past 07:30 — the band's end
        coord._flip_times["living_room"] = dt_util.now()  # ignore the Eco ladder
        await coord.force_recompute()
        assert not room.consideration


async def test_a_measured_empty_bed_ends_the_consideration(
    hass: HomeAssistant,
) -> None:
    """D-2026-136: consideration follows the wake doctrine — inside the
    band the night holds, and the moment a bed reports *empty* the
    morning's proof ends it. One clock, not two."""
    raw = raw_for_test_house()
    person = raw["global"]["persons"][0]
    person["bedroom"] = "living_room"
    person["bed_sides"] = [
        {"name": "left", "side": "left", "entity": "binary_sensor.bed_left"}
    ]
    _wire_bed_side(hass)
    with frozen_clock("2026-06-15 07:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        room = coord.areas["living_room"]
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("binary_sensor.bed_left", "on")
        await coord.force_recompute()
        assert room.consideration

        hass.states.async_set("binary_sensor.bed_left", "off")
        await coord.force_recompute()
        assert not room.consideration


async def test_the_tucked_in_room_takes_consideration(
    hass: HomeAssistant,
) -> None:
    """D-2026-136: a room that tucked itself in (D-2026-131) sleeps —
    and while it sleeps it takes care, robot and main light waiting,
    even without a single bed sensor in the house."""
    raw = raw_for_test_house()  # night rest: 22:30 - 06:30
    _auto_night_room(raw, sleep_fallback_min=30)
    with frozen_clock("2026-06-15 22:35:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        room = coord.areas["living_room"]
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()
        assert not room.consideration  # not tucked in yet, no reason yet
        clock.tick(timedelta(minutes=32))  # 23:07 - half an hour of silence
        await coord.force_recompute()
        assert room.auto_night and room.consideration


# ------------------------------------- the alarm strikes the human waits (D-2026-130)


def _alarm_bedroom(raw: dict, up_at: str, up_time: str = "07:00") -> None:
    """Wire the test house's living room as an alarm bedroom with one
    opening (D-2026-130 fixtures)."""
    person = raw["global"]["persons"][0]
    person["bedroom"] = "living_room"
    person["wake_times"] = [{"days": [0, 1, 2, 3, 4], "start": "07:00", "end": "08:00"}]
    person["alarm"] = "binary_sensor.rene_alarm"
    lr = raw["areas"]["living_room"]
    lr["domains"][DOMAIN_SHADING] = True
    lr["windows"] = [
        {
            "id": "west",
            "cover": "cover.lr_west",
            "azimuth": 270.0,
            "down_at": "night_rest",
            "up_at": up_at,
            "up_time": up_time,
        }
    ]


async def _close_the_night(hass: HomeAssistant, coord, moves, west_moves) -> None:
    """Close the opening with the night rest and report its arrival."""
    coord.async_set_select(None, "Sleep")
    await coord.force_recompute()
    assert west_moves() == [100]
    from homeassistant.core import Context

    hass.states.async_set(
        "cover.lr_west",
        "closed",
        {"current_position": 100},
        context=Context(parent_id="device-update"),
    )
    moves.clear()
    coord.async_set_select(None, "Auto")
    await coord.force_recompute()


async def test_the_rung_alarm_strikes_the_fixed_hour(hass: HomeAssistant) -> None:
    """D-2026-130/186: an alarm that has been answered is the higher
    human word than a fixed up time - the opening rises at the alarm's
    silence, not at the hour someone once typed in. While it still
    speaks, the blinds hold."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    _alarm_bedroom(raw, "time", "07:00")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    room = coord.areas["living_room"]
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.rene_alarm", "off")
    hass.states.async_set("cover.lr_west", "open", {"current_position": 0})
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 100.0, "elevation": 5.0}
    )
    west = lambda: [  # noqa: E731
        c.data["position"] for c in moves if "cover.lr_west" in _cover_targets(c)
    ]
    with frozen_clock("2026-06-22 06:30:00"):  # Monday, light out already
        await _close_the_night(hass, coord, moves, west)
        # 06:30 - before the fixed hour, nothing has proven a morning:
        # the fixed hour stands, and it may not open even at the gate
        assert west() == []
        assert room.wake_held and not room.wake_released
        hass.states.async_set("binary_sensor.rene_alarm", "on")
        await coord.force_recompute()
        # while the alarm speaks the blinds stay down (D-2026-186) -
        # blinds and alarm rising in one second is the shock of a life
        assert not room.wake_released, "the ringing is not yet the morning"
        assert west() == []
        # silenced - the answered alarm is the morning's proof, and the
        # typed hour falls
        hass.states.async_set("binary_sensor.rene_alarm", "off")
        await coord.force_recompute()
        assert room.wake_released
        assert west() == [0], "the answered alarm outranks the fixed hour"


async def test_a_woken_bedroom_rises_at_dawn_not_at_morning_light(
    hass: HomeAssistant,
) -> None:
    """D-2026-130/186: the +6° wish is spoken for the sleeper - once the
    room's night has proven over - the alarm answered in silence -
    dawn is light enough to rise at. While the alarm speaks, it holds."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    _alarm_bedroom(raw, "morning")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    room = coord.areas["living_room"]
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.rene_alarm", "off")
    hass.states.async_set("cover.lr_west", "open", {"current_position": 0})
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 100.0, "elevation": 0.0}
    )  # between the dawn line and the +6° wish
    west = lambda: [  # noqa: E731
        c.data["position"] for c in moves if "cover.lr_west" in _cover_targets(c)
    ]
    with frozen_clock("2026-06-22 06:30:00"):
        await _close_the_night(hass, coord, moves, west)
        assert west() == [], "the +6° wish stands while the night rules"
        assert room.wake_held and not room.wake_released
        hass.states.async_set("binary_sensor.rene_alarm", "on")
        await coord.force_recompute()
        # the ringing alone is not the morning - no blind rises against
        # the alarm that is still speaking (D-2026-186)
        assert not room.wake_released
        assert west() == []
        hass.states.async_set("binary_sensor.rene_alarm", "off")
        await coord.force_recompute()
        assert room.wake_released, "silence after the ring is the night's end"
        assert west() == [0], "nobody sleeps - dawn is morning enough"


async def test_nothing_proven_keeps_the_fixed_hour(hass: HomeAssistant) -> None:
    """D-2026-130: a Sunday morning nothing could hold has no morning
    proof - no alarm rang, no bed was read, no band ran out. The fixed
    hour stands untouched, and no release opens the opening early."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    _alarm_bedroom(raw, "time", "07:00")
    await setup_de(hass, raw)
    coord = coord_of(hass)
    room = coord.areas["living_room"]
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.rene_alarm", "off")
    hass.states.async_set("cover.lr_west", "open", {"current_position": 0})
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 100.0, "elevation": 5.0}
    )
    west = lambda: [  # noqa: E731
        c.data["position"] for c in moves if "cover.lr_west" in _cover_targets(c)
    ]
    with frozen_clock("2026-06-21 06:30:00") as clock:  # Sunday - no band
        await _close_the_night(hass, coord, moves, west)
        # the gate never held (no band, no bed) - and nothing proves a
        # morning, so no release strikes the hour
        assert not room.wake_held and not room.wake_released
        assert west() == [], "without proof the typed hour is the whole truth"
        clock.tick(timedelta(minutes=35))  # past 07:00
        await coord.force_recompute()
        assert west() == [0], "the hour itself still opens it"


# ------------------------------------------------ auto night (D-2026-131)


def _auto_night_room(raw: dict, **minutes: int) -> None:
    """Let the test house's living room go to bed on its own."""
    lr = raw["areas"]["living_room"]
    lr["auto_sleep"] = True
    lr.update(minutes)


def _wire_bed_side(hass: HomeAssistant) -> None:
    """One bed side, mapped into the living room."""
    from homeassistant.helpers import entity_registry as entity_registry

    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "binary_sensor",
        "template",
        "bed-left-uid",
        suggested_object_id="bed_left",
    )
    reg.async_update_entity("binary_sensor.bed_left", area_id="living_room")


async def test_the_plan_engine_tucks_the_room_in(hass: HomeAssistant) -> None:
    """D-2026-131 without any bed witness: the night window opens, the
    room stays silent - and it falls asleep on its own. The window's
    own end is what wakes it again."""
    raw = raw_for_test_house()  # night rest: 22:30 - 06:30
    _auto_night_room(raw, sleep_fallback_min=30)
    room_sensor = "sensor.dynamic_environment_living_room_hypothetical"
    with frozen_clock("2026-06-15 22:35:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        room = coord.areas["living_room"]
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()
        assert not room.auto_night and room.mode != "Sleep"
        clock.tick(timedelta(minutes=26))  # 23:01 - silence, not yet enough
        await coord.force_recompute()
        assert not room.auto_night
        clock.tick(timedelta(minutes=6))  # 23:07 - half an hour of silence
        await coord.force_recompute()
        assert room.auto_night and room.mode == "Sleep"
        assert hass.states.get(room_sensor).state == "Sleep"
        clock.tick(timedelta(hours=7, minutes=25))  # 06:32 - window ends
        await coord.force_recompute()
        assert not room.auto_night and room.mode != "Sleep"


async def test_a_brief_visit_does_not_tuck_in(hass: HomeAssistant) -> None:
    """D-2026-131: going to bed for a quick fetch is not going to bed -
    the occupied minutes only count when they run in one stretch."""
    raw = raw_for_test_house()
    _auto_night_room(raw, sleep_fallback_min=600)  # witness engine alone
    raw["global"]["persons"][0]["bed_sides"] = [
        {"name": "left", "side": "left", "entity": "binary_sensor.bed_left"}
    ]
    _wire_bed_side(hass)
    with frozen_clock("2026-06-15 22:35:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        room = coord.areas["living_room"]
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.bed_left", "off")
        await coord.force_recompute()
        # 22:40 - in for three minutes, out again
        clock.tick(timedelta(minutes=5))
        hass.states.async_set("binary_sensor.bed_left", "on")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=3))
        hass.states.async_set("binary_sensor.bed_left", "off")
        await coord.force_recompute()
        assert not room.auto_night, "a fetch never sleeps"
        # 22:50 - this time for real
        clock.tick(timedelta(minutes=4))
        hass.states.async_set("binary_sensor.bed_left", "on")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=6))
        await coord.force_recompute()
        assert room.auto_night and room.mode == "Sleep"


async def test_the_playing_veto_delays_until_silence_tucks_in(
    hass: HomeAssistant,
) -> None:
    """D-2026-131: whoever listens in bed is not sleeping yet - the
    room's speaker vetoes, and the fallback counts from the silence.
    Once the room sleeps, the veto no longer bites: it opened no door."""
    raw = raw_for_test_house()
    _auto_night_room(raw, sleep_fallback_min=30)
    with frozen_clock("2026-06-15 22:35:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        room = coord.areas["living_room"]
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("media_player.living_room", "playing")
        await coord.force_recompute()
        clock.tick(timedelta(hours=1))  # an hour of radio - no night
        await coord.force_recompute()
        assert not room.auto_night
        hass.states.async_set("media_player.living_room", "idle")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=25))  # silence still young
        await coord.force_recompute()
        assert not room.auto_night
        clock.tick(timedelta(minutes=8))  # 00:08 - silence matured
        await coord.force_recompute()
        assert room.auto_night and room.mode == "Sleep"
        # the radio starts again - the night is already being slept
        hass.states.async_set("media_player.living_room", "playing")
        await coord.force_recompute()
        assert room.auto_night, "a veto is a doorkeeper, not a bouncer"


async def test_getting_up_gives_the_room_back(hass: HomeAssistant) -> None:
    """D-2026-131: rising in the night releases the room after the
    empty bed has held its minutes - and while it sleeps, a hand's
    Manual still stands above the auto night."""
    raw = raw_for_test_house()
    _auto_night_room(raw, sleep_fallback_min=600, sleep_release_min=25)
    raw["global"]["persons"][0]["bed_sides"] = [
        {"name": "left", "side": "left", "entity": "binary_sensor.bed_left"}
    ]
    _wire_bed_side(hass)
    with frozen_clock("2026-06-15 22:35:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        room = coord.areas["living_room"]
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.bed_left", "on")
        clock.tick(timedelta(minutes=10))  # 22:45 - in bed
        await coord.force_recompute()
        clock.tick(timedelta(minutes=6))  # six settled minutes
        await coord.force_recompute()
        assert room.auto_night and room.mode == "Sleep"
        # 23:21 - up for water; a quarter of an empty bed is still night
        clock.tick(timedelta(minutes=30))
        hass.states.async_set("binary_sensor.bed_left", "off")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=15))
        await coord.force_recompute()
        assert room.auto_night, "fifteen minutes of empty are not rising"
        # a hand's Manual outranks even a sleeping room
        coord.async_set_select("living_room", "Manual")
        await coord.force_recompute()
        assert room.mode == "Manual"
        coord.async_set_select("living_room", "Follow house")
        await coord.force_recompute()
        assert room.mode == "Sleep"
        # 23:50 - the empty bed has held long: the night lets go
        clock.tick(timedelta(minutes=20))
        await coord.force_recompute()
        assert not room.auto_night and room.mode != "Sleep"


async def test_white_noise_is_a_sleep_aid_not_a_veto(
    hass: HomeAssistant,
) -> None:
    """D-2026-131: a white-noise machine plays for sleep - a speaker
    declared a sleep aid never vetoes the auto night, no matter how
    long it runs."""
    raw = raw_for_test_house()
    _auto_night_room(raw, sleep_fallback_min=30)
    raw["areas"]["living_room"]["entities"] = {
        "media_player.living_room": {"sleep_aid": True}
    }
    with frozen_clock("2026-06-15 22:35:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        room = coord.areas["living_room"]
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("media_player.living_room", "playing")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=35))  # half an hour of soft hissing
        await coord.force_recompute()
        assert room.auto_night and room.mode == "Sleep", [
            "white noise is a sleep aid, not a witness of the living"
        ]


async def test_a_zero_delay_never_earns_eco_from_ignorance(
    hass: HomeAssistant,
) -> None:
    """D-2026-132: eco_delay_min 0 says "set back the moment a witness
    reads empty" - it never says "set back while nobody is measuring".
    Ignorance has no length, so it can never be long enough."""
    raw = raw_for_test_house()
    raw["areas"]["living_room"]["bounds"] = {"eco_delay_min": 0}
    room_sensor = "sensor.dynamic_environment_living_room_hypothetical"
    with frozen_clock("2026-06-15 12:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        # the witness stays silent - the room knows nothing of itself
        hass.states.async_set("binary_sensor.presence_lr", "unavailable")
        await coord.force_recompute()
        face = hass.states.get(room_sensor).state
        assert face != "Eco", "an unwitnessed room never earns the setback"
        # a witness reads empty - with zero delay that earns it at once
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()
        assert hass.states.get(room_sensor).state == "Eco", [
            "zero delay still pays out on measurements"
        ]


async def test_the_house_never_reads_its_own_reports(
    hass: HomeAssistant, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-133: the integration's own ``occupied`` sensor sits in the
    room's area on the room's controller device and carries the
    occupancy class - auto-discovery must never claim it as evidence.
    A room of its own reports would read itself empty forever and earn
    every absence setback from nothing."""
    area_registry.async_create("Living Room")  # the live-house setting
    raw = raw_for_test_house()
    raw["areas"]["living_room"]["roles"].pop("presence", None)
    raw["areas"]["living_room"]["bounds"] = {"eco_delay_min": 0}
    occupied = "binary_sensor.dynamic_environment_living_room_occupied"
    away = "sensor.dynamic_environment_living_room_away_for"
    face = "sensor.dynamic_environment_living_room_hypothetical"
    with frozen_clock("2026-06-15 12:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        await coord.force_recompute()
        # the report itself exists and says empty - and proves nothing
        assert hass.states.get(occupied).state == "off"
        assert hass.states.get(away).state == "unknown"
        await coord.force_recompute()
        assert hass.states.get(face).state != "Eco", [
            "a room must never earn its setback by listening to itself"
        ]


# ------------------- what one sleeping night taught (D-2026-143)


async def test_a_sleeping_house_defers_the_auto_release(
    hass: HomeAssistant,
) -> None:
    """D-2026-143/149: the release window sleeps while the household sleeps.

    The kitchen blind was pulled down by hand; hours later the global
    window runs out — in the middle of the collective night. Handing
    the device back then would move it alone around sleeping people,
    so the release only marks the hold *waiting*: the pin stands,
    nothing moves. The morning does not errand for it either — the
    hold rides the automation's own wave and rises with the others."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        await coord.force_recompute()
        # a hand pulls the kitchen blind all the way down
        hass.states.async_set("cover.kitchen_west", "open", {"current_position": 0})
        await hass.async_block_till_done()
        hass.states.async_set("cover.kitchen_west", "closed", {"current_position": 100})
        await hass.async_block_till_done()
        kitchen = coord.areas["kitchen"]
        assert kitchen.held.keys() == {"cover.kitchen_west"}
        # the bedroom turns in and the house sleeps with it
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"

        # the window runs out during the night — the pin stands, waiting
        kitchen.held["cover.kitchen_west"] = dt_util.now() - timedelta(hours=7)
        moves.clear()
        await coord.force_recompute()
        assert kitchen.held.keys() == {"cover.kitchen_west"}, (
            "no device is handed back while the household sleeps"
        )
        assert kitchen.held_pending == {"cover.kitchen_west"}, (
            "the due release waits for a moment that moves it unobtrusively"
        )
        assert not moves, "and no cover moves around the sleepers"

        # the bedroom gets up — but the very tick the house wakes on is
        # still a quiet one: no solo errand in the waking moment either
        coord.async_set_select("living_room", "Follow house")
        await coord.force_recompute()
        assert coord.house.mode != "Sleep"
        assert kitchen.held.keys() == {"cover.kitchen_west"}
        assert not moves, "the waking house sends no lone blind on its way"

        # the morning wave: first light opens the blinds by themselves —
        # and the waiting hold rides along with all the others
        clock.tick(timedelta(hours=8))  # 07:00, June dawn
        hass.states.async_set(
            "sun.sun", "above_horizon", {"azimuth": 100.0, "elevation": -5.0}
        )
        moves.clear()
        await coord.force_recompute()
        assert moves, "the automation opens the blinds of its own accord"
        assert kitchen.held.keys() == set(), "the waiting hold rode along"
        assert kitchen.held_pending == set()


async def test_an_emptied_room_gives_its_blinds_back_aloud(
    hass: HomeAssistant,
) -> None:
    """D-2026-157: the hush protects sleep, not empty rooms.

    Someone closes a blind halfway in the sleeping household's kitchen
    and leaves: the room keeps no night, its emptiness is presence's
    own proof that nobody is there to be woken — so the release speaks
    like any ordinary hour and the night's own pass takes the cover
    down with the others. Whoever left it could have closed it fully
    by hand and trusted the house instead."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        kitchen = coord.areas["kitchen"]
        hass.states.async_set("binary_sensor.kitchen_motion", "on")
        hass.states.async_set(
            "sun.sun", "below_horizon", {"azimuth": 320.0, "elevation": -20.0}
        )
        await coord.force_recompute()
        # a hand pulls the blind halfway down and the person leaves
        hass.states.async_set("cover.kitchen_blind", "open", {"current_position": 100})
        hass.states.async_set(
            "cover.kitchen_blind", "closing", {"current_position": 40}
        )
        await hass.async_block_till_done()
        assert kitchen.held.keys() == {"cover.kitchen_blind"}
        assert kitchen.held_down == {"cover.kitchen_blind"}
        moves.clear()
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        await coord.force_recompute()
        assert kitchen.held.keys() == set() and kitchen.held_pending == set(), (
            "an emptied room that keeps no night gives its blinds back at once"
        )
        assert any("cover.kitchen_blind" in _cover_targets(c) for c in moves), (
            "the night's own pass closes the cover with the others"
        )


async def test_the_sleeping_room_keeps_quiet_when_it_empties(
    hass: HomeAssistant,
) -> None:
    """D-2026-157's border: a room that keeps its night stays silent.

    The bedroom may empty at dawn while the household still sleeps —
    whoever slept there might be asleep in the next room. The night's
    calm (D-2026-149/151) stands untouched there: the emptying hand
    only marks itself waiting, and no cover travels."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    _house_night(raw)
    lr = raw["areas"]["living_room"]
    lr["domains"][DOMAIN_SHADING] = True
    lr["membership"].append("cover.lr_blind")
    lr["roles"]["blinds"] = ["cover.lr_blind"]
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        living = coord.areas["living_room"]
        hass.states.async_set("binary_sensor.presence_lr", "on")
        await coord.force_recompute()
        hass.states.async_set("cover.lr_blind", "open", {"current_position": 100})
        hass.states.async_set("cover.lr_blind", "closing", {"current_position": 40})
        await hass.async_block_till_done()
        assert living.held.keys() == {"cover.lr_blind"}
        assert living.held_down == {"cover.lr_blind"}
        moves.clear()
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()
        assert living.held.keys() == {"cover.lr_blind"}, (
            "the room that keeps its night hands nothing back aloud"
        )
        assert living.held_pending == {"cover.lr_blind"}, (
            "the release only marks itself waiting, as the calm release knows it"
        )
        assert all("cover.lr_blind" not in _cover_targets(c) for c in moves), (
            "and no blind travels around the sleepers"
        )


async def test_the_night_finishes_a_downward_hand(hass: HomeAssistant) -> None:
    """D-2026-157: where emptiness is never measured, the night finishes
    what the hand began.

    A room without presence sensorry is never seen empty — its holds
    fall due at the timer alone, and the calm release would leave a
    half-closed blind standing open until the morning plan. The
    household's verdict: the night may *complete* a hand that was seen
    closing — the cover is insulation, and the completion travels with
    the night's own pass, so it is the one loud return worth hearing."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    _house_night(raw)
    raw["areas"]["kitchen"]["membership"].remove("binary_sensor.kitchen_motion")
    raw["areas"]["kitchen"]["roles"].pop("presence")
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        hass.states.async_set(
            "sun.sun", "below_horizon", {"azimuth": 320.0, "elevation": -20.0}
        )
        await coord.force_recompute()
        kitchen = coord.areas["kitchen"]
        # a hand pulls the blind halfway down — and nobody sees it
        hass.states.async_set("cover.kitchen_blind", "open", {"current_position": 100})
        hass.states.async_set(
            "cover.kitchen_blind", "closing", {"current_position": 40}
        )
        await hass.async_block_till_done()
        assert kitchen.held.keys() == {"cover.kitchen_blind"}
        assert kitchen.held_down == {"cover.kitchen_blind"}, (
            "the hand was seen closing this cover"
        )
        # the release window runs out during the night
        kitchen.held["cover.kitchen_blind"] = dt_util.now() - timedelta(hours=7)
        moves.clear()
        await coord.force_recompute()
        assert kitchen.held.keys() == set() and kitchen.held_pending == set(), (
            "the night finished the hand instead of leaving it waiting"
        )
        assert kitchen.held_down == set()
        closing = [
            c.data["position"]
            for c in moves
            if "cover.kitchen_blind" in _cover_targets(c)
        ]
        assert closing == [0], "and it travelled down to the night position, never up"


async def test_an_upward_hand_outlives_the_night(hass: HomeAssistant) -> None:
    """D-2026-157's direction: the night completes a closing hand and
    never turns an opening one.

    Whoever pulled the blind *up* at night wanted exactly that — the
    night may not answer with the opposite travel. The hand stays
    standing through its due moment, waits, and the house only speaks
    again with the next plan."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    _house_night(raw)
    raw["areas"]["kitchen"]["membership"].remove("binary_sensor.kitchen_motion")
    raw["areas"]["kitchen"]["roles"].pop("presence")
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        hass.states.async_set(
            "sun.sun", "below_horizon", {"azimuth": 320.0, "elevation": -20.0}
        )
        await coord.force_recompute()
        kitchen = coord.areas["kitchen"]
        # a hand lifts the blind up — the opposite direction
        hass.states.async_set("cover.kitchen_blind", "closed", {"current_position": 0})
        hass.states.async_set(
            "cover.kitchen_blind", "opening", {"current_position": 70}
        )
        await hass.async_block_till_done()
        assert kitchen.held.keys() == {"cover.kitchen_blind"}
        assert kitchen.held_down == set(), "an upward hand is no one's permission"
        kitchen.held["cover.kitchen_blind"] = dt_util.now() - timedelta(hours=7)
        moves.clear()
        await coord.force_recompute()
        assert kitchen.held.keys() == {"cover.kitchen_blind"}, (
            "the upward hand stands through its due moment"
        )
        assert kitchen.held_pending == {"cover.kitchen_blind"}
        assert all("cover.kitchen_blind" not in _cover_targets(c) for c in moves)
        # the night re-asks its waits — and keeps sparing this one
        moves.clear()
        await coord.force_recompute()
        assert kitchen.held.keys() == {"cover.kitchen_blind"}


async def test_the_night_never_opens_a_cover(hass: HomeAssistant) -> None:
    """D-2026-157's invariant: the completion only travels down.

    A hand that closed the blind *deeper* than the night's own position
    left the cover beyond what the night wants — completing the hand
    now would mean opening it. The probe stays false, the release
    waits, and the cover stands where the hand left it."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    _house_night(raw)
    raw["areas"]["kitchen"]["bounds"] = {"night_blind_position": 40.0}
    raw["areas"]["kitchen"]["membership"].remove("binary_sensor.kitchen_motion")
    raw["areas"]["kitchen"]["roles"].pop("presence")
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        hass.states.async_set(
            "sun.sun", "below_horizon", {"azimuth": 320.0, "elevation": -20.0}
        )
        await coord.force_recompute()
        kitchen = coord.areas["kitchen"]
        # a hand closes the blind to 80 degrees — deeper than the
        # kitchen's night position of 40
        hass.states.async_set("cover.kitchen_blind", "open", {"current_position": 100})
        hass.states.async_set(
            "cover.kitchen_blind", "closing", {"current_position": 20}
        )
        await hass.async_block_till_done()
        assert kitchen.held_down == {"cover.kitchen_blind"}
        kitchen.held["cover.kitchen_blind"] = dt_util.now() - timedelta(hours=7)
        moves.clear()
        await coord.force_recompute()
        assert kitchen.held.keys() == {"cover.kitchen_blind"}, (
            "completing this hand would open — the night spares it"
        )
        assert kitchen.held_pending == {"cover.kitchen_blind"}
        assert all("cover.kitchen_blind" not in _cover_targets(c) for c in moves)


async def test_a_venting_window_keeps_the_hand(hass: HomeAssistant) -> None:
    """D-2026-157 x D-2026-37: over an open window no blind falls.

    The night's completion is economy, not a command of its own —
    while the vent owns the room's covers, the probe says no and the
    night never closes the held cover. What the vent's own pin wave
    does afterwards is the existing calm hand-back (D-2026-151): the
    cover goes back where the hand left it, and the vent takes it from
    there — a falling blind would fight the ventilation the contacts
    asked for."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    _house_night(raw)
    raw["areas"]["kitchen"]["membership"].remove("binary_sensor.kitchen_motion")
    raw["areas"]["kitchen"]["roles"].pop("presence")
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        hass.states.async_set(
            "sun.sun", "below_horizon", {"azimuth": 320.0, "elevation": -20.0}
        )
        hass.states.async_set("binary_sensor.kitchen_window", "on")
        await coord.force_recompute()
        kitchen = coord.areas["kitchen"]
        hass.states.async_set("cover.kitchen_blind", "open", {"current_position": 100})
        hass.states.async_set(
            "cover.kitchen_blind", "closing", {"current_position": 40}
        )
        await hass.async_block_till_done()
        assert kitchen.held_down == {"cover.kitchen_blind"}
        kitchen.held["cover.kitchen_blind"] = dt_util.now() - timedelta(hours=7)
        moves.clear()
        await coord.force_recompute()
        closing = [
            c.data["position"]
            for c in moves
            if "cover.kitchen_blind" in _cover_targets(c)
        ]
        assert closing == [], "the night commanded nothing to fall over the open window"
        assert kitchen.held.keys() == set() and kitchen.held_pending == set(), (
            "the vent's own pin wave carries the hand home quietly (D-2026-151)"
        )


async def test_the_hand_direction_survives_the_restart(hass: HomeAssistant) -> None:
    """D-2026-157 x D-2026-53: a wait outlives the boot, its direction
    with it.

    The night that finishes a downward hand must know which way the
    hand turned even after Home Assistant slept through it — the
    direction rides in the manual store beside its hold, and a restored
    closing hand is still completed, not spared."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    _house_night(raw)
    raw["areas"]["kitchen"]["membership"].remove("binary_sensor.kitchen_motion")
    raw["areas"]["kitchen"]["roles"].pop("presence")
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        entry = coord.entry
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        hass.states.async_set(
            "sun.sun", "below_horizon", {"azimuth": 320.0, "elevation": -20.0}
        )
        await coord.force_recompute()
        kitchen = coord.areas["kitchen"]
        hass.states.async_set("cover.kitchen_blind", "open", {"current_position": 100})
        hass.states.async_set(
            "cover.kitchen_blind", "closing", {"current_position": 40}
        )
        await hass.async_block_till_done()
        assert kitchen.held_down == {"cover.kitchen_blind"}
        await hass.async_block_till_done()  # let the manual store flush

        # "restart": fresh coordinators, same entry data
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        coord2 = coord_of(hass)
        kitchen2 = coord2.areas["kitchen"]
        assert kitchen2.held.keys() == {"cover.kitchen_blind"}
        assert kitchen2.held_down == {"cover.kitchen_blind"}, (
            "the direction of the hand survives the boot with its hold"
        )
        await coord2.force_recompute()
        kitchen2.held["cover.kitchen_blind"] = dt_util.now() - timedelta(hours=7)
        moves.clear()
        await coord2.force_recompute()
        assert kitchen2.held.keys() == set() and kitchen2.held_pending == set(), (
            "and the woken night still finishes the hand it was told about"
        )
        assert any("cover.kitchen_blind" in _cover_targets(c) for c in moves)


async def test_a_waiting_hold_rides_its_own_kind(hass: HomeAssistant) -> None:
    """D-2026-149 x D-2026-152: the wave decides, kind by kind — and
    only for kinds that can be heard.

    A silent lamp never waits at all: it goes straight back through
    the sleeping house, for a lamp at its target makes no noise. What
    can be heard waits — a blind keeps waiting until blinds move.
    Riding along means being part of the movement, and the household's
    night list (D-2026-144) retired into exactly this rule."""
    on = async_mock_service(hass, "light", "turn_on")
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        stale = dt_util.now() - timedelta(hours=7)
        kitchen = coord.areas["kitchen"]
        kitchen.held["cover.kitchen_west"] = stale
        kitchen.held["light.kitchen_ceiling"] = stale
        await coord.force_recompute()
        assert kitchen.held.keys() == {"cover.kitchen_west"}, (
            "lamps are silent — the lamp went back at once, through the night"
        )
        assert kitchen.held_pending == {"cover.kitchen_west"}, (
            "only what can be heard waits for a movement of its kind"
        )
        assert coord.house.mode == "Sleep", "waiting holds never wake the house"

        # the bedroom gets up at dawn — but the wake tick itself stays
        # quiet: no page turn of this tick may hand a device back alone
        clock.tick(timedelta(hours=8, minutes=15))  # 07:15, a work morning
        coord.async_set_select("living_room", "Follow house")
        await coord.force_recompute()
        assert coord.house.mode != "Sleep"
        assert kitchen.held_pending == {"cover.kitchen_west"}

        # someone walks into the dark living room: its lamps go on — a
        # lamp wave — and the waiting blind lets it pass, because it
        # waits for blinds, not for lamps
        hass.states.async_set("binary_sensor.presence_lr", "on")
        hass.states.async_set("sensor.lux_lr", "5", {"unit_of_measurement": "lx"})
        coord.areas["living_room"].smoother.value = 5.0  # skip the slow EMA
        on.clear()
        moves.clear()
        await coord.force_recompute()
        assert any(
            "lr_ceiling" in str(c.data) or "lr_floor_lamp" in str(c.data) for c in on
        ), "the automation lights the living room by itself"
        assert kitchen.held.keys() == {"cover.kitchen_west"}
        assert kitchen.held_pending == {"cover.kitchen_west"}, (
            "blinds moved in no such wave — the blind keeps waiting"
        )
        assert not moves, "and nobody fetched it on its own account"

        # the blinds' own wave: the rising sun opens them — the hold rides
        clock.tick(timedelta(hours=1))  # 08:15
        hass.states.async_set(
            "sun.sun", "above_horizon", {"azimuth": 100.0, "elevation": -5.0}
        )
        moves.clear()
        await coord.force_recompute()
        assert moves, "the automation opens the blinds of its own accord"
        assert kitchen.held.keys() == set() and kitchen.held_pending == set()


async def test_a_waiting_hold_survives_the_restart(
    hass: HomeAssistant,
) -> None:
    """D-2026-149: a wait that outlives Home Assistant keeps waiting.

    A release that fell due during the night is stored with the hold
    itself — after the restart it must not turn into the first lone
    device move of the boot, however eager the automation is."""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        entry = coord.entry
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        kitchen = coord.areas["kitchen"]
        kitchen.held["cover.kitchen_west"] = dt_util.now() - timedelta(hours=7)
        kitchen.held_seen.add("cover.kitchen_west")
        await coord.force_recompute()
        assert kitchen.held_pending == {"cover.kitchen_west"}

        # "restart": fresh coordinators, same entry data
        await hass.async_block_till_done()  # let the manual store flush
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        coord2 = coord_of(hass)
        moves.clear()
        await coord2.force_recompute()
        kitchen2 = coord2.areas["kitchen"]
        assert kitchen2.held.keys() == {"cover.kitchen_west"}
        assert kitchen2.held_pending == {"cover.kitchen_west"}, (
            "the wait survives the boot with the hold"
        )
        assert not moves, "and the awakened integration sends no lone blind"


async def test_agreement_still_hands_back_through_the_night(
    hass: HomeAssistant,
) -> None:
    """D-2026-149 x D-2026-115 x D-2026-152: a release that moves nothing
    is quiet.

    The calm release hushes every *move* — and since D-2026-152 even a
    lamp waits when the sheet has declared it loud (a clattering relay
    is no silent class). But where the house wants exactly what the
    held device already reports, the hand is over regardless of the
    hour: nothing moves, nobody is woken."""
    on = async_mock_service(hass, "light", "turn_on")
    off = async_mock_service(hass, "light", "turn_off")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    _house_night(raw)
    raw["areas"]["living_room"]["entities"] = {"light.lr_ceiling": {"noise": "loud"}}
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        living = coord.areas["living_room"]
        living.held["light.lr_ceiling"] = dt_util.now() - timedelta(hours=7)
        living.held_seen.add("light.lr_ceiling")
        await coord.force_recompute()
        assert living.held_pending == {"light.lr_ceiling"}, (
            "a lamp declared loud waits like a blind (D-2026-152)"
        )
        # the sleeping house wants the lamp dark — and it is dark
        hass.states.async_set("light.lr_ceiling", "off")
        on.clear()
        off.clear()
        await coord.force_recompute()
        assert living.held.keys() == set() and living.held_pending == set(), (
            "agreement ends the hand without a single move"
        )
        assert not on and not off


async def test_the_tick_the_house_falls_asleep_is_already_night(
    hass: HomeAssistant,
) -> None:
    """D-2026-147: the night's handback gate reads *this* tick's mode.

    The auto-release used to sit inside the fact pass and read the mode
    as the *previous* tick had resolved it. So in the very tick the
    household fell asleep, a held device whose window had run out was
    handed back a moment before the night was noticed. The pass now
    runs after the modes resolve: the tick that says Sleep also stands
    guard at once. (The kitchen keeps its own word here — a room whose
    mode turns with the house hands its holds back at the page turn
    itself, D-2026-115, a different matter entirely.)"""
    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["manual_release_h"] = 6
    raw["global"]["security_entity"] = "input_text.alarm"
    raw["global"]["security_armed_state"] = "armed_away"
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("kitchen", "Manual")
        await coord.force_recompute()
        assert coord.house.mode != "Sleep"
        kitchen = coord.areas["kitchen"]
        kitchen.held["cover.kitchen_west"] = dt_util.now() - timedelta(hours=7)
        kitchen.held_seen.add("cover.kitchen_west")

        # the alarm is armed for the night — the household sleeps *this*
        # tick, and the blind's release window is already run out
        hass.states.async_set("input_text.alarm", "armed_home")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep", "the house slept this tick"
        assert kitchen.mode == "Manual"
        assert kitchen.held.keys() == {"cover.kitchen_west"}, (
            "the night stands guard in its own first tick, not one late"
        )
        assert kitchen.held_pending == {"cover.kitchen_west"}, (
            "the due release only marks itself waiting (D-2026-149)"
        )
        assert not moves, "and no cover moves around the walk to bed"

        # the disarmed morning — but the very tick the house wakes on
        # is still a quiet one: the hold keeps waiting, it never errands
        # alone into the waking moment (D-2026-149)
        hass.states.async_set("input_text.alarm", "disarmed")
        await coord.force_recompute()
        assert coord.house.mode != "Sleep"
        assert kitchen.held.keys() == {"cover.kitchen_west"}
        assert kitchen.held_pending == {"cover.kitchen_west"}
        assert not moves, "the waking house sends no lone blind on its way"

        # the hand that set the kitchen's word gives it back too — a
        # human's pick needs no wave
        coord.async_set_select("kitchen", "Follow house")
        await coord.force_recompute()
        assert kitchen.held.keys() == set() and kitchen.held_pending == set()


async def test_retired_night_settings_load_and_vanish(
    hass: HomeAssistant,
) -> None:
    """D-2026-149: a store written before the calm release still loads.

    The wake timer and the night's hand-back list are gone — but an
    upgraded household's saved config may still carry them. They may
    neither break the load nor survive the next save."""
    from custom_components.dynamic_environment import models

    raw = raw_for_test_house()
    raw["global"]["house_night_wake_min"] = 7
    raw["global"]["night_release_controllers"] = ["shading"]
    await setup_de(hass, raw)
    coord = coord_of(hass)
    assert not hasattr(coord.config.global_, "house_night_wake_min")
    assert not hasattr(coord.config.global_, "night_release_controllers")
    stored = models.dump(coord.config)["global"]
    assert "house_night_wake_min" not in stored, "the save buries the timer"
    assert "night_release_controllers" not in stored, "and the night's list"


async def test_the_hypothetical_quotes_the_latched_night(
    hass: HomeAssistant,
) -> None:
    """D-2026-120/143/150: the theory lives the night the house lives.

    The hypothetical mode is what Auto would decide — and Auto's
    collective night is the latched one. Whoever is up in the kitchen
    at midnight lives their own room, not a new house day: the theory
    keeps answering "Sleep" for the house while the kitchen's own
    theory wakes with them."""
    raw = raw_for_test_house()
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"

        clock.tick(timedelta(hours=1))  # 00:00 - the night's water glass
        hass.states.async_set("binary_sensor.kitchen_motion", "on")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep", "a walk does not wake the house"
        hypo = hass.states.get("sensor.dynamic_environment_house_mode_hypothetical")
        assert hypo.state == "Sleep", (
            "the theory must not deny the night it is still living in"
        )
        assert hypo.attributes["source"] == "night"

        # the watcher who stays wins only their own room — the house's
        # theory keeps the night, the kitchen's own theory lets go
        clock.tick(timedelta(minutes=11))
        await coord.force_recompute()
        assert coord.house.mode == "Sleep", "the watcher never wakes the house"
        assert (
            hass.states.get("sensor.dynamic_environment_house_mode_hypothetical").state
            == "Sleep"
        )
        assert coord.areas["kitchen"].mode != "Sleep"
        assert coord.areas["kitchen"].hypothetical_mode != "Sleep"


async def test_an_armed_alarm_gets_its_morning_overlap(
    hass: HomeAssistant,
) -> None:
    """D-2026-117/143: the ring may trail the band's last minute.

    A wake band that ends at eight and an alarm that rings at eight
    are a race: the ring's signal can arrive seconds after the tick
    that ends the band, and the blinds would be up before the alarm
    ever spoke. An armed alarm that has not rung yet gets a short
    overlap past the band's end; a ring within it takes the full
    snooze, silence hands the morning over when the overlap runs out."""
    from homeassistant.helpers import entity_registry as entity_registry

    raw = _snooze_house(raw_for_test_house(), 10)
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "binary_sensor",
        "template",
        "bed-left-uid",
        suggested_object_id="bed_left",
    )
    reg.async_update_entity("binary_sensor.bed_left", area_id="living_room")
    seed_entity_states(hass, raw)
    hass.states.async_set("binary_sensor.alex_alarm", "off")
    hass.states.async_set("binary_sensor.bed_left", "on")
    hass.states.async_set("person.rene", "home")
    with frozen_clock("2026-06-22 07:55:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        lr = coord.areas["living_room"]
        assert lr.wake_held is True

        # 08:00 — the band ends and the alarm has not rung yet: an armed
        # alarm is owed the moment its ring may still need
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()
        assert lr.wake_held is True, "the morning waits its overlap for the ring"

        # 08:01 — the ring arrives late, past the band's end: from its
        # onset the full snooze speaks
        hass.states.async_set("binary_sensor.alex_alarm", "on")
        await coord.force_recompute()
        assert lr.wake_held is True, "the late ring is respected like any"


async def test_a_quiet_band_end_still_ends_the_morning(
    hass: HomeAssistant,
) -> None:
    """D-2026-143: the overlap is a courtesy to a ringing alarm, not a
    new alarm clock — a band that ends in silence to an armed alarm
    still hands over the morning once the overlap has run out."""
    from homeassistant.helpers import entity_registry as entity_registry

    raw = _snooze_house(raw_for_test_house(), 10)
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "binary_sensor",
        "template",
        "bed-left-uid",
        suggested_object_id="bed_left",
    )
    reg.async_update_entity("binary_sensor.bed_left", area_id="living_room")
    seed_entity_states(hass, raw)
    hass.states.async_set("binary_sensor.alex_alarm", "off")
    hass.states.async_set("binary_sensor.bed_left", "on")
    hass.states.async_set("person.rene", "home")
    with frozen_clock("2026-06-22 07:55:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        lr = coord.areas["living_room"]
        clock.tick(timedelta(minutes=5))
        await coord.force_recompute()
        assert lr.wake_held is True, "inside the overlap"
        clock.tick(timedelta(minutes=3))
        await coord.force_recompute()
        assert lr.wake_held is False, "silence was heard — the day begins"


async def test_a_timestamp_alarm_ends_the_night_at_its_moment(
    hass: HomeAssistant,
) -> None:
    """D-2026-148: a phone that reports its alarm as a timestamp and
    never lets Home Assistant see it ring still ends the night — the
    reported moment passing *is* the ring, the snooze starts there, and
    the morning proves itself long before the band's end."""
    from homeassistant.helpers import entity_registry as entity_registry

    raw = _snooze_house(raw_for_test_house(), 10)
    raw["global"]["persons"][0]["alarm"] = "sensor.rene_next_alarm"
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "binary_sensor", "template", "bed-left-uid", suggested_object_id="bed_left"
    )
    reg.async_update_entity("binary_sensor.bed_left", area_id="living_room")
    seed_entity_states(hass, raw)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.bed_left", "on")
    with frozen_clock("2026-06-22 06:30:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        lr = coord.areas["living_room"]
        rung = dt_util.now().replace(hour=6, minute=35, second=0, microsecond=0)
        hass.states.async_set("sensor.rene_next_alarm", rung.isoformat())
        await coord.force_recompute()
        assert lr.wake_held is True, "the coming moment holds the night"

        # 06:37 — the moment has passed and the phone has not moved:
        # the alarm has spoken, and the snooze is owed from the moment
        clock.tick(timedelta(minutes=7))
        await coord.force_recompute()
        assert lr.wake_held is True, "the ringing moment is respected like any"

        # 06:46 — the snooze ran out, but the phone still shows the
        # very moment: it re-rings, unsilenced (D-2026-186) — the night
        # holds and no blind rises against the alarm
        clock.tick(timedelta(minutes=9))
        await coord.force_recompute()
        assert lr.wake_held is True, "the unsilenced moment still holds"

        # dismissed — the phone reports tomorrow again: silence has
        # come, and the morning proves itself long before the band's
        # end
        hass.states.async_set(
            "sensor.rene_next_alarm", (rung + timedelta(days=1)).isoformat()
        )
        await coord.force_recompute()
        assert lr.wake_held is False, "the answered alarm ends the night early"


async def test_a_stale_timestamp_belongs_to_a_finished_night(
    hass: HomeAssistant,
) -> None:
    """D-2026-148: yesterday's dismissed alarm must not speak today.

    A timestamp sensor nobody dismissed can carry an old moment for
    days. Such a stale report is neither a ring nor an armed alarm
    waiting for one: the night stays the band's to end."""
    from homeassistant.helpers import entity_registry as entity_registry

    raw = _snooze_house(raw_for_test_house(), 10)
    raw["global"]["persons"][0]["alarm"] = "sensor.rene_next_alarm"
    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "binary_sensor", "template", "bed-left-uid", suggested_object_id="bed_left"
    )
    reg.async_update_entity("binary_sensor.bed_left", area_id="living_room")
    seed_entity_states(hass, raw)
    hass.states.async_set("person.rene", "home")
    hass.states.async_set("binary_sensor.bed_left", "on")
    with frozen_clock("2026-06-22 06:30:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        lr = coord.areas["living_room"]
        stale = (dt_util.now() - timedelta(days=1)).replace(
            hour=6, minute=35, second=0, microsecond=0
        )
        hass.states.async_set("sensor.rene_next_alarm", stale.isoformat())
        await coord.force_recompute()
        assert lr.wake_held is True, (
            "the running band holds, the stale moment stays silent"
        )

        # 08:03 — past the band and its courtesy: the morning proves
        # itself the ordinary way, the old timestamp never rang
        clock.tick(timedelta(minutes=93))
        await coord.force_recompute()
        assert lr.wake_held is False, "the band ends the morning, as ever"


async def test_a_set_alarm_holds_the_morning_past_the_band(
    hass: HomeAssistant,
) -> None:
    """D-2026-185/186: an alarm that is set outranks the wake band.

    The band's end is the morning's rule only for a morning no alarm
    was called for. A phone whose next alarm reads half an hour ahead
    is owed the whole night — the morning gate holds whatever the band
    decided. And the snooze is followed for as long as it lasts: while
    the phone still shows the very moment, the alarm has not been
    silenced and no blind rises. Silence — the phone moving on — or the
    day's own noon ends the night."""
    raw = _snooze_house(raw_for_test_house(), 10)
    raw["global"]["persons"][0]["alarm"] = "sensor.rene_next_alarm"
    from homeassistant.helpers import entity_registry as entity_registry

    reg = entity_registry.async_get(hass)
    reg.async_get_or_create(
        "binary_sensor", "template", "bed-left-uid", suggested_object_id="bed_left"
    )
    reg.async_update_entity("binary_sensor.bed_left", area_id="living_room")
    with frozen_clock("2026-06-22 08:05:00") as clock:  # band ran out 08:00
        await setup_de(hass, raw)
        coord = coord_of(hass)
        lr = coord.areas["living_room"]
        due = dt_util.now().replace(hour=8, minute=35, second=0, microsecond=0)
        hass.states.async_set("sensor.rene_next_alarm", due.isoformat())
        hass.states.async_set("person.rene", "home")
        await coord.force_recompute()
        assert lr.wake_held, "the alarm is set — the band's word is spent"

        # 08:36 — the moment passed unheard: the ring has spoken, and
        # the snooze is owed from the moment it was set for
        clock.tick(timedelta(minutes=31))
        await coord.force_recompute()
        assert lr.wake_held, "the ringing is respected like any"

        # 08:47 — the snooze window ran out, but the phone still shows
        # the very moment: it re-rings and re-rings (D-2026-186). The
        # old rule ended the night here — blinds against a speaking
        # alarm, the shock of a life. Now the night holds.
        clock.tick(timedelta(minutes=11))
        await coord.force_recompute()
        assert lr.wake_held, "the unsilenced snooze still carries the night"

        # noon — the day takes over whatever still stands armed: late
        # sleepers sleep in, no phone holds the house past midday
        clock.tick(timedelta(hours=3, minutes=15))
        await coord.force_recompute()
        assert not lr.wake_held, "noon ends the alarm's courtesy"


# ------------------------------------------- collective night (D-2026-134)


def _house_night(raw: dict) -> None:
    """Let the test house go to bed with its bedroom."""
    raw["global"]["house_night"] = True


async def test_the_house_goes_to_bed_with_its_bedroom(
    hass: HomeAssistant,
) -> None:
    """D-2026-134: the bedroom sleeps and nowhere else is anybody up -
    the whole house turns in (source ``night``), and it gets up with
    the last sleeper again."""
    raw = raw_for_test_house()  # living_room inhabited, kitchen, hallway
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        await coord.force_recompute()
        assert coord.house.mode != "Sleep"
        # the bedroom goes to bed; the house follows one tick later
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        assert coord.house.source == "night"
        assert (
            hass.states.get("sensor.dynamic_environment_house_mode_source").state
            == "night"
        )
        # the whole house sleeps: kitchen and hallway live the night too
        assert coord.areas["kitchen"].mode == "Sleep"
        # the last sleeper gets up - the night had nothing left to hold
        coord.async_set_select("living_room", "Follow house")
        await coord.force_recompute()
        assert coord.house.mode == "Auto"


async def test_the_night_survives_the_restart(hass: HomeAssistant) -> None:
    """D-2026-185: a reload is not a waking.

    The auto night had latched when HA restarted — and the memory of
    the night was gone with the old runtime: the speaker that played
    from that evening on kept the plan engine from ever re-arming, and
    the house lay awake through the rest of the night. The latch now
    sleeps through the restart; the window's own end still ends it."""
    raw = raw_for_test_house()
    _house_night(raw)
    raw["global"]["persons"][0]["bedroom"] = "living_room"
    raw["areas"]["living_room"]["auto_sleep"] = True
    with frozen_clock("2026-06-15 22:00:00") as clock:  # night rest 22:30
        entry = await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=31))  # 22:31 — window open, quiet aged
        await coord.force_recompute()
        assert coord.house.mode == "Sleep", "the house went to bed with its room"
        # the radio runs the rest of the night — a watcher inside the
        # sleeping room, and a veto that would bar any re-arming
        hass.states.async_set("media_player.living_room", "playing")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        await hass.async_block_till_done()  # flush the latch store

        # "restart" — the night must simply go on
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        coord = coord_of(hass)
        await coord.force_recompute()
        assert coord.areas["living_room"].auto_night, (
            "the room was asleep when the reload came — it still is"
        )
        assert coord.house.mode == "Sleep", (
            "the night slept through the restart (D-2026-185)"
        )

        # the window's end still ends the night: 06:31
        clock.tick(timedelta(hours=8))
        await coord.force_recompute()
        assert not coord.areas["living_room"].auto_night
        assert coord.house.mode != "Sleep", "the window ends the night, as ever"


async def test_a_watcher_lives_their_own_room(hass: HomeAssistant) -> None:
    """D-2026-134/150: a kitchen genuinely lived in never wakes the
    house - it wakes *itself*. The house sleeps with its bedrooms; the
    watcher lives their own room until they give up."""
    raw = raw_for_test_house()
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.kitchen_motion", "on")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=11))  # the couch is won, not crossed
        await coord.force_recompute()
        assert coord.areas["kitchen"].promoted
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep" and coord.house.source == "night", (
            "the watcher does not wake the household"
        )
        kitchen = coord.areas["kitchen"]
        assert kitchen.mode != "Sleep", "the watcher lives their own room"
        assert kitchen.hypothetical_mode != "Sleep", (
            "and the room's own theory wakes with it"
        )
        # 23:31 - the watcher gives up and follows into the bedroom
        clock.tick(timedelta(minutes=20))
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=16))  # absence must age out the room
        await coord.force_recompute()
        assert not kitchen.promoted
        assert kitchen.mode == "Sleep", "the room follows the house back"
        assert coord.house.mode == "Sleep" and coord.house.source == "night"


async def test_a_playing_player_is_a_watcher_without_sensors(
    hass: HomeAssistant,
) -> None:
    """D-2026-134/150: a room without any presence witness reads unknown -
    but a player running in it is a person, and one that *stays* wakes
    the room itself - never the house. A radio that just started is not
    yet a witness."""
    raw = raw_for_test_house()
    _house_night(raw)
    kitchen = raw["areas"]["kitchen"]
    kitchen["roles"].pop("presence", None)  # no witness at all
    kitchen["roles"]["speaker"] = ["media_player.kitchen_radio"]
    with frozen_clock("2026-06-15 23:00:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("media_player.kitchen_radio", "playing")
        await coord.force_recompute()
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        assert coord.areas["kitchen"].mode == "Sleep", (
            "a player that only just started is a doorbell, not a watcher"
        )
        clock.tick(timedelta(minutes=11))  # the radio has stayed on
        await coord.force_recompute()
        assert coord.areas["kitchen"].mode != "Sleep", (
            "someone listens - their room wakes"
        )
        assert coord.house.mode == "Sleep", "and the household sleeps on"
        hass.states.async_set("media_player.kitchen_radio", "idle")
        await coord.force_recompute()
        assert coord.areas["kitchen"].mode == "Sleep"


async def test_a_sleep_aid_never_keeps_the_house_up(
    hass: HomeAssistant,
) -> None:
    """D-2026-134 x D-2026-131/150: white noise plays for sleep - even
    in a mixed room it never wakes the room itself."""
    raw = raw_for_test_house()
    _house_night(raw)
    kitchen = raw["areas"]["kitchen"]
    kitchen["roles"].pop("presence", None)
    kitchen["roles"]["speaker"] = ["media_player.kitchen_radio"]
    kitchen["entities"] = {"media_player.kitchen_radio": {"sleep_aid": True}}
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("media_player.kitchen_radio", "playing")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep", "white noise sleeps, it does not watch"
        assert coord.areas["kitchen"].mode == "Sleep", "not even its own room"


async def test_a_passing_watcher_does_not_wake_the_room(
    hass: HomeAssistant,
) -> None:
    """D-2026-134/150: the house asleep, someone crosses the kitchen -
    the room sleeps on. Only a watcher who *stays* - the room's
    promotion is that proof - wakes the room itself, and the house was
    never awake at all."""
    raw = raw_for_test_house()
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        clock.tick(timedelta(hours=1))  # 00:00 - the night's water glass
        hass.states.async_set("binary_sensor.kitchen_motion", "on")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=6))  # six minutes are a passage
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        assert coord.areas["kitchen"].mode == "Sleep", (
            "a walk does not wake even the room"
        )
        clock.tick(timedelta(minutes=5))  # 00:11 - someone settled in
        await coord.force_recompute()
        assert coord.areas["kitchen"].mode != "Sleep", (
            "the couch has won the night - for the kitchen alone"
        )
        assert coord.house.mode == "Sleep", "while the house sleeps on"
        # and back to bed: the room ages out of its promotion and
        # follows the house into the night
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=16))
        await coord.force_recompute()
        assert coord.areas["kitchen"].mode == "Sleep"
        assert coord.house.mode == "Sleep" and coord.house.source == "night"


async def test_a_transit_room_never_wakes_the_house(hass: HomeAssistant) -> None:
    """D-2026-149: a passage is a passage however long it takes.

    The old grace minute said a watcher must *stay* ten minutes; the
    calm release makes the room's class answer alone - transit rooms
    never watch, not even after half the night with motion in the hall."""
    raw = raw_for_test_house()
    _house_night(raw)
    with frozen_clock("2026-06-15 23:00:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode == "Sleep"
        clock.tick(timedelta(hours=1))  # 00:00 - the night's water glass
        hass.states.async_set("binary_sensor.hallway_motion", "on")
        await coord.force_recompute()
        clock.tick(timedelta(minutes=30))  # half an hour of pacing
        await coord.force_recompute()
        assert coord.house.mode == "Sleep", (
            "the hallway is transit - no watcher, no matter how long"
        )
        hass.states.async_set("binary_sensor.hallway_motion", "off")
        await coord.force_recompute()


async def test_the_collective_night_stays_off_when_switched_off(
    hass: HomeAssistant,
) -> None:
    """D-2026-134: the collective night is opt-in - without the switch
    the house keeps its Auto evening however soundly the bedroom
    sleeps."""
    raw = raw_for_test_house()
    with frozen_clock("2026-06-15 23:00:00"):
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        coord.async_set_select("living_room", "Sleep")
        await coord.force_recompute()
        assert coord.house.mode != "Sleep"


async def test_editor_save_never_retravels_the_nights_open(
    hass: HomeAssistant,
) -> None:
    """D-2026-162: saving never re-travels the blackout's idle open.

    The user could toggle the living room blinds with every plain
    ``Save changes`` click: fully open they came down a bit, half down
    they flew fully up — although nothing had been edited. The save's
    re-assert pass (D-2026-99) made the blackout re-travel its open
    latch over whatever stood under it: the sun path's live shade
    answered in the same tick, and a position the hand left simply
    went up. A plain HA restart, which never arms that pass, set
    everything correctly. Saving re-asserts closes — opens belong to
    the sun path's own line and to the hand's respect."""
    from sample_config import raw_for_test_house

    from custom_components.dynamic_environment import editor

    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["weather_entity"] = "weather.test_sky"
    kit = raw["areas"]["kitchen"]
    kit["membership"] = [e for e in kit["membership"] if e != "sensor.lux_kitchen"]
    kit["shade_partlycloudy"] = True
    entry = await setup_de(hass, raw)
    coord = coord_of(hass)
    cover = "cover.kitchen_west"
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set("weather.test_sky", "partlycloudy")
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 275.0, "elevation": 30.0}
    )
    await coord.force_recompute()

    def west_positions() -> list[int]:
        return [c.data["position"] for c in moves if c.data["entity_id"] == [cover]]

    assert 80 in west_positions(), "the hedged sky shades the opted-in room"
    # the blind physically arrives at its shade
    hass.states.async_set(cover, "open", {"current_position": 80})
    # and the room's blinds-role blind sits half down by hand — no sun
    # demand anywhere, only the night's open latch under it
    hand = "cover.kitchen_blind"
    hass.states.async_set(hand, "open", {"current_position": 45})
    await hass.async_block_till_done()

    def hand_positions() -> list[int]:
        return [c.data["position"] for c in moves if c.data["entity_id"] == [hand]]

    for rnd in (1, 2):
        # exactly what the editor's ``Save changes`` does — reload plus
        # the D-2026-99 re-assert pass — without changing a thing
        moves.clear()
        editor._PENDING_APPLY.add(entry.entry_id)
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        coord = coord_of(hass)
        coord.request_reapply()
        await coord.force_recompute()
        assert 0 not in west_positions() and 100 not in west_positions(), (
            f"save round {rnd} re-travelled the blackout's open over the "
            "sun's shade — the toggle of the live house"
        )
        assert hand_positions() == [], (
            f"save round {rnd} re-travelled the blackout's open over a "
            "position the hand left"
        )


async def test_the_facade_sensor_is_the_windows_own_witness(
    hass: HomeAssistant,
) -> None:
    """D-2026-163: an outdoor brightness sensor decides this window's sun.

    The weather entity speaks for one sky above the whole house; a
    brightness sensor on the window's own wall knows whether that wall
    is lit. Configured per opening (``sun_sensor``), its reading
    outranks the sky report both ways: it witnesses a full shading
    where the sky hedges, and it vetoes a sky that claims a sun the
    wall cannot see. Without a readable value the sky decides as ever,
    and a veto releases like a passing cloud — only after the settle."""
    from custom_components.dynamic_environment.domains.shading import (
        SHADE_OPEN_SETTLE,
    )

    moves = async_mock_service(hass, "cover", "set_cover_position")
    raw = raw_for_test_house()
    raw["global"]["weather_entity"] = "weather.test_sky"
    kit = raw["areas"]["kitchen"]
    kit["membership"] = [e for e in kit["membership"] if e != "sensor.lux_kitchen"]
    kit["windows"][0]["sun_sensor"] = "sensor.kitchen_facade"
    await setup_de(hass, raw)
    coord = coord_of(hass)
    shading = next(c for c in coord.controllers if c.domain == DOMAIN_SHADING)
    hass.states.async_set("binary_sensor.kitchen_window", "off")
    hass.states.async_set(
        "sun.sun", "above_horizon", {"azimuth": 275.0, "elevation": 30.0}
    )

    def west_moves() -> list[int]:
        return [
            c.data["position"]
            for c in moves
            if _cover_targets(c) == ["cover.kitchen_west"]
        ]

    # a grey sky and a lit wall: the wall wins, and it is no hedge —
    # the measured hit shades at the depth the room is configured to
    hass.states.async_set("weather.test_sky", "cloudy")
    hass.states.async_set("sensor.kitchen_facade", "25000")
    await coord.force_recompute()
    assert west_moves() == [100, 60], (
        "the lit wall shades at full depth where the grey sky wants none"
    )

    # the wall falls into shadow: the release waits its settle like any
    # passing cloud — no lone errand through the house on one reading
    moves.clear()
    hass.states.async_set("sensor.kitchen_facade", "300")
    await coord.force_recompute()
    assert west_moves() == [], "a dimming wall never yanks the blind up at once"

    # a wall that stays dim has no shade to keep
    moves.clear()
    mem = shading._shade["cover.kitchen_west"]
    mem.dark_since -= SHADE_OPEN_SETTLE + timedelta(minutes=1)
    await coord.force_recompute()
    assert west_moves() == [100], "a wall that stays dim has no shade to keep"

    # and the veto holds even against a sky claiming sun: the forecast
    # may be right over the town and wrong over this wall
    moves.clear()
    hass.states.async_set("weather.test_sky", "sunny")
    await coord.force_recompute()
    assert west_moves() == [], "the wall outranks a sky that lied"

    # no readable value at all — the old sky path stands: a hedged
    # sunny without lux shades half as deep (D-2026-50)
    moves.clear()
    hass.states.async_set("sensor.kitchen_facade", "unavailable")
    await coord.force_recompute()
    assert west_moves() == [80], "without a reading the old sky path stands"


async def test_fraction_bounds_speak_percent(hass: HomeAssistant) -> None:
    """D-2026-168: a factor bound reads and takes percent everywhere.

    The pass-through brightness was the one lighting number a household
    could not read at a glance — "0.9?". The bound keeps storing the
    factor the engine multiplies with, but every surface shows percent:
    the editor field (pinned in the panel check) and the number entity
    here. No migration: the stored canon and the display are simply
    two dialects of one number (the D-2026-101 pattern)."""
    async_mock_service(hass, "light", "turn_off")
    await setup_de(hass)
    coord = coord_of(hass)
    eid = "number.dynamic_environment_living_room_transit_dim_frac"
    state = hass.states.get(eid)
    assert state is not None, "the pass-through bound lost its number entity"
    assert float(state.state) == 90.0, "0.9 must show as 90 percent"
    assert state.attributes["unit_of_measurement"] == "%"
    assert float(state.attributes["max"]) == 100.0
    await hass.services.async_call(
        "number", "set_value", {"entity_id": eid, "value": 35}, blocking=True
    )
    stored = coord.config.areas["living_room"].bound("transit_dim_frac")
    assert stored == 0.35, "a typed 35 % must store the factor 0.35"
    assert float(hass.states.get(eid).state) == 35.0


async def test_the_sky_and_its_brightness_may_speak_two_dialects(
    hass: HomeAssistant,
) -> None:
    """D-2026-169: weather services differ, the house reads them all.

    The household's weather.com sky reports its location's clouds more
    accurately than met.no ever did — and stays silent about outdoor
    brightness, where met.no carries one as an attribute. The house
    therefore asks for brightness in whichever dialect answers: the
    entity's numeric state (a light sensor), a generic ``illuminance``
    attribute, or met.no's own name — the configured sky included.
    What every weather service shares rides along as a new fact: the
    UV index, the sun's strength."""
    raw = raw_for_test_house()
    raw["global"]["weather_entity"] = "weather.com_sky"
    await setup_de(hass, raw)
    coord = coord_of(hass)
    diag = hass.states.get("sensor.dynamic_environment_house_diagnostics")
    assert diag is not None

    # the weather.com dialect: an accurate sky, no brightness to give
    hass.states.async_set(
        "weather.com_sky", "cloudy", {"temperature": 8.0, "uv_index": 1}
    )
    await coord.force_recompute()
    attrs = hass.states.get("sensor.dynamic_environment_house_diagnostics").attributes
    assert attrs["weather_state"] == "cloudy"
    assert attrs["outdoor_uv"] == 1.0
    assert attrs.get("outdoor_lux") is None, "weather.com has no brightness"

    # the same entity in the met.no dialect: brightness as an attribute
    hass.states.async_set(
        "weather.com_sky",
        "sunny",
        {"temperature": 2.0, "uv_index": 5, "forecast_home_illuminance": 31000},
    )
    await coord.force_recompute()
    attrs = hass.states.get("sensor.dynamic_environment_house_diagnostics").attributes
    assert attrs["outdoor_lux"] == 31000
    assert attrs["outdoor_uv"] == 5.0


async def test_a_named_brightness_entity_serves_a_silent_sky(
    hass: HomeAssistant,
) -> None:
    """D-2026-169: a precise sky and another light may join forces.

    Weather.com for the clouds, the old met.no entity (or any light
    sensor) for the brightness — the household names its brightness
    source once and both halves of the sun's evidence stay alive. A
    sensor's state counts even when it reads zero (darkness is a
    value), and a silent named entity falls back to the sky's own
    attribute rather than giving up."""
    raw = raw_for_test_house()
    raw["global"]["weather_entity"] = "weather.com_sky"
    raw["global"]["outdoor_lux_entity"] = "sensor.outdoor_light"
    await setup_de(hass, raw)
    coord = coord_of(hass)
    hass.states.async_set(
        "weather.com_sky", "partlycloudy", {"temperature": 3.0, "uv_index": 2}
    )
    hass.states.async_set("sensor.outdoor_light", "0")
    await coord.force_recompute()
    attrs = hass.states.get("sensor.dynamic_environment_house_diagnostics").attributes
    assert attrs["outdoor_lux"] == 0.0, "a sensor reading zero still measures"

    hass.states.async_set("sensor.outdoor_light", "12345")
    await coord.force_recompute()
    attrs = hass.states.get("sensor.dynamic_environment_house_diagnostics").attributes
    assert attrs["outdoor_lux"] == 12345
    assert attrs["weather_state"] == "partlycloudy", "the sky keeps answering"

    # a named entity that goes silent: the sky's own dialect may answer
    hass.states.async_set("sensor.outdoor_light", "unavailable")
    hass.states.async_set(
        "weather.com_sky", "sunny", {"temperature": 2.0, "illuminance": 40000}
    )
    await coord.force_recompute()
    attrs = hass.states.get("sensor.dynamic_environment_house_diagnostics").attributes
    assert attrs["outdoor_lux"] == 40000


async def test_an_unwatched_passage_never_stops_the_robot(
    hass: HomeAssistant, floor_registry, area_registry: ar.AreaRegistry
) -> None:
    """D-2026-171: a passage nobody measures is never a wall.

    Not every door wears a contact, and inventing one per doorway should
    not be the price of wiring the graph at all. A passage configured
    without a sensor is always walkable — the robot drives through it,
    no blocked-way ask ever fires for it — and the bare edge survives
    the config load as an edge without a watcher."""
    start = async_mock_service(hass, "vacuum", "start")
    push = async_mock_service(hass, "notify", "cellar_phone")
    floor = floor_registry.async_create("Ground")
    area_registry.async_create("Cellar", floor_id=floor.floor_id)
    hass.states.async_set("vacuum.roomba", "docked")
    with frozen_clock("2026-06-22 10:00:00"):
        await setup_de(
            hass,
            _raw_cellar_floor(
                floor.floor_id,
                edges=[{"between": ["cellar", "hall"]}],
            ),
        )
        coord = coord_of(hass)
        assert coord.config.edges[0].sensor is None, "the edge has no watcher"
        hass.states.async_set("calendar.cellar_cleaning", "on")
        await coord.force_recompute()
        await hass.async_block_till_done()
        assert start, "the unwatched passage never blocks the way"
        assert not push, "nothing measured, nothing to ask"


async def test_the_robot_waits_for_the_sleeper_next_door(
    hass: HomeAssistant,
) -> None:
    """D-2026-173: the loudest thing the house moves also wakes the
    rooms around the target. Consideration reaches through every
    passage sound can take — unwatched passages always (D-2026-171),
    watched ones while the door is not measurably shut — and a closed
    contact cuts the noise out of the plan again."""
    from sample_config import raw_for_test_house

    from custom_components.dynamic_environment.models import Edge

    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    start = async_mock_service(hass, "vacuum", "start")
    raw = raw_for_test_house()
    kitchen = raw["areas"]["kitchen"]
    kitchen["domains"][DOMAIN_TASKS] = True
    kitchen["membership"] += ["vacuum.cleaner", "calendar.kueche_reinigung"]
    kitchen["roles"]["cleaner"] = ["vacuum.cleaner"]
    kitchen["roles"]["cleaning_calendar"] = ["calendar.kueche_reinigung"]
    raw["global"]["persons"][0]["bedroom"] = "living_room"
    with frozen_clock("2026-06-15 07:00:00"):  # inside rene's wake band
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.hallway_motion", "off")
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("binary_sensor.door_hallway_lr", "on")
        hass.states.async_set("binary_sensor.door_hallway_kitchen", "on")
        hass.states.async_set("calendar.kueche_reinigung", "on")
        await coord.force_recompute()
        assert coord.areas["living_room"].consideration, "the band keeps the night"
        assert not start, "sound reaches the kitchen through two open doors"

        # an unwatched passage carries sound always (D-2026-171)
        coord.config.edges = [
            Edge(sensor=None, between=["hallway", "living_room"]),
            Edge(sensor=None, between=["hallway", "kitchen"]),
        ]
        await coord.force_recompute()
        assert not start, "an unmeasured doorway is no sound barrier"

        # a measured, shut door is: the sleeper is cut off, the way
        # through the kitchen door stays free
        coord.config.edges = [
            Edge(
                sensor="binary_sensor.door_hallway_lr",
                between=["hallway", "living_room"],
            ),
            Edge(sensor=None, between=["hallway", "kitchen"]),
        ]
        hass.states.async_set("binary_sensor.door_hallway_lr", "closed")
        start.clear()
        await coord.force_recompute()
        assert start, "a shut contact proves the noise stays away"


async def test_an_unmapped_house_halts_for_its_sleeper(hass: HomeAssistant) -> None:
    """D-2026-173: no graph means no proven isolation. A household that
    drew no passages gets the conservative reading — the robot waits
    for the sleeper anywhere in the house — and the wake band's end
    frees it again."""
    from sample_config import raw_for_test_house

    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    start = async_mock_service(hass, "vacuum", "start")
    raw = raw_for_test_house()
    raw["graph"]["edges"] = []
    kitchen = raw["areas"]["kitchen"]
    kitchen["domains"][DOMAIN_TASKS] = True
    kitchen["membership"] += ["vacuum.cleaner", "calendar.kueche_reinigung"]
    kitchen["roles"]["cleaner"] = ["vacuum.cleaner"]
    kitchen["roles"]["cleaning_calendar"] = ["calendar.kueche_reinigung"]
    raw["global"]["persons"][0]["bedroom"] = "living_room"
    with frozen_clock("2026-06-15 07:00:00") as clock:
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("calendar.kueche_reinigung", "on")
        await coord.force_recompute()
        assert not start, "unmapped rooms are neighbours until proven walls"
        clock.tick(timedelta(minutes=45))  # past 07:30 — the band's end
        coord._flip_times["living_room"] = dt_util.now()  # ignore the Eco ladder
        await coord.force_recompute()
        assert start, "the wake band's end frees the robot too"


async def test_a_quiet_room_is_left_in_peace(hass: HomeAssistant) -> None:
    """D-2026-174: the calendar orders a clean *if dirty*. A freshly
    swept room whose event opens again stays put — no attempt, no day
    mark, no news — until a witness says otherwise. And dust is the
    witness that needs nobody home: the holiday case fills the clock
    by itself and the very same event then gets its robot."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    start = async_mock_service(hass, "vacuum", "start")
    push = async_mock_service(hass, "notify", "mobile_app_rene")
    from sample_config import raw_for_test_house

    raw = raw_for_test_house()
    with frozen_clock("2026-06-22 10:00:00") as clock:
        raw["areas"]["living_room"]["learned"] = {
            "dirt_clean_at": dt_util.now().timestamp()
        }
        await setup_de(hass, raw)
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("calendar.lr_cleaning", "on")
        await coord.force_recompute()
        assert not start, "a room at peace stays at peace"
        assert tasks._last_sent_for("living_room") is None, (
            "no attempt, no day mark — the day is not spent"
        )
        assert not push, "a spared clean is never news"

        # eight days of dust (8/14 of the settling span, over the 50 %
        # line) — nobody visited, nobody needed to
        clock.tick(timedelta(days=8))
        await coord.force_recompute()
        assert start, "dust alone calls the robot — the holiday case"


async def test_the_dirtiest_room_travels_first(
    hass: HomeAssistant,
) -> None:
    """D-2026-174: the queue is planned dirt-first — the band with
    the most dirt leads, and a per-room robot is ordered room by room
    in that order (workflow efficiency needs no permission, D-2026-170;
    each room travels in its own order, D-2026-177)."""
    from homeassistant.helpers import entity_registry as entity_registry
    from sample_config import raw_for_test_house

    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    clean_area = async_mock_service(hass, "vacuum", "clean_area")
    raw = raw_for_test_house()
    kitchen = raw["areas"]["kitchen"]
    kitchen["domains"][DOMAIN_TASKS] = True
    kitchen["membership"] += ["vacuum.cleaner", "calendar.kueche_reinigung"]
    kitchen["roles"]["cleaner"] = ["vacuum.cleaner"]
    kitchen["roles"]["cleaning_calendar"] = ["calendar.kueche_reinigung"]
    with frozen_clock("2026-06-22 10:00:00"):
        # the kitchen was honestly cleaned eight days ago (dust 57 %);
        # nobody ever cleaned the living room (dust 100 %)
        kitchen["learned"] = {
            "dirt_clean_at": (dt_util.now() - timedelta(days=8)).timestamp()
        }
        registry = entity_registry.async_get(hass)
        registry.async_get_or_create(
            "vacuum", "demo", "cleaner", suggested_object_id="cleaner"
        )
        registry.async_update_entity_options(
            "vacuum.cleaner",
            "vacuum",
            {"area_mapping": {"kitchen": ["zone_k"], "living_room": ["zone_lr"]}},
        )
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        await setup_de(hass, raw)
        coord = coord_of(hass)
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.presence_lr", "off")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.door_hallway_kitchen", "on")
        hass.states.async_set("binary_sensor.door_hallway_lr", "on")
        hass.states.async_set("calendar.lr_cleaning", "on")
        hass.states.async_set("calendar.kueche_reinigung", "on")
        await coord.force_recompute()
        assert clean_area, "two booked dirty rooms send the robot out"
        assert len(clean_area) == 1, "one order carries one room (D-2026-177)"
        assert clean_area[-1].data["cleaning_area_id"] == ["living_room"], (
            "dirt leads the queue — not the alphabet, not the age"
        )


async def test_a_later_event_rides_along_never_alone(
    hass: HomeAssistant,
) -> None:
    """D-2026-174: a room whose own event starts within the lead joins
    a journey the booked rooms begin anyway — and never begins one.
    Too far ahead (past ``early_clean_lead``), it is not even a rider."""
    from homeassistant.helpers import entity_registry as entity_registry
    from sample_config import raw_for_test_house

    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    clean_area = async_mock_service(hass, "vacuum", "clean_area")
    raw = raw_for_test_house()
    kitchen = raw["areas"]["kitchen"]
    kitchen["domains"][DOMAIN_TASKS] = True
    kitchen["membership"] += ["vacuum.cleaner", "calendar.kueche_reinigung"]
    kitchen["roles"]["cleaner"] = ["vacuum.cleaner"]
    kitchen["roles"]["cleaning_calendar"] = ["calendar.kueche_reinigung"]
    # the kitchen is dirty by use on a dust clock a day old — its own
    # order is not what this test follows (D-2026-176), it rides the
    # lead (D-2026-187: a day old, because no floor fills sooner)
    kitchen.setdefault("learned", {}).update(
        {
            "dirt_clean_at": datetime(
                2026, 6, 21, 10, 0, tzinfo=ZoneInfo("UTC")
            ).timestamp(),
            "dirt_occ_min": 300.0,
        }
    )
    with frozen_clock("2026-06-22 10:00:00") as clock:
        registry = entity_registry.async_get(hass)
        registry.async_get_or_create(
            "vacuum", "demo", "cleaner", suggested_object_id="cleaner"
        )
        registry.async_update_entity_options(
            "vacuum.cleaner",
            "vacuum",
            {"area_mapping": {"kitchen": ["zone_k"], "living_room": ["zone_lr"]}},
        )
        hass.states.async_set(
            "vacuum.cleaner", "docked", {"supported_features": 1 << 14}
        )
        await setup_de(hass, raw)
        coord = coord_of(hass)
        tasks = coord._controller_for("tasks")
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("binary_sensor.kitchen_motion", "off")
        hass.states.async_set("binary_sensor.door_hallway_kitchen", "on")
        hass.states.async_set("binary_sensor.door_hallway_lr", "on")
        # only the living room is booked — and it is occupied
        hass.states.async_set("binary_sensor.presence_lr", "on")
        hass.states.async_set("calendar.lr_cleaning", "on")
        # the kitchen's own event starts in six hours: far away
        hass.states.async_set(
            "calendar.kueche_reinigung",
            "off",
            {"start_time": dt_util.now() + timedelta(hours=6)},
        )
        await coord.force_recompute()
        assert not tasks._ready_now, "six hours out, nobody rides"

        # the event moves to 90 minutes — inside the three-hour lead,
        # the kitchen becomes a rider…
        hass.states.async_set(
            "calendar.kueche_reinigung",
            "off",
            {"start_time": dt_util.now() + timedelta(minutes=90)},
        )
        await coord.force_recompute()
        assert {entry[1] for entry in tasks._ready_now} == {"kitchen"}
        assert not clean_area, "a rider never begins a journey alone"

        # …and when the booked room finally travels, it joins the order
        hass.states.async_set("binary_sensor.presence_lr", "off")
        clock.tick(timedelta(minutes=5))
        hass.states.async_set(
            "calendar.kueche_reinigung",
            "off",
            {"start_time": dt_util.now() + timedelta(minutes=85)},
        )
        await coord.force_recompute()
        assert clean_area, "the journey began — the rider is aboard"
        order = [a for call in clean_area for a in call.data["cleaning_area_id"]]
        assert order == ["living_room", "kitchen"]


async def test_carpet_and_the_pet_corner_weigh_the_use(
    hass: HomeAssistant,
) -> None:
    """D-2026-174/187: what no robot map reliably tells, the household
    knows — carpet and the pet's corner. The same two hours of living,
    a day on, leave a bare room at peace (32 %) and send the robot into
    the same room once it is carpeted and the dog sleeps there (82 %)."""
    async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    start = async_mock_service(hass, "vacuum", "start")
    from sample_config import raw_for_test_house

    raw = raw_for_test_house()
    with frozen_clock("2026-06-22 10:00:00") as clock:
        raw["areas"]["living_room"]["learned"] = {
            "dirt_clean_at": dt_util.now().timestamp()
        }
        await setup_de(hass, raw)
        coord = coord_of(hass)
        dirt = hass.states.get("sensor.dynamic_environment_living_room_dirt")
        assert dirt.state == "0", "freshly swept, quiet"
        hass.states.async_set("person.rene", "home")
        hass.states.async_set("vacuum.cleaner", "docked")
        hass.states.async_set("binary_sensor.presence_lr", "on")
        await coord.force_recompute()
        clock.tick(timedelta(hours=2))
        hass.states.async_set("binary_sensor.presence_lr", "off")
        await coord.force_recompute()
        # the hours are banked — but no floor fills faster than its own
        # day (D-2026-187): the verdict weighs itself a day later
        clock.tick(timedelta(hours=22))
        await coord.force_recompute()
        dirt = hass.states.get("sensor.dynamic_environment_living_room_dirt")
        assert dirt.state == "32", "two hours of a bare room is no errand"
        hass.states.async_set("calendar.lr_cleaning", "on")
        await coord.force_recompute()
        assert not start, "32 % dirt does not send a robot"

        # the household says: carpet, and the dog's bed in the corner
        room = coord.config.areas["living_room"]
        room.carpet = True
        room.pet_area = True
        await coord.force_recompute()
        assert (
            hass.states.get("sensor.dynamic_environment_living_room_dirt").state == "82"
        ), "the same hours weigh three times as much here"
        await coord.force_recompute()
        assert start, "and the same booking is now worth a journey"
