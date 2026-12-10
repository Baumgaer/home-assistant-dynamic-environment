"""The condition stack — validation, leaves, groups, clocks (D-2026-111)."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
import voluptuous as vol

from custom_components.dynamic_environment.conditions import (
    evaluate,
    validate_condition,
)


class States:
    """A tiny stand-in for Home Assistant's state machine."""

    def __init__(self, states: dict) -> None:
        self._states = {
            name: (
                SimpleNamespace(state=value, attributes={}, last_changed=None)
                if isinstance(value, str)
                else SimpleNamespace(
                    state=value[0], attributes=value[1], last_changed=value[2]
                )
            )
            for name, value in states.items()
        }

    def get(self, entity_id: str):
        return self._states.get(entity_id)


def st(value: str, attributes: dict | None = None, since=None):
    """One entity with attributes and a reported age."""
    return (value, attributes or {}, since)


NOON = datetime(2026, 6, 22, 12, 0, 0)  # a Monday
EVENING = datetime(2026, 6, 22, 23, 30)  # the same Monday, late
SATURDAY = datetime(2026, 6, 27, 23, 30)
EMPTY = States({})


def run(node: dict, states: States, now: datetime = NOON):
    """Evaluate once with fresh clocks; return (holds, clocks)."""
    clocks: dict[str, datetime] = {}
    holds = evaluate(node, states, now, clocks, set())
    return holds, clocks


# ---------------------------------------------------------------- validation


def test_legacy_gate_row_loads_as_sugar() -> None:
    node = validate_condition(
        {"entity": "media_player.bed", "state": "playing,paused", "for_min": 5}
    )
    assert node["is"] == ["playing", "paused"]
    assert "state" not in node
    assert node["for_min"] == 5


def test_group_nesting_validates_every_child() -> None:
    node = {
        "and": [
            {
                "or": [
                    {"entity": "switch.a", "is": "on"},
                    {"not": [{"time": {"from": "22:00", "to": "06:00"}}]},
                ]
            },
            {"entity": "person.rene", "is": ["home", "standby"]},
        ]
    }
    assert validate_condition(node) is node
    with pytest.raises(vol.Invalid):
        validate_condition({"and": [{"entity": "switch.a", "nope": 1}]})


def test_unknown_shapes_are_refused() -> None:
    for bad in (
        {},
        [1],
        {"and": []},
        {"and": [{"entity": "a.b", "is": "on"}], "or": [{"entity": "a.b", "is": "on"}]},
        {"entity": "switch.a"},
        {"entity": "switch.a", "op": "><", "value": 1},
        {"entity": "a.b", "is": "on", "extra": 1},
        {"time": {"from": "25:00"}},
        {"time": {"days": [7]}},
    ):
        with pytest.raises(vol.Invalid):
            validate_condition(bad)


# ---------------------------------------------------------------- leaves


def test_state_leaf_reads_the_world() -> None:
    states = States(
        {
            "switch.a": "on",
            "media_player.b": "playing",
            "sensor.gone": "unavailable",
        }
    )
    assert run({"entity": "switch.a", "is": "on"}, states)[0]
    assert run({"entity": "media_player.b", "is": ["idle", "playing"]}, states)[0]
    assert not run({"entity": "media_player.b", "is": "idle"}, states)[0]
    # an unreadable world never matches — not even when read for it
    assert not run({"entity": "sensor.gone", "is": "unavailable"}, states)[0]
    assert not run({"entity": "sensor.absent", "is": "on"}, states)[0]


def test_for_min_matures_on_the_clock() -> None:
    node = {"entity": "media_player.b", "is": "playing", "for_min": 5}
    playing = States({"media_player.b": "playing"})
    clocks: dict[str, datetime] = {}
    matched: set[str] = set()
    assert not evaluate(node, playing, NOON, clocks, matched)
    assert not evaluate(node, playing, NOON + timedelta(minutes=4), clocks, matched)
    assert evaluate(node, playing, NOON + timedelta(minutes=5), clocks, matched)
    # the interruption loses the clock, the next stretch starts fresh
    idle = States({"media_player.b": "idle"})
    matched = set()
    assert not evaluate(node, idle, NOON + timedelta(minutes=6), clocks, matched)
    clocks = {k: v for k, v in clocks.items() if k in matched}
    assert clocks == {}
    assert not evaluate(node, playing, NOON + timedelta(minutes=7), clocks, matched)


def test_for_min_one_shot_reads_the_reported_age() -> None:
    node = {"entity": "media_player.b", "is": "playing", "for_min": 5}
    started = NOON - timedelta(minutes=9)
    states = States({"media_player.b": st("playing", since=started)})
    # one-shot (clocks None): the entity's own report of the stretch
    assert evaluate(node, states, NOON, None, set())
    young = NOON - timedelta(minutes=1)
    states = States({"media_player.b": st("playing", since=young)})
    assert not evaluate(node, states, NOON, None, set())


def test_numeric_leaf_compares_state_and_attributes() -> None:
    states = States(
        {
            "sensor.room": st("21.5", {"battery_level": 12}),
            "vacuum.bot": st("docked", {"battery_level": 80}),
            "lock.front": "locked",
        }
    )
    assert run({"entity": "sensor.room", "op": ">", "value": 21}, states)[0]
    assert run(
        {
            "entity": "sensor.room",
            "attribute": "battery_level",
            "op": "<",
            "value": 20,
        },
        states,
    )[0]
    assert run({"entity": "lock.front", "op": "==", "value": "locked"}, states)[0]
    # a word that is no number never wins a number comparison
    assert not run({"entity": "lock.front", "op": "<", "value": 5}, states)[0]
    assert run(
        {"entity": "vacuum.bot", "attribute": "battery_level", "op": ">=", "value": 80},
        states,
    )[0]


def test_time_leaf_window_and_days() -> None:
    assert run({"time": {"from": "22:00", "to": "06:00"}}, EMPTY, EVENING)[0]
    assert not run({"time": {"from": "22:00", "to": "06:00"}}, EMPTY, NOON)[0]
    assert run({"time": {"from": "22:00", "to": "06:00", "days": [0]}}, EMPTY, EVENING)[
        0
    ]
    assert not run(
        {"time": {"from": "22:00", "to": "06:00", "days": [0, 1, 2, 3, 4]}},
        EMPTY,
        SATURDAY,
    )[0]
    # half windows stand on their own
    assert run({"time": {"from": "06:00"}}, EMPTY, NOON)[0]
    assert not run({"time": {"to": "06:00"}}, EMPTY, NOON)[0]


# ---------------------------------------------------------------- groups


def test_groups_combine_children() -> None:
    states = States({"switch.a": "on", "switch.b": "off"})
    assert run(
        {
            "and": [
                {"entity": "switch.a", "is": "on"},
                {"entity": "switch.b", "is": "off"},
            ]
        },
        states,
    )[0]
    assert not run(
        {
            "and": [
                {"entity": "switch.a", "is": "on"},
                {"entity": "switch.b", "is": "on"},
            ]
        },
        states,
    )[0]
    assert run(
        {
            "or": [
                {"entity": "switch.a", "is": "off"},
                {"entity": "switch.b", "is": "off"},
            ]
        },
        states,
    )[0]
    assert run({"not": [{"entity": "switch.b", "is": "on"}]}, states)[0]
    nested = {
        "or": [
            {
                "and": [
                    {"entity": "switch.a", "is": "on"},
                    {"not": [{"entity": "switch.b", "is": "off"}]},
                ]
            },
            {"entity": "switch.b", "is": "off"},
        ]
    }
    assert run(nested, states)[0]


def test_groups_keep_every_clock_maturing() -> None:
    # a decided group must still age its other leaves — short-circuiting
    # would freeze their for-min clocks (D-2026-44/111)
    states = States({"switch.a": "off", "media_player.b": "playing"})
    node = {
        "and": [
            {"entity": "switch.a", "is": "on"},  # already decides: no
            {"entity": "media_player.b", "is": "playing", "for_min": 5},
        ]
    }
    clocks: dict[str, datetime] = {}
    matched: set[str] = set()
    assert not evaluate(node, states, NOON, clocks, matched)
    assert any(p.endswith("[1]") for p in matched), "the mature leaf kept no clock"
