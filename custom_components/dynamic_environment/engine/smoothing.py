"""Lux smoothing — port of the proven legacy pipeline (see decisions D-2026-08).

Median over the room's illuminance sensors, then an asymmetric EMA:
darkening reacts fast (70/30), storms (raw drop >35 %) override the inertia
(30/70 toward the raw value), brightening is extremely slow (95/5). Changes
below 5 % of the smoothed value are discarded entirely.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median as _median

#: Relative change below which an update is discarded.
DEADBAND: float = 0.05
#: Drop fraction treated as "storm" (override the inertia).
STORM_DROP: float = 0.35


def median(values: list[float]) -> float | None:
    return _median(values) if values else None


@dataclass(slots=True)
class LuxSmoother:
    """One smoother per area; feed the raw room median, read ``value``."""

    value: float | None = None

    def update(self, raw: float | None) -> float | None:
        """Feed the raw (median) reading; returns the smoothed value."""
        if raw is None:
            return self.value
        if self.value is None:
            self.value = max(raw, 0.0)
            return self.value
        old = self.value
        old_safe = old if old > 0 else 1.0
        pct = (raw - old_safe) / old_safe
        if abs(pct) <= DEADBAND:
            return self.value  # sensor noise: discard before blending

        if pct < 0:
            if abs(pct) > STORM_DROP:
                new = old * 0.3 + raw * 0.7  # storm: react immediately
            else:
                new = old * 0.7 + raw * 0.3  # moderate dimming
        else:
            new = old * 0.95 + raw * 0.05  # extremely slow brightening
        self.value = max(new, 0.0)
        return self.value

    def reset(self, raw: float | None) -> None:
        """Jump to *raw* without smoothing (e.g. after a HA restart)."""
        self.value = raw
