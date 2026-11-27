"""Central circadian curve (plan §5: computed once, used by all domains).

Time-of-day based, legacy shape preserved (decisions D-2026-08):
1800→6000 K and 60→100 % brightness ramping 06:00→12:00, descending again
until 21:30; ambient variant 5→50 % with saturation 70→30→70.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

AUFSTAND = 6.0  # 06:00
MITTAG = 12.0
BETTZEIT = 21.5  # 21:30

CT_MIN_K, CT_MAX_K = 1800.0, 6000.0
B_MIN, B_MAX = 60.0, 100.0
AMBIENT_B_MIN, AMBIENT_B_MAX = 5.0, 50.0
SAT_MAX, SAT_MIN = 70.0, 30.0


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def tages_faktor(hour: float) -> float:
    """0 at night, 1 at noon — the legacy piecewise ramp."""
    if hour < AUFSTAND or hour > BETTZEIT:
        return 0.0
    if hour < MITTAG:
        return (hour - AUFSTAND) / (MITTAG - AUFSTAND)
    return _clamp(1.0 - (hour - MITTAG) / (BETTZEIT - MITTAG), 0.0, 1.0)


@dataclass(frozen=True, slots=True)
class Circadian:
    brightness_pct: float
    color_temp_k: float
    ambient_brightness_pct: float
    ambient_saturation: float


def circadian_for(moment: datetime) -> Circadian:
    """All circadian values for one instant."""
    hour = moment.hour + moment.minute / 60.0
    faktor = tages_faktor(hour)
    if hour < AUFSTAND:
        sat = SAT_MAX
    elif hour < MITTAG:
        sat = _clamp(
            SAT_MAX - (hour - 7.0) / 5.0 * (SAT_MAX - SAT_MIN), SAT_MIN, SAT_MAX
        )
    elif hour < 18.0:
        sat = SAT_MIN
    elif hour < BETTZEIT:
        sat = _clamp(
            SAT_MIN + (hour - 18.0) / 4.0 * (SAT_MAX - SAT_MIN), SAT_MIN, SAT_MAX
        )
    else:
        sat = SAT_MAX
    return Circadian(
        brightness_pct=B_MIN + (B_MAX - B_MIN) * faktor,
        color_temp_k=CT_MIN_K + (CT_MAX_K - CT_MIN_K) * faktor,
        ambient_brightness_pct=AMBIENT_B_MIN + (AMBIENT_B_MAX - AMBIENT_B_MIN) * faktor,
        ambient_saturation=sat,
    )
