"""Domain controller interface: facts in, intent out (plan §1).

A controller knows only its own domain, the typed roles of an area and the
winning rule intent — never HA plumbing beyond ``coordinator.async_issue``.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, ClassVar

from ..const import MODE_MANUAL

if TYPE_CHECKING:
    from ..coordinator import DynamicEnvironmentCoordinator
    from ..rules_runtime import Intent

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class HouseView:
    """Read-only snapshot of house-level facts for one tick."""

    mode: str
    source: str
    at_home: bool
    security_mode: str | None
    elevation: float | None
    azimuth: float | None
    weather_state: str | None
    outdoor_lux: float | None
    #: the sun's UV strength as the sky's service reports it (D-2026-169)
    outdoor_uv: float | None
    outdoor_temperature: float | None
    energy_price: float | None
    people_home: int
    night_rest: bool
    now: datetime
    #: minutes the house has been continuously Away (D-2026-87), None
    #: while not Away — the heating absence ladder reads this
    away_min: float | None = None


@dataclass(frozen=True, slots=True)
class AreaView:
    """Read-only snapshot of one area for one tick."""

    area_id: str
    area_class: str
    mode: str
    house_mode: str
    occupied: bool
    occupied_for_min: float | None
    lux: float | None
    temperature: float | None
    preset_current: str | None
    people_in_room: int
    consideration: bool
    override: bool
    away_in_min: float | None
    reheat_rate: float | None
    #: minutes the house has been continuously Away (D-2026-87) — the
    #: heating quick-trip / deep-eco ladder reads this
    away_min: float | None = None
    #: someone sleeps here (D-2026-24); consideration stays the dimming cue
    sleeping: bool = False
    #: how dirty the room is, 0-100 (D-2026-174) — the scheduler's
    #: threshold reads this; diagnostics show it
    dirt: int = 0
    #: the room's own night rest (D-2026-111): its effective mode is
    #: Sleep and no night gate of the room defers it — the night_rest
    #: trigger and the blackout read this, not the house mode
    night_rest: bool = False
    #: bedroom wake-up gate (D-2026-60): while true the night is not
    #: provably over — blackout UP triggers defer and the heating night
    #: setback keeps holding
    wake_held: bool = False
    #: the morning's release (D-2026-130): the night ended measurably —
    #: a rung alarm, an empty bed or the band's end — so the openings'
    #: personal waiting (a fixed up time, the +6° wish) falls while the
    #: dark floor (-6°) stays; the blackout reads this
    wake_released: bool = False
    #: somebody's bedroom (D-2026-185): while the house's night rest is
    #: open this room stays night — no up trigger opens its blinds for
    #: the window's whole length; the blackout reads this
    bedroom: bool = False
    #: entities under manual hold — the controllers leave them alone (D-2026-32)
    held: frozenset[str] = frozenset()
    zone_occupied: Mapping[str, bool] = field(default_factory=dict)
    bounds: Mapping[str, float] = field(default_factory=dict)
    now: datetime | None = None

    def bound(self, name: str) -> float:
        return self.bounds[name]

    @property
    def manual(self) -> bool:
        """Does ``Manual`` rule this room — its own pick or the house's?

        The room select's ``Manual`` silences the room's controllers,
        the house select's silences every room — even one holding a
        mode of its own (docs/modes/manual.md: the house keeps its
        hands off). A room on ``Follow house`` already carries the
        house's ``Manual`` in ``mode``; this catches the rest.
        """
        return self.mode == MODE_MANUAL or self.house_mode == MODE_MANUAL


class DomainController(ABC):
    """One controller per domain, instantiated once per config entry."""

    domain: ClassVar[str]

    def __init__(self, coordinator: DynamicEnvironmentCoordinator) -> None:
        self.coord = coordinator
        #: last issued command per (area, kind) for cheap dedup
        self._last_commands: dict[tuple[str, str], Any] = {}

    # -- helpers ------------------------------------------------------------
    def role(self, area_id: str, role: str) -> list[str]:
        area = self.coord.config.areas[area_id]
        return area.role(role)

    async def issue(self, domain: str, service: str, **payload: Any) -> bool:
        """Send a service call unless the identical one was just sent.

        Returns True when the command is (or already was) delivered, False
        when a target entity is missing — callers must then not record the
        world as changed.

        A lamp the user promoted from a plug answers the generic power
        services, not the light ones — HA rejects ``light.turn_on`` at a
        switch entity (D-2026-102). A lighting power command therefore
        fans out: light-domain targets keep the light service with all
        its attributes, the rest go to ``homeassistant.turn_on/off``
        with nothing but their entity — a switch cannot dim.
        """
        commands: list[tuple[str, str, dict[str, Any]]] = [(domain, service, payload)]
        if domain == "light" and service in ("turn_on", "turn_off"):
            target = payload.get("entity_id")
            entities = target if isinstance(target, list) else [target]
            lamps = [e for e in entities if str(e).startswith("light.")]
            others = [e for e in entities if not str(e).startswith("light.")]
            if others:
                commands = []
                if lamps:
                    commands.append((domain, service, {**payload, "entity_id": lamps}))
                commands.append(("homeassistant", service, {"entity_id": others}))
        delivered = True
        for cmd_domain, cmd_service, cmd_payload in commands:
            if not await self._issue_one(cmd_domain, cmd_service, **cmd_payload):
                delivered = False
        return delivered

    async def _issue_one(self, domain: str, service: str, **payload: Any) -> bool:
        """One service call, deduplicated against what was just sent.

        Only the *last* command per entity survives: a different command to
        the same entity (on vs. off, new brightness) changes the world that
        any other cached command used to assume, so those entries are
        dropped (generalized D-2026-13 — without this, an on→off→on cycle
        at identical values would silently skip the second on). The dedup
        key holds the target as a sorted tuple, so a whole-room ``off``
        invalidates per-lamp ``on`` entries and vice versa.
        """
        target = payload.get("entity_id")
        entities = sorted(target) if isinstance(target, list) else [target]
        key = (domain, service, tuple(entities))
        signature = repr(sorted((k, v) for k, v in payload.items() if k != "entity_id"))
        if self._last_commands.get(key) == signature:
            return True
        # never fire at entities that do not exist: HA only *warns* for a
        # missing target and no-ops, so the cached entry would swallow the
        # retry once the entity actually shows up (slow demo/boot scenario)
        missing = [e for e in entities if self.coord.hass.states.get(e) is None]
        if missing:
            self.purge_entity_cache(missing)
            _LOGGER.debug("skipped %s.%s: missing targets %s", domain, service, missing)
            return False
        wanted = set(entities)
        for stale in [
            k
            for k in self._last_commands
            if len(k) == 3 and k[0] == domain and k[2] and wanted & set(k[2])
        ]:
            del self._last_commands[stale]
        self._last_commands[key] = signature
        self.coord.record_desired(
            self.domain,
            entities,
            domain,
            service,
            {k: v for k, v in payload.items() if k != "entity_id"},
            **self._want_extra(domain, service, payload),
        )
        await self.coord.async_issue(domain, service, payload)
        return True

    def _want_extra(
        self, domain: str, service: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Facts that make the raw command readable in the diagnostics
        ledger (D-2026-68). The base delivers the command as it goes out;
        controllers whose service values only mean something in their own
        language override this to add that reading."""
        return {}

    def remember(self, area_id: str, kind: str) -> Any:
        if kind.startswith("nacht"):
            # the blackout latches live in the persisted store (D-2026-73),
            # not in the in-memory command dedup — they must survive a
            # restart, or a morning restart loses the "closed last night"
            # decision and the blinds sit down until the next dusk
            return self.coord.night_latches.get(f"{area_id}::{kind}")
        return self._last_commands.get((area_id, kind))

    def note(self, area_id: str, verdict: str, **facts: Any) -> None:
        """Record this domain's latest decision for the diagnostics sensor."""
        self.coord.note(area_id, self.domain, verdict, **facts)

    def forget(self, area_id: str, kind: str) -> None:
        if kind.startswith("nacht"):
            self.coord.forget_night_latch(f"{area_id}::{kind}")
            return
        self._last_commands.pop((area_id, kind), None)

    def mark(self, area_id: str, kind: str, value: Any) -> None:
        if kind.startswith("nacht"):
            self.coord.set_night_latch(f"{area_id}::{kind}", bool(value))
            return
        self._last_commands[(area_id, kind)] = value

    def reassert(self) -> None:
        """A config save asked to show its effect (D-2026-99): forget what
        was last sent so the next tick re-commands what the config wants.
        Respect layers (manual holds, venting) keep their say — a save
        shows the household its decisions, it does not seize the devices.
        """
        self._last_commands.clear()

    def tick_finished(  # noqa: B027  (intentional default no-op)
        self,
    ) -> None:
        """End-of-tick housekeeping (base: nothing to finish)."""

    def purge_entity_cache(self, entity_ids: list[str]) -> None:
        """Drop the ``issue`` dedup entries targeting these entities.

        Used when a human override window closes: the real world may differ
        from what we last sent, so the next auto tick must re-assert.
        """
        wanted = set(entity_ids)
        for key in [
            k
            for k in self._last_commands
            if len(k) == 3 and k[2] and wanted & set(k[2])
        ]:
            del self._last_commands[key]

    def release_entities(
        self, entity_ids: list[str], area_id: str, quietly: bool = False
    ) -> None:
        """Devices came back from a manual hold (D-2026-32).

        The base job is forgetting the dedup; controllers with extra
        anti-thrash memory override to clear that as well. ``quietly``
        marks the calm hand-back of a release that waited for the
        household (D-2026-149): the device goes back exactly where the
        hand left it, and nothing may be armed that would move it to
        re-join (D-2026-151) — the next plan takes care of that.
        """
        self.purge_entity_cache(entity_ids)

    def held_agreements(self, view: AreaView) -> list[str]:
        """Held entities the house currently wants exactly as they stand.

        A hand and a house that agree need no clock (D-2026-115): the
        coordinator releases whatever this returns, silently — giving a
        device back without moving it surprises nobody. A domain without
        a standing target has no word to say and returns nothing.
        """
        return []

    # -- lifecycle ------------------------------------------------------------
    @abstractmethod
    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        """Per enabled area each tick."""

    async def house_tick(  # noqa: B027  (intentional default no-op)
        self, view: HouseView, intent: Intent | None
    ) -> None:
        """House scope once per tick (default: nothing)."""

    async def release(  # noqa: B027  (intentional default no-op)
        self, view: AreaView, token: str
    ) -> None:
        """An ``release`` fired for a rule intent of this domain."""

    async def house_release(  # noqa: B027  (intentional default no-op)
        self, view: HouseView, token: str
    ) -> None:
        """House-scope release."""

    def shutdown(  # noqa: B027  (intentional default no-op)
        self,
    ) -> None:
        """Entry unload: cancel timers and drop memory (default: nothing)."""
