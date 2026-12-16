"""Person model: bed-side wake detection and the ``consideration`` window (plan §4).

All functions are pure state machines over plain values; ``now_min`` is
minutes-of-day (floats) and callers keep the state objects per person/area.
"""

from __future__ import annotations

from dataclasses import dataclass, field

#: A wake confirmation needs this many motion events inside the window.
DEFAULT_MOTION_COUNT: int = 3
#: Rolling window for motion events while in bed (minutes).
DEFAULT_REHEAT_WINDOW_MIN: float = 10.0


@dataclass(frozen=True, slots=True)
class BedInfo:
    """Snapshot of one bed side for the consideration computation."""

    occupied: bool
    awake: bool


@dataclass(slots=True)
class PersonAwakeState:
    """Wake detection for one bed side (bed occupancy + motion, time-confirmed)."""

    awake: bool = False
    movements: list[float] = field(default_factory=list)  # minutes-of-day, in window

    def update(
        self,
        *,
        bed_occupied: bool,
        motion: bool,
        now_min: float,
        window_min: float = DEFAULT_REHEAT_WINDOW_MIN,
        count: int = DEFAULT_MOTION_COUNT,
    ) -> bool:
        """Feed one observation; returns True if ``awake`` flipped."""
        if not bed_occupied:
            changed = self.awake
            self.awake = False
            self.movements.clear()
            return changed
        if motion:
            self.movements.append(now_min)
        horizon = now_min - window_min
        self.movements = [m for m in self.movements if m >= horizon]
        awake_now = len(self.movements) >= count
        if awake_now != self.awake:
            self.awake = awake_now
            return True
        return False
