"""Mutable runtime state (world model) — kept by the coordinator.

Pure dataclasses holding per-area/per-house facts between ticks. Nothing
here touches Home Assistant; the coordinator fills them from states.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .engine.persons import PersonWachState, RuecksichtState
from .engine.smoothing import LuxSmoother


@dataclass(slots=True)
class AreaRuntime:
    """Volatile world-model slice for one area."""

    area_id: str
    select_value: str = "Auto"
    mode: str = "Auto"
    belegt: bool = False
    praesenz_min: float | None = None  # continuous presence (minutes)
    abwesenheit_min: float | None = None  # continuous absence (minutes)
    promoted: bool = False
    lux: float | None = None
    comfort_temp: float | None = None  # observed comfort reference (heizung)
    smoother: LuxSmoother = field(default_factory=LuxSmoother)
    temp_ist: float | None = None
    preset_ist: str | None = None
    personen_im_raum: int = 0
    erwartet_ab_min: float | None = None
    aufheizrate: float | None = None  # learned K/h (heizung)
    zone_belegt: dict[str, bool] = field(default_factory=dict)
    wach: dict[str, PersonWachState] = field(default_factory=dict)
    ruecksicht: RuecksichtState = field(default_factory=RuecksichtState)
    override_bis: datetime | None = None
    letzter_befehl: dict[str, Any] = field(default_factory=dict)  # dedup per controller

    def override_aktiv(self, now: datetime) -> bool:
        return self.override_bis is not None and now < self.override_bis


@dataclass(slots=True)
class HouseRuntime:
    """Volatile world-model slice for the house."""

    select_value: str = "Auto"
    mode: str = "Auto"
    quelle: str = "anwesenheit"
    at_home: bool = False
    security_mode: str | None = None
    elevation: float | None = None
    azimuth: float | None = None
    wetter_zustand: str | None = None
    aussen_lux: float | None = None
    temp_aussen: float | None = None
    energiepreis: float | None = None
    personen_zuhause: int = 0
