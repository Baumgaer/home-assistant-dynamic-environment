"""Person model: bed-side wake detection and the ``rücksicht`` window (plan §4).

All functions are pure state machines over plain values; ``now_min`` is
minutes-of-day (floats) and callers keep the state objects per person/area.
"""

from __future__ import annotations

from dataclasses import dataclass, field

#: A wake confirmation needs this many motion events inside the window.
DEFAULT_ANZAHL_BEWEGUNG: int = 3
#: Rolling window for motion events while in bed (minutes).
DEFAULT_FENSTER_MIN: float = 10.0


@dataclass(frozen=True, slots=True)
class BettInfo:
    """Snapshot of one bed side for the rücksicht computation."""

    belegt: bool
    wach: bool


@dataclass(slots=True)
class PersonWachState:
    """Wake detection for one bed side (bed occupancy + motion, time-confirmed)."""

    wach: bool = False
    bewegungen: list[float] = field(default_factory=list)  # minutes-of-day, in window

    def update(
        self,
        *,
        bett_belegt: bool,
        bewegung: bool,
        now_min: float,
        fenster_min: float = DEFAULT_FENSTER_MIN,
        anzahl: int = DEFAULT_ANZAHL_BEWEGUNG,
    ) -> bool:
        """Feed one observation; returns True if ``wach`` flipped."""
        if not bett_belegt:
            changed = self.wach
            self.wach = False
            self.bewegungen.clear()
            return changed
        if bewegung:
            self.bewegungen.append(now_min)
        horizon = now_min - fenster_min
        self.bewegungen = [m for m in self.bewegungen if m >= horizon]
        awake_now = len(self.bewegungen) >= anzahl
        if awake_now != self.wach:
            self.wach = awake_now
            return True
        return False


def rücksicht_active(personen_im_raum: int, betten: list[BettInfo]) -> bool:
    """``rücksicht`` condition (plan §4).

    ``personen_im_raum >= 2`` AND at least one bed-side awake AND at least
    one bed-side still asleep (occupied, not awake).
    """
    if personen_im_raum < 2:
        return False
    belegte = [b for b in betten if b.belegt]
    return any(b.wach for b in belegte) and any(not b.wach for b in belegte)


@dataclass(slots=True)
class RuecksichtState:
    """The rücksicht window with its timeout (``rücksicht_max_min``)."""

    aktiv_seit: float | None = None  # minutes-of-day of activation

    @property
    def aktiv(self) -> bool:
        return self.aktiv_seit is not None

    def update(
        self,
        *,
        now_min: float,
        personen_im_raum: int,
        betten: list[BettInfo],
        max_min: float,
    ) -> bool:
        """Advance the window; returns True when the value changed."""
        was = self.aktiv
        if self.aktiv_seit is None:
            if rücksicht_active(personen_im_raum, betten):
                self.aktiv_seit = now_min
        else:
            dauer = (now_min - self.aktiv_seit) % (24 * 60)
            belegte = [b for b in betten if b.belegt]
            alle_wach = bool(belegte) and all(b.wach for b in belegte)
            if not belegte or alle_wach or dauer >= max_min:
                self.aktiv_seit = None
        return self.aktiv != was
