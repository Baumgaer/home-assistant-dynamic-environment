"""Cleaning domain (shown as "Cleaning"; internal key ``tasks``) — v1 scheduler.

One house-wide scheduler, single lane (only one run at a time):

- A cleaning run starts in an area when: the house mode is not ``Manual``
  and the area is not on ``Manual`` of its own,
  the area has a ``cleaning_calendar`` of its own and *that* calendar
  currently shows an event (D-2026-70) — a room nobody booked has no
  hour-window fallback, only its own dirt past the maximum may still
  order it (D-2026-177); the room was
  not already cleaned today (once a day — an explicit re-queue lifts
  that, D-2026-70; the mark is earned at the dispatch, not at the
  return, D-2026-85); the area is unoccupied and no ``consideration``
  is active — its own night or a sleeper an audible passage leads to
  it (D-2026-173: sound goes wherever no measured door says closed);
  at least one graph passage into it is free (D-2026-48) and a
  cleaner resolves for it.
  Rooms sharing one vacuum share the day mark (D-2026-59): the robot
  physically cleans the whole house per run, so several calendars that
  happen to be on at the same time must not multiply whole-house passes.
  A pass that cleaned honestly has swept *every* room its robot serves,
  and each of them has its day done — a booking opening later the same
  day reads "cleaned today" and stays put (D-2026-146 amends
  D-2026-116; one clean a day). A hand's dispatch still always runs,
  and a room the plan already holds is never planned twice.
- The calendar window is **the boundary of a start** (D-2026-184
  amends D-2026-172): a room begins its own journey only while its
  event shows — until the window's final second — and outside it only
  dirt past ``dirt_max`` (D-2026-177) or a hand may send it out. A
  room the event closed uncleaned no longer chases a journey of its
  own: it may *ride* one the robot makes anyway, past a closed or an
  unopened window (D-2026-174/184) — riding is not starting, and no
  window bounds it. Night rest starts and rides nobody (a hand
  always may). An unservable day ends quietly: in the diagnostics,
  never as news.
- The day's order is **conditional on dirt** (D-2026-174, amended by
   D-2026-177): a room goes out only while its dirt reaches its
   ``dirt_min`` — settling dust (full marks in two untouched weeks)
   plus weighed use: traffic class, carpet, the pet's corner, the
   kitchen and the dining table; a room whose presence nobody
   measures lives a simulated average life instead (``dirt_sim_min``).
   ``dirt_min`` is the appointment's *permission*, never a second
   appointment: a room at peace waits without attempt, mark or news;
   the witnesses keep counting. The queue runs dirt-first —
   inside one tie band the nearer room travels first — and a room
   whose own event starts within ``early_clean_lead`` may ride along
   with a journey the booked rooms begin anyway, never begin one.
   An order carries **one room** (D-2026-178, kept): the robot's own
   zone routing is no plan the house can rank (D-2026-181) — DE
   sequences the orders, dirt-first and, inside one band, by the
   fewest room transitions from where the robot's location sensor
   says it actually stands. Only the hand's own multi-room call and
   the invited riders share a journey; on such orders a robot that
   says where it stands still settles, and stops showing, each room
   the moment it has honestly worked and left it (D-2026-180).
 - Cleaning also waits for the **use gate** (D-2026-177): a room whose
   presence is measured goes out only once an episode of at least
   ``clean_use_min`` minutes has been seen and at least
   ``clean_calm_min`` minutes have passed since — walk-throughs are
   not use. A room no sensor measures has nothing to answer with and
   passes; a hand's dispatch always may. Dirt at or over its maximum
   waives the proof of use (D-2026-188) — a hallway at full dirt does
   not wait for somebody to move in — but the calm after the last real
   use rules whatever orders, and the maximum's journey still waits a
   booking that awaits the room today (D-2026-187).
- Candidates are ordered oldest-finished-first (simple priority queue).
- Before every scheduled or retried attempt a room that has a
  ``prep_message`` set opens a preparation window (D-2026-94): the
  message (``{room}`` names the room) goes out through the notifications
  domain at the room's urgency ``prep_lead_min`` minutes ahead of the
  dispatch, and the robot leaves when the lead has passed and the room is
  ready again. A room with no message sends nothing and leaves at once.
  An explicit ``an: true`` dispatch is immediate — whoever sends the
  robot by hand needs no warning.
- A run ends when the vacuum reports ``docked`` after having
  started to clean — but a landing only counts as the honest end when
  the robot's own ``status`` word says so (D-2026-189): a station that
  empties the dust bin and washes the mop sends a still-working robot
  home in the middle of its task (``going_to_wash_the_mop``,
  ``washing_the_mop``, ``emptying_the_bin``) and it drives back out,
  so such a landing keeps the run and its lane alive. Without any word
  to go by, the floor's landing rest is the judge: only a landing the
  robot *stayed* through ends the run. A run also ends after
  ``max_runtime`` (forced
  ``return_to_base``), when it never left the dock, when ``consideration``
  starts, or when every passage out of the room fills up with people
  (D-2026-48). A robot that *stops* mid-run away from its dock does not
  end a run either — it is read as a pause (D-2026-145), however its
  integration spells the stop (``paused``, ``idle`` or even ``error``:
  many never say ``paused`` when the household pressed the button at
  the device itself). The run waits until it moves on (D-2026-97);
  reading such a stop as a failure would send the robot out again
  straight over the hand that stopped it. A closing *calendar event*
  does not interrupt a run in flight — the robot finishes what it
  started (D-2026-59).
- A room the robot *cannot reach* — every passage into it shut
  by doors or surrounded by people — is never driven into (D-2026-48),
  booked or hand-queued alike (D-2026-142).
  It waits without burning an attempt; a room whose ``blocked_message``
  is set asks the household with that text once per waiting episode
  (D-2026-95, ``warning``; occupied rooms never ask). When a passage
  frees itself while the booking is still on, the robot goes; when the
  booking ends first, the asking ends quietly — and the room keeps its
  dirt for a journey it may yet ride (D-2026-184).
- Nothing else about a cleaning ever announces itself (D-2026-95):
  failed attempts, exhausted retries and given-up bookings stay in the
  diagnostics and on the sensors — the domain only ever sends the
  room's own texts.
- A run that ends without the robot ever reporting ``cleaning``, or ends
  in ``error``/``unavailable``, is a failed attempt (D-2026-94): the
  floor's ``attempts`` count dispatches per booking and the next one
  goes out after ``retry_min`` minutes — past the day mark, the room is
  booked and still dirty. When the attempts run out, the room waits for
  the next event. A retry is a start, so it lives and dies inside the
  window: a booking window that closes while a retry is pending gives
  up on that booking quietly (D-2026-184 amends D-2026-172); the room
  keeps its dirt and may still *ride* a later journey (D-2026-184).
  A run that cleaned clears the attempt cycle. All of it survives
  restarts (learned store ``clean_try``/``clean_retry_at``), but a
  cycle does not outlive its day's right: a retry that slept far past
  its due time dissolves and the next booking starts fresh
  (D-2026-146). A dispatch is only ever spoken to a robot that answers:
  against an ``unavailable``/``unknown`` entity the order waits, queue
  place kept, burning nothing (D-2026-146). And a cycle the *hand*
  started is owed its retries regardless of any calendar — its failure
  hands the day mark back, so the room's own booking still gets its
  robot (D-2026-146).
- A room the robot cannot serve *right now* never holds up the others
  (D-2026-114): a blocked preparation keeps its ask and its attempt but
  frees the lane, and a whole-house pass that cleaned nothing hands the
  day mark back to every room it never drove into — a booked room would
  otherwise watch its turn get swallowed by a sibling that could not
  leave, instead of the robot "trying to reach another room that is
  also supposed to be cleaned".
- Rule intent ``an: false`` stops a running area and cancels its
  preparation; ``an: true`` re-queues it immediately, lifting day mark,
  calendar gate and attempt cycle — the explicit "send it out again"
  the once-a-day rule bows to (D-2026-70). The same machinery is the
  dashboard's: the services ``dynamic_environment.schedule_clean``
  (one call may name several rooms — they queue in the order given;
  a house-wide robot decides itself which ones a pass sweeps),
  ``unschedule_clean``, ``pause_clean`` and ``resume_clean`` run rooms
  from any button (D-2026-97, the reshaped D-2026-96 pair). Hand-sent
  rooms take the lane first, in the order they were sent; bookings
  keep oldest-finished-first behind them.
 - Past its maximum, dirt orders itself (D-2026-177, amending
   D-2026-176): a room whose dirt reads at or over its ``dirt_max``
   is cleaned even where no calendar names it and no window stands
   open — an appointment is permission and never a gate. One patience
   since D-2026-187: a calendar whose event still awaits its room
   *today* is waited for, however high the dirt — the appointment
   will find it dirty; only a day whose event passed uncleaned, or a
   calendar silent about today, earns the journey of its own. The
   order still honours the night's rest, the day's one pass, the calm
   after its last real use (the use gate's proof of presence yields,
   D-2026-188) and a blocked way, and on the integration's first day a
   room the robot was sent to before starts its clock at that dispatch,
   not at full dirt — recent, unproven, but no emergency.
- A paused run waits (D-2026-97): ``pause_clean`` — or a pause on the
  robot itself — holds the booking, the lane stays taken, no attempt
  burns and the run's clocks stand still until it resumes. The room's
  ``…_cleaning`` sensor shows ``cleaning``, ``paused`` or ``idle``,
  and the house-level ``…_cleaning_queue`` sensor lays the whole plan
  bare: the running room first, then what waits behind it, in order.
- A run the household paused and then ended without a clean was stopped
  by hand, not failed (D-2026-116): the booking gives up on the spot —
  the ``…_clean_failed`` sensor carries that — with no automatic second
  dispatch, and the rooms the pass carried keep their marks: nobody
  sends the robot back out behind a stop.
- A booking that ended unresolved — attempts exhausted, or the window
  passed while the room was unreachable — marks the room
  ``clean_failed``; a problem binary sensor of the same name shows it,
  silently (D-2026-95), until the room's next dispatch (D-2026-96).
- Robots that report HA's ``CLEAN_AREA`` feature *and* have the entity
  registry's area mapping for the booked room are steered into exactly
  that room with ``vacuum.clean_area``; every other robot gets the
  whole-house ``vacuum.start`` (D-2026-70). How hard or with which
  accessories the robot then works is the robot's own decision — the
  scheduler never touches fan speeds or mopping (D-2026-94).
  When several rooms of the same robot are ready at once they ride one
  single ``clean_area`` order (D-2026-159): the robot walks them one
  after the other and does its dock chore once, at the end of the
  journey, instead of fetching dust between every two rooms — a queue
  is one journey. A room whose household was promised a preparation
  announcement waits for its own announced turn; a hand's room, which
  needs no ceremony, always rides along.
- A run started elsewhere — the custom_map dashboard button, a hand on the
  robot — is never fought: while a cleaner reports ``cleaning`` without
  being in our bookkeeping, new starts are deferred (D-2026-49).
- A robot that came home must land before it is sent out again
  (D-2026-127): a robot that stays silent about its busy state waits
  ``ready_min`` minutes (the floor's setting, 0 switches it off) past
  its last run, ours or a foreign one, before the next dispatch. A
  robot still undocking, dust-emptying or mop-washing swallows the
  order and cleans some other room than the one it was given; the
  queue keeps the order in the meantime, only the handover waits.
- The robot's own word outranks the clock (D-2026-137/140): when the
  cleaner's device carries a ``running`` binary sensor — integrations
  like Roborock keep it on through the whole dock chore — no dispatch
  leaves while it reports running, and one that reports ready takes
  the next order at once: the ``ready_min`` rest is the silent
  robot's fallback, never a wait a talking robot must serve. Only
  the short landing settle stays (D-2026-140) — a dock chore some
  robots first notice half a minute after reporting home, and a
  silence spoken in that beat is not yet the robot's word.
- Where the device also offers a cleaning progress sensor, its
  percentage is the robot's own proof of a finished clean
  (D-2026-140): 100 % earned the run even a small room's short
  minutes, while an early return below it stays the drive-by the
  attempt machinery retries. The plan sensors carry the live
  percentage of the running room along.
- A finished room does not have to see the dock (D-2026-182/183):
  the robot still cleans every room to its own end — but the drive
  home is no longer the boundary between two asked-for rooms. When a
  solo order's room is honestly worked (D-2026-180) and the robot
  reports its way home, the next waiting order catches it on the
  road and it diverts to the new room. The way home must be the real
  one: Home Assistant calls the mop-wash dash the same ``returning``
  as the end of a task, so the device's ``status`` sensor has to
  agree, and a robot its battery called home may charge in peace.
  Without a waiting order, without the witness, or on the way to a
  dock chore, nothing is diverted and the old dock rules judge the
  run as ever.

The robot belongs to the floor (D-2026-76/94): ``global.floors`` resolves
which vacuum serves a room, and the same floor object carries that
robot's preparation lead, message urgency, retry delay, attempt limit
and per-attempt modes.

Run bookkeeping: the last *started* run persists through the areas'
learned stores (``vacuum_end``), mirrored to the rooms the pass speaks
for — the robot's other rooms whose booking is on at that moment
(D-2026-116) — so the day mark and the cooldown survive restarts (the
legacy kept it in an ``input_datetime``) while a room booked for later
keeps its turn. Since D-2026-85 the mark goes in when the robot is sent
out, not when it docks — rebooting mid-run can no longer make a booked
room clean twice in one day.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from ..const import (
    DIRT_TIE_BAND,
    DOMAIN_TASKS,
    MODE_MANUAL,
    ROLE_CLEANER,
    ROLE_CLEANING_CALENDAR,
)
from ..models import FloorConfig
from .base import AreaView, DomainController, HouseView

if TYPE_CHECKING:
    from ..coordinator import DynamicEnvironmentCoordinator
    from ..rules_runtime import Intent

_LOGGER = logging.getLogger(__name__)

#: grace before judging a vacuum that never started cleaning
START_GRACE = timedelta(minutes=10)

#: a persisted retry older than this has slept past its world — the
#: attempt cycle it belongs to is stale and starts over (D-2026-146)
RETRY_STALE = timedelta(hours=6)
#: the shortest span of observed cleaning that may end a run as finished
#: (D-2026-98): a robot that gives up on an unreachable target drives
#: home silently — Roborock says "target unreachable" in its app only,
#: never in the vacuum state — and the state machine alone cannot tell
#: that drive-by from a completed clean
MIN_CLEAN = timedelta(minutes=2)
#: how long a tour's robot must be seen standing in a room, cleaning,
#: before that room counts as worked (D-2026-180): routes to the next
#: zone cross rooms, and passing through is not cleaning — only the
#: slow stay of a robot truly at work earns the room's settle
TOUR_ROOM_WORK = timedelta(minutes=2)
#: how long a re-task may take to reach the robot (D-2026-182): the
#: handoff catches the robot on its finished way home, where it still
#: reports work — this window lets the queue speak over that word
#: until the new order is on its way
DIVERT_WINDOW = timedelta(minutes=5)
#: a robot under this charge on the road home was called by its
#: battery, not by a finished room (D-2026-182) — it may charge in
#: peace; only a robot with breath left diverts to the next order
DIVERT_MIN_BATTERY = 40
#: the beat between a reported arrival and the dock chore's start
#: (D-2026-140): some robots first notice their own dust-emptying half
#: a minute after they deigned to report home — a silence spoken in
#: that beat is not yet the robot's word, so a just-landed talking
#: robot gets this short settle before its quiet counts as ready
#: (the live truth ran 34 seconds late)
LANDING_SETTLE = timedelta(seconds=90)
#: the progress reading that proves a finished clean (D-2026-140)
FULL_PROGRESS = 100
#: what a floor without any settings of its own dictates (D-2026-94)
STANDARD_FLOOR = FloorConfig()


class TasksController(DomainController):
    """Single-lane cleaning scheduler across all enabled areas."""

    domain = DOMAIN_TASKS

    #: CLEAN_AREA — the robot accepts ``vacuum.clean_area`` per room
    #: (HA core's feature bit; the legacy central-control automation
    #: steered the robot exactly this way)
    FEATURE_CLEAN_AREA = 1 << 14

    def __init__(self, coordinator: DynamicEnvironmentCoordinator) -> None:
        super().__init__(coordinator)
        self._runs: dict[str, dict] = {}  # area -> {start, gereinigt, ...}
        self._last_sent: dict[str, datetime] = {}  # area -> last finish
        #: explicit ``an: true`` and ``dynamic_environment.schedule_clean``
        #: dispatches waiting to happen (D-2026-70) — insertion-ordered:
        #: rooms leave in the order they were sent (D-2026-96)
        self._forced: dict[str, None] = {}
        #: areas whose explicit intent is currently held — one run each
        self._forced_held: set[str] = set()
        #: bookings that ended unresolved (D-2026-96) — the source of
        #: the ``…_clean_failed`` problem sensor, persisted as the
        #: learned value ``clean_failed``
        self._unresolved: set[str] = set()
        #: preparation windows (D-2026-94): area -> {due, attempt}
        self._preparations: dict[str, dict] = {}
        #: attempt bookkeeping of the current booking (D-2026-94):
        #: dispatches used, and the time the next attempt is due
        self._attempts: dict[str, int] = {}
        self._retry_due: dict[str, datetime | None] = {}
        #: booked rooms whose "cannot get in" ask already went out
        #: (D-2026-95) — one per waiting episode, not one per tick
        self._blocked_asks: set[str] = set()
        #: when each cleaner may take its next order again (D-2026-127):
        #: a freshly docked robot swallows dispatches mid-landing —
        #: the silent robots' fallback rest, the talking ones only
        #: settle for the chore's late start (D-2026-140)
        self._ready_at: dict[str, datetime] = {}
        #: until when a talking robot's silence does not yet count as
        #: ready after landing (D-2026-140)
        self._settle_at: dict[str, datetime] = {}
        #: cleaners the queue just handed to a new order (D-2026-182) —
        #: until the order lands the robot still reports work, and only
        #: this window lets the queue speak over that word
        self._divert_at: dict[str, datetime] = {}
        #: cleaners seen on foreign runs (D-2026-49) — when one of them
        #: stops, its rest window opens like a finished run's (D-2026-127)
        self._foreign_seen: set[str] = set()
        #: rooms whose owed retry came from the hand, not a booking
        #: (D-2026-146) — a hand's order is not tied to a booking
        #: window, so its retry survives a closed calendar; persisted
        #: as the learned value ``clean_hand``
        self._hand_retry: set[str] = set()
        #: the ranked ready list of the current tick (D-2026-159) — the
        #: dispatch reads it to ride along only the rooms the hand sent
        #: itself and the riders the early lead invited (D-2026-177);
        #: every room that orders for itself gets its own journey
        self._ready_now: list[tuple[datetime, str, int]] = []
        self._ready_riders: set[str] = set()
        #: the room the robot was last sent to (D-2026-174) — the near
        #: or far of the next candidates is measured from where it is,
        #: not from a dock position DE cannot know
        self._last_room: str | None = None

    # ------------------------------------------------------------------ house
    async def house_tick(self, view: HouseView, intent: Intent | None) -> None:
        await self._check_runs(view)
        if self._runs and not await self._check_diversions(view):
            return  # single lane
        if view.mode == MODE_MANUAL:
            self._note_all("house Manual — cleaning idle")
            return
        foreign = self._foreign_cleaners(view.now)
        if self._foreign_seen - foreign:
            # a foreign run just ended (D-2026-49): it lands like our
            # own — the next of our orders waits for the robot's word,
            # or for the rest if it has none (D-2026-127/140)
            for cleaner in self._foreign_seen - foreign:
                if self._cleaner_word(cleaner) is None:
                    self._ready_at[cleaner] = view.now + self._rest_for(cleaner)
                else:
                    self._settle_at[cleaner] = view.now + LANDING_SETTLE
        self._foreign_seen = foreign
        if foreign:
            self._note_all("another run on the robot — waiting (D-2026-49)")
            return  # someone else is cleaning — do not fight it (D-2026-49)
        if await self._check_preparations(view):
            return  # a ready room waits its lead out (D-2026-94)
        candidate = await self._next_area(view)
        if candidate is None:
            return
        area_id, attempt = candidate
        if area_id in self._forced:
            # a hand-sent robot needs no ceremony (D-2026-70): it leaves
            # now, no announcement, no lead
            await self._dispatch(area_id, view.now, attempt)
        else:
            await self._prepare(area_id, view.now, attempt)

    async def _check_diversions(self, view: HouseView) -> bool:
        """A finished room hands the robot to the next order (D-2026-182).

        The robot cleans every room whole — that is its task and its
        own word. What the house refuses to pay for is the errand in
        between: when the witness saw the room honestly worked
        (D-2026-180) and the robot reports its real way home, the
        next waiting order catches it on the road and it diverts to
        the new room. Without a waiting order nothing changes; the
        hand's multi-room journey is the human's own routing; and a
        hand that paused the run is never overruled (D-2026-97).
        """
        if view.mode == MODE_MANUAL:
            return False
        ready = []
        for area_id, run in self._runs.items():
            cleaner = run.get("cleaner")
            state = self.coord.hass.states.get(cleaner) if cleaner else None
            status = state.state if state else "unavailable"
            if self._divert_ready(run, status):
                ready.append((area_id, run))
        if not ready:
            return False
        candidate = await self._next_area(view)
        if candidate is None:
            return False  # the last room of the day drives home in peace
        next_area, _attempt = candidate
        next_robot = next(iter(self.role(next_area, ROLE_CLEANER)), None)
        for area_id, run in ready:
            if run.get("cleaner") != next_robot:
                continue  # another robot's turn does not free this one
            self._end_run(area_id, view.now, diverted=True)
            self.note(
                area_id,
                "finished — the next order catches the robot on its "
                "way home (D-2026-182)",
            )
            return not self._runs
        return False

    def _divert_ready(self, run: dict, status: str) -> bool:
        """May the next order catch this robot on its way?

        Only a solo order whose carried room the witness says is
        worked (D-2026-180), only while the robot reports its way
        home, and only when that way is the real one (D-2026-182).
        A tour's rooms are the hand's own journey, and a paused run
        is the household's hand on the robot (D-2026-97).
        """
        if not run.get("per_room") or len(run.get("rooms") or []) != 1:
            return False
        if run.get("paused_recent") is not None or "paused_since" in run:
            return False
        rooms = run.get("rooms") or []
        if not rooms or rooms[0] not in (run.get("worked") or {}):
            return False
        return status in ("returning", "docking") and self._heading_home(run)

    def _heading_home(self, run: dict) -> bool:
        """The real way home, or an errand to a dock chore?

        Home Assistant folds the robot's ``returning_home``, its
        ``docking`` and its ``going_to_wash_the_mop`` into one and
        the same ``returning`` state — the mop-wash dash the
        household has watched would look exactly like a finished
        room (D-2026-182). The device's own ``status`` sensor keeps
        them apart: it names the state in the robot's language-
        neutral enum key, and only a way that leads to the dock for
        good — not to wash a mop or empty a bin mid-task — diverts.
        A device that names no status must at least have reached its
        own 100 % (D-2026-140) — the only other word that says
        finished — and a robot that its battery called home never
        diverts: it wants its charge, and an order now would strand
        it in the wrong room.
        """
        cleaner = run.get("cleaner")
        battery = self._battery_for(cleaner) if cleaner else None
        if battery is not None and battery < DIVERT_MIN_BATTERY:
            return False
        word = self._status_word(cleaner) if cleaner else None
        if word is None:
            return run.get("progress", 0) >= FULL_PROGRESS
        return "wash" not in word and "bin" not in word

    def _status_word(self, cleaner: str) -> str | None:
        """The device's own word for what it is doing, lower-cased —
        the ``status`` sensor of the robot's device, when it has one."""
        for other in self._device_sensors(cleaner, "sensor"):
            if other.translation_key != "status":
                continue
            state = self.coord.hass.states.get(other.entity_id)
            if state is not None and state.state not in ("unknown", "unavailable"):
                return state.state.lower()
        return None

    def _battery_for(self, cleaner: str) -> int | None:
        """The robot's charge, when its device says (D-2026-182)."""
        for other in self._device_sensors(cleaner, "sensor"):
            state = self.coord.hass.states.get(other.entity_id)
            if self._device_class(other, state) != "battery":
                continue
            try:
                return int(float(state.state))
            except (TypeError, ValueError):
                continue  # unknown/unavailable — no word this tick
        return None

    def _note_all(self, verdict: str) -> None:
        """One verdict for every area that owns a cleaner (D-2026-65)."""
        for area_id in self.coord.areas:
            if self.role(area_id, ROLE_CLEANER):
                self.note(area_id, verdict)

    async def _check_runs(self, view: HouseView) -> None:
        for area_id, run in list(self._runs.items()):
            cleaner = next(iter(self.role(area_id, ROLE_CLEANER)), None)
            state = self.coord.hass.states.get(cleaner) if cleaner else None
            status = state.state if state else "unavailable"
            now = view.now
            if status == "paused" or (status in ("idle", "error") and run["cleaned"]):
                # someone pressed pause (D-2026-97): the run waits —
                # lane held, no attempt burned — until the robot moves
                # on, by ``resume_clean`` or by hand. And a robot that
                # stops mid-run away from its dock *is* such a hand,
                # however its integration spells the stop: plenty
                # never say ``paused``, some spell the pause at the
                # device as ``idle`` or even ``error`` (D-2026-145).
                # Reading that as a failed attempt would send the robot
                # out again straight over the hand that stopped it —
                # reading it as a pause leaves the decision with the
                # household. Only a robot that never left its dock is
                # a failed start, and a drive-back home stays an end.
                run.setdefault("paused_since", now)
                # the household's hand is on this run — the decision
                # must outlive the beat a stopped look takes (D-2026-141)
                run["paused_recent"] = True
                self.note(
                    area_id,
                    "run paused — the robot waits where it stands (D-2026-97)",
                    status="paused",
                )
                continue
            paused_since = run.pop("paused_since", None)
            if paused_since is not None:
                # pause time is not run time (D-2026-97): the runtime
                # cap and the never-left-the-dock deadline continue
                # exactly where they stood
                run["start"] += now - paused_since
            started_cleaning = run["cleaned"] or status == "cleaning"
            if status == "cleaning":
                run["cleaned"] = True
                # the robot's own span of cleaning (D-2026-98): the only
                # honest proof an end was earned — the drive-by to a
                # target it never reached looks exactly like finishing.
                # Seen on several checks and a real span of minutes: one
                # glance at a driving robot proves nothing yet
                run["clean_seen"] = run.get("clean_seen", 0) + 1
                run.setdefault("clean_first", now)
                run["clean_last"] = now
                # and where the device meters the task, its percentage
                # rides along (D-2026-140): 100 % is the robot's own
                # word that this room is done — however small it was
                progress = self._progress_for(cleaner) if cleaner else None
                if progress is not None and (
                    # the percentage only speaks for this run once the
                    # run has lived under it (D-2026-140): the robot
                    # that just came home may still carry its last
                    # task's 100 when the next one leaves - a 100 read
                    # in that carry-over would bless a drive-by as a
                    # finished clean and bury its retry
                    progress < FULL_PROGRESS or "progress" in run
                ):
                    run["progress"] = max(run.get("progress", 0), progress)
                self._tour_witness(run, status, now)
            if status in ("cleaning", "returning"):
                # the robot is moving again — the hand that paused it
                # earlier has let go
                run.pop("paused_recent", None)
                # and a robot that left its dock again was only emptying
                # itself — the run never ended (D-2026-189)
                run.pop("dock_seen", None)
            if status in ("returning", "docking"):
                # the way to the dock names itself before the landing
                # (D-2026-189): a mop-wash or dust errand rides to the
                # station and comes back, ``returning_home`` is the way
                # that stays — the same word the divert heeds (D-2026-182)
                trip = self._status_word(cleaner) if cleaner else None
                if trip is not None:
                    if "wash" in trip or "bin" in trip:
                        run["home_trip"] = False
                    elif "return" in trip or trip == "docking":
                        run["home_trip"] = True
            elif status != "docked":
                run.pop("home_trip", None)
            elapsed = now - run["start"]
            tour = run.get("rooms") or []
            self.note(
                area_id,
                f"cleaning — {elapsed.total_seconds() / 60:.0f} min, robot {status}"
                + (f", {run['progress']} %" if "progress" in run else "")
                + (
                    f" (tour: {', '.join(tour)})"
                    if run.get("per_room") and len(tour) > 1
                    else (
                        " (this room only)" if run.get("per_room") else " (whole house)"
                    )
                ),
                status=status,
            )
            max_min = self.coord.bound(area_id, "max_runtime")
            docked = started_cleaning and status == "docked"
            if docked:
                dock_first = run.setdefault("dock_seen", now)
                # the robot's own word says what this landing is
                # (D-2026-189): a dock that empties and washes sends the
                # robot away in the middle of a task — the errand is
                # named on the way (``going_to_wash_the_mop``) and while
                # it is done (``washing_the_mop``, ``emptying_the_bin``),
                # and only the words of a robot that parked for good
                # (``charging``, ``idle``) or of the way that stays
                # (``returning_home``) end the run. A robot that names
                # nothing is judged by its running word (D-2026-137/140)
                # or, when it is silent too, may only be buried by a
                # landing it *stayed* through the floor's landing rest.
                word = self._status_word(cleaner) if cleaner else None
                trip = run.get("home_trip")
                errand = word is not None and any(
                    it in word for it in ("wash", "bin", "mop")
                )
                # the robot sat down and plugged in — no errand can
                # still be open; and a way that promised to stay is
                # believed even when the station starts its final
                # wash right on the landing (D-2026-189: the live
                # robot ends its day charging, washing, emptying,
                # washing — the promise says which landing it was)
                parked = (
                    word in ("charging", "charging_complete", "idle")
                    or trip is True
                    or (
                        trip is None
                        and word is not None
                        and ("return" in word or word == "docking")
                    )
                )
                # a talking robot whose running word fell silent past
                # the landing beat has its chore audibly done (D-2026-
                # 137/140) — when nothing was promised and nothing at
                # the station speaks, silence is the word
                quiet = (
                    trip is None
                    and not errand
                    and not parked
                    and self._cleaner_word(cleaner) is False
                    and now - dock_first >= LANDING_SETTLE
                )
                if (
                    not parked
                    and not quiet
                    and (
                        # an errand the robot promised is believed past
                        # any timer — a station that takes its time
                        # must not bury a live run
                        trip is False or now - dock_first < self._dock_chore(area_id)
                    )
                    and elapsed <= timedelta(minutes=max_min)
                ):
                    # the run keeps its lane and its face — a landing
                    # the robot leaves again was never the honest end
                    self.note(
                        area_id,
                        f"cleaning — at the dock for its chore, the run "
                        f"waits {(now - dock_first).total_seconds() / 60:.0f} "
                        "min (D-2026-189)",
                        status=status,
                    )
                    continue
            must_end = (
                status == "unavailable"
                or docked
                or elapsed > timedelta(minutes=max_min)
                or (not started_cleaning and elapsed > START_GRACE)
                or self._consideration(area_id)
                or not self._reachable(area_id)
            )
            if not must_end:
                continue
            if cleaner and (
                status == "cleaning" or elapsed > timedelta(minutes=max_min)
            ):
                await self.issue("vacuum", "return_to_base", entity_id=[cleaner])
            # a failed attempt is pure robot-state logic (D-2026-94): it
            # never reported cleaning, or it ended broken. Why the room
            # was not ready is not the scheduler's to guess. A robot
            # stopped mid-run never reaches this judgement — it waits
            # as a pause (D-2026-145).
            cleaned_span = run.get("clean_last", now) - run.get("clean_first", now)
            thoroughly = (
                # the robot's own percentage outranks the stopwatch
                # (D-2026-140): a small room can honestly be done in
                # under two minutes — and a battery abort never says 100
                run.get("progress", 0) >= FULL_PROGRESS
                or (run.get("clean_seen", 0) >= 2 and cleaned_span >= MIN_CLEAN)
            )
            if (
                thoroughly
                and run.get("divert_in")
                and not run.get("worked")
                and run.get("progress", 0) < FULL_PROGRESS
            ):
                # a robot the queue re-tasked mid-flight (D-2026-182)
                # may have swallowed the new order and finished its
                # old chore instead — minutes of cleaning it was, but
                # for the room this run carries only the witness and
                # the robot's own 100 % still count as the truth
                thoroughly = False
            # home again before a clean was earned
            gave_up = started_cleaning and status == "docked" and not thoroughly
            failed = (
                not started_cleaning or gave_up or status in ("error", "unavailable")
            )
            # ended on the tick after a seen pause — the household paused
            # this run and then stopped it (D-2026-116): the hand ended
            # this attempt, so no retry sends the robot out against it
            stopped = failed and (
                paused_since is not None or run.get("paused_recent") is not None
            )
            self._end_run(
                area_id,
                now,
                failed=failed,
                why=(
                    "a hand paused this run and stopped it before it finished a clean"
                    if stopped
                    else (
                        f"robot came back after {cleaned_span.total_seconds():.0f} s"
                        " — target unreachable?"
                        if gave_up
                        else ""
                    )
                ),
                stopped=stopped,
            )

    async def _next_area(self, view: HouseView) -> tuple[str, int] | None:
        """The next area to send the robot to, and which attempt it is.

        Order of the queue (D-2026-174): the hand first, in the order
        it sent; then owed retries by their due time; then the booked
        rooms dirt-first — the dirtiest band leads, inside a band the
        nearer room travels first, and the older clean breaks the
        last tie. A room **starts** only inside the bounds it owns:
        its window open until its final second, its dirt past its
        maximum, or the hand (D-2026-184). A room outside its window
        may still *ride* a journey the booked rooms begin anyway —
        its event starting within ``early_clean_lead`` (D-2026-174)
        or its day's window gone by uncleaned (D-2026-184); riding
        never begins a journey. Night rest rides and starts nobody.
        """
        now = view.now
        ready: list[tuple[tuple, str, int]] = []
        riders: list[tuple[tuple, str, int]] = []
        self._ready_now = []
        self._ready_riders = set()
        for area_id, rt in self.coord.areas.items():
            if not self.coord.config.areas[area_id].domain_enabled(self.domain):
                continue
            if not self.role(area_id, ROLE_CLEANER):
                continue
            robot = next(iter(self.role(area_id, ROLE_CLEANER)), None)
            if rt.mode == MODE_MANUAL and area_id not in self._forced:
                # the room said "hands off" — only the human's own
                # dispatch may still send the robot in (manual.md)
                self.note(area_id, "room on Manual — the robot waits")
                continue
            forced = area_id in self._forced
            calendars = self.role(area_id, ROLE_CLEANING_CALENDAR)
            booked = bool(calendars) and self._calendar_open(calendars)
            if booked and not forced:
                # the event is the day's order (D-2026-172) — record it
                # while it shows, so the day remembers past its closing
                self._book_today(area_id, now)
            dirty = rt.dirt >= self.coord.bound(area_id, "dirt_min")
            if rt.occupied:
                self.note(area_id, "room occupied — waiting")
                continue
            if self._consideration(area_id):
                self.note(area_id, "someone sleeps nearby — waiting")
                continue
            gate = (
                None
                if forced
                else self._use_gate_note(
                    area_id, now, usage_waived=self._dirt_ordered(area_id, rt)
                )
            )
            if gate is not None:
                self.note(area_id, gate)
                continue
            if not calendars and not forced:
                if self._max_verdict(
                    view, area_id, rt, now, ready, robot, calendars=[]
                ):
                    continue
                self.note(
                    area_id,
                    "no cleaning calendar and dirt under its maximum "
                    "(D-2026-70; a dispatch or the maximum may send it)",
                )
                continue
            retry_due = self._retry_due_for(area_id)
            owed = retry_due is not None and not forced
            hand = owed and self._hand_owed(area_id)
            if owed and calendars and not booked and not hand:
                # the booking window passed while a retry was pending —
                # nothing left to retry for (D-2026-94/184): a retry is
                # a start, and a start belongs inside the window. A
                # *hand's* retry is not tied to any window (D-2026-146).
                self._give_up(area_id, "the booking window ended")
                continue
            if calendars and not forced and not hand and not booked:
                # the window is shut — closed or not yet open. The room
                # may not *start* out of it (D-2026-184); only its dirt
                # maximum may override the calendar and send it out on
                # a journey of its own (D-2026-177) — and even that
                # journey waits a booking still to come today
                # (D-2026-187).
                if self._max_verdict(
                    view, area_id, rt, now, ready, robot, calendars=calendars
                ):
                    continue
                if (
                    dirty
                    and not view.night_rest  # the night rides nobody (D-2026-172)
                    and not self._day_settled(area_id, now)
                    and self._reachable(area_id)
                    and (
                        # the event near ahead (D-2026-174) — or the
                        # day's window gone unserved (D-2026-184): both
                        # may ride a journey that happens anyway
                        self._event_within_lead(calendars, area_id, now)
                        or self._booked_today(area_id, now)
                    )
                ):
                    # this room rides along, it never sends the robot
                    # out on its own — only an open window, the maximum
                    # or the hand may do that
                    self.note(
                        area_id,
                        "the day's window passed — it rides a journey "
                        "that happens anyway (D-2026-184)"
                        if self._booked_today(area_id, now)
                        else (
                            "event soon and the robot rides past — "
                            "joining the journey (D-2026-174)"
                        ),
                    )
                    riders.append(
                        (
                            (
                                3,
                                -(rt.dirt // DIRT_TIE_BAND),
                                self._way_rank(area_id, robot),
                            ),
                            area_id,
                            1,
                        )
                    )
                    continue
                # the waiting episode ends quietly, so the next booking
                # may ask again (D-2026-95)
                self._end_waiting(area_id)
                self.note(area_id, "calendar shows no cleaning event now — waiting")
                continue
            if not dirty and not forced and not owed:
                # the event orders a clean *if the room is dirty*
                # (D-2026-174): dust and use both quiet, the robot
                # stays — no attempt, no mark, no news; the witnesses
                # keep counting and a later tick inside the same
                # event may still send it
                self.note(area_id, "not dirty yet — the day waits (D-2026-174)")
                continue
            if view.night_rest and not forced:
                # from the night's rest there is no autonomous way out
                # (D-2026-172) — the hand dispatches whenever it likes
                self.note(area_id, "night rest — the robot rests")
                continue
            if not self._reachable(area_id):
                self.note(area_id, "not reachable — passages blocked by people or shut")
                # the household can open a door, the scheduler cannot
                # (D-2026-95) — ask once per episode, however the room
                # came to be waiting: a hand-queued one wants its way
                # opened just as much as a booked one (D-2026-142)
                await self._notify_blocked(area_id)
                continue  # every passage blocked or surrounded by people (D-2026-48)
            attempt = 1
            if owed:
                # a failed attempt is owed another dispatch (D-2026-94):
                # past the day mark — the room is booked and still dirty
                if now < retry_due:
                    self.note(
                        area_id,
                        f"attempt {self._attempts_for(area_id)} failed — "
                        f"retry at {retry_due:%H:%M} (D-2026-94)",
                    )
                    continue
                attempt = self._attempts_for(area_id) + 1
                ready.append(((1, retry_due), area_id, attempt))
                continue
            zuletzt = self._last_sent_for(area_id)
            if zuletzt is not None and zuletzt.date() == now.date() and not forced:
                self.note(
                    area_id,
                    f"cleaned today at {zuletzt:%H:%M} — one pass a day "
                    "(D-2026-70; an explicit dispatch lifts this)",
                )
                continue
            self.note(
                area_id,
                "explicitly dispatched — queued (D-2026-70)"
                if forced
                else "queued — waiting for its turn",
            )
            if forced:
                # hand-sent rooms take the lane first, in the order
                # they were sent (D-2026-96)
                rank: tuple = (0, list(self._forced).index(area_id))
            else:
                # dirt leads (D-2026-174): the dirtiest band travels
                # first; inside one band the nearer room comes first
                # (workflow efficiency needs no permission, D-2026-170;
                # near means steps from where the robot actually stands,
                # D-2026-181) and the older clean breaks the last tie
                rank = (
                    2,
                    -(rt.dirt // DIRT_TIE_BAND),
                    self._way_rank(area_id, robot),
                    datetime.min if zuletzt is None else zuletzt,
                )
            ready.append((rank, area_id, attempt))
        # the dispatch reads this list to ride queued siblings along with
        # the order (D-2026-159) — riders (D-2026-174) only join a
        # journey that happens anyway, they never begin one
        self._ready_now = sorted(ready + riders)
        self._ready_riders = {peer for _rank, peer, _attempt in riders}
        if not ready:
            return None
        _, area_id, attempt = min(ready)
        return area_id, attempt

    def _event_within_lead(self, calendars: list[str], area_id: str, now) -> bool:
        """Is the room's own event close enough to pick up on the way?

        D-2026-174: a calendar at rest carries its next start — when
        that lies within the room's ``early_clean_lead`` hours, a
        journey the booked rooms begin anyway may sweep this room
        along. With the lead at 0 nothing is ever picked up early.
        """
        lead = self.coord.bound(area_id, "early_clean_lead")
        if lead <= 0:
            return False
        states = self.coord.hass.states
        for entity in calendars:
            state = states.get(entity)
            if state is None or state.state != "off":
                continue  # only a resting calendar names its next event
            start = state.attributes.get("start_time")
            if not isinstance(start, datetime):
                continue
            if timedelta(0) < start - now <= timedelta(hours=lead):
                return True
        return False

    def _robot_here(self, cleaner: str | None) -> str | None:
        """The room the robot's own location sensor names right now
        (D-2026-181) — where its next route truly starts. None when
        the robot keeps its location to itself."""
        if cleaner is None:
            return None
        loc_id = self._location_sensor(cleaner)
        if loc_id is None:
            return None
        state = self.coord.hass.states.get(loc_id)
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        return self._zone_map(cleaner).get(state.state.strip().lower())

    def _way_rank(self, area_id: str, cleaner: str | None = None) -> int:
        """The graph's steps from where the robot actually stands
        (D-2026-181): its own location sensor first, the last room it
        was sent to as the fallback (D-2026-174 tie-break) — no
        passages drawn means no distance signal, no known path counts
        as the far end. The robot's own zone routing is not the
        house's plan: DE sequences the orders, the robot walks them."""
        origin = self._robot_here(cleaner) or self._last_room
        if origin is None or origin == area_id:
            return 0
        graph = self.coord.graph()
        if not graph.edges:
            return 0
        steps = graph.path_length(origin, area_id)
        return 99 if steps is None else steps

    def _calendar_open(self, calendars: list[str]) -> bool:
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

    def _dirt_ordered(self, area_id: str, rt: AreaView) -> bool:
        """Does dirt itself order this room right now (D-2026-177)?

        The room's dirt sits at or over its ``dirt_max`` — the strongest
        word an area can speak. Since D-2026-188 the scheduler consults
        it wherever the use gate once demanded proof of presence: a
        room at full dirt does not wait for somebody to move in, only
        the calm since its last real use still rules.
        """
        dirt_max = self.coord.bound(area_id, "dirt_max")
        return dirt_max > 0 and rt.dirt >= dirt_max

    def _max_verdict(
        self,
        view: HouseView,
        area_id: str,
        rt: AreaView,
        now: datetime,
        ready: list[tuple[tuple, str, int]],
        robot: str | None = None,
        calendars: list[str] | None = None,
    ) -> bool:
        """Dirt past its maximum orders its own pass (D-2026-177) —
        True when the maximum spoke for this room and its calendar note
        should stay quiet.

        Dirt at or over ``dirt_max`` is an order, calendar or none: an
        appointment *permits* a clean, it never gates one — the room no
        calendar names and no open window honors still goes out when
        its dirt says enough, and since D-2026-188 that order needs no
        proof of use (the use gate yields to it, only the calm stays).
        But a day that already plans this room's
        pass is waited out (D-2026-187): an event still to come today
        will find the room dirty, and the journey of its own is the
        maximum's last word, not its first. The household's rest still
        rules: night rest defers the order, the day's one pass bounds
        it (the mark an honest clean leaves on every room the robot
        serves) and a blocked way outranks it all.
        """
        if not self._dirt_ordered(area_id, rt):
            return False
        if view.night_rest:
            self.note(
                area_id,
                "dirt past its maximum — but the night rests (D-2026-177)",
            )
            return True
        if self._cleaned_today(area_id, now):
            return False  # the day's one pass stands (D-2026-70)
        if self._event_aheads_today(calendars or [], now):
            self.note(
                area_id,
                "dirt past its maximum — today's calendar is still waited "
                "for (D-2026-187)",
            )
            return True
        if not self._reachable(area_id):
            self.note(
                area_id,
                "dirt past its maximum — but the way is blocked (D-2026-177)",
            )
            return True
        band = rt.dirt // DIRT_TIE_BAND
        zuletzt = self._last_sent_for(area_id)
        self.note(area_id, "dirt past its maximum — ordered a pass (D-2026-177)")
        ready.append(
            (
                (
                    3,
                    -band,
                    self._way_rank(area_id, robot),
                    datetime.min if zuletzt is None else zuletzt,
                ),
                area_id,
                1,
            )
        )
        return True

    def _event_aheads_today(self, calendars: list[str], now: datetime) -> bool:
        """Does the room's calendar still await its event today?

        D-2026-187: dirt past its maximum waits for a booking still to
        come — the day has this room's pass on its plan and the
        appointment will find it dirty, so no journey of its own yet.
        A day whose event already spoke (and did not clean) has no
        patience left: then the maximum orders as ever.
        """
        states = self.coord.hass.states
        for entity in calendars:
            state = states.get(entity)
            if state is None or state.state != "off":
                continue  # an open event is the day's order itself
            start = state.attributes.get("start_time")
            if (
                isinstance(start, datetime)
                and start > now
                and start.date() == now.date()
            ):
                return True
        return False

    def _use_gate_note(
        self, area_id: str, now: datetime, usage_waived: bool = False
    ) -> str | None:
        """Why the use gate (D-2026-177) holds this room back, or None
        when it may go. Only rooms whose presence is *measured* answer:
        they must have seen an episode of ``clean_use_min`` minutes —
        walk-throughs are not use — and that episode must lie
        ``clean_calm_min`` minutes back. A room no sensor measures has
        nothing to answer with (its dirt lives simulated anyway), and a
        gate switched to 0 asks for nothing.

        Dirt at or over its maximum waives the proof of use (D-2026-188)
        — a hallway at 100 % does not wait for somebody to move in —
        but the calm after the last real use rules whatever orders:
        the robot never drives into a room whose people have only just
        left.
        """
        use_min = self.coord.bound(area_id, "clean_use_min")
        if use_min <= 0:
            return None
        area = self.coord.config.areas.get(area_id)
        if area is None or not area.presence_sources():
            return None
        use_at = area.learned.get("use_at")
        if not use_at:
            if usage_waived:
                return None  # full dirt needs no proof of use (D-2026-188)
            return "never used for long — the robot stays (D-2026-177)"
        calm = self.coord.bound(area_id, "clean_calm_min")
        left = (now.timestamp() - float(use_at)) / 60
        if left < calm:
            return (
                f"only {int(left)} min since its last real use — "
                f"the calm waits (D-2026-177)"
            )
        return None

    def _book_today(self, area_id: str, now: datetime) -> None:
        """Note that the room's calendar showed an event today — the
        day's order, remembered past the event's closing (D-2026-172).
        Persisted, so a restart does not forget what the day was for."""
        day = now.date().toordinal()
        area = self.coord.config.areas.get(area_id)
        if area is not None and area.learned.get("clean_open_date") != day:
            area.learned["clean_open_date"] = day
            self.coord.note_learned(area_id, "clean_open_date", float(day))

    def _booked_today(self, area_id: str, now: datetime) -> bool:
        """Did the room's calendar call for cleaning today at all?"""
        area = self.coord.config.areas.get(area_id)
        return (
            area is not None
            and area.learned.get("clean_open_date") == now.date().toordinal()
        )

    def _cleaned_today(self, area_id: str, now: datetime) -> bool:
        """Was the room sent to be cleaned today already?"""
        last = self._last_sent_for(area_id)
        return last is not None and last.date() == now.date()

    def _day_settled(self, area_id: str, now: datetime) -> bool:
        """Has today's order reached an end — served or finally given up?

        A room never sent out has not — it may still ride a journey
        that happens anyway (D-2026-184). Neither has one whose
        attempt cycle is still alive (a retry pending, attempts spent).
        The day mark alone settles the day — a run that cleaned clears
        its cycle, and an exhausted one gives itself up — so a settled
        room rides no more; it waits for the next event.
        """
        if not self._cleaned_today(area_id, now):
            return False
        return not (
            self._retry_due_for(area_id) is not None or self._attempts_for(area_id)
        )

    # ------------------------------------------------------- attempt plumbing
    def _floor_of(self, area_id: str) -> FloorConfig:
        """The floor whose robot settings steer this room (D-2026-94)."""
        area = self.coord.config.areas.get(area_id)
        floor = getattr(area, "floor", "") or ""
        return self.coord.config.global_.floors.get(floor) or STANDARD_FLOOR

    async def _prepare(self, area_id: str, now: datetime, attempt: int) -> None:
        """Open the preparation window, then dispatch (D-2026-94).

        The room's own announcement text — ``{room}`` stands for the
        room's name — goes out once per attempt; asking again every tick
        would be noise, not courtesy. The dispatch follows
        ``prep_lead_min`` minutes later. A room with no message set sends
        nothing and leaves at once: the message is what opens the window.
        """
        area = self.coord.config.areas[area_id]
        message = area.prep_message.replace("{room}", self._room_name(area_id))
        if not message:
            await self._dispatch(area_id, now, attempt)
            return
        await self._announce(message, area.prep_urgency)
        if area.prep_lead_min > 0:
            self._preparations[area_id] = {
                "due": now + timedelta(minutes=area.prep_lead_min),
                "attempt": attempt,
            }
            self.note(
                area_id,
                f"household asked — attempt {attempt} starts at "
                f"{self._preparations[area_id]['due']:%H:%M} (D-2026-94)",
            )
            return
        await self._dispatch(area_id, now, attempt)

    async def _check_preparations(self, view: HouseView) -> bool:
        """Hold the lane for pending preparations; dispatch when due.

        A room that turns unready *during* its lead delays the dispatch
        without re-notification and without burning the attempt — the
        lead measured the household's preparation, not the robot's
        patience. It releases the lane though (D-2026-114): a room that
        cannot be served right now must not hold every other booked room
        hostage — the robot is free and the next room's booking waits.
        A closed booking window drops the preparation; the
        attempt bookkeeping decides about the retry itself.
        """
        held = False
        for area_id, prep in list(self._preparations.items()):
            rt = self.coord.areas.get(area_id)
            if rt is None:
                self._preparations.pop(area_id, None)
                continue
            calendars = self.role(area_id, ROLE_CLEANING_CALENDAR)
            if calendars and not self._calendar_open(calendars):
                self._end_waiting(area_id)  # D-2026-95
                self._preparations.pop(area_id, None)
                self.note(area_id, "booking window ended — preparation dropped")
                continue
            why = self._unready_verdict(area_id, rt)
            if why:
                self.note(area_id, f"preparing — {why}")
                if why.startswith("not reachable"):
                    # the way shut *after* the ask — new news, and the
                    # household is the one who can undo it (D-2026-95)
                    await self._notify_blocked(area_id)
                continue  # the preparation stands — but the lane is free
            if view.now < prep["due"]:
                self.note(
                    area_id,
                    f"household asked — attempt {prep['attempt']} starts at "
                    f"{prep['due']:%H:%M}",
                )
                held = True
                continue
            cleaner = next(iter(self.role(area_id, ROLE_CLEANER)), None)
            hold = self._cleaner_hold(cleaner, view.now) if cleaner else ""
            if hold:
                # the robot is not free (D-2026-127/137/140): the
                # preparation stands — what it measured was the
                # household's preparation, not the robot's patience
                self.note(
                    area_id,
                    f"robot not free — attempt {prep['attempt']}: {hold}",
                )
                held = True
                continue
            self._preparations.pop(area_id, None)
            # an announced room travels alone (D-2026-159): its
            # announcement promised this room's journey, and the ready
            # list of the current tick was never drawn for this path —
            # siblings wait for their own announced turn
            self._ready_now = []
            self._ready_riders = set()
            await self._dispatch(area_id, view.now, prep["attempt"])
            held = True
        return held

    def _rest_for(self, cleaner: str) -> timedelta:
        """How long a silent cleaner rests after landing (D-2026-127) —
        the setting of the floor whose robot it is, the standard otherwise."""
        for floor in self.coord.config.global_.floors.values():
            if floor.cleaner == cleaner:
                return timedelta(minutes=floor.ready_min)
        return timedelta(minutes=STANDARD_FLOOR.ready_min)

    def _dock_chore(self, area_id: str) -> timedelta:
        """How long a docked robot may stay before its run counts as
        ended (D-2026-189): the floor's own landing rest — the time a
        robot spends emptying and washing at the station, during which
        it swallows every order (D-2026-127) — plus the beat a late
        reporter needs (D-2026-140). Back out of the dock within it,
        and the run was never over; staying through it is the honest
        end the scheduler has always honoured."""
        cleaner = next(iter(self.role(area_id, ROLE_CLEANER)), None)
        rest = self._rest_for(cleaner) if cleaner else timedelta(minutes=0)
        return rest + LANDING_SETTLE

    def _device_sensors(self, cleaner: str, domain: str) -> list:
        """The registry entries of *cleaner*'s own device, by domain —
        the robot speaks through what hangs beside it."""
        registry = er.async_get(self.coord.hass)
        entry = registry.async_get(cleaner)
        if entry is None or entry.device_id is None:
            return []
        return [
            other
            for other in er.async_entries_for_device(registry, entry.device_id)
            if other.entity_id.startswith(f"{domain}.")
        ]

    def _device_class(self, entry, state) -> str:
        """The entity's class — registry first, state attribute as the
        fallback integrations and test harnesses use alike."""
        return (
            entry.device_class
            or entry.original_device_class
            or (state.attributes.get("device_class") if state else None)
            or ""
        )

    def _cleaner_word(self, cleaner: str) -> bool | None:
        """Is this cleaner at work — by its own word (D-2026-137)?

        A ``running`` binary sensor on the robot's own device is the
        robot's word that it is busy — cleaning or deep in its dock
        chore, long after it deigned to report ``docked``. An order
        spoken into that noise is swallowed; the house listens to the
        sensor instead of guessing from a timer. ``None`` answers the
        robots whose device offers no such sensor — they live off the
        landing rest alone.
        """
        word: bool | None = None
        for other in self._device_sensors(cleaner, "binary_sensor"):
            state = self.coord.hass.states.get(other.entity_id)
            if self._device_class(other, state) != "running":
                continue
            if state is not None and state.state == "on":
                return True
            word = False if word is None else word
        return word

    def _cleaner_hold(self, cleaner: str, now: datetime) -> str:
        """Why this cleaner takes no order right now, "" when it is free.

        The talking robots are gated by their own word (D-2026-140):
        running holds, ready hands over at once — the ``ready_min``
        rest is the silent robots' fallback, not a wait a robot that
        says ready must serve. Only the landing settle guards the beat
        before a dock chore begins, when even a talking robot has not
        yet learned it is busy.
        """
        word = self._cleaner_word(cleaner)
        if word is None:
            rest = self._ready_at.get(cleaner)
            if rest is not None and now < rest:
                return (
                    "robot still lands — dispatch waits until "
                    f"{rest:%H:%M} (D-2026-127)"
                )
            return ""
        if word:
            divert = self._divert_at.get(cleaner)
            if divert is not None and now - divert <= DIVERT_WINDOW:
                return ""  # the queue just handed this robot its next
                # room (D-2026-182) — its word still speaks of the old
                # one, and the order must reach it before the dock does
            return "robot still working — dispatch waits for its own word (D-2026-137)"
        settle = self._settle_at.get(cleaner)
        if settle is not None and now < settle:
            return (
                f"robot just landed — dispatch waits until {settle:%H:%M} (D-2026-140)"
            )
        return ""

    def _busy_cleaner(self, cleaner: str) -> bool:
        """Legacy view of :meth:`_cleaner_word` — busy, silent included."""
        return bool(self._cleaner_word(cleaner))

    def _progress_for(self, cleaner: str) -> int | None:
        """The robot's own cleaning progress, if its device reports one
        (D-2026-140): a ``progress`` sensor — the Roborock way carries
        the ``_cleaning_progress`` name or the language-neutral
        ``clean_percent`` translation key, since its visible name is
        the user's language — as a whole percentage."""
        for other in self._device_sensors(cleaner, "sensor"):
            state = self.coord.hass.states.get(other.entity_id)
            if (
                self._device_class(other, state) != "progress"
                and not other.entity_id.endswith("_cleaning_progress")
                and other.translation_key != "clean_percent"
            ):
                continue
            try:
                return max(0, min(FULL_PROGRESS, int(float(state.state))))
            except (TypeError, ValueError):
                continue  # unknown/unavailable — no word this tick
        return None

    def _location_sensor(self, cleaner: str) -> str | None:
        """The robot's own "where does it stand" sensor (D-2026-180):
        the device entity the language-neutral ``current_room``
        translation key names — or None when the robot keeps its
        location to itself."""
        for other in self._device_sensors(cleaner, "sensor"):
            if other.translation_key == "current_room":
                return other.entity_id
        return None

    def _zone_map(self, cleaner: str) -> dict[str, str]:
        """Zone name (lower-cased) to room, for this robot (D-2026-180).

        The integration keeps the robot's own zone names beside the
        per-room mapping the editor drew — ``area_mapping`` names the
        segments of each room, ``last_seen_segments`` their names;
        the join of the two is what the location sensor's words mean
        as rooms. A robot whose map the editor never drew has no
        join: its location stays unread."""
        entry = er.async_get(self.coord.hass).async_get(cleaner)
        if entry is None:
            return {}
        opts = (entry.options or {}).get("vacuum") or {}
        names = {
            str(seg.get("id")): str(seg.get("name") or "").strip().lower()
            for seg in opts.get("last_seen_segments") or []
            if isinstance(seg, dict)
        }
        out: dict[str, str] = {}
        for area_id, ids in (opts.get("area_mapping") or {}).items():
            for seg in ids or []:
                name = names.get(str(seg), "")
                if name:
                    out.setdefault(name, area_id)
        return out

    def _tour_witness(self, run: dict, status: str, now: datetime) -> None:
        """A worked room tells the truth while the robot is out
        (D-2026-180) — and since D-2026-182 it is also the witness a
        solo order hands off on.

        Only rooms the order carries are ever witnessed — DE knows
        what it ordered, and a room the robot merely drives through
        keeps its dirt and its status. A carried room counts as
        **worked** on three witnesses: the robot is seen standing in
        that very room for ``TOUR_ROOM_WORK`` while it reports
        ``cleaning``, *and* the task's own percentage rose during the
        stay — a robot spending two desperate minutes against a closed
        door (D-2026-98's unreachable target, room by room) moves the
        robot but not the percentage, and works nothing. Every passage
        through restarts the stay, so a walk-through never earns
        anything. A worked room of a multi-room journey **settles**
        when the robot is seen in another carried room of the order —
        pass-throughs and unnamed ground, dock dashes included,
        settle nothing. The last room settles with the honest end,
        as ever.
        """
        if status != "cleaning":
            return
        rooms = run.get("rooms") or []
        if not rooms:
            return
        loc_id = self._location_sensor(run["cleaner"])
        if loc_id is None:
            return
        state = self.coord.hass.states.get(loc_id)
        if state is None or state.state in ("unknown", "unavailable"):
            return
        here = self._zone_map(run["cleaner"]).get(state.state.strip().lower())
        worked = run.setdefault("worked", {})
        since = run.setdefault("loc_since", {})
        entry_pct = run.setdefault("loc_pct", {})
        done = run.setdefault("done", {})
        for room in list(since):
            if room != here and room not in worked:
                del since[room]  # passed through — any stay starts anew
                entry_pct.pop(room, None)
        if here in rooms:
            if here not in since:
                since[here] = now
                entry_pct[here] = run.get("progress")
            elif entry_pct.get(here) is None and "progress" in run:
                entry_pct[here] = run["progress"]  # the % just started
            if here not in worked and now - since[here] >= TOUR_ROOM_WORK:
                entry = entry_pct.get(here)
                # the percentage is the work's own witness — a robot
                # that stands in the room without advancing the task
                # is fighting something, not cleaning (a robot whose
                # device speaks no percentage keeps the plain dwell)
                if entry is None or run.get("progress", entry) > entry:
                    worked[here] = now
                    self.note(here, "the robot works this room (D-2026-180)")
        if here is None or here not in rooms:
            return  # a dock dash or a pass-through settles nothing
        for room in worked:
            if room in done or room == here:
                continue
            done[room] = now
            self.coord.settle_dirt(room, now)
            self.note(room, "swept — the robot moved on (D-2026-180)")

    def _unready_verdict(self, area_id: str, rt) -> str:
        """Why this room is not robot-ready right now, "" when it is."""
        if rt.occupied:
            return "room occupied — waiting"
        if self._consideration(area_id):
            return "someone sleeps nearby — waiting"
        if not self._reachable(area_id):
            return "not reachable — passages blocked by people or shut"
        return ""

    async def _dispatch(self, area_id: str, now: datetime, attempt: int) -> None:
        cleaner = next(iter(self.role(area_id, ROLE_CLEANER)), None)
        if cleaner is None:
            return
        state = self.coord.hass.states.get(cleaner)
        if state is None or state.state in ("unavailable", "unknown"):
            # the robot does not speak — powered off, offline, still
            # booting. An order into that silence is a guaranteed
            # failed attempt: the day mark stamped at dispatch, an
            # attempt burned, the hand's queue poisoned (D-2026-146).
            # D-2026-97's patience moves in front of the dispatch: the
            # order simply waits, queue place kept, until the robot
            # answers again
            word = state.state if state is not None else "gone"
            self.note(area_id, f"{cleaner} says nothing ({word}) — waiting")
            return
        hold = self._cleaner_hold(cleaner, now)
        if hold:
            # the robot is not free — the order waits in the queue:
            # sending it now, the robot would swallow it mid-landing or
            # mid-chore and clean another room than asked (D-2026-127/137)
            self.note(area_id, hold)
            return
        hand = area_id in self._forced or self._hand_owed(area_id)
        self._forced.pop(area_id, None)  # the dispatch is taken (D-2026-70)
        self._blocked_asks.discard(area_id)  # the episode of waiting is over
        # whose wish is this cycle? a hand's retry outranks the closed
        # booking window (D-2026-146); a booked one does not
        if hand:
            self._hand_retry.add(area_id)
        else:
            self._hand_retry.discard(area_id)
        self.coord.note_learned(area_id, "clean_hand", float(hand))
        self._clear_unresolved(area_id)  # a new attempt reopens hope (D-2026-96)
        per_room = self._room_capable(cleaner, area_id)
        # an order carries its own room (D-2026-177) — plus the hand's
        # own rooms and the riders the early lead invited; every other
        # ready room waits for its own journey, so its status and its
        # dirt tell the truth while the robot is out
        batch = [area_id]
        if per_room:
            batch += self._batch_peers(cleaner, area_id)
        # say it before sending — the action log quotes this verdict as
        # the why of the command (D-2026-86)
        scope = (
            f"rooms {', '.join(batch)}"
            if per_room and len(batch) > 1
            else ("this room" if per_room else "whole house")
        )
        self.note(
            area_id,
            f"sending {cleaner} — attempt {attempt}, {scope}",
            status="starting",
        )
        for peer in batch[1:]:
            self.note(peer, f"riding {cleaner}'s order with {area_id} (D-2026-159)")
        if per_room:
            # steer the robot to this one room — the legacy central
            # control did exactly this; ``vacuum.start`` would let it
            # clean whatever its own map feels like (D-2026-70). The
            # queued siblings ride along in the same order (D-2026-159).
            started = await self.issue(
                "vacuum", "clean_area", entity_id=[cleaner], cleaning_area_id=batch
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
            for peer in batch[1:]:
                # the order went out — their own turn is taken with it
                peer_hand = peer in self._forced or self._hand_owed(peer)
                self._forced.pop(peer, None)
                self._blocked_asks.discard(peer)
                if peer_hand:
                    self._hand_retry.add(peer)
                else:
                    self._hand_retry.discard(peer)
                self.coord.note_learned(peer, "clean_hand", float(peer_hand))
                self._clear_unresolved(peer)
            # a whole-house pass sweeps every room this robot serves —
            # whether or not a calendar had named them (D-2026-146):
            # the robot physically cleans them, one clean a day counts
            # for all of them; the run remembers the marks it overwrites
            # so a pass that fails can hand them back (D-2026-114)
            target_areas = batch if per_room else self._shared_rooms(cleaner, area_id)
            divert = self._divert_at.get(cleaner)
            self._runs[area_id] = {
                "start": now,
                "cleaned": False,
                "cleaner": cleaner,
                "per_room": per_room,
                "rooms": batch,  # the rooms this order carries (D-2026-159)
                "attempt": attempt,
                # caught on the road home from its last room
                # (D-2026-182): the cleaning this run may first see is
                # the old task's, so only the witness or the robot's
                # own 100 % may call an early dock an honest end
                "divert_in": divert is not None and now - divert <= DIVERT_WINDOW,
                # a whole-house pass marks the rooms it sweeps along the
                # way — a pass that never cleaned has to give them back
                # their own turn (D-2026-114), so the run remembers what
                # it is overwriting
                "collateral": {
                    target: self._last_sent.get(target)
                    for target in target_areas
                    if target != area_id
                },
            }
            # the attempt is spent, its pending retry consumed
            # (D-2026-94) — the day mark below covers the waiting time
            self._attempts[area_id] = attempt
            self.coord.note_learned(area_id, "clean_try", float(attempt))
            self._retry_due[area_id] = None
            self.coord.note_learned(area_id, "clean_retry_at", 0.0)
            # the day mark is earned at the dispatch, not at the return
            # (D-2026-85): a restart mid-run used to erase the in-memory
            # run bookkeeping while the still-open calendar then sent the
            # robot out a second time — the double-cleaned kitchen. A run
            # that ends early or badly consumed its day before as well,
            # so this only moves the mark across restarts, not its meaning.
            for target in target_areas:
                self._mark_day(target, now)
            # the journey's last stop is where the next route starts
            # from (D-2026-174)
            self._last_room = batch[-1]
            if divert is not None:
                # the re-task has landed (D-2026-182) — from here the
                # new run's own state guards the lane, not the window
                self._divert_at.pop(cleaner, None)

    def _batch_peers(self, cleaner: str, area_id: str) -> list[str]:
        """The rooms that ride this room's order (D-2026-159).

        Since D-2026-177 an order carries only its own room — a room
        that ordered itself (booking or dirt maximum) travels in its
        own journey, so its status and its dirt tell the truth while
        the robot is out. Two guests still ride along: the rooms the
        *hand* sent in one call (the human chose one journey for them),
        and the riders whose event the early lead invited into a
        journey that happens anyway (D-2026-174). Only true siblings
        join: this very robot's rooms, ready at their first attempt (a
        retry keeps its own bookkeeping), whose preparation ceremony is
        already satisfied. A room this robot cannot be steered to
        per-room stays in the queue for its own lane.
        """
        peers: list[str] = []
        for _rank, peer, attempt in self._ready_now:
            if peer == area_id or attempt != 1:
                continue
            hand = peer in self._forced
            if not hand and peer not in self._ready_riders:
                # one order, one room (D-2026-178, kept): the robot's
                # own zone routing is not the house's plan — DE
                # sequences the orders and the robot walks them
                # (D-2026-181). Only the hand, who chose one journey,
                # and the riders the early lead invited still ride.
                continue  # its own order will fetch it (D-2026-177)
            if peer in self._preparations or peer in self._forced_held:
                continue
            if not hand and self.coord.config.areas[peer].prep_message:
                continue  # its household was promised an announcement
            if next(iter(self.role(peer, ROLE_CLEANER)), None) != cleaner:
                continue  # another robot's room — another journey
            if not self._room_capable(cleaner, peer):
                continue  # no per-room mapping — its order would be rejected
            peers.append(peer)
        return peers

    def _room_capable(self, cleaner: str, area_id: str) -> bool:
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

    @staticmethod
    def _effective_status(run: dict | None, state) -> str:
        """What the robot is really doing (D-2026-145).

        A robot stopped mid-run away from its dock *is* a hand's pause
        even when the integration spells it ``idle`` or ``error`` —
        plenty of robots never say ``paused`` when their own button was
        pressed. The run waits it out exactly as a spoken pause
        (D-2026-97) and the room's sensor reports it as one; only
        motion or the way home ends the waiting."""
        status = state.state if state is not None else "unavailable"
        if status in ("idle", "error") and run is not None and run.get("cleaned"):
            return "paused"
        return status

    def _run_for(self, area_id: str) -> tuple[dict, str] | None:
        """The run serving this room and what its robot reports right
        now — the base of the ``…_cleaning`` sensor states (D-2026-97).

        The room a run was dispatched to counts while its robot lives;
        a whole-house run (no per-room support) counts for every room
        that robot serves (D-2026-71)."""
        for target, run in self._runs.items():
            cleaner = run.get("cleaner")
            state = self.coord.hass.states.get(cleaner) if cleaner else None
            if state is None:
                continue
            if target == area_id:
                return run, self._effective_status(run, state)
            if run.get("per_room") and area_id in (run.get("rooms") or []):
                # a batched room of this order (D-2026-159) — its turn is
                # inside this very run
                return run, self._effective_status(run, state)
            if not run.get("per_room") and cleaner in self.role(area_id, ROLE_CLEANER):
                return run, self._effective_status(run, state)
        return None

    def is_cleaning(self, area_id: str) -> bool:
        """Is a cleaning run underway for this room (D-2026-141)?

        From the moment the robot is dispatched — the preparation is
        done, the order is out, and the robot crawling off its dock
        belongs to the run rather than preceding it. A whole-house run
        (no per-room support) counts for every room that robot serves
        (D-2026-71). While its robot reports ``paused`` the run waits,
        not ended — :meth:`is_paused` tells the two apart. A room a
        tour has already settled — worked, and the robot moved on
        (D-2026-180) — rests again: its part of the journey is done."""
        serving = self._run_for(area_id)
        if serving is None:
            return False
        return area_id not in (serving[0].get("done") or {})

    def is_paused(self, area_id: str) -> bool:
        """Is the run serving this room paused right now (D-2026-97) —
        by ``pause_clean`` or by a hand on the robot itself?"""
        serving = self._run_for(area_id)
        if serving is None or area_id in (serving[0].get("done") or {}):
            return False
        return serving[1] == "paused"

    def is_preparing(self, area_id: str) -> bool:
        """Is this room inside its preparation window (D-2026-94) —
        the household asked, the robot not yet sent? Part of the
        cleaning as the household experiences it (D-2026-141)."""
        return area_id in self._preparations

    def cleaning_plan(self) -> list[dict]:
        """The plan at a glance (D-2026-97): the running room first —
        ``running`` or ``paused`` as its robot reports — then rooms in
        a preparation window, then the hand queue in the order it was
        filled. The ``…_cleaning_queue`` sensor's view; the calendar's
        open bookings are not on this list — only what was *told* to go."""
        entries: list[dict] = []
        seen: set[str] = set()
        for area_id in self._runs:
            serving = self._run_for(area_id)
            status = (
                "paused"
                if serving is not None and serving[1] == "paused"
                else "running"
            )
            entry = self._plan_entry(area_id, status)
            # the running room tells how far its robot has come
            # (D-2026-140) — where the device meters it at all
            if (progress := self._runs[area_id].get("progress")) is not None:
                entry["progress"] = progress
            entries.append(entry)
            seen.add(area_id)
        for area_id in self._preparations:
            if area_id not in seen:
                entries.append(self._plan_entry(area_id, "preparing"))
                seen.add(area_id)
        for area_id in self._forced:
            if area_id not in seen:
                entries.append(self._plan_entry(area_id, "queued"))
                seen.add(area_id)
        return entries

    def _plan_entry(self, area_id: str, status: str) -> dict:
        return {"area_id": area_id, "room": self._room_name(area_id), "state": status}

    def _end_run(
        self,
        area_id: str,
        now: datetime,
        failed: bool = False,
        why: str = "",
        stopped: bool = False,
        diverted: bool = False,
    ) -> None:
        """One room's run is over — settle marks, attempts and give-ups.

        ``stopped`` says the household paused the run and never let it
        finish cleaning: that is a decision, not a failure, and the
        scheduler bows to it (D-2026-116).

        ``diverted`` says the run did not end at the dock at all
        (D-2026-182): the room was finished and the next order caught
        the robot on its way home — such a run rests nothing, the
        robot never landed.
        """
        run = self._runs.pop(area_id, None)
        cleaner = (run or {}).get("cleaner") or next(
            iter(self.role(area_id, ROLE_CLEANER)), None
        )
        # the day mark follows what was physically cleaned (D-2026-70): a
        # per-room run marks its room, a whole-house pass marks every
        # room the robot serves, so parallel calendars cannot multiply
        # passes (D-2026-59)
        if run and run.get("per_room"):
            # the order carried every batched room (D-2026-159) — they
            # were physically cleaned, one after the other
            mark = list(run.get("rooms") or [area_id])
        else:
            # the whole house was physically cleaned — every room this
            # robot serves has its day done (D-2026-146), booked or not
            mark = self._shared_rooms(cleaner, area_id)
        if run and failed:
            if stopped:
                # a hand stopped this run: the rooms the pass carried keep
                # their marks — sending the robot back out this moment
                # would fight the decision (D-2026-116)
                mark = [area_id]
            else:
                # the pass that failed cleaned nothing — the rooms it had
                # marked along the way never got their robot through, so
                # they get their marks (and their turn) back (D-2026-114);
                # the tried room alone keeps its mark, its retry is owed
                # one anyway and ignores the mark (D-2026-94). A tour room
                # the robot physically worked and settled on its way
                # (D-2026-180) keeps its day: it really was swept
                done = run.get("done") or {}
                for target, prior in (run.get("collateral") or {}).items():
                    if target in done:
                        continue
                    self._mark_day(target, prior)
                mark = [area_id]
        for target in mark:
            self._mark_day(target, now)
        if run and failed:
            if stopped:
                # seen paused by the household and then ended without a
                # clean — that is a decision, not a robot failure: no
                # automatic second chance on this booking (D-2026-116)
                self._give_up(area_id, why or "stopped by hand", keep_mark=True)
            else:
                self._attempt_failed(area_id, run.get("attempt", 1), now, why)
        elif run:
            self._clear_cycle(area_id)
            # what was honestly swept is clean now (D-2026-174): the
            # dust clock starts anew and the use it weighed is gone —
            # for every room the journey carried, not just this one.
            # A diverted run (D-2026-182) settled because the robot
            # finished the room whole and only skipped the dock.
            for target in mark:
                self.coord.settle_dirt(target, now)
        # the real world moved on (dock, manual stop): the next run must
        # not be swallowed by the issue dedup cache (D-2026-13)
        if cleaner:
            self.purge_entity_cache([cleaner])
            if diverted:
                # the robot never landed (D-2026-182) — no chore to
                # wait out, and the next order must reach it while it
                # is still on the road
                self._divert_at[cleaner] = now
            else:
                # the chore's clock runs from the landing, not from the
                # tick its patience ran out (D-2026-189): a silent robot
                # held to the end of its dock chore must not then rest
                # the whole landing rest again on top
                landed = min(now, (run or {}).get("dock_seen") or now)
                if self._cleaner_word(cleaner) is None:
                    # talking robots settle for the chore's late start,
                    # the silent one rests the floor's minutes
                    # (D-2026-127/140)
                    self._ready_at[cleaner] = landed + self._rest_for(cleaner)
                else:
                    self._settle_at[cleaner] = landed + LANDING_SETTLE

    def _attempt_failed(
        self, area_id: str, attempt: int, now: datetime, why: str = ""
    ) -> None:
        """One attempt did not clean — schedule the next or give up (D-2026-94)."""
        floor_cfg = self._floor_of(area_id)
        if attempt >= floor_cfg.attempts:
            self._give_up(
                area_id,
                why or f"no attempt got the robot cleaning (after {attempt})",
            )
            return
        bis = now + timedelta(minutes=floor_cfg.retry_min)
        self._retry_due[area_id] = bis
        self.coord.note_learned(area_id, "clean_retry_at", bis.timestamp())
        self.note(
            area_id,
            f"attempt {attempt} of {floor_cfg.attempts} failed — "
            f"retry at {bis:%H:%M} (D-2026-94)" + (f" — {why}" if why else ""),
        )
        # no message: a failed attempt is nothing the household can
        # still act on — the retry itself is what helps (D-2026-95);
        # the verdict stands in the diagnostics and on the sensors

    def _give_up(self, area_id: str, reason: str, *, keep_mark: bool = False) -> None:
        """Stop owing this booking anything (D-2026-94).

        A *booked* room keeps its day mark — its booking got the robot
        out, and the room waits for the *next* calendar event. A *hand's*
        cycle that died without a clean hands the day back (D-2026-146):
        the hand asked, not the calendar, and the room's own booking
        must still get its robot today. A hand that stopped a running
        run made a decision, and marks stand (D-2026-116) —
        ``keep_mark``.
        """
        if (
            self._retry_due.get(area_id) is None
            and not self._attempts.get(area_id)
            and area_id not in self._hand_retry
        ):
            return  # nothing pending — one verdict is enough
        hand = area_id in self._hand_retry
        self._hand_retry.discard(area_id)
        self.coord.note_learned(area_id, "clean_hand", 0.0)
        self._retry_due[area_id] = None
        self._attempts[area_id] = 0
        self.coord.note_learned(area_id, "clean_retry_at", 0.0)
        self.coord.note_learned(area_id, "clean_try", 0.0)
        if hand and not keep_mark:
            # the failed hand must not cost the room its own booking
            self._mark_day(area_id, None)
        self.note(area_id, f"giving up on this booking — {reason} (D-2026-94)")
        self._mark_unresolved(area_id)  # the sensor keeps the news (D-2026-96)

    def _mark_unresolved(self, area_id: str) -> None:
        """A booking that ended unresolved marks the room (D-2026-96)
        — silently (D-2026-95); the ``…_clean_failed`` sensor carries
        it until the room's next dispatch."""
        if area_id not in self._unresolved:
            self._unresolved.add(area_id)
            self.coord.note_learned(area_id, "clean_failed", 1.0)

    def _clear_unresolved(self, area_id: str) -> None:
        """A fresh dispatch clears the mark (D-2026-96): the room is
        being tried again, the old booking is no longer the verdict."""
        if area_id in self._unresolved:
            self._unresolved.discard(area_id)
            self.coord.note_learned(area_id, "clean_failed", 0.0)

    async def _notify_blocked(self, area_id: str) -> None:
        """Ask the household to open the way (D-2026-95/142).

        A room the robot cannot reach — door shut, passage surrounded
        — never gets driven into; it waits without burning an attempt,
        whether its booking or a hand sent it. A room whose
        ``blocked_message`` is set asks the household with exactly
        that text (``{room}`` names the room): once per waiting
        episode, not once per tick. No text, no ask — the robot then
        simply waits. The episode ends with the dispatch, an explicit
        intent or the booking; occupied rooms never ask — nobody wants
        a notification for their own presence.
        """
        if area_id in self._blocked_asks:
            return
        area = self.coord.config.areas[area_id]
        if not area.blocked_message:
            return
        self._blocked_asks.add(area_id)
        await self._announce(
            area.blocked_message.replace("{room}", self._room_name(area_id)),
            "warning",
        )

    def _end_waiting(self, area_id: str) -> None:
        """The booking ended while the robot waited outside (D-2026-95).

        No message — a booking that passed unseen is water under the
        bridge; what it never earned matters, not what it says. No
        attempt was ever spent, so no attempt cycle needs clearing:
        the day mark was never earned and the next event starts the
        room's very first attempt. A room that had actually been
        blocked marks itself failed (D-2026-96); only the episode mark
        goes away, so the *next* booking asks again when its text is
        set.
        """
        if area_id in self._blocked_asks:
            self._mark_unresolved(area_id)  # booked, blocked, undone
        self._blocked_asks.discard(area_id)

    def _clear_cycle(self, area_id: str) -> None:
        """A run that cleaned (or a hand that stopped one) resets the cycle."""
        if area_id in self._hand_retry:
            self._hand_retry.discard(area_id)
            self.coord.note_learned(area_id, "clean_hand", 0.0)
        if area_id in self._attempts or area_id in self._retry_due:
            if self._retry_due.get(area_id) is not None:
                # consumed at dispatch already — nothing to reset here
                return
            self._attempts[area_id] = 0
            self._retry_due[area_id] = None
            self.coord.note_learned(area_id, "clean_try", 0.0)
            self.coord.note_learned(area_id, "clean_retry_at", 0.0)

    # ------------------------------------------------------------ messaging
    def _room_name(self, area_id: str) -> str:
        """The room's display name — the household reads names, not ids."""
        area = ar.async_get(self.coord.hass).async_get_area(area_id)
        return (getattr(area, "name", None) or area_id) if area else area_id

    async def _announce(self, message: str, urgency: str) -> None:
        controller = self.coord._controller_for("notifications")
        if controller is None:
            return
        await controller.async_notify(message, urgency=urgency)

    def _shared_rooms(self, cleaner: str | None, area_id: str) -> list[str]:
        """All areas whose cleaner role includes this robot (D-2026-59)."""
        if not cleaner:
            return [area_id]
        return [
            target
            for target in self.coord.areas
            if cleaner in self.role(target, ROLE_CLEANER)
        ] or [area_id]

    def _last_sent_for(self, area_id: str) -> datetime | None:
        """Last finish, hydrated from the persisted learned value once."""
        mem = self._last_sent.get(area_id)
        if mem is not None:
            return mem
        epoch = self.coord.config.areas[area_id].learned.get("vacuum_end")
        if epoch:
            # local wall time: the day mark speaks the household's
            # calendar, not UTC's (which would flip it around midnight)
            mem = dt_util.as_local(dt_util.utc_from_timestamp(epoch))
            self._last_sent[area_id] = mem
        return mem

    def _mark_day(self, area_id: str, when: datetime | None) -> None:
        """Set or clear a room's day mark (D-2026-70) — both copies.

        The learned-value flush is batched (D-2026-114): what the
        scheduler must decide on *this* tick cannot wait for storage,
        and rehydrating from a stale learned value would resurrect the
        very mark the scheduler has just given back."""
        epoch = when.timestamp() if when is not None else 0.0
        self.coord.note_learned(area_id, "vacuum_end", epoch)
        self.coord.config.areas[area_id].learned["vacuum_end"] = epoch
        if when is None:
            self._last_sent.pop(area_id, None)
        else:
            self._last_sent[area_id] = when

    def _attempts_for(self, area_id: str) -> int:
        """Attempts used in this booking (D-2026-94), hydrated once."""
        if area_id not in self._attempts:
            self._attempts[area_id] = int(
                self.coord.config.areas[area_id].learned.get("clean_try") or 0
            )
        return self._attempts[area_id]

    def _retry_due_for(self, area_id: str) -> datetime | None:
        """When the next attempt is due (D-2026-94), hydrated once."""
        if area_id not in self._retry_due:
            epoch = self.coord.config.areas[area_id].learned.get("clean_retry_at")
            due = dt_util.as_local(dt_util.utc_from_timestamp(epoch)) if epoch else None
            if due is not None and dt_util.now() > due + RETRY_STALE:
                # a cycle that slept far past its due time is stale —
                # yesterday's spent attempts must not send the robot
                # out as "attempt 3 of 3" under a fresh booking
                # (D-2026-146); the cycle starts over
                due = None
                self._attempts[area_id] = 0
                self._hand_retry.discard(area_id)
                self.coord.note_learned(area_id, "clean_try", 0.0)
                self.coord.note_learned(area_id, "clean_hand", 0.0)
            self._retry_due[area_id] = due
        return self._retry_due[area_id]

    def _hand_owed(self, area_id: str) -> bool:
        """Is this room's owed retry the hand's, not a booking's
        (D-2026-146)? Hydrated from the learned store across restarts."""
        if area_id not in self._hand_retry:
            area = self.coord.config.areas.get(area_id)
            if area is not None and area.learned.get("clean_hand"):
                self._hand_retry.add(area_id)
        return area_id in self._hand_retry

    # public view for the sensors (D-2026-94)
    def last_clean_for(self, area_id: str) -> datetime | None:
        """When this room was last sent to be cleaned."""
        return self._last_sent_for(area_id)

    def next_attempt_for(self, area_id: str) -> datetime | None:
        """When the next attempt is due, while a retry is pending."""
        return self._retry_due_for(area_id)

    def is_clean_failed(self, area_id: str) -> bool:
        """The room's last booking ended unresolved (D-2026-96).

        Attempts exhausted, or the booking passed while the robot
        could not get in — the room stayed dirty and the problem
        sensor says so until the room's next dispatch. Hydrated from
        the learned store, so a restart keeps the verdict.
        """
        if area_id not in self._unresolved:
            area = self.coord.config.areas.get(area_id)
            if area is not None and area.learned.get("clean_failed"):
                self._unresolved.add(area_id)
        return area_id in self._unresolved

    # -------------------------------------------------------------- helpers
    def _foreign_cleaners(self, now: datetime) -> set[str]:
        """The cleaners that are cleaning without being started by us
        (D-2026-49).

        The robot can be sent out externally too — e.g. by the custom_map
        dashboard button or by hand. The scheduler never fights it: a run
        it did not launch is neither tracked nor stopped, it simply defers
        its own starts until the robot is back on its own. A robot the
        queue has just handed to its next order (D-2026-182) is not a
        foreign one — its old chore still speaks through the state while
        it turns toward the new room.
        """
        ours = {
            cleaner
            for area_id in self._runs
            if (cleaner := next(iter(self.role(area_id, ROLE_CLEANER)), None))
        }
        foreign: set[str] = set()
        for area_id in self.coord.areas:
            if not self.coord.config.areas[area_id].domain_enabled(self.domain):
                continue
            for cleaner in self.role(area_id, ROLE_CLEANER):
                if cleaner in ours:
                    continue
                divert = self._divert_at.get(cleaner)
                if divert is not None and now - divert <= DIVERT_WINDOW:
                    continue  # between two of our own orders (D-2026-182)
                state = self.coord.hass.states.get(cleaner)
                if state is not None and state.state == "cleaning":
                    foreign.add(cleaner)
        return foreign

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
        """The room's own night — or a neighbour's it would wake (D-2026-173).

        The vacuum is the loudest thing the house moves (D-2026-152:
        what the house does not know is loud, and unknown may not mean
        careless), so it waits for sleepers it reaches acoustically,
        not just the one in its own room. Sound goes where no measured
        door shuts it out: an unwatched passage always carries it
        (D-2026-171), a watched one carries it while its sensor does
        not report closed, and a room the graph does not map at all is
        acoustic neighbours with every other room — what a household
        has not drawn, DE must not assume to isolate.
        """
        if self.coord.areas[area_id].consideration:
            return True
        graph = self.coord.graph()
        if not any(area_id in e.between for e in graph.edges):
            return any(
                aid != area_id and rt.consideration
                for aid, rt in self.coord.areas.items()
            )
        for other in graph.reachable(area_id) - {area_id}:
            rt = self.coord.areas.get(other)
            if rt is not None and rt.consideration:
                return True
        return False

    # ----------------------------------------------------------------- area
    async def async_schedule_rooms(self, area_ids: list[str]) -> None:
        """Queue rooms for cleaning (D-2026-97) — the dashboard and
        ``schedule_clean`` path of the explicit dispatch: exactly what
        the ``an: true`` intent arms, one queue place per room in the
        order given. Whether one pass then sweeps several rooms or
        every room drives out alone is the robot's own business; the
        queue just never forgets who was named first."""
        for area_id in area_ids:
            await self._arm(area_id)

    async def async_unschedule_rooms(self, area_ids: list[str] | None = None) -> None:
        """Take rooms off the plan (D-2026-97): a named room leaves the
        hand queue, its preparation drops, and a running one is stopped
        with its robot sent home. Without *area_ids* only the runs in
        flight stop — the queue keeps its rooms and the next takes
        over as soon as the robot is back, the dashboard's abort
        button; who should no longer be planned at all, says the hand."""
        target_areas = list(self._runs) if area_ids is None else area_ids
        for target in target_areas:
            await self._stop_run(target, dt_util.now())  # leaves the queue too

    async def async_pause_rooms(self, area_ids: list[str] | None = None) -> None:
        """Pause running rooms (D-2026-97): the robot stops mid-run and
        the booking waits with it — ended by nothing, its clocks stand
        still (:meth:`_check_runs`) until it resumes. Rooms that
        merely queue are left alone; there is nothing to pause yet.
        A pause on the robot itself (app, card) holds it just the same.
        """
        for target in self._running_rooms(area_ids):
            cleaner = self._runs[target].get("cleaner")
            if cleaner:
                await self.issue("vacuum", "pause", entity_id=[cleaner])

    async def async_resume_rooms(self, area_ids: list[str] | None = None) -> None:
        """Send paused rooms on (D-2026-97): the robot continues its
        run and the run's clocks continue where they stopped. Rooms
        that are not paused right now are left alone."""
        for target in self._running_rooms(area_ids):
            cleaner = self._runs[target].get("cleaner")
            state = self.coord.hass.states.get(cleaner) if cleaner else None
            if cleaner and state is not None and state.state == "paused":
                await self.issue("vacuum", "start", entity_id=[cleaner])

    def _running_rooms(self, area_ids: list[str] | None) -> list[str]:
        """The requested rooms that actually run right now (unknown and
        merely queued rooms drop out — pause and resume speak to runs
        in flight, nothing else)."""
        wanted = list(self._runs) if area_ids is None else area_ids
        return [target for target in wanted if target in self._runs]

    async def _stop_run(self, area_id: str, now: datetime) -> None:
        """Stop the run *serving* one room, and its preparation.

        Three hands' wishes, in order (D-2026-146): a room with a run of
        its own stops it — a room that merely *waits* (queue,
        preparation) only loses that place, the driving pass belongs to
        another room and nobody aborts it here — and a room that is
        being carried by a whole-house pass with nothing else pending:
        unscheduling it is the household saying "not this room, not
        now", and the pass that occupies its robot stops with it. One
        robot is one body; the end is a hand's decision (D-2026-116),
        no retry rides.
        """
        self._preparations.pop(area_id, None)
        # the queue place goes too — but the knowledge that the room
        # only *waited* must outlive the pop: a waiting room loses
        # exactly that place and never stops a driving pass (D-2026-146)
        waiting = area_id in self._forced
        self._forced.pop(area_id, None)
        target = area_id if area_id in self._runs else None
        if target is None and not waiting:
            target = self._run_serving(area_id)
        if target is not None:
            cleaner = self._runs[target].get("cleaner")
            if cleaner:
                await self.issue("vacuum", "return_to_base", entity_id=[cleaner])
            self._end_run(
                target, now, failed=True, stopped=True, why="cancelled by hand"
            )
        self._forced_held.discard(area_id)
        self._blocked_asks.discard(area_id)  # episode over (D-2026-95)

    def _run_serving(self, area_id: str) -> str | None:
        """Which run's robot serves this room (D-2026-146): the room it
        was dispatched to, or any room a whole-house pass carries
        (D-2026-71)."""
        for target, run in self._runs.items():
            if target == area_id:
                return target
            if not run.get("per_room") and run.get("cleaner") in self.role(
                area_id, ROLE_CLEANER
            ):
                return target
        return None

    async def _arm(self, area_id: str) -> None:
        """Arm one explicit dispatch (D-2026-70): it outranks a closed
        calendar and the day mark — exactly the legacy
        ``force_cleaning`` label — resets the attempt cycle
        (D-2026-94) and queues in the order it was sent in
        (D-2026-96). It never plans the same cleaning twice (D-2026-146):
        a room whose own run is driving, or that already waits in the
        queue, is named once — naming it again changes nothing. A
        hand's wish otherwise always runs, however cleaned today.
        """
        if area_id in self._runs:
            self.note(area_id, "this room's run is already driving (D-2026-146)")
            return
        if area_id in self._forced:
            self.note(area_id, "already on the plan — waiting its turn")
            return
        self._forced[area_id] = None  # last in the queue
        self._blocked_asks.discard(area_id)  # a fresh start (D-2026-95)
        # the day mark must not resurrect from storage after a
        # restart; the room's own mark is what the robot owes
        # this dispatch (D-2026-70)
        had = self._last_sent.get(area_id)
        persisted = self.coord.config.areas[area_id].learned.get("vacuum_end")
        if had is not None or persisted:
            self._mark_day(area_id, None)  # both copies (D-2026-114)
        # no pending retry, no spent attempts — a hand-pushed
        # robot starts a clean cycle (D-2026-94)
        self._preparations.pop(area_id, None)
        if self._retry_due_for(area_id) or self._attempts_for(area_id):
            self._retry_due[area_id] = None
            self._attempts[area_id] = 0
            self.coord.note_learned(area_id, "clean_retry_at", 0.0)
            self.coord.note_learned(area_id, "clean_try", 0.0)

    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        """Rule intents: ``an: false`` stops, ``an: true`` dispatches.

        ``an: true`` is the rule way to send the robot (D-2026-70) —
        the shared machinery lives in :meth:`_arm`, the
        ``dynamic_environment.schedule_clean`` service uses it too
        (D-2026-96).
        It arms once per intent acquisition: a held intent causes one
        run, not a cleaning loop.
        """
        action = intent.action if intent is not None else {}
        if action.get("on") is False:
            await self._stop_run(view.area_id, view.now)
        elif action.get("on") is True:
            if view.area_id not in self._forced_held:
                self._forced_held.add(view.area_id)
                await self._arm(view.area_id)
        else:
            self._forced_held.discard(view.area_id)
