"""Cleaning domain (shown as "Cleaning"; internal key ``tasks``) — v1 scheduler.

One house-wide scheduler, single lane (only one run at a time):

- A cleaning run starts in an area when: the house mode is not ``Manual``,
  the area has a ``cleaning_calendar`` of its own and *that* calendar
  currently shows an event (D-2026-70) — a room nobody booked is never
  auto-cleaned, there is no hour-window fallback any more; the room was
  not already cleaned today (once a day — an explicit re-queue lifts
  that, D-2026-70; the mark is earned at the dispatch, not at the
  return, D-2026-85); the area is unoccupied, no ``consideration`` is
  active, at least one graph passage into it is free (D-2026-48) and the
  cleaner role is configured.
  Rooms sharing one vacuum share the day mark (D-2026-59): the robot
  physically cleans the whole house per run, so several calendars that
  happen to be on at the same time must not multiply whole-house passes.
- Candidates are ordered oldest-finished-first (simple priority queue).
- A run ends when the vacuum reports ``idle``/``docked``/``paused`` after
  having started to clean, after ``max_runtime`` (forced
  ``return_to_base``), when it never left the dock, when ``consideration``
  starts, or when every passage out of the room fills up with people
  (D-2026-48). A closing *calendar event* does not interrupt a run in
  flight — the robot finishes what it started (D-2026-59). A
  blocked/ended run counts as "finished now" so it retries later instead
  of hammering.
- Rule intent ``an: false`` stops a running area; ``an: true`` re-queues
  it immediately, lifting day mark and calendar gate — the explicit
  "send it out again" the once-a-day rule bows to (D-2026-70).
- Robots that report HA's ``CLEAN_AREA`` feature *and* have the entity
  registry's area mapping for the booked room are steered into exactly
  that room with ``vacuum.clean_area``; every other robot gets the
  whole-house ``vacuum.start`` (D-2026-70).
- A run started elsewhere — the custom_map dashboard button, a hand on the
  robot — is never fought: while a cleaner reports ``cleaning`` without
  being in our bookkeeping, new starts are deferred (D-2026-49).

Run bookkeeping: the last *started* run persists through the areas'
learned stores (``vacuum_end``), mirrored to every area sharing the
robot, so the day mark and the cooldown survive restarts (the legacy
kept it in an ``input_datetime``). Since D-2026-85 the mark goes in
when the robot is sent out, not when it docks — rebooting mid-run can
no longer make a booked room clean twice in one day.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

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

    #: CLEAN_AREA — the robot accepts ``vacuum.clean_area`` per room
    #: (HA core's feature bit; the legacy central-control automation
    #: steered the robot exactly this way)
    FEATURE_CLEAN_AREA = 1 << 14

    def __init__(self, coordinator: DynamicEnvironmentCoordinator) -> None:
        super().__init__(coordinator)
        self._lauf: dict[str, dict] = {}  # area → {start, gereinigt, …}
        self._zuletzt: dict[str, datetime] = {}  # area → last finish
        #: explicit ``an: true`` dispatches waiting to happen (D-2026-70)
        self._erzwungen: set[str] = set()
        #: areas whose explicit intent is currently held — one run each
        self._erzw_seit: set[str] = set()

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
                f"cleaning — {elapsed.total_seconds() / 60:.0f} min, robot {status}"
                + (" (this room only)" if lauf.get("per_room") else " (whole house)"),
                status=status,
            )
            max_min = self.coord.bound(area_id, "max_runtime")
            zu_ende = (
                status == "unavailable"
                or (started_cleaning and status in RUHE_ZUSTANDE)
                or elapsed > timedelta(minutes=max_min)
                or (not started_cleaning and elapsed > ANLAUF_FRIST)
                or self._consideration(area_id)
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
            forced = area_id in self._erzwungen
            calendars = self.role(area_id, ROLE_CLEANING_CALENDAR)
            if not calendars and not forced:
                self.note(
                    area_id,
                    "no cleaning calendar — never cleaned on its own "
                    "(D-2026-70; an explicit dispatch may send the robot)",
                )
                continue
            if calendars and not forced and not self._fenster_auf(calendars):
                self.note(area_id, "calendar shows no cleaning event now — waiting")
                continue
            zuletzt = self._zuletzt_fuer(area_id)
            if zuletzt is not None and zuletzt.date() == now.date() and not forced:
                self.note(
                    area_id,
                    f"cleaned today at {zuletzt:%H:%M} — one pass a day "
                    "(D-2026-70; an explicit dispatch lifts this)",
                )
                continue
            if not self._reachable(area_id):
                self.note(area_id, "passages blocked by people")
                continue  # every passage blocked or surrounded by people (D-2026-48)
            self.note(
                area_id,
                "explicitly dispatched — queued (D-2026-70)"
                if forced
                else "queued — waiting for its turn",
            )
            ready.append((zuletzt or datetime.min, area_id))
        if not ready:
            return None
        return min(ready)[1]

    def _fenster_auf(self, calendars: list[str]) -> bool:
        """True while one of the area's own calendars shows an event.

        A calendar assigned to another room never opens this one
        (D-2026-35); an entity that does not exist reads closed — nobody
        booked, nobody cleans.
        """
        states = self.coord.hass.states
        return any(
            (cal := states.get(entity)) is not None and cal.state == "on"
            for entity in calendars
        )

    async def _start(self, area_id: str, now: datetime) -> None:
        cleaner = next(iter(self.role(area_id, ROLE_CLEANER)), None)
        if cleaner is None:
            return
        self._erzwungen.discard(area_id)  # the dispatch is taken (D-2026-70)
        per_room = self._kann_raum(cleaner, area_id)
        # say it before sending — the action log quotes this verdict as
        # the why of the command (D-2026-86)
        self.note(
            area_id,
            f"sending {cleaner} — " + ("this room" if per_room else "whole house"),
            status="starting",
        )
        if per_room:
            # steer the robot to this one room — the legacy central
            # control did exactly this; ``vacuum.start`` would let it
            # clean whatever its own map feels like (D-2026-70)
            started = await self.issue(
                "vacuum", "clean_area", entity_id=[cleaner], cleaning_area_id=[area_id]
            )
        else:
            started = False
        if not started:
            # ``vacuum.start`` is the canonical "begin cleaning" service;
            # many robot vacuums (all demo ones) do not implement turn_on
            # and offer no per-room target at all
            started = await self.issue("vacuum", "start", entity_id=[cleaner])
            per_room = False
        if started:
            self._lauf[area_id] = {
                "start": now,
                "gereinigt": False,
                "cleaner": cleaner,
                "per_room": per_room,
            }
            # the day mark is earned at the dispatch, not at the return
            # (D-2026-85): a restart mid-run used to erase the in-memory
            # run bookkeeping while the still-open calendar then sent the
            # robot out a second time — the double-cleaned kitchen. A run
            # that ends early or badly consumed its day before as well,
            # so this only moves the mark across restarts, not its meaning.
            gebiete = (
                [area_id] if per_room else self._geteilte_gebiete(cleaner, area_id)
            )
            for gebiet in gebiete:
                self._zuletzt[gebiet] = now
                self.coord.note_learned(gebiet, "vacuum_end", now.timestamp())

    def _kann_raum(self, cleaner: str, area_id: str) -> bool:
        """Does this robot take per-room orders (``vacuum.clean_area``)?

        HA 2026 routes ``clean_area`` through the entity registry's area
        mapping (HA area → the robot's own zones/segments). A robot that
        advertises the feature but has no mapping for this exact area
        would only reject the order — so per-room steering needs the
        feature bit *and* a non-empty mapping entry for the booked room;
        everything else takes the whole-house lane.
        """
        if not self.coord.hass.services.has_service("vacuum", "clean_area"):
            return False
        state = self.coord.hass.states.get(cleaner)
        features = state.attributes.get("supported_features", 0) if state else 0
        if not isinstance(features, int) or not features & self.FEATURE_CLEAN_AREA:
            return False
        entry = er.async_get(self.coord.hass).async_get(cleaner)
        if entry is None:
            return False
        mapping = entry.options.get("vacuum", {}).get("area_mapping")
        return bool(isinstance(mapping, dict) and mapping.get(area_id))

    def is_cleaning(self, area_id: str) -> bool:
        """Is the robot physically cleaning this room right now?

        The room a run was dispatched to counts while its robot reports
        ``cleaning``; a whole-house run (no per-room support) counts for
        every room that robot serves (D-2026-71).
        """
        for target, lauf in self._lauf.items():
            cleaner = lauf.get("cleaner")
            state = self.coord.hass.states.get(cleaner) if cleaner else None
            if state is None or state.state != "cleaning":
                continue
            if target == area_id:
                return True
            if not lauf.get("per_room") and cleaner in self.role(area_id, ROLE_CLEANER):
                return True
        return False

    def _beende(self, area_id: str, now: datetime) -> None:
        lauf = self._lauf.pop(area_id, None)
        cleaner = (lauf or {}).get("cleaner") or next(
            iter(self.role(area_id, ROLE_CLEANER)), None
        )
        # the day mark follows what was physically cleaned (D-2026-70): a
        # per-room run marks its room, a whole-house pass marks every
        # room the robot serves, so parallel calendars cannot multiply
        # passes (D-2026-59)
        if lauf and lauf.get("per_room"):
            mark = [area_id]
        else:
            mark = self._geteilte_gebiete(cleaner, area_id)
        for gebiet in mark:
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
            # local wall time: the day mark speaks the household's
            # calendar, not UTC's (which would flip it around midnight)
            mem = dt_util.as_local(dt_util.utc_from_timestamp(epoch))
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

    # ----------------------------------------------------------------- area
    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        """Rule intents: ``an: false`` stops, ``an: true`` dispatches.

        ``an: true`` is the explicit way to send the robot (D-2026-70):
        it outranks a calendar that shows nothing and a room already
        cleaned today — exactly the legacy ``force_cleaning`` label. It
        arms once per intent acquisition: a held intent causes one run,
        not a cleaning loop.
        """
        action = intent.action if intent is not None else {}
        if action.get("on") is False and view.area_id in self._lauf:
            cleaner = next(iter(self.role(view.area_id, ROLE_CLEANER)), None)
            if cleaner:
                await self.issue("vacuum", "return_to_base", entity_id=[cleaner])
            self._beende(view.area_id, view.now)
            self._erzw_seit.discard(view.area_id)
        elif action.get("on") is True:
            if view.area_id not in self._erzw_seit:
                self._erzw_seit.add(view.area_id)
                self._erzwungen.add(view.area_id)
                # the day mark must not resurrect from storage after a
                # restart; the room's own mark is what the robot owes
                # this dispatch (D-2026-70)
                had = self._zuletzt.pop(view.area_id, None)
                persisted = self.coord.config.areas[view.area_id].learned.get(
                    "vacuum_end"
                )
                if had is not None or persisted:
                    self.coord.note_learned(view.area_id, "vacuum_end", 0.0)
        else:
            self._erzw_seit.discard(view.area_id)
