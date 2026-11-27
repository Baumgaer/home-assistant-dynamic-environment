"""Pure unit tests for the engine package (no Home Assistant involved)."""

from datetime import datetime

import pytest

from custom_components.dynamic_environment.const import (
    CLASS_BEWOHNT,
    CLASS_GEMISCHT,
    CLASS_TRANSIT,
    MODE_ABWESENHEIT,
    MODE_AUTO,
    MODE_DERIVE,
    MODE_FOLLOW,
    MODE_MANUELL,
    MODE_PARTY,
    MODE_SCHLAFEN,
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
    update_gemischt_promotion,
)
from custom_components.dynamic_environment.engine.persons import (
    BettInfo,
    PersonWachState,
    RuecksichtState,
    rücksicht_active,
)
from custom_components.dynamic_environment.engine.timeutil import (
    in_window,
    is_weekend,
    minutes_until,
    parse_hhmm,
    wake_time,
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


def test_wake_time_weekend_and_until():
    assert wake_time("06:30", "08:30", datetime(2026, 11, 25).date()) == 390  # Wed
    assert wake_time("06:30", "08:30", datetime(2026, 11, 28).date()) == 510  # Sat
    assert is_weekend(datetime(2026, 11, 29).date())
    now = datetime(2026, 11, 27, 23, 30)
    assert minutes_until(6 * 60 + 30, now) == pytest.approx(420)


# ---------------------------------------------------------------------------
# graph
# ---------------------------------------------------------------------------
def _graph() -> Graph:
    return Graph(
        areas=("flur", "kueche", "wohnzimmer", "badezimmer", "keller"),
        edges=(
            GraphEdge("binary_sensor.tuer_flur_kueche", ("flur", "kueche")),
            GraphEdge("binary_sensor.tuer_flur_wohn", ("flur", "wohnzimmer")),
            GraphEdge("binary_sensor.tuer_flur_bad", ("flur", "badezimmer")),
        ),
    )


def test_graph_reachability_and_barriers():
    g = _graph()
    assert g.reachable("kueche") == {"kueche", "flur", "wohnzimmer", "badezimmer"}
    g.barrier_states["binary_sensor.tuer_flur_kueche"] = False
    assert g.reachable("kueche") == {"kueche"}
    assert g.path_length("kueche", "wohnzimmer") is None
    assert g.path_length("flur", "badezimmer") == 1
    assert g.reachable("kueche", ignore_barriers=True) >= {"kueche", "flur"}


def test_graph_islands_and_fail_open():
    g = _graph()
    assert g.islands() == {"keller"}
    # unknown barrier sensor => passable (D-2026-03)
    g.barrier_states["binary_sensor.tuer_flur_kueche"] = True
    assert g.path_length("kueche", "wohnzimmer") == 2
    main = [c for c in g.components() if "flur" in c]
    assert main == [{"flur", "kueche", "wohnzimmer", "badezimmer"}]
    assert {"keller"} in g.components()


# ---------------------------------------------------------------------------
# modes
# ---------------------------------------------------------------------------
def _profiles():
    return (("06:30", "22:30", MODE_AUTO), ("22:30", "06:30", MODE_SCHLAFEN))


def test_house_priority_manuell_over_alarm_over_time_over_presence():
    now = datetime(2026, 11, 27, 14, 0)
    st = HouseSourceState(
        select_value=MODE_MANUELL,
        alarm_mode=MODE_ABWESENHEIT,
        time_profiles=_profiles(),
    )
    assert resolve_house_mode(st, now) == (MODE_MANUELL, "manuell")

    st = HouseSourceState(select_value=MODE_AUTO, alarm_mode=MODE_ABWESENHEIT)
    assert resolve_house_mode(st, now) == (MODE_ABWESENHEIT, "alarm")

    st = HouseSourceState(
        select_value=MODE_AUTO, alarm_mode=None, time_profiles=_profiles()
    )
    assert resolve_house_mode(st, now) == (MODE_AUTO, "zeit")

    st = HouseSourceState(
        select_value=MODE_AUTO, alarm_mode=None, time_profiles=(), at_home=False
    )
    assert resolve_house_mode(st, now) == (MODE_ABWESENHEIT, "anwesenheit")


def test_area_resolution_follow_and_explicit():
    state = AreaModeState("wu", CLASS_BEWOHNT, MODE_FOLLOW)
    assert resolve_area_mode(state, MODE_SCHLAFEN) == MODE_SCHLAFEN
    state.select_value = MODE_MANUELL
    assert resolve_area_mode(state, MODE_SCHLAFEN) == MODE_MANUELL
    state.select_value = MODE_PARTY
    assert resolve_area_mode(state, MODE_AUTO) == MODE_PARTY


def test_gemischt_promotion_hysteresis():
    state = AreaModeState("ki", CLASS_GEMISCHT, MODE_DERIVE)
    state.praesenz_min = 9
    assert update_gemischt_promotion(state, hoch_min=10, rueck_min=15) is False
    state.praesenz_min = 11
    assert update_gemischt_promotion(state, hoch_min=10, rueck_min=15) is True
    state.praesenz_min = None
    state.abwesenheit_min = 14
    assert update_gemischt_promotion(state, hoch_min=10, rueck_min=15) is True
    state.abwesenheit_min = 16
    assert update_gemischt_promotion(state, hoch_min=10, rueck_min=15) is False


def _area(area_id, klasse, select, **kw):
    return AreaModeState(area_id, klasse, select, **kw)


def test_transit_derivation_most_active_wins():
    flur = _area("flur", CLASS_TRANSIT, MODE_DERIVE)
    wohn = _area("wu", CLASS_BEWOHNT, MODE_FOLLOW)
    kueche = _area("ki", CLASS_GEMISCHT, MODE_DERIVE, promoted=True)
    # follow falls through to house mode
    assert derive_transit_mode([wohn, kueche, flur], MODE_AUTO) == MODE_AUTO
    wohn.select_value = MODE_PARTY
    assert derive_transit_mode([wohn, kueche, flur], MODE_AUTO) == MODE_PARTY
    # manual areas are excluded from derivation
    wohn.select_value = MODE_MANUELL
    assert derive_transit_mode([wohn, kueche, flur], MODE_AUTO) == MODE_AUTO
    # inhabited but sleeping house: rest-rank tie prefers the house mode
    wohn.select_value = MODE_SCHLAFEN
    assert derive_transit_mode([wohn, kueche], MODE_ABWESENHEIT) == MODE_ABWESENHEIT


def test_transit_without_inhabited_falls_back_to_house():
    flur = _area("flur", CLASS_TRANSIT, MODE_DERIVE)
    bad = _area("bad", CLASS_TRANSIT, MODE_DERIVE)
    assert derive_transit_mode([flur, bad], MODE_SCHLAFEN) == MODE_SCHLAFEN


def test_rank_tie_break_order():
    assert rank_of(MODE_SCHLAFEN) == rank_of(MODE_ABWESENHEIT) == 0
    assert rank_of(MODE_MANUELL) == -1  # rankless
    assert "Folge Haus" in room_options() and MODE_MANUELL in room_options()


# ---------------------------------------------------------------------------
# persons
# ---------------------------------------------------------------------------
def test_wach_requires_motion_streak_while_in_bed():
    st = PersonWachState()
    changed = False
    for minute in range(0, 10):
        changed |= st.update(
            bett_belegt=True, bewegung=(minute in (0, 3, 7)), now_min=minute
        )
    assert changed and st.wach
    st.update(bett_belegt=False, bewegung=False, now_min=11)
    assert not st.wach


def test_rücksicht_condition_and_timeout():
    assert rücksicht_active(2, [BettInfo(True, True), BettInfo(True, False)])
    assert not rücksicht_active(2, [BettInfo(True, True), BettInfo(True, True)])
    assert not rücksicht_active(1, [BettInfo(True, True), BettInfo(True, False)])

    st = RuecksichtState()
    betten = [BettInfo(True, True), BettInfo(True, False)]
    assert st.update(now_min=6 * 60, personen_im_raum=2, betten=betten, max_min=120)
    assert st.aktiv
    # second person wakes up -> window ends
    betten = [BettInfo(True, True), BettInfo(True, True)]
    assert st.update(
        now_min=6 * 60 + 30, personen_im_raum=2, betten=betten, max_min=120
    )
    assert not st.aktiv
    # timeout path
    st2 = RuecksichtState()
    mixed = [*betten[:1], BettInfo(True, False)]
    st2.update(now_min=6 * 60, personen_im_raum=2, betten=mixed, max_min=120)
    assert st2.aktiv
    assert st2.update(
        now_min=6 * 60 + 121,
        personen_im_raum=2,
        betten=[BettInfo(True, True), BettInfo(True, False)],
        max_min=120,
    )
    assert not st2.aktiv
