"""Mutable runtime state (world model) — kept by the coordinator.

Pure dataclasses holding per-area/per-house facts between ticks. Nothing
here touches Home Assistant; the coordinator fills them from states.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .engine.persons import PersonAwakeState
from .engine.smoothing import LuxSmoother


@dataclass(slots=True)
class AreaRuntime:
    """Volatile world-model slice for one area."""

    area_id: str
    select_value: str = "Auto"
    mode: str = "Auto"
    #: the invariant of the moment this room lives in (D-2026-121) —
    #: what Auto would make of the room right now, as a real mode
    hypothetical_mode: str = "Auto"
    occupied: bool = False
    #: whether a presence source actually reports right now (D-2026-128):
    #: no sensor, or only unavailable ones, is not absence but ignorance —
    #: absence timers only run on knowledge
    presence_known: bool = True
    presence_min: float | None = None  # continuous presence (minutes)
    #: how dirty the room is, 0-100 (D-2026-174): the dirtier of use
    #: and dust; the cleaning scheduler's threshold answers "dirty?"
    dirt: int = 0
    away_min: float | None = None  # continuous absence (minutes)
    promoted: bool = False
    lux: float | None = None
    comfort_temp: float | None = None  # observed comfort reference (heating)
    smoother: LuxSmoother = field(default_factory=LuxSmoother)
    temperature: float | None = None
    preset_current: str | None = None
    #: what the heating ladder demands of this room right now (D-2026-126)
    #: — None while nobody is demanding (no devices, manual, override)
    preset_wanted: str | None = None
    people_in_room: int = 0
    away_in_min: float | None = None
    reheat_rate: float | None = None  # learned K/h (heating)
    zone_occupied: dict[str, bool] = field(default_factory=dict)
    #: someone sleeps here (asleep bed side or occupied sleep zone, D-2026-24)
    sleeping: bool = False
    #: bedroom mornings only (D-2026-60): at least one sleeper's night is
    #: not provably over — an alarm could still ring, someone is still in
    #: bed, or the wake-up window has not elapsed. Blackout schedules and
    #: the heating night setback hold while this is true.
    wake_held: bool = False
    #: the morning's release (D-2026-130): this room's night ended
    #: *measurably* — its gate fell and somebody's night has a proof
    #: (an alarm that rang, a bed read empty, the band's own end). The
    #: room's personal waiting (a fixed up time, the +6° wish) falls
    #: then; the dark floor (-6°) stays
    wake_released: bool = False
    #: somebody's bedroom (D-2026-185): a person sleeps here, or a sleep
    #: zone lives here — the house's night rest holds this room's night
    #: for the window's whole length, whatever the sun says
    bedroom: bool = False
    #: the room tucked itself in (D-2026-131 auto night): night window
    #: open and a measured bed or a sustained veto-free silence - the
    #: coordinator turns this into the room's effective Sleep
    auto_night: bool = False
    #: someone here is still sleeping (D-2026-136): measured in bed, a
    #: morning the wake logic holds, or an auto night - derived each pass,
    #: no state machine of its own
    consideration: bool = False
    awake: dict[str, PersonAwakeState] = field(default_factory=dict)
    override_until: datetime | None = None
    #: entities a human operates — held until the empty-release gate
    #: (which needs presence to have been *seen* empty), the global
    #: auto-release horizon (D-2026-62) or release_override; a room
    #: without presence sensorry holds at most until that horizon
    #: (D-2026-32, D-2026-53). Value: the last hand on the device.
    held: dict[str, datetime] = field(default_factory=dict)
    #: holds the empty-release gate may end (D-2026-81): entities whose
    #: room presence has been seen *occupied* at some point since the
    #: hand — proof the holder was sensed and could leave. A holder no
    #: sensor ever saw (motion-blind corner) is only given back by the
    #: auto-release horizon or release_override, never by a mere
    #: "empty" reading seconds after the touch.
    held_seen: set[str] = field(default_factory=set)
    #: holds the last hand moved *toward closed* (D-2026-157): a cover
    #: whose hand was seen closing it. Only direction from the device's
    #: own reports counts — an unseen or upward hand is simply absent,
    #: and the night leaves it standing.
    held_down: set[str] = field(default_factory=set)
    #: holds whose return fell due while the house was quiet
    #: (D-2026-149): still held — the pin stands — but the release is
    #: only waiting for a moment that moves it unobtrusively: the next
    #: automatic movement of its kind (it rides along with the others)
    #: or the next mode page of the awake house.
    held_pending: set[str] = field(default_factory=set)
    last_command: dict[str, Any] = field(default_factory=dict)  # dedup per controller
    #: latest decision per domain for the diagnostics sensors (D-2026-65) —
    #: domain → {verdict, at, …facts}; rebuilt from scratch on every tick
    debug: dict[str, Any] = field(default_factory=dict)
    #: the state the integration currently wants for each device (D-2026-68):
    #: entity → {domain, service, want, …} — stamped by every command, gone
    #: while a hand holds the device, and pruned whenever the entry's domain
    #: survives a dispatch without recording any decision
    desired: dict[str, Any] = field(default_factory=dict)
    #: domains that recorded a decision in the ongoing / the last dispatch
    #: (D-2026-68): a domain that stopped ticking must not leave a stale
    #: "wanted" behind
    noted: set[str] = field(default_factory=set)
    noted_last: set[str] = field(default_factory=set)

    def override_active(self, now: datetime) -> bool:
        return self.override_until is not None and now < self.override_until


@dataclass(slots=True)
class HouseRuntime:
    """Volatile world-model slice for the house."""

    select_value: str = "Auto"
    mode: str = "Auto"
    source: str = "presence"
    #: what Auto would decide right now, the selects' words unheard
    #: (D-2026-120) — the one theory every room's sensor can quote;
    #: the mode the moment is wearing (D-2026-121): Auto refined to
    #: Morning, Aktiv, Abend or Ambiente
    hypothetical_mode: str = "Auto"
    #: the unrefined resolution behind that face (for diagnostics)
    hypothetical_base: str = "Auto"
    hypothetical_source: str = "presence"
    at_home: bool = False
    security_mode: str | None = None
    elevation: float | None = None
    azimuth: float | None = None
    weather_state: str | None = None
    outdoor_lux: float | None = None
    #: the sun's UV strength as the sky's service reports it (D-2026-169)
    outdoor_uv: float | None = None
    outdoor_temperature: float | None = None
    energy_price: float | None = None
    people_home: int = 0
    #: when the house entered Away (D-2026-87) — persisted across
    #: restarts so the heating absence ladder keeps counting
    away_since: datetime | None = None
