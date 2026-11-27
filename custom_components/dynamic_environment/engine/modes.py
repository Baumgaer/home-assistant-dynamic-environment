"""Mode resolution: house → area → transit derivation (plan §2/§3).

Pure functions over small dataclasses. The coordinator feeds current select
values, presence facts and time; it applies the returned modes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..const import (
    CLASS_BEWOHNT,
    CLASS_GEMISCHT,
    HOUSE_MODE_SOURCES,
    MODE_ABWESENHEIT,
    MODE_AUTO,
    MODE_DERIVE,
    MODE_FOLLOW,
    MODE_MANUELL,
    MODE_REGISTRY,
)
from .timeutil import in_window, minutes_of

#: Registry order — first entry wins when two modes tie on rank.
_RANK_TIE_ORDER: tuple[str, ...] = (
    MODE_AUTO,
    "Energiespar",
    MODE_ABWESENHEIT,
    "Schlafen",
    "Konzentriert",
    "Ambiente",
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
    alarm_mode: str | None  # mapped alarm fact (``Abwesenheit``/``Schlafen``) or None
    time_profiles: tuple[tuple[str, str, str], ...] = ()  # (von, bis, mode)
    at_home: bool = True


def resolve_house_mode(state: HouseSourceState, now: datetime) -> tuple[str, str]:
    """Return ``(mode, source)`` for the house.

    Source priority (plan §2): Manuell (freezes) > alarm > time > presence.
    """
    if state.select_value == MODE_MANUELL:
        return MODE_MANUELL, "manuell"
    if state.alarm_mode:
        return state.alarm_mode, "alarm"
    minutes = minutes_of(now)
    for von, bis, mode in state.time_profiles:
        if in_window(minutes, von, bis):
            return mode, "zeit"
    return (MODE_AUTO if state.at_home else MODE_ABWESENHEIT), "anwesenheit"


def next_source_after(manuell: bool, alarm: bool, has_profiles: bool) -> str:
    """First enabled source below ``manuell`` — helper for the UI/debug."""
    for source in HOUSE_MODE_SOURCES:
        if source == "manuell":
            continue
        if (source == "alarm" and alarm) or (source == "zeit" and has_profiles):
            return source
    return "anwesenheit"


# ---------------------------------------------------------------------------
# Area level
# ---------------------------------------------------------------------------
@dataclass(slots=True)
class AreaModeState:
    """Per-area inputs for resolution (coordinator keeps these fresh)."""

    area_id: str
    klasse: str
    select_value: str  # value of the area select (sentinel/mode/explicit)
    belegt: bool = False
    #: minutes of *continuous* presence (None while absent)
    praesenz_min: float | None = None
    #: minutes of *continuous* absence (None while present)
    abwesenheit_min: float | None = None
    promoted: bool = False  # gemischt currently counts as inhabited


def area_counts_as_inhabited(state: AreaModeState) -> bool:
    """Transit aggregation view of the area (plan §3 "promotion")."""
    if state.klasse == CLASS_BEWOHNT:
        return True
    if state.klasse == CLASS_GEMISCHT:
        return state.promoted
    return False


def update_gemischt_promotion(
    state: AreaModeState, *, hoch_min: float, rueck_min: float
) -> bool:
    """Recompute the promotion flag of a ``gemischt`` area (hysteresis).

    Promotes after ``hoch_min`` continuous presence, drops after
    ``rueck_min`` continuous absence. Returns the new flag.
    """
    if state.klasse != CLASS_GEMISCHT:
        state.promoted = False
        return False
    if state.praesenz_min is not None and state.praesenz_min >= hoch_min:
        state.promoted = True
    elif state.abwesenheit_min is not None and state.abwesenheit_min >= rueck_min:
        state.promoted = False
    return state.promoted


def resolve_area_mode(state: AreaModeState, house_mode: str) -> str:
    """Effective mode of one area given the resolved house mode."""
    value = state.select_value
    if value == MODE_FOLLOW:
        return house_mode
    if value == MODE_DERIVE:
        return house_mode  # placeholder — replaced by derive_transit_mode()
    return value  # explicit pick or Manuell: own will


def derive_transit_mode(states: list[AreaModeState], house_mode: str) -> str:
    """Transit derivation: most active mode among inhabited areas.

    Areas on ``Manuell`` are excluded — their will is opaque to derivation.
    No inhabited area (or only manual ones) → fall back to the house mode.
    Rank ties are broken by ``_RANK_TIE_ORDER``; ``house_mode`` itself wins
    an exact tie to avoid flicker between Schlafen/Abwesenheit.
    """

    def effective(state: AreaModeState) -> str | None:
        value = state.select_value
        if value == MODE_MANUELL:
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
    """Options of the house select (plan §2)."""
    return [MODE_AUTO, "Energiespar", MODE_ABWESENHEIT, "Schlafen", MODE_MANUELL]


def room_options() -> list[str]:
    """Options for a ``bewohnt``/``gemischt`` area select."""
    return [MODE_FOLLOW, *MODE_REGISTRY]


def transit_options() -> list[str]:
    """Options for a transit area select."""
    return [MODE_DERIVE, *MODE_REGISTRY]
