"""Pure unit tests for the engine package (no Home Assistant involved)."""

from datetime import datetime

import pytest

from custom_components.dynamic_environment.const import (
    CLASS_INHABITED,
    CLASS_MIXED,
    CLASS_TRANSIT,
    MODE_AUTO,
    MODE_AWAY,
    MODE_DERIVE,
    MODE_FOLLOW,
    MODE_MANUAL,
    MODE_PARTY,
    MODE_SLEEP,
)
from custom_components.dynamic_environment.engine.graph import Graph, GraphEdge
from custom_components.dynamic_environment.engine.modes import (
    AreaModeState,
    HouseSourceState,
    derive_transit_mode,
    rank_of,
    resolve_area_mode,
    resolve_house_mode,
    room_options,
    update_mixed_promotion,
)
from custom_components.dynamic_environment.engine.persons import (
    BedInfo,
    ConsiderationState,
    PersonAwakeState,
    consideration_active,
)
from custom_components.dynamic_environment.engine.timeutil import (
    in_window,
    is_weekend,
    minutes_until,
    parse_hhmm,
    wake_band,
)


# ---------------------------------------------------------------------------
# timeutil
# ---------------------------------------------------------------------------
def test_parse_hhmm_and_window_wrap():
    assert parse_hhmm("22:30") == 22 * 60 + 30
    assert in_window(parse_hhmm("23:15"), "22:30", "06:30")
    assert in_window(parse_hhmm("02:00"), "22:30", "06:30")
    assert not in_window(parse_hhmm("12:00"), "22:30", "06:30")
    assert in_window(0, "06:30", "06:30")  # equal bounds = all day


def test_wake_band_weekdays_and_until():
    """D-2026-90: the first band covering the weekday wins."""

    class _Band:
        def __init__(self, days, start, end):
            self.days, self.start, self.end = days, start, end

    bands = [
        _Band([0, 1, 2, 3, 4], "06:30", "07:30"),
        _Band([5, 6], "08:00", "09:00"),
    ]
    assert wake_band(bands, datetime(2026, 11, 25).date()) == (390, 450)  # Wed
    assert wake_band(bands, datetime(2026, 11, 28).date()) == (480, 540)  # Sat
    assert wake_band([], datetime(2026, 11, 28).date()) is None  # no schedule
    assert is_weekend(datetime(2026, 11, 29).date())
    now = datetime(2026, 11, 27, 23, 30)
    assert minutes_until(6 * 60 + 30, now) == pytest.approx(420)


# ---------------------------------------------------------------------------
# graph
# ---------------------------------------------------------------------------
def _graph() -> Graph:
    return Graph(
        areas=("hallway", "kitchen", "living_room", "badezimmer", "keller"),
        edges=(
            GraphEdge("binary_sensor.door_hallway_kitchen", ("hallway", "kitchen")),
            GraphEdge("binary_sensor.door_hallway_wohn", ("hallway", "living_room")),
            GraphEdge("binary_sensor.door_hallway_bad", ("hallway", "badezimmer")),
        ),
    )


def test_graph_reachability_and_barriers():
    g = _graph()
    assert g.reachable("kitchen") == {"kitchen", "hallway", "living_room", "badezimmer"}
    g.barrier_states["binary_sensor.door_hallway_kitchen"] = False
    assert g.reachable("kitchen") == {"kitchen"}
    assert g.path_length("kitchen", "living_room") is None
    assert g.path_length("hallway", "badezimmer") == 1
    assert g.reachable("kitchen", ignore_barriers=True) >= {"kitchen", "hallway"}


def test_graph_islands_and_fail_open():
    g = _graph()
    assert g.islands() == {"keller"}
    # unknown barrier sensor => passable (D-2026-03)
    g.barrier_states["binary_sensor.door_hallway_kitchen"] = True
    assert g.path_length("kitchen", "living_room") == 2
    main = [c for c in g.components() if "hallway" in c]
    assert main == [{"hallway", "kitchen", "living_room", "badezimmer"}]
    assert {"keller"} in g.components()


# ---------------------------------------------------------------------------
# modes
# ---------------------------------------------------------------------------
def _profiles():
    return (("06:30", "22:30", MODE_AUTO), ("22:30", "06:30", MODE_SLEEP))


def test_house_priority_manual_over_alarm_over_time_over_presence():
    now = datetime(2026, 11, 27, 14, 0)
    st = HouseSourceState(
        select_value=MODE_MANUAL,
        alarm_mode=MODE_AWAY,
        time_profiles=_profiles(),
    )
    assert resolve_house_mode(st, now) == (MODE_MANUAL, "manual")

    st = HouseSourceState(select_value=MODE_AUTO, alarm_mode=MODE_AWAY)
    assert resolve_house_mode(st, now) == (MODE_AWAY, "alarm")
    st = HouseSourceState(
        select_value=MODE_AUTO, alarm_mode=None, time_profiles=_profiles()
    )
    assert resolve_house_mode(st, now) == (MODE_AUTO, "time")

    st = HouseSourceState(
        select_value=MODE_AUTO, alarm_mode=None, time_profiles=(), at_home=False
    )
    assert resolve_house_mode(st, now) == (MODE_AWAY, "presence")


def test_house_select_pin_beats_every_other_source():
    now = datetime(2026, 11, 27, 14, 0)
    # an explicit mode in the house select is "own will" — like Manual,
    # but running the mode instead of freezing
    st = HouseSourceState(
        select_value="Eco",
        alarm_mode=MODE_AWAY,
        time_profiles=_profiles(),
        at_home=False,
    )
    assert resolve_house_mode(st, now) == ("Eco", "manual")
    st = HouseSourceState(select_value=MODE_SLEEP, alarm_mode=MODE_AWAY)
    assert resolve_house_mode(st, now) == (MODE_SLEEP, "manual")


def test_area_resolution_follow_and_explicit():
    state = AreaModeState("wu", CLASS_INHABITED, MODE_FOLLOW)
    assert resolve_area_mode(state, MODE_SLEEP) == MODE_SLEEP
    state.select_value = MODE_MANUAL
    assert resolve_area_mode(state, MODE_SLEEP) == MODE_MANUAL
    state.select_value = MODE_PARTY
    assert resolve_area_mode(state, MODE_AUTO) == MODE_PARTY


def test_mixed_promotion_hysteresis():
    state = AreaModeState("ki", CLASS_MIXED, MODE_DERIVE)
    state.presence_min = 9
    assert update_mixed_promotion(state, promote_min=10, demote_min=15) is False
    state.presence_min = 11
    assert update_mixed_promotion(state, promote_min=10, demote_min=15) is True
    state.presence_min = None
    state.away_min = 14
    assert update_mixed_promotion(state, promote_min=10, demote_min=15) is True
    state.away_min = 16
    assert update_mixed_promotion(state, promote_min=10, demote_min=15) is False


def _area(area_id, area_class, select, **kw):
    return AreaModeState(area_id, area_class, select, **kw)


def test_transit_derivation_most_active_wins():
    hallway = _area("hallway", CLASS_TRANSIT, MODE_DERIVE)
    living = _area("wu", CLASS_INHABITED, MODE_FOLLOW)
    kitchen = _area("ki", CLASS_MIXED, MODE_DERIVE, promoted=True)
    # follow falls through to house mode
    assert derive_transit_mode([living, kitchen, hallway], MODE_AUTO) == MODE_AUTO
    living.select_value = MODE_PARTY
    assert derive_transit_mode([living, kitchen, hallway], MODE_AUTO) == MODE_PARTY
    # manual areas are excluded from derivation
    living.select_value = MODE_MANUAL
    assert derive_transit_mode([living, kitchen, hallway], MODE_AUTO) == MODE_AUTO
    # inhabited but sleeping house: rest-rank tie prefers the house mode
    living.select_value = MODE_SLEEP
    assert derive_transit_mode([living, kitchen], MODE_AWAY) == MODE_AWAY


def test_transit_without_inhabited_falls_back_to_house():
    hallway = _area("hallway", CLASS_TRANSIT, MODE_DERIVE)
    bad = _area("bad", CLASS_TRANSIT, MODE_DERIVE)
    assert derive_transit_mode([hallway, bad], MODE_SLEEP) == MODE_SLEEP


def test_rank_tie_break_order():
    assert rank_of(MODE_SLEEP) == rank_of(MODE_AWAY) == 0
    assert rank_of(MODE_MANUAL) == -1  # rankless
    assert "Follow house" in room_options() and MODE_MANUAL in room_options()


# ---------------------------------------------------------------------------
# persons
# ---------------------------------------------------------------------------
def test_awake_requires_motion_streak_while_in_bed():
    st = PersonAwakeState()
    changed = False
    for minute in range(0, 10):
        changed |= st.update(
            bed_occupied=True, motion=(minute in (0, 3, 7)), now_min=minute
        )
    assert changed and st.awake
    st.update(bed_occupied=False, motion=False, now_min=11)
    assert not st.awake


def test_consideration_condition_and_timeout():
    assert consideration_active(2, [BedInfo(True, True), BedInfo(True, False)])
    assert not consideration_active(2, [BedInfo(True, True), BedInfo(True, True)])
    assert not consideration_active(1, [BedInfo(True, True), BedInfo(True, False)])

    st = ConsiderationState()
    bed_sides = [BedInfo(True, True), BedInfo(True, False)]
    assert st.update(now_min=6 * 60, people_in_room=2, bed_sides=bed_sides, max_min=120)
    assert st.active
    # second person wakes up -> window ends
    bed_sides = [BedInfo(True, True), BedInfo(True, True)]
    assert st.update(
        now_min=6 * 60 + 30, people_in_room=2, bed_sides=bed_sides, max_min=120
    )
    assert not st.active
    # timeout path
    st2 = ConsiderationState()
    mixed = [*bed_sides[:1], BedInfo(True, False)]
    st2.update(now_min=6 * 60, people_in_room=2, bed_sides=mixed, max_min=120)
    assert st2.active
    assert st2.update(
        now_min=6 * 60 + 121,
        people_in_room=2,
        bed_sides=[BedInfo(True, True), BedInfo(True, False)],
        max_min=120,
    )
    assert not st2.active
