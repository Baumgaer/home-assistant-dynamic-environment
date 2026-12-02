"""Cleaning domain (shown as "Cleaning"; internal key ``tasks``) — v1 scheduler.

One house-wide scheduler, single lane (only one run at a time):

- A cleaning run starts in an area when: the house mode is not ``Manual``,
  the area is inside its run window — a configured ``cleaning_calendar``
  owns that window, so the room is a candidate only while *its own*
  calendar has an event running (D-2026-35) — otherwise ``start_hour`` to
  ``end_hour``; the area is
  unoccupied, no ``consideration`` is active, at least one graph passage
  into it is free (D-2026-48), the cleaner role is configured
  and the robot's last finished run is older than ``interval_hours``.
  Rooms sharing one vacuum share that lock (D-2026-59): the robot
  physically cleans the whole house per run, so several calendars that
  happen to be on at the same time must not multiply whole-house passes.
- Candidates are ordered oldest-finished-first (simple priority queue).
- A run ends when the vacuum reports ``idle``/``docked``/``paused`` after
  having started to clean, after ``max_runtime`` (forced
  ``return_to_base``), when it never left the dock, when ``consideration``
  starts, when the hour window of a calendar-free room closes, or when
  every passage out of the room fills up with people (D-2026-48). A
  closing *calendar event* does not interrupt a run in flight — the robot
  finishes what it started (D-2026-59). A blocked/ended run counts as
  "finished now" so it retries on the next interval instead of hammering.
- Rule intent ``an: false`` stops a running area; ``an: true`` re-queues
  it immediately — and with it the robot's shared interval lock.
- A run started elsewhere — the custom_map dashboard button, a hand on the
  robot — is never fought: while a cleaner reports ``cleaning`` without
  being in our bookkeeping, new starts are deferred (D-2026-49).

Run bookkeeping: the last *finished* run persists through the areas'
learned stores (``vacuum_end``), mirrored to every area sharing the
robot, so the interval lock survives restarts (the legacy kept it in an
``input_datetime``). A run in flight does not — rebooting mid-run at most
shifts the next one by one interval.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from ..const import (
    DOMAIN_TASKS,
    MODE_MANUAL,
    ROLE_CLEANER,
    ROLE_CLEANING_CALENDAR,
)
from .base import AreaView, DomainController, HouseView

if TYPE_CHECKING:
    from ..coordinator import DynamicEnvironmentCoordinator
    from ..rules_runtime import Intent

_LOGGER = logging.getLogger(__name__)

#: vacuum states that mean "not cleaning (anymore)"
RUHE_ZUSTANDE = ("idle", "docked", "paused", "unavailable", "error")
#: grace before judging a vacuum that never started cleaning
ANLAUF_FRIST = timedelta(minutes=10)


class TasksController(DomainController):
    """Single-lane cleaning scheduler across all enabled areas."""

    domain = DOMAIN_TASKS

    def __init__(self, coordinator: DynamicEnvironmentCoordinator) -> None:
        super().__init__(coordinator)
        self._lauf: dict[str, dict] = {}  # area → {start, gereinigt}
        self._zuletzt: dict[str, datetime] = {}  # area → last finish

    # ------------------------------------------------------------------ house
    async def house_tick(self, view: HouseView, intent: Intent | None) -> None:
        await self._lauefe_pruefen(view)
        if self._lauf:
            return  # single lane
        if view.mode == MODE_MANUAL:
            self._note_all("house Manual — cleaning idle")
            return
        if self._fremdlauf():
            self._note_all("another run on the robot — waiting (D-2026-49)")
            return  # someone else is cleaning — do not fight it (D-2026-49)
        candidate = self._naechste_flaeche(view)
        if candidate is None:
            return
        await self._start(candidate, view.now)

    def _note_all(self, verdict: str) -> None:
        """One verdict for every area that owns a cleaner (D-2026-65)."""
        for area_id in self.coord.areas:
            if self.role(area_id, ROLE_CLEANER):
                self.note(area_id, verdict)

    async def _lauefe_pruefen(self, view: HouseView) -> None:
        for area_id, lauf in list(self._lauf.items()):
            cleaner = next(iter(self.role(area_id, ROLE_CLEANER)), None)
            state = self.coord.hass.states.get(cleaner) if cleaner else None
            status = state.state if state else "unavailable"
            now = view.now
            started_cleaning = lauf["gereinigt"] or status == "cleaning"
            if status == "cleaning":
                lauf["gereinigt"] = True
            elapsed = now - lauf["start"]
            self.note(
                area_id,
                f"cleaning — {elapsed.total_seconds() / 60:.0f} min, robot {status}",
                status=status,
            )
            max_min = self.coord.bound(area_id, "max_runtime")
            zu_ende = (
                status == "unavailable"
                or (started_cleaning and status in RUHE_ZUSTANDE)
                or elapsed > timedelta(minutes=max_min)
                or (not started_cleaning and elapsed > ANLAUF_FRIST)
                or self._consideration(area_id)
                or self._fenster_zu(area_id, now)
                or not self._reachable(area_id)
            )
            if not zu_ende:
                continue
            if cleaner and (
                status == "cleaning" or elapsed > timedelta(minutes=max_min)
            ):
                await self.issue("vacuum", "return_to_base", entity_id=[cleaner])
            self._beende(area_id, now)

    def _naechste_flaeche(self, view: HouseView) -> str | None:
        now = view.now
        ready: list[tuple[datetime, str]] = []
        for area_id, rt in self.coord.areas.items():
            if not self.coord.config.areas[area_id].domain_enabled(self.domain):
                continue
            if not self.role(area_id, ROLE_CLEANER):
                continue
            if rt.occupied:
                self.note(area_id, "room occupied — waiting")
                continue
            if self._consideration(area_id):
                self.note(area_id, "someone sleeps nearby — waiting")
                continue
            if not self._window_open(area_id, now):
                self.note(area_id, "outside the cleaning window")
                continue
            if not self._reachable(area_id):
                self.note(area_id, "passages blocked by people")
                continue  # every passage blocked or surrounded by people (D-2026-48)
            zuletzt = self._zuletzt_fuer(area_id)
            intervall = timedelta(hours=self.coord.bound(area_id, "interval_hours"))
            if zuletzt is not None and now - zuletzt < intervall:
                self.note(
                    area_id,
                    f"interval lock — next run from {(zuletzt + intervall):%H:%M}"
                    " (D-2026-59)",
                )
                continue
            self.note(area_id, "queued — waiting for its turn")
            ready.append((zuletzt or datetime.min, area_id))
        if not ready:
            return None
        return min(ready)[1]

    async def _start(self, area_id: str, now: datetime) -> None:
        cleaner = next(iter(self.role(area_id, ROLE_CLEANER)), None)
        # ``vacuum.start`` is the canonical "begin cleaning" service; many
        # robot vacuums (all demo ones) do not implement turn_on at all
        if await self.issue("vacuum", "start", entity_id=[cleaner]):
            self._lauf[area_id] = {"start": now, "gereinigt": False}
            _LOGGER.debug("cleaning run started in %s (%s)", area_id, cleaner)

    def _beende(self, area_id: str, now: datetime) -> None:
        self._lauf.pop(area_id, None)
        cleaner = next(iter(self.role(area_id, ROLE_CLEANER)), None)
        # the interval lock lives on the robot, not on the room (D-2026-59):
        # one vacuum physically cleans the whole house per run, so every
        # area sharing it mirrors the finish and parallel calendars cannot
        # multiply passes
        for gebiet in self._geteilte_gebiete(cleaner, area_id):
            self._zuletzt[gebiet] = now
            self.coord.note_learned(gebiet, "vacuum_end", now.timestamp())
        # the real world moved on (dock, manual stop): the next run must
        # not be swallowed by the issue dedup cache (D-2026-13)
        if cleaner:
            self.purge_entity_cache([cleaner])

    def _geteilte_gebiete(self, cleaner: str | None, area_id: str) -> list[str]:
        """All areas whose cleaner role includes this robot (D-2026-59)."""
        if not cleaner:
            return [area_id]
        return [
            gebiet
            for gebiet in self.coord.areas
            if cleaner in self.role(gebiet, ROLE_CLEANER)
        ] or [area_id]

    def _zuletzt_fuer(self, area_id: str) -> datetime | None:
        """Last finish, hydrated from the persisted learned value once."""
        mem = self._zuletzt.get(area_id)
        if mem is not None:
            return mem
        epoch = self.coord.config.areas[area_id].learned.get("vacuum_end")
        if epoch:
            mem = datetime.fromtimestamp(epoch)
            self._zuletzt[area_id] = mem
        return mem

    # -------------------------------------------------------------- helpers
    def _fremdlauf(self) -> bool:
        """True while a cleaner cleans without being started by us (D-2026-49).

        The robot can be sent out externally too — e.g. by the custom_map
        dashboard button or by hand. The scheduler never fights it: a run
        it did not launch is neither tracked nor stopped, it simply defers
        its own starts until the robot is back on its own.
        """
        ours = {
            cleaner
            for area_id in self._lauf
            if (cleaner := next(iter(self.role(area_id, ROLE_CLEANER)), None))
        }
        for area_id in self.coord.areas:
            if not self.coord.config.areas[area_id].domain_enabled(self.domain):
                continue
            for cleaner in self.role(area_id, ROLE_CLEANER):
                if cleaner in ours:
                    continue
                state = self.coord.hass.states.get(cleaner)
                if state is not None and state.state == "cleaning":
                    return True
        return False

    def _reachable(self, area_id: str) -> bool:
        """Passage-aware reachability (D-2026-48).

        The graph's edges are the doors and passages between rooms. A room
        the graph knows nothing about is always reachable — most homes
        never configure edges. A connected room needs one free path: an
        edge whose barrier is not blocked that leads to an *unoccupied*
        neighbour. The robot never drives through people; surrounded rooms
        wait until a passage frees itself.
        """
        graph = self.coord.graph()
        if not any(area_id in e.between for e in graph.edges):
            return True
        for edge in graph.edges:
            if area_id not in edge.between or not graph.is_passable(edge):
                continue
            for other in edge.between:
                rt = self.coord.areas.get(other)
                if other != area_id and rt is not None and not rt.occupied:
                    return True
        return False

    def _consideration(self, area_id: str) -> bool:
        rt = self.coord.areas[area_id]
        return rt.consideration.active

    def _window_open(self, area_id: str, now: datetime) -> bool:
        """Run window: a configured calendar owns it (D-2026-35).

        While one of the area's *own* calendar entities is ``on`` (an event
        is running) cleaning may run — a calendar assigned to another room
        never opens this one. The hour bounds only apply to areas without
        a calendar.
        """
        calendars = self.role(area_id, ROLE_CLEANING_CALENDAR)
        if calendars:
            states = self.coord.hass.states
            return any(
                (cal := states.get(entity)) is not None and cal.state == "on"
                for entity in calendars
            )
        start = int(self.coord.bound(area_id, "start_hour"))
        ende = int(self.coord.bound(area_id, "end_hour"))
        return start <= now.hour < ende

    def _fenster_zu(self, area_id: str, now: datetime) -> bool:
        """Mid-run window check (D-2026-59).

        A closing calendar event does *not* interrupt a run — the robot
        finishes what it started. Only the plain hour window of a
        calendar-free room still ends a run when it closes.
        """
        if self.role(area_id, ROLE_CLEANING_CALENDAR):
            return False
        start = int(self.coord.bound(area_id, "start_hour"))
        ende = int(self.coord.bound(area_id, "end_hour"))
        return not (start <= now.hour < ende)

    # ----------------------------------------------------------------- area
    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        """Rule intents: ``an: false`` stops, ``an: true`` re-queues."""
        if intent is None:
            return
        action = intent.action
        if action.get("on") is False and view.area_id in self._lauf:
            cleaner = next(iter(self.role(view.area_id, ROLE_CLEANER)), None)
            if cleaner:
                await self.issue("vacuum", "return_to_base", entity_id=[cleaner])
            self._beende(view.area_id, view.now)
        elif action.get("on") is True:
            # "run this now" — allowed again on the next house tick; the
            # persisted lock must not resurrect after a restart. Clears the
            # robot's whole shared lock (D-2026-59). Idempotent: a held
            # ``an: true`` intent must not re-write storage every tick
            cleaner = next(iter(self.role(view.area_id, ROLE_CLEANER)), None)
            for gebiet in self._geteilte_gebiete(cleaner, view.area_id):
                had = self._zuletzt.pop(gebiet, None)
                persisted = self.coord.config.areas[gebiet].learned.get("vacuum_end")
                if had is not None or persisted:
                    self.coord.note_learned(gebiet, "vacuum_end", 0.0)
