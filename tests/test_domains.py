"""Controller baselines (D-2026-21) — pure unit tests, no HA harness.

These behaviours used to ship as built-in rulesets and now live in the
domain controllers: the return-expected reheat in the heating ladder,
night-light-only under consideration, presence light for transit rooms
and the night rest for blinds-role covers. The wiring through the whole
coordinator is covered in ``test_integration.py``.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest

from custom_components.dynamic_environment.const import BOUNDS
from custom_components.dynamic_environment.domains.base import AreaView, HouseView
from custom_components.dynamic_environment.domains.heating import (
    PRESET_COMFORT,
    PRESET_DEEP_ECO,
    PRESET_ECO,
    PRESET_FROST,
    PRESET_SLEEP,
    HeatingController,
)
from custom_components.dynamic_environment.domains.lighting import LightingController
from custom_components.dynamic_environment.domains.shading import ShadingController
from custom_components.dynamic_environment.models import (
    WindowConfig,
    ZoneConfig,
    ZoneLight,
)

DEFAULTS = {name: spec.default for name, spec in BOUNDS.items()}
NOW = datetime(2026, 6, 21, 22, 0)


def view(**kwargs) -> AreaView:
    base = {
        "area_id": "bedroom",
        "area_class": "inhabited",
        "mode": "Auto",
        "house_mode": "Auto",
        "occupied": False,
        "occupied_for_min": None,
        "lux": None,
        "temperature": 20.0,
        "preset_current": None,
        "people_in_room": 0,
        "consideration": False,
        "override": False,
        "away_in_min": None,
        "reheat_rate": None,
        "bounds": DEFAULTS,
        "now": NOW,
    }
    base.update(kwargs)
    return AreaView(**base)


class FakeArea:
    def __init__(self, roles: dict[str, list[str]], domains=()) -> None:
        self._roles = roles
        self._domains = set(domains)
        self.bounds: dict[str, float] = {}
        self.zones = {}
        self.windows = []
        self.auto_windows = []
        self.presence_sim = False
        self.shade_partlycloudy = False
        # the room's night rhythm (D-2026-89) — the default mirrors the
        # old dusk-close pairing
        self.night_down_at = "dusk"
        self.night_up_at = "dawn"
        # the rhythm's night hours for "time" (D-2026-92)
        self.night_down_time = "22:00"
        self.night_up_time = "07:00"

    def all_windows(self):
        return [*self.windows, *self.auto_windows]

    def role(self, name: str) -> list[str]:
        return list(self._roles.get(name, []))

    def has_bound(self, name: str) -> bool:
        return name in self.bounds

    def bound(self, name: str) -> float:
        return self.bounds.get(name, DEFAULTS[name])

    def participates(self, entity_id: str) -> bool:
        return True

    def domain_enabled(self, domain: str) -> bool:
        return domain in self._domains


class FakeCoord:
    """Everything the controllers touch — and record."""

    def __init__(self, roles: dict[str, list[str]] | None = None) -> None:
        self.config = type(
            "C",
            (),
            {
                "areas": {"bedroom": FakeArea(roles or {})},
                "is_excluded": lambda self, entity: False,
                "global_": type("G", (), {"night_rest": ("22:30", "06:30")})(),
            },
        )()
        self.empty_min: float | None = None
        self.commands: list[tuple[str, str, dict]] = []
        self.debug: dict[str, dict] = {}
        self.night_latches: dict[str, bool] = {}
        self.hass = type(
            "H", (), {"states": type("S", (), {"get": lambda self, eid: None})()}
        )()

    def empty_minutes(self, area_id: str) -> float | None:
        return self.empty_min

    def set_night_latch(self, key: str, closed: bool) -> None:
        self.night_latches[key] = bool(closed)

    def forget_night_latch(self, key: str) -> None:
        self.night_latches.pop(key, None)

    def comfort_temp(self, area_id: str) -> float:
        return 21.0

    def note(self, area_id: str, domain: str, verdict: str, **facts) -> None:
        entry = self.debug.setdefault(domain, {})
        entry["verdict"] = verdict
        for key, value in facts.items():
            if isinstance(value, dict) and isinstance(entry.get(key), dict):
                entry[key].update(value)
            else:
                entry[key] = value


class Recorder:
    """Records service commands instead of talking to HA."""

    async def issue(self, domain: str, service: str, **payload) -> bool:
        self.coord.commands.append((domain, service, payload))
        return True

    def commands_out(self, service: str) -> list[dict]:
        return [c[2] for c in self.coord.commands if c[1] == service]


# --------------------------------------------------------------------- heating
def eco_held_controller() -> HeatingController:
    """Ladder pre-armed with an eco hold (the kurz_weg state)."""
    controller = HeatingController(FakeCoord())
    controller._last_applied["bedroom"] = (PRESET_ECO, 19.0)
    return controller


def test_reheat_upgrades_eco_hold_when_return_is_expected() -> None:
    controller = eco_held_controller()
    assert controller._ladder(view(away_in_min=40)) == PRESET_COMFORT
    assert controller._ladder(view(away_in_min=200)) == PRESET_ECO
    assert controller._ladder(view()) == PRESET_ECO  # no wake time known


def test_reheat_upgrades_sleep_and_deep_setback() -> None:
    controller = HeatingController(FakeCoord())
    assert (
        controller._ladder(view(house_mode="Sleep", away_in_min=30)) == PRESET_COMFORT
    )
    assert controller._ladder(view(house_mode="Away", away_in_min=30)) == PRESET_COMFORT


def test_reheat_respects_manual_mode() -> None:
    controller = eco_held_controller()
    held = view(house_mode="Manual", away_in_min=10)
    assert controller._ladder(held) == PRESET_ECO


def test_reheat_never_touches_the_transit_floor() -> None:
    controller = HeatingController(FakeCoord())
    passed = view(area_class="transit", away_in_min=5)
    assert controller._ladder(passed) == PRESET_FROST


def test_reheat_lead_is_learned_rate_floored_by_the_bound() -> None:
    # 4 K short at 10 K/h → 24 min + 20 min buffer = 44 min < 45 min bound
    controller = eco_held_controller()
    close = view(away_in_min=45, temperature=17.0, reheat_rate=10.0)
    assert controller._ladder(close) == PRESET_COMFORT
    # bound switched off → only the learned 44 min ramp decides
    tight = view(
        away_in_min=45,
        temperature=17.0,
        reheat_rate=10.0,
        bounds={**DEFAULTS, "reheat_lead_min": 0},
    )
    assert controller._ladder(tight) == PRESET_ECO
    earlier = view(
        away_in_min=43,
        temperature=17.0,
        reheat_rate=10.0,
        bounds={**DEFAULTS, "reheat_lead_min": 0},
    )
    assert controller._ladder(earlier) == PRESET_COMFORT


def test_configured_comfort_temp_pins_the_ladder_top() -> None:
    """D-2026-33: the comfort_temp bound beats the learned reference."""
    controller = HeatingController(FakeCoord())  # learned comfort is 21.0
    assert controller._target(view(), PRESET_COMFORT) == 21.0
    controller.coord.config.areas["bedroom"].bounds["comfort_temp"] = 23.0
    assert controller._target(view(), PRESET_COMFORT) == 23.0
    assert controller._target(view(), PRESET_ECO) == 21.0  # 23 - eco_delta 2
    assert controller._target(view(), PRESET_FROST) == DEFAULTS["frost_min"]


def test_plain_ladder_still_holds_setback() -> None:
    controller = HeatingController(FakeCoord())
    controller._last_applied["bedroom"] = (PRESET_SLEEP, 18.5)
    assert controller._ladder(view()) == PRESET_SLEEP
    controller = HeatingController(FakeCoord())
    assert controller._ladder(view(house_mode="Away")) == PRESET_DEEP_ECO


def test_morning_wants_the_room_warm() -> None:
    """D-2026-121: the ramp does its name justice — Morgen heats to
    comfort even while the bedroom's wake-up gate still holds."""
    controller = HeatingController(FakeCoord())
    assert controller._ladder(view(mode="Morning", wake_held=True)) == PRESET_COMFORT


def test_holiday_settles_deep_without_graces() -> None:
    """D-2026-123: Ferien is declared absence — no quick-trip grace,
    the deep setback comes at once; a room that is somehow occupied
    still gets comfort, a room where somebody sleeps stays at eco."""
    controller = HeatingController(FakeCoord())
    assert controller._ladder(view(house_mode="Holiday")) == PRESET_DEEP_ECO
    assert (
        controller._ladder(view(house_mode="Holiday", occupied=True)) == PRESET_COMFORT
    )
    assert (
        controller._ladder(view(house_mode="Holiday", consideration=True)) == PRESET_ECO
    )


# -------------------------------------------------------------------- lighting
class RecordingLighting(Recorder, LightingController):
    pass


async def test_dim_band_bounds_the_automatic_look() -> None:
    """D-2026-31: floor and cap wrap the circadian level."""
    # NOW=22:00 → circadian brightness 60
    capped = RecordingLighting(FakeCoord({"main_light": ["light.bed_main"]}))
    await capped._auto_look(
        view(occupied=True, bounds={**DEFAULTS, "dim_max_pct": 50.0}), full=True
    )
    on = capped.commands_out("turn_on")
    assert on[0]["brightness_pct"] == 50.0

    floored = RecordingLighting(FakeCoord({"main_light": ["light.bed_main"]}))
    await floored._auto_look(
        view(occupied=True, bounds={**DEFAULTS, "dim_min_pct": 80.0}), full=True
    )
    assert floored.commands_out("turn_on")[0]["brightness_pct"] == 80.0


async def test_ambient_sits_relative_to_the_room_level() -> None:
    """D-2026-31: ambient = room level minus ``ambient_drop_pct``."""
    # circadian 60 at NOW; default drop 45 → 15 (Ambience drives the ambient
    # branch without needing zone plumbing)
    plain = RecordingLighting(FakeCoord({"ambient_light": ["light.bed_corner"]}))
    await plain._auto_look(view(occupied=True, mode="Ambience"), full=True)
    assert plain.commands_out("turn_on")[0]["brightness_pct"] == 15.0

    close = RecordingLighting(FakeCoord({"ambient_light": ["light.bed_corner"]}))
    await close._auto_look(
        view(
            occupied=True,
            mode="Ambience",
            bounds={**DEFAULTS, "ambient_drop_pct": 20.0},
        ),
        full=True,
    )
    assert close.commands_out("turn_on")[0]["brightness_pct"] == 40.0


async def test_active_mode_leaves_ambient_lamps_dark() -> None:
    """D-2026-121: Aktiv is the circadian programme without ambient lamps."""
    area_lights = {
        "main_light": ["light.desk_main"],
        "ambient_light": ["light.bed_corner"],
    }

    def lit_entities(controller: RecordingLighting) -> set[str]:
        return {
            eid for c in controller.commands_out("turn_on") for eid in c["entity_id"]
        }

    def zoned() -> RecordingLighting:
        controller = RecordingLighting(FakeCoord(area_lights))
        controller.coord.config.areas["bedroom"].zones = {
            "desk": ZoneConfig(
                lights=[ZoneLight(entity="light.desk_main", type="main")]
            )
        }
        return controller

    auto = zoned()
    await auto._auto_look(view(occupied=True, zone_occupied={"desk": True}), full=True)
    assert lit_entities(auto) == {"light.desk_main", "light.bed_corner"}

    active = zoned()
    await active._auto_look(
        view(occupied=True, mode="Active", zone_occupied={"desk": True}), full=True
    )
    assert lit_entities(active) == {"light.desk_main"}  # the corner stays dark


async def test_active_mode_also_skips_ambient_inside_an_occupied_zone() -> None:
    """D-2026-121: an ambient-typed lamp in the lit zone knows Aktiv too."""
    controller = RecordingLighting(FakeCoord())
    controller.coord.config.areas["bedroom"].zones = {
        "desk": ZoneConfig(
            lights=[
                ZoneLight(entity="light.desk_main", type="main"),
                ZoneLight(entity="light.desk_corner", type="ambient"),
            ]
        )
    }
    await controller._auto_look(
        view(occupied=True, mode="Active", zone_occupied={"desk": True}), full=True
    )
    lit = [c["entity_id"] for c in controller.commands_out("turn_on")]
    assert lit == [["light.desk_main"]]


async def test_morning_and_evening_ride_the_curve_under_a_lid() -> None:
    """D-2026-121: the day's ramps keep the curve — warm and low.

    Noon: Auto rides the full curve (100 %, 6000 K); Morning caps the
    day factor at 0.5 (80 %, 3900 K), Evening at 0.4 (76 %, 3480 K).
    """
    noon = datetime(2026, 6, 21, 12, 0)

    auto = RecordingLighting(FakeCoord({"main_light": ["light.bed_main"]}))
    await auto._auto_look(view(occupied=True, now=noon), full=True)
    on = auto.commands_out("turn_on")[0]
    assert (on["brightness_pct"], on["color_temp_kelvin"]) == (100.0, 6000)

    morning = RecordingLighting(FakeCoord({"main_light": ["light.bed_main"]}))
    await morning._auto_look(view(occupied=True, mode="Morning", now=noon), full=True)
    on = morning.commands_out("turn_on")[0]
    assert (on["brightness_pct"], on["color_temp_kelvin"]) == (80.0, 3900)

    evening = RecordingLighting(FakeCoord({"main_light": ["light.bed_main"]}))
    await evening._auto_look(view(occupied=True, mode="Evening", now=noon), full=True)
    on = evening.commands_out("turn_on")[0]
    assert (on["brightness_pct"], on["color_temp_kelvin"]) == (76.0, 3480)


async def test_film_is_ambience_one_step_darker() -> None:
    """D-2026-123: Kino still glows — just darker than Ambience."""
    bounds = {**DEFAULTS, "ambient_drop_pct": 20.0}  # circadian 60 → 40
    ambience = RecordingLighting(FakeCoord({"ambient_light": ["light.bed_corner"]}))
    await ambience._auto_look(
        view(occupied=True, mode="Ambience", bounds=bounds), full=True
    )
    film = RecordingLighting(FakeCoord({"ambient_light": ["light.bed_corner"]}))
    await film._auto_look(view(occupied=True, mode="Film", bounds=bounds), full=True)
    assert ambience.commands_out("turn_on")[0]["brightness_pct"] == 40.0
    assert film.commands_out("turn_on")[0]["brightness_pct"] == 25.0


async def test_holiday_plays_the_evening_only_where_configured() -> None:
    """D-2026-123: Ferien is the away scene — except the rooms that
    were asked to play their evening, and never past the night rest."""
    evening = datetime(2026, 6, 21, 19, 0)

    sim = RecordingLighting(FakeCoord({"ambient_light": ["light.bed_corner"]}))
    sim.coord.config.areas["bedroom"].presence_sim = True
    await sim.tick(view(mode="Holiday", occupied=False, now=evening), None)
    on = sim.commands_out("turn_on")
    assert on and on[0]["entity_id"] == ["light.bed_corner"]

    dark = RecordingLighting(FakeCoord({"main_light": ["light.bed_main"]}))
    await dark.tick(view(mode="Holiday", occupied=False, now=evening), None)
    assert dark.commands_out("turn_on") == []
    assert dark.commands_out("turn_off")  # the honest away scene

    late = RecordingLighting(FakeCoord({"ambient_light": ["light.bed_corner"]}))
    late.coord.config.areas["bedroom"].presence_sim = True
    await late.tick(
        view(mode="Holiday", occupied=False, now=datetime(2026, 6, 21, 23, 0)), None
    )
    assert late.commands_out("turn_on") == []  # the night rest goes quiet
    assert late.commands_out("turn_off")


async def test_consideration_night_light_only() -> None:
    controller = RecordingLighting(
        FakeCoord(
            {"main_light": ["light.bed_main"], "night_light": ["light.bed_night"]}
        )
    )
    await controller._consideration_look(view(occupied=True, consideration=True))
    off = controller.commands_out("turn_off")
    on = controller.commands_out("turn_on")
    assert [c["entity_id"] for c in off] == [["light.bed_main"]]
    assert on[0]["entity_id"] == ["light.bed_night"]
    assert on[0]["brightness_pct"] == DEFAULTS["consideration_dim_pct"]


async def test_consideration_forbids_main_lights_but_caps_the_rest() -> None:
    only_main = RecordingLighting(FakeCoord({"main_light": ["light.bed_main"]}))
    await only_main._consideration_look(view(occupied=True, consideration=True))
    assert only_main.coord.commands == []  # §5: nothing gentle to offer
    ambient = RecordingLighting(FakeCoord({"ambient_light": ["light.bed_corner"]}))
    await ambient._consideration_look(view(occupied=True, consideration=True))
    on = ambient.commands_out("turn_on")
    assert on, "the capped look must still light the room"
    assert on[0]["brightness_pct"] <= DEFAULTS["consideration_dim_pct"]


async def test_consideration_in_a_lightless_room_issues_nothing() -> None:
    controller = RecordingLighting(FakeCoord())
    await controller._consideration_look(view(occupied=True, consideration=True))
    assert controller.coord.commands == []


# --------------------------------------------------------------------- shading
def night_controller(
    elevation: float | None,
    roles: dict[str, list[str]] | None = None,
    house_mode: str = "Auto",
) -> ShadingController:
    class RecordingShading(Recorder, ShadingController):
        pass

    controller = RecordingShading(
        FakeCoord(
            roles if roles is not None else {"blinds": ["cover.bed_blind"]},
        )
    )
    controller._house = HouseView(
        mode=house_mode,
        source="presence",
        at_home=True,
        security_mode=None,
        elevation=elevation,
        azimuth=180.0,
        weather_state=None,
        outdoor_lux=None,
        outdoor_uv=None,
        outdoor_temperature=None,
        energy_price=None,
        people_home=1,
        night_rest=False,
        now=NOW,
    )
    return controller


def positions(controller: ShadingController) -> list[int]:
    return [c["position"] for c in controller.commands_out("set_cover_position")]  # type: ignore[attr-defined]


async def test_night_rest_closes_at_dusk_and_reopens_at_dawn() -> None:
    controller = night_controller(-10.0)
    # first reading: no trend yet — the down line rules
    await controller._night_rest(view())
    assert positions(controller) == [0]
    await controller._night_rest(view())  # identical → nothing re-sent
    controller.coord.commands.clear()

    controller._house = night_controller(-5.0)._house
    # the sun climbs past dawn's own line: it opens (D-2026-91) even
    # though the dusk close line (-1°) would technically still hold
    await controller._night_rest(view())
    assert positions(controller) == [100]
    controller.coord.commands.clear()

    controller._house = night_controller(2.0)._house
    await controller._night_rest(view())
    assert positions(controller) == []  # still climbing, still open

    controller._house = night_controller(-3.0)._house
    await controller._night_rest(view())
    # … and sinking again, the down trigger takes the chair back
    assert positions(controller) == [0]


async def test_a_cover_at_twenty_percent_still_gets_the_open_push() -> None:
    """The state word "open" is not the open end stop (D-2026-107).

    A cover counting the HA way at 20 % calls itself "open" although it
    is nowhere near up — the morning command must still go out. Only
    where the reported number (or the end-stop state of a cover that
    reports no number at all) confirms the demand may silence pass.
    """
    from types import SimpleNamespace

    controller = night_controller(5.0)
    states: dict[str, SimpleNamespace] = {}
    controller.coord.hass.states.get = lambda eid: states.get(eid)  # type: ignore[method-assign]
    cover = "cover.bed_blind"

    # HA-standard: 20 % is "open" but 80 % down — the push goes out
    states[cover] = SimpleNamespace(state="open", attributes={"current_position": 20})
    assert await controller._positions([cover], 0)
    assert [c["position"] for c in controller.commands_out("set_cover_position")] == [
        100
    ]
    controller.coord.commands.clear()

    # the reported number sits at the demand — silence
    states[cover] = SimpleNamespace(state="open", attributes={"current_position": 100})
    assert await controller._positions([cover], 0)
    assert controller.commands_out("set_cover_position") == []

    # a cover that reports no number: the state word is all the world
    # says — "open" where open is wanted is believed
    states[cover] = SimpleNamespace(state="open", attributes={})
    assert await controller._positions([cover], 0)
    assert controller.commands_out("set_cover_position") == []

    # and the closed end stop stays trusted: "closed" means closed
    states[cover] = SimpleNamespace(state="closed", attributes={})
    assert await controller._positions([cover], 100)
    assert controller.commands_out("set_cover_position") == []


async def test_night_rhythm_opens_on_a_fresh_boot_at_day() -> None:
    """D-2026-91: a due up trigger is the permission — a restart in the
    morning opens covers that were already down, no prior close needed."""
    controller = night_controller(5.0)
    await controller._night_rest(view())
    assert positions(controller) == [100]


async def test_night_rest_non_bedroom_closes_at_dusk() -> None:
    """D-2026-38: rooms nobody sleeps in close at civil twilight already."""
    controller = night_controller(-2.0)  # between dusk (-1) and deep dusk (-4)
    await controller._night_rest(view())
    assert positions(controller) == [0]


async def test_night_rhythm_dark_instead_of_dusk() -> None:
    """D-2026-89/91: the room picks its night — "dark" keeps closing late."""
    controller = night_controller(-2.0)
    controller.coord.config.areas["bedroom"].night_down_at = "dark"
    await controller._night_rest(view())
    # -2° is simply not dark: the up trigger rules and the cover is free
    assert positions(controller) == [100]
    controller.coord.commands.clear()
    controller._house = night_controller(-5.0)._house
    await controller._night_rest(view())
    assert positions(controller) == []  # still short of dark — holding
    controller._house = night_controller(-7.0)._house
    await controller._night_rest(view())
    assert positions(controller) == [0]  # past dark — closed


async def test_night_rest_no_room_type_exceptions() -> None:
    """D-2026-47: bedrooms behave exactly like every other room."""
    controller = night_controller(-2.0)  # civil twilight, not deep dusk
    area = controller.coord.config.areas["bedroom"]
    area.zones = {"b": type("Z", (), {"sleep": True})()}
    await controller._night_rest(view())
    assert positions(controller) == [0]


async def test_night_rest_morning_waits_for_sleepers() -> None:
    """D-2026-47: the morning twilight must not wake sleepers — the blind
    stays down while someone sleeps *in this room* (D-2026-72 moved the
    opener itself into the twilight)."""
    controller = night_controller(-10.0)
    await controller._night_rest(view())  # evening close
    controller.coord.commands.clear()
    controller._house = night_controller(-0.5)._house  # morning twilight
    await controller._night_rest(view(sleeping=True))
    assert positions(controller) == []  # someone sleeps here — hold
    await controller._night_rest(view(wake_held=True))
    assert positions(controller) == []  # wake-up window still holds (D-2026-73)
    await controller._night_rest(view())  # woken up — open now
    assert positions(controller) == [100]


async def test_vent_guard_window_then_door_then_release() -> None:
    """D-2026-37: window pins blinds at the vent position, door fully open,
    closing the contacts lets the normal paths re-assert."""
    roles = {
        "blinds": ["cover.bed_blind"],
        "window_contact": ["binary_sensor.bed_window"],
        "door_contact": ["binary_sensor.bed_door"],
    }
    states = {"binary_sensor.bed_window": "on"}
    controller = night_controller(-10.0, roles)
    controller.coord.hass = type(
        "H",
        (),
        {
            "states": type(
                "S",
                (),
                {
                    "get": lambda self, eid: type(
                        "St", (), {"state": states.get(eid, "off")}
                    )()
                },
            )()
        },
    )()

    await controller.tick(view(), None)
    assert positions(controller) == [80]  # ventilation position
    controller.coord.commands.clear()

    states["binary_sensor.bed_door"] = "on"
    await controller.tick(view(), None)
    assert positions(controller) == [100]  # the door outranks — never locked in
    controller.coord.commands.clear()

    states.clear()
    await controller.tick(view(), None)  # contacts closed → blackout re-asserts
    assert positions(controller) == [0]


@pytest.mark.parametrize(
    ("mode", "house_mode", "manual"),
    [
        ("Auto", "Auto", False),
        ("Manual", "Auto", True),  # the room's own Manual (manual.md)
        ("Sleep", "Manual", True),  # the house's Manual outranks a pick
        ("Manual", "Manual", True),
    ],
)
def test_area_manual_view_outranks_own_pick(
    mode: str, house_mode: str, manual: bool
) -> None:
    """manual.md: room ``Manual`` silences the room; house ``Manual``
    silences every room, even one holding a mode of its own."""
    assert view(mode=mode, house_mode=house_mode).manual is manual


@pytest.mark.parametrize(
    ("elevation", "roles", "house_mode", "override"),
    [
        (-10.0, {}, "Auto", False),  # no blinds role → nothing to close
        (None, None, "Auto", False),  # no sun entity
        (-10.0, None, "Manual", False),  # Manual house mode
        (-10.0, None, "Auto", True),  # manual override window
    ],
)
async def test_night_rest_guards(
    elevation: float | None,
    roles: dict[str, list[str]] | None,
    house_mode: str,
    override: bool,
) -> None:
    controller = night_controller(elevation, roles, house_mode)
    await controller._night_rest(view(override=override, house_mode=house_mode))
    assert positions(controller) == []


async def test_night_rest_bound_zero_disables() -> None:
    controller = night_controller(-10.0)
    await controller._night_rest(view(bounds={**DEFAULTS, "night_blind_position": 0}))
    assert positions(controller) == []


# ------------------------------------------------------- opening schedule
def schedule_controller(
    window: WindowConfig,
    elevation: float | None,
    house_mode: str = "Auto",
    now: datetime | None = None,
) -> ShadingController:
    """A bedroom whose only opening follows the given schedule (D-2026-60)."""

    class RecordingShading(Recorder, ShadingController):
        pass

    controller = RecordingShading(FakeCoord({}))
    controller.coord.config.areas["bedroom"].windows.append(window)
    controller._house = HouseView(
        mode=house_mode,
        source="presence",
        at_home=True,
        security_mode=None,
        elevation=elevation,
        azimuth=180.0,
        weather_state=None,
        outdoor_lux=None,
        outdoor_uv=None,
        outdoor_temperature=None,
        energy_price=None,
        people_home=1,
        night_rest=False,
        now=now or NOW,  # NOW is 22:00
    )
    return controller


async def test_schedule_time_pair_closes_and_opens() -> None:
    window = WindowConfig(
        id="k", cover="cover.k", down_at="time", down_time="21:00", up_at="time"
    )  # up_time default 07:00 — closed span 21:00 → 07:00
    controller = schedule_controller(window, elevation=15.0)
    await controller._night_rest(view())
    assert positions(controller) == [0]  # 22:00 sits in the closed span
    controller.coord.commands.clear()
    await controller._night_rest(view())
    assert positions(controller) == []  # unchanged → nothing re-sent

    controller._house = replace(controller._house, now=NOW.replace(hour=7, minute=30))
    await controller._night_rest(view())
    assert positions(controller) == [100]


async def test_schedule_opens_freely_when_up_is_due() -> None:
    """D-2026-91: booting in daylight opens — the retired blind-opening
    guard used to strand such covers until the next evening."""
    window = WindowConfig(id="k", cover="cover.k", down_at="time", down_time="21:00")
    controller = schedule_controller(window, elevation=15.0, now=NOW.replace(hour=12))
    await controller._night_rest(view())
    assert positions(controller) == [100]


async def test_schedule_zero_width_time_pair_never_closes() -> None:
    """An unfilled time pair is not an all-day close (D-2026-64).

    ``in_window`` reads start == end as "all day" — the opening schedule
    must not inherit that: a half-filled pair used to hold the cover
    closed every hour of the day, right after a release gave it back.
    """
    window = WindowConfig(
        id="k",
        cover="cover.k",
        down_at="time",
        down_time="22:00",
        up_at="time",
        up_time="22:00",
    )
    controller = schedule_controller(window, elevation=15.0)
    await controller._night_rest(view())  # 22:00 — the old code closed here
    assert positions(controller) == []
    note = controller.coord.debug["shading"]
    assert note["schedule"]["cover.k"]["down_now"] is False
    assert note["schedule"]["cover.k"]["up_now"] is False
    assert "acted" not in note["schedule"]["cover.k"]


# ------------------------------------------------- manual release (D-2026-81)
async def test_release_into_darkness_recloses_not_opens() -> None:
    """A released blackout cover goes back DOWN, never up.

    The reported bug: raising blinds during the night blackout, then
    giving them back — the house opened them fully instead of closing
    them again. The blackout's down trigger is still true, so releasing
    re-arms the latch and the next pass closes the cover.
    """
    controller = night_controller(-10.0)
    await controller._night_rest(view())
    assert positions(controller) == [0]  # dusk: the blackout closes it
    # the human raises it, stops, and gives it back
    controller.release_entities(["cover.bed_blind"], "bedroom")
    controller.coord.commands.clear()
    await controller._night_rest(view())
    assert positions(controller) == [0]  # the re-armed latch closes it


async def test_release_never_opens_a_cover_the_dark_owns() -> None:
    """The sun path may not talk a blackout-owned cover upward.

    The old gate only consulted the sun path's *own* memory — a cover
    whose memory had been popped by the blackout's assert sailed past it
    and received a full opening into the night (the wife's and the
    tester's exact scenario, seconds after release).
    """
    window = WindowConfig(id="w", cover="cover.w", down_at="dusk", up_at="dawn")
    controller = schedule_controller(window, elevation=-10.0)
    await controller._night_rest(view())
    assert positions(controller) == [0]  # the schedule closes for the night
    controller.release_entities(["cover.w"], "bedroom")
    controller.coord.commands.clear()
    await controller._auto_shade(view())  # sun pass takes the released device
    assert 100 not in positions(controller)  # never an opening into darkness
    await controller._night_rest(view())  # the re-armed schedule closes it
    assert 0 in positions(controller)


async def test_release_returns_the_cover_to_the_auto_flow() -> None:
    """Noon, no sun on this glass: releasing hands the cover back.

    A cover with no demand has *open* as its baseline, and giving a
    device back means returning to the house's rhythm (D-2026-82) — so
    the release re-asserts it and the blind rises. What the D-2026-81
    fix keeps is the respect *while the hold stands* and the blackout's
    claim over a release into darkness.
    """
    window = WindowConfig(id="w", cover="cover.w", night=False)  # shading only
    controller = schedule_controller(window, elevation=30.0, now=NOW.replace(hour=12))
    await controller._auto_shade(view())  # first observation, nothing demanded
    controller.release_entities(["cover.w"], "bedroom")
    controller.coord.commands.clear()
    await controller._auto_shade(view())
    assert 100 in positions(controller)  # fully open — back in the flow


async def test_active_and_morning_silence_the_sun() -> None:
    """D-2026-121: Aktiv and Morgen keep the blinds where they are.

    The sun path stays quiet in these modes — the room's night rhythm
    and the vent guard above keep their say, only the closing hand of
    the sun is muted.
    """
    controller = night_controller(30.0)
    passes: list[str] = []

    async def spy(passed_view) -> None:
        passes.append(passed_view.mode)

    controller._auto_shade = spy
    await controller.tick(view(mode="Auto"), None)
    await controller.tick(view(mode="Active"), None)
    await controller.tick(view(mode="Morning"), None)
    await controller.tick(view(mode="Ambience"), None)
    assert passes == ["Auto", "Ambience"]


async def test_film_lays_the_room_dark_and_gives_it_back() -> None:
    """D-2026-123: Kino closes the covers and keeps them closed; when
    the film ends, they go back to the house's rhythm, open again."""
    controller = night_controller(30.0)  # broad daylight
    await controller.tick(view(mode="Film"), None)
    assert positions(controller) == [0]  # the room wills it dark
    controller.coord.commands.clear()
    await controller.tick(view(), None)  # film over — rhythm resumes
    assert 100 in positions(controller)  # back into the flow, open


async def test_schedule_night_rest_pair() -> None:
    window = WindowConfig(
        id="k", cover="cover.k", down_at="night_rest", up_at="night_rest"
    )
    controller = schedule_controller(window, elevation=8.0)
    await controller._night_rest(view())
    assert positions(controller) == [100]  # up holds, night rest off —
    # a due up trigger opens even without any prior close (D-2026-91)
    controller.coord.commands.clear()
    # the room's night rest begins (D-2026-111: the coordinator resolves
    # Sleep mode plus free night gates into this one word)
    await controller._night_rest(view(mode="Sleep", night_rest=True))
    assert positions(controller) == [0]  # the night rest began
    controller.coord.commands.clear()
    await controller._night_rest(view(night_rest=False))
    assert positions(controller) == [100]  # and ended


async def test_schedule_dark_and_morning() -> None:
    """Dark waits past dusk; morning light waits past dawn."""
    window = WindowConfig(id="k", cover="cover.k", down_at="dark", up_at="morning")
    controller = schedule_controller(window, elevation=-2.0)
    await controller._night_rest(view())
    assert positions(controller) == []  # dusk, but "dark" not reached
    controller._house = replace(controller._house, elevation=-6.0)
    await controller._night_rest(view())
    assert positions(controller) == [0]
    controller.coord.commands.clear()
    controller._house = replace(controller._house, elevation=4.0)
    await controller._night_rest(view())
    assert positions(controller) == []  # dawn light, but "morning" waits
    controller._house = replace(controller._house, elevation=8.0)
    await controller._night_rest(view())
    assert positions(controller) == [100]


async def test_schedule_wake_gate_defers_the_opening() -> None:
    """Bedroom mornings: no blind goes up while the night might go on."""
    window = WindowConfig(id="k", cover="cover.k")  # dusk → dawn
    controller = schedule_controller(window, elevation=-10.0)
    await controller._night_rest(view())
    assert positions(controller) == [0]
    controller.coord.commands.clear()
    controller._house = replace(controller._house, elevation=5.0)
    await controller._night_rest(view(wake_held=True))
    assert positions(controller) == []  # an alarm could still ring — hold
    await controller._night_rest(view())
    assert positions(controller) == [100]  # the wake-up released — up it goes


async def test_schedule_down_outranks_up() -> None:
    """While the dark condition is true the privacy decision wins."""
    window = WindowConfig(
        id="k", cover="cover.k", up_at="time", up_time="05:00"
    )  # down stays dusk
    controller = schedule_controller(window, elevation=-5.0, now=NOW.replace(hour=6))
    await controller._night_rest(view())
    assert positions(controller) == [0]  # up time passed, but it is dark
    controller.coord.commands.clear()
    controller._house = replace(controller._house, elevation=1.0)  # past dusk rising
    await controller._night_rest(view())
    assert positions(controller) == [100]
