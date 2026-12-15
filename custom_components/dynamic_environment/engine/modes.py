"""Mode resolution: house → area → transit derivation (plan §2/§3).

Pure functions over small dataclasses. The coordinator feeds current select
values, presence facts and time; it applies the returned modes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..const import (
    CLASS_INHABITED,
    CLASS_MIXED,
    HOUSE_MODE_SOURCES,
    MODE_ACTIVE,
    MODE_AUTO,
    MODE_AWAY,
    MODE_DERIVE,
    MODE_ECO,
    MODE_EVENING,
    MODE_FILM,
    MODE_FOLLOW,
    MODE_HOLIDAY,
    MODE_MANUAL,
    MODE_MORNING,
    MODE_REGISTRY,
    MODE_SLEEP,
)
from .timeutil import in_window, minutes_of

#: Registry order — first entry wins when two modes tie on rank.
_RANK_TIE_ORDER: tuple[str, ...] = (
    MODE_AUTO,
    MODE_ECO,
    MODE_MORNING,
    MODE_EVENING,
    MODE_AWAY,
    MODE_HOLIDAY,
    "Sleep",
    MODE_ACTIVE,
    "Focus",
    MODE_FILM,
    "Ambience",
    "Party",
)


def rank_of(mode: str) -> int:
    spec = MODE_REGISTRY.get(mode)
    return spec.rank if spec and spec.rank is not None else -1


# ---------------------------------------------------------------------------
# House level
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class HouseSourceState:
    """Snapshot of everything that can set the house mode."""

    select_value: str  # value of the house select
    alarm_mode: str | None  # mapped alarm fact (``Away``/``Sleep``) or None
    time_profiles: tuple[tuple[str, str, str], ...] = ()  # (start, end, mode)
    at_home: bool = True


def resolve_house_mode(state: HouseSourceState, now: datetime) -> tuple[str, str]:
    """Return ``(mode, source)`` for the house.

    Source priority (plan §2): Manual (freezes) > alarm > time > presence.
    Any explicit select value other than ``Auto`` pins the house to that
    mode — same "own will" rule as the area selects; ``Manual`` simply
    pins the freeze mode itself.
    """
    if state.select_value != MODE_AUTO:
        return state.select_value, "manual"
    if state.alarm_mode:
        return state.alarm_mode, "alarm"
    minutes = minutes_of(now)
    for start, end, mode in state.time_profiles:
        if in_window(minutes, start, end):
            return mode, "time"
    return (MODE_AUTO if state.at_home else MODE_AWAY), "presence"


def next_source_after(manual: bool, alarm: bool, has_profiles: bool) -> str:
    """First enabled source below ``manual`` — helper for the UI/debug."""
    for source in HOUSE_MODE_SOURCES:
        if source == "manual":
            continue
        if (source == "alarm" and alarm) or (source == "time" and has_profiles):
            return source
    return "presence"


# ---------------------------------------------------------------------------
# Area level
# ---------------------------------------------------------------------------
@dataclass(slots=True)
class AreaModeState:
    """Per-area inputs for resolution (coordinator keeps these fresh)."""

    area_id: str
    area_class: str
    select_value: str  # value of the area select (sentinel/mode/explicit)
    occupied: bool = False
    #: minutes of *continuous* presence (None while absent)
    presence_min: float | None = None
    #: minutes of *continuous* absence (None while present)
    away_min: float | None = None
    promoted: bool = False  # mixed currently counts as inhabited


def area_counts_as_inhabited(state: AreaModeState) -> bool:
    """Transit aggregation view of the area (plan §3 "promotion")."""
    if state.area_class == CLASS_INHABITED:
        return True
    if state.area_class == CLASS_MIXED:
        return state.promoted
    return False


def update_mixed_promotion(
    state: AreaModeState, *, promote_min: float, demote_min: float
) -> bool:
    """Recompute the promotion flag of a ``mixed`` area (hysteresis).

    Promotes after ``promote_min`` continuous presence, drops after
    ``demote_min`` continuous absence. Returns the new flag.
    """
    if state.area_class != CLASS_MIXED:
        state.promoted = False
        return False
    if state.presence_min is not None and state.presence_min >= promote_min:
        state.promoted = True
    elif state.away_min is not None and state.away_min >= demote_min:
        state.promoted = False
    return state.promoted


def resolve_area_mode(state: AreaModeState, house_mode: str) -> str:
    """Effective mode of one area given the resolved house mode."""
    value = state.select_value
    if value == MODE_FOLLOW:
        return house_mode
    if value == MODE_DERIVE:
        return house_mode  # placeholder — replaced by derive_transit_mode()
    return value  # explicit pick or Manual: own will


def derive_transit_mode(states: list[AreaModeState], house_mode: str) -> str:
    """Transit derivation: most active mode among inhabited areas.

    Areas on ``Manual`` are excluded — their will is opaque to derivation.
    No inhabited area (or only manual ones) → fall back to the house mode.
    Rank ties are broken by ``_RANK_TIE_ORDER``; ``house_mode`` itself wins
    an exact tie to avoid flicker between Sleep/Away.
    """

    def effective(state: AreaModeState) -> str | None:
        value = state.select_value
        if value == MODE_MANUAL:
            return None
        if value in (MODE_FOLLOW, MODE_DERIVE):
            return house_mode
        return value

    modes = [
        m
        for m in (effective(s) for s in states if area_counts_as_inhabited(s))
        if m is not None
    ]
    if not modes:
        return house_mode
    top = max(rank_of(m) for m in modes)
    tied = {m for m in modes if rank_of(m) == top}
    if house_mode in tied:
        return house_mode
    for candidate in _RANK_TIE_ORDER:
        if candidate in tied:
            return candidate
    return sorted(tied)[0]


# ---------------------------------------------------------------------------
# Select options per level (shared by config flow and select entities)
# ---------------------------------------------------------------------------
def house_options() -> list[str]:
    """Options of the house select (plan §2, D-2026-121).

    The machine value ``Auto`` plus the modes a whole building can
    mean: Aktiv and Abend joined the plateau and the ramp; Morning,
    Focus, Ambience and Party stay a room's decision.
    """
    return [
        MODE_AUTO,
        MODE_ACTIVE,
        MODE_EVENING,
        MODE_ECO,
        MODE_AWAY,
        MODE_HOLIDAY,
        MODE_SLEEP,
        MODE_MANUAL,
    ]


def room_options() -> list[str]:
    """Options for a ``inhabited``/``mixed`` area select."""
    return [MODE_FOLLOW, *MODE_REGISTRY]


def transit_options() -> list[str]:
    """Options for a transit area select."""
    return [MODE_DERIVE, *MODE_REGISTRY]
