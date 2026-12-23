"""Heating controller — setback ladder, learned reheat, anti-thrash (plan §6).

Presets: ``comfort`` / ``eco`` / ``eco_deep`` / ``sleep`` / ``frost``.
The controller computes the target temperature per preset from the configured
deltas and drives ``climate.set_temperature`` (works across devices, unlike
device-specific preset names). ``reheat_rate`` (K/h) is learned per area from
genuine warm-up ramps and persisted through the coordinator. The reheat
baseline (D-2026-21, formerly the shipped ``reheat`` rule) lives in the
ladder: any setback preset is upgraded to comfort once presence is expected
within the lead time — the learned ramp, floored by ``reheat_lead_min``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

from ..const import (
    CLASS_TRANSIT,
    DOMAIN_HEATING,
    MODE_AWAY,
    MODE_ECO,
    MODE_HOLIDAY,
    MODE_MORNING,
    MODE_SLEEP,
    OVERHEAT_MARGIN_K,
    ROLE_DOOR_CONTACT,
    ROLE_THERMOSTATS,
    ROLE_WINDOW_CONTACT,
)
from .base import AreaView, DomainController

if TYPE_CHECKING:
    from ..rules_runtime import Intent

PRESET_FROST = "frost"
PRESET_DEEP_ECO = "eco_deep"
PRESET_ECO = "eco"
PRESET_SLEEP = "sleep"
PRESET_COMFORT = "comfort"
LADDER_ORDER = (
    PRESET_FROST,
    PRESET_DEEP_ECO,
    PRESET_ECO,
    PRESET_SLEEP,
    PRESET_COMFORT,
)

DEFAULT_REHEAT_RATE = 3.0  # K/h until the room has taught us better

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class _Ramp:
    """Tracks one warm-up ramp to learn ``reheat_rate``."""

    start_temperature: float
    start_min: float
    target: float


class HeatingController(DomainController):
    """Setback ladder + reheat scheduling with anti-thrash guards."""

    domain = DOMAIN_HEATING

    def __init__(self, coordinator) -> None:  # type: ignore[no-untyped-def]
        super().__init__(coordinator)
        self._ramps: dict[str, _Ramp] = {}
        self._change_log: dict[str, list[float]] = {}  # area → minutes of changes
        self._last_applied: dict[str, tuple[str, float]] = {}  # area → (preset, target)
        self._last_write_at: dict[str, float] = {}  # area → minutes of last write
        self._intent_sig: dict[str, tuple] = {}  # area → current intent signature
        # venting state machine (D-2026-36): area → {open: bool, since: datetime}
        self._vent_states: dict[str, dict] = {}
        # why the ladder decided as it did — for the diagnostics (D-2026-65)
        self._reason: dict[str, str] = {}

    # ------------------------------------------------------------------ tick
    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        _LOGGER.debug(
            "heat tick %s: mode=%s occupied=%s held=%s override=%s cons=%s "
            "temp=%s comfort=%s intent=%s zuletzt=%s",
            view.area_id,
            view.house_mode,
            view.occupied,
            view.held,
            view.override,
            view.consideration,
            view.temperature,
            self.coord.comfort_temp(view.area_id),
            intent.action if intent else None,
            self._last_applied.get(view.area_id),
        )
        if view.temperature is not None:
            self._learn(view)  # observation continues even while held
        # a thermostat the human touched is theirs until released (D-2026-32)
        # — even a rule intent does not reset it while it is held
        thermostats = [
            t for t in self.role(view.area_id, ROLE_THERMOSTATS) if t not in view.held
        ]
        if not self.role(view.area_id, ROLE_THERMOSTATS):
            # no heating devices here — the house has nothing to demand
            self.coord.areas[view.area_id].preset_wanted = None
            return
        if not thermostats or view.temperature is None:
            return
        if view.manual:
            # the room's own Manual, or the house's — no preset ever
            # leaves (docs/modes/manual.md: no eco setback under Manual);
            # observation above keeps running so the room is current
            # the moment Manual ends
            self.coord.areas[view.area_id].preset_wanted = None
            self.note(view.area_id, "Manual mode — thermostats idle")
            return
        if intent and "preset" in intent.action:
            if view.override:
                # a human still owns this room — remember nothing
                self.coord.areas[view.area_id].preset_wanted = None
                return
            # intents are imperative (D-2026-16): hold on the identical
            # intent, but a changed intent must punch through anti-thrash
            sig = (intent.action["preset"], tuple(thermostats))
            self.coord.areas[view.area_id].preset_wanted = intent.action["preset"]
            if self._intent_sig.get(view.area_id) == sig:
                return
            self._intent_sig[view.area_id] = sig
            self._unlock(view.area_id, thermostats)
            preset = intent.action["preset"]
            target = self._target(view, preset)
            self.note(
                view.area_id,
                f"rule preset {preset} → {target:.1f} °C",
                preset=preset,
                target=round(target, 1),
                reason="rule intent",
            )
            await self._set_preset(view.area_id, thermostats, preset, target, view)
            return
        if self._intent_sig.pop(view.area_id, None) is not None:
            # a rule intent just lapsed: the anti-thrash memory may describe
            # a state the real world left behind → re-assert (D-2026-13)
            self._unlock(view.area_id, thermostats)
        if view.override:
            self.coord.areas[view.area_id].preset_wanted = None
            self.note(view.area_id, "override window — thermostats idle")
            return  # manual operation wins during the override window
        phase = self._vent_phase(view, thermostats)
        if phase == "open":
            # vented for a while now — step back to eco regardless of the
            # ladder, but no deeper: the room must not freeze while nobody
            # is watching the window
            self.coord.areas[view.area_id].preset_wanted = PRESET_ECO
            self.note(
                view.area_id,
                "vented — eco floor",
                preset=PRESET_ECO,
                reason="window open",
            )
            if self._last_applied.get(view.area_id, (None,))[0] != PRESET_ECO:
                self._unlock(view.area_id, thermostats)
                await self._set_preset(
                    view.area_id,
                    thermostats,
                    PRESET_ECO,
                    self._target(view, PRESET_ECO),
                    view,
                )
            return
        if phase:
            # the buffer holds whatever the room is at — that is the demand
            rt = self.coord.areas[view.area_id]
            if rt.preset_wanted is None:
                rt.preset_wanted = self._last_applied.get(view.area_id, (None,))[0]
            self.note(view.area_id, f"vent buffer ({phase}) — holding")
            return  # buffer running: hold whatever the room is at
        preset = self._ladder(view)
        self.coord.areas[view.area_id].preset_wanted = preset
        target = self._target(view, preset)
        reason = self._reason.get(view.area_id, "")
        if self._blocked(view, preset, target):
            self.note(
                view.area_id,
                f"{preset} → {target:.1f} °C — blocked (anti-thrash)",
                preset=preset,
                target=round(target, 1),
                reason=reason,
            )
            return
        self.note(
            view.area_id,
            f"{preset} → {target:.1f} °C — {reason}",
            preset=preset,
            target=round(target, 1),
            reason=reason,
        )
        await self._set_preset(view.area_id, thermostats, preset, target, view)

    def _unlock(self, area_id: str, thermostats: list[str]) -> None:
        """Forget anti-thrash + dedup so the next write always goes out."""
        self._last_applied.pop(area_id, None)
        self._last_write_at.pop(area_id, None)
        self.purge_entity_cache(thermostats)

    def release_entities(
        self, entity_ids: list[str], area_id: str, quietly: bool = False
    ) -> None:
        super().release_entities(entity_ids, area_id, quietly=quietly)
        # the anti-thrash memory must not swallow the post-release write —
        # neither the preset stamp nor an applied rule intent
        self._last_write_at.pop(area_id, None)
        self._intent_sig.pop(area_id, None)
        # (D-2026-152) the preset stamp belonged here too: a valve the
        # hand turned must be rewritten even when the ladder still
        # wants the very word it applied before the hand — otherwise
        # the release re-asserts nothing and the hand's setting survives
        # the release silently. The quiet hand-back (D-2026-151) keeps
        # the stamp: its device waits for the next plan anyway
        if not quietly:
            self._last_applied.pop(area_id, None)

    # ----------------------------------------------------------- stufenleiter
    # ------------------------------------------------------------ agreement
    def held_agreements(self, view: AreaView) -> list[str]:
        """A held thermostat the ladder now wants exactly as it stands
        comes back to the house unseen (D-2026-115).

        The preset word counts as much as the number: a valve the human
        dialled to the temperature the ladder is asking for needs no
        second push. While a rule intent or a venting episode owns the
        room there is no ladder word to agree with, and the probe stays
        quiet rather than read the world through someone else's intent.
        """
        held = [t for t in self.role(view.area_id, ROLE_THERMOSTATS) if t in view.held]
        if not held or view.manual or view.override or view.temperature is None:
            return []
        if self._intent_sig.get(view.area_id) or self._vent_states.get(view.area_id):
            return []
        preset = self._ladder(view)
        target = self._target(view, preset)
        out = []
        for ent in held:
            state = self.coord.hass.states.get(ent)
            if state is None or state.state in ("unknown", "unavailable"):
                continue
            attrs = state.attributes or {}
            agree = attrs.get("preset_mode") == preset
            if not agree:
                cur = attrs.get("temperature")
                agree = (
                    isinstance(cur, (int, float))
                    and not isinstance(cur, bool)
                    and abs(float(cur) - target) <= 0.2
                )
            if agree:
                out.append(ent)
        return out

    def would_warm(self, view: AreaView) -> bool:
        """Would the ladder send heat into this room right now (D-2026-152)?

        The night-floor fetch asks the ladder without writing anything:
        only when the wanted preset's target sits above the measured
        temperature does handing a held valve back actually warm the
        room instead of merely letting it click. Like
        :meth:`held_agreements` the probe deliberately ignores the
        hold — the held valve *is* the question — and stays quiet
        while Manual, an override window, a rule intent or a venting
        episode owns the room.
        """
        if (
            not self.role(view.area_id, ROLE_THERMOSTATS)
            or view.manual
            or view.override
            or view.temperature is None
        ):
            return False
        if self._intent_sig.get(view.area_id) or self._vent_states.get(view.area_id):
            return False
        return self._target(view, self._ladder(view)) > view.temperature

    def too_warm(self, view: AreaView) -> bool:
        """Does the room sit clearly above the temperature it wants
        (D-2026-158)?

        The overheat side of the winter-sun economy: a room that has
        climbed past its ladder's target by the margin earns nothing
        more from sun coming in, and the shading path may close
        against the sun again. A room that cannot prove its own
        temperature has not overheated — there the winter sun keeps
        its claim. Like :meth:`would_warm` the probe ignores holds.
        """
        if not self.role(view.area_id, ROLE_THERMOSTATS) or view.temperature is None:
            return False
        return view.temperature >= self._target(view, self._ladder(view)) + (
            OVERHEAT_MARGIN_K
        )

    def _ladder(self, view: AreaView) -> str:
        """The plan §6 ladder, gate chain house → class → presence.

        Side effect (D-2026-65): records *why* it decided under
        ``self._reason`` so the diagnostics sensor can show the reason.
        """
        reason = self._reason
        if view.area_class == CLASS_TRANSIT:
            reason[view.area_id] = "transit room — frost floor"
            return PRESET_FROST  # non-configurable floor
        if view.house_mode == MODE_HOLIDAY:
            # Ferien (D-2026-123): declared absence, not a quick trip —
            # the deep setback comes at once, without the Away ladder's
            # graces, and nothing about the holiday teaches the house
            # anything (no reheat learning, no return rhythm)
            if view.occupied:
                reason[view.area_id] = "Holiday but occupied — comfort"
                return PRESET_COMFORT
            preset = PRESET_ECO if view.consideration else PRESET_DEEP_ECO
            reason[view.area_id] = (
                "Holiday — eco (consideration)"
                if view.consideration
                else "Holiday — deep setback"
            )
        elif view.house_mode == MODE_AWAY:
            if view.occupied:
                reason[view.area_id] = "Away flag but occupied — comfort"
                return PRESET_COMFORT  # someone is there despite the flag
            # absence ladder (D-2026-87): a quick trip leaves the
            # temperature alone, a longer one ecools, and only an
            # absence past ``eco_deep_min`` really cools the house down
            quick = view.bound("quick_trip_min")
            deep = view.bound("eco_deep_min")
            minutes_away = view.away_min if view.away_min is not None else deep
            if quick > 0 and minutes_away < quick:
                last = self._last_applied.get(view.area_id, (None,))[0]
                # "leave the temperature alone" — keep the pre-departure
                # preset; a deep one never carries over, eco is the cap
                preset = (
                    last
                    if last in (PRESET_COMFORT, PRESET_ECO, PRESET_SLEEP)
                    else PRESET_ECO
                )
                reason[view.area_id] = (
                    f"away {minutes_away:.0f} min < quick trip — holding {preset}"
                )
            elif deep > 0 and minutes_away < deep:
                preset = PRESET_ECO
                reason[view.area_id] = f"away {minutes_away:.0f} min < deep — eco"
            else:
                # deep setback, but consideration keeps the sleeping side
                # at eco
                preset = PRESET_ECO if view.consideration else PRESET_DEEP_ECO
                reason[view.area_id] = (
                    "Away — eco (consideration)"
                    if view.consideration
                    else f"Away {minutes_away:.0f} min — deep setback"
                )
        elif view.house_mode == MODE_SLEEP:
            preset = PRESET_SLEEP if not view.occupied else PRESET_ECO
            reason[view.area_id] = (
                "Sleep — night setback" if not view.occupied else "Sleep — occupied eco"
            )
        elif view.house_mode == MODE_ECO:
            if view.occupied:
                reason[view.area_id] = "Eco mode but occupied — comfort"
                return PRESET_COMFORT
            preset = PRESET_ECO
            reason[view.area_id] = "Eco mode — eco"
        elif view.mode == MODE_MORNING:
            # Morgen wants the room pleasantly warm before the day
            # starts walking (D-2026-121) — the ramp does its name
            # justice even while the bed side still reads occupied
            reason[view.area_id] = "morning — comfort"
            return PRESET_COMFORT
        elif view.wake_held and not view.occupied:
            # D-2026-61: the night is not over while the bedroom wake-up
            # gate holds — the setback stays even though the house mode
            # already moved on; waking up counts as coming home, and the
            # reheat below preheats towards the window's end
            preset = PRESET_SLEEP
            reason[view.area_id] = "wake-up gate holds — night setback stays"
        elif view.occupied:  # Auto: presence refinement
            reason[view.area_id] = "occupied — comfort"
            return PRESET_COMFORT
        else:
            # empty longer than eco_verzug → eco
            empty_min = self.coord.empty_minutes(view.area_id)
            if empty_min is not None and empty_min >= view.bound("eco_delay_min"):
                preset = PRESET_ECO
                reason[view.area_id] = f"empty {empty_min:.0f} min ≥ delay — eco"
            elif self._last_applied.get(view.area_id, (None,))[0] in (
                PRESET_ECO,
                PRESET_DEEP_ECO,
                PRESET_SLEEP,
            ):
                preset = self._last_applied[view.area_id][0]  # hold during kurz_weg
                reason[view.area_id] = f"brief absence — holding {preset}"
            else:
                reason[view.area_id] = "brief absence — comfort"
                return PRESET_COMFORT
        # Reheat baseline (D-2026-21, used to ship as the ``reheat`` rule):
        # presence expected within the lead time → preheat. The lead time is
        # the learned ramp (§6, §13) floored by ``reheat_lead_min``. Manual
        # rules every preheat out too — the tick gate already stands down.
        if not view.manual and self._return_expected(view, preset):
            reason[view.area_id] = f"reheat — presence expected (from {preset})"
            return PRESET_COMFORT
        return preset

    def _return_expected(self, view: AreaView, preset: str) -> bool:
        """Presence is due before the setback could be warmed back in time."""
        if view.away_in_min is None:
            return False
        lead = max(view.bound("reheat_lead_min"), self._lead_time(view, preset))
        return view.away_in_min <= lead

    def _delta(self, view: AreaView, preset: str) -> float:
        return {
            PRESET_COMFORT: 0.0,
            PRESET_ECO: view.bound("eco_delta"),
            PRESET_SLEEP: view.bound("sleep_delta"),
            PRESET_DEEP_ECO: view.bound("eco_deep_delta"),
            PRESET_FROST: 0.0,  # absolute floor instead of a delta
        }[preset]

    def _comfort(self, view: AreaView) -> float:
        """Comfort setpoint: explicit bound wins, else the learned one.

        ``comfort_temp`` doubles as the top of the heating ladder — the
        temperature the automation will not heat past (D-2026-33).
        """
        area = self.coord.config.areas[view.area_id]
        if area.has_bound("comfort_temp"):
            return area.bound("comfort_temp")
        return self.coord.comfort_temp(view.area_id) or view.bound("comfort_temp")

    def _target(self, view: AreaView, preset: str) -> float:
        if preset == PRESET_FROST:
            return view.bound("frost_min")
        comfort = self._comfort(view)
        delta = self._delta(view, preset)
        if preset == PRESET_ECO and view.consideration:
            delta -= view.bound("consideration_delta")  # eco + consideration_delta
        return round(comfort - delta, 1)

    def _lead_time(self, view: AreaView, preset: str) -> float:
        """Reheat lead time in minutes (plan §6 formula)."""
        comfort = self._comfort(view)
        ist = view.temperature if view.temperature is not None else comfort
        rate = view.reheat_rate or DEFAULT_REHEAT_RATE
        delta_k = max(comfort - ist - self._delta(view, PRESET_COMFORT), 0.0)
        return delta_k / max(rate, 0.1) * 60 + view.bound("resume_buffer_min")

    # ------------------------------------------------------------ anti-thrash
    def _blocked(self, view: AreaView, preset: str, target: float) -> bool:
        now_min = _minutes(view)
        previous = self._last_applied.get(view.area_id)
        if previous and previous[0] == preset:
            return True
        if previous:
            # hysterese: refuse shallow flaps across the same boundary
            if abs(previous[1] - target) < view.bound("setback_hysteresis_k") * 0.5:
                return True
            last_write = self._last_write_at.get(view.area_id)
            if last_write is not None and now_min - last_write < view.bound(
                "preset_hold_min"
            ):
                return True
            changes = self._change_log.setdefault(view.area_id, [])
            changes[:] = [m for m in changes if now_min - m < 24 * 60]
            if len(changes) >= int(view.bound("max_changes_per_day")):
                return True
        return False

    # --------------------------------------------------------------- actuate
    async def _set_preset(
        self,
        area_id: str,
        thermostats: list[str],
        preset: str,
        target: float,
        view: AreaView,
    ) -> None:
        now_min = _minutes(view)
        sent = await self.issue(
            "climate",
            "set_temperature",
            entity_id=thermostats,
            temperature=target,
        )
        if not sent:
            return  # thermostat gone — nothing was applied, retry next tick
        self._last_applied[area_id] = (preset, target)
        self._last_write_at[area_id] = now_min
        self._change_log.setdefault(area_id, []).append(now_min)

    # ---------------------------------------------------------------- lernen
    def _learn(self, view: AreaView) -> None:
        """Learn reheat_rate from genuine eco→comfort ramps.

        Ramps are discarded when the sample is tainted — an open window
        contact or a human override during the warm-up (plan §13 point 3).
        """
        area_id = view.area_id
        if view.temperature is None:
            return
        preset, target = self._last_applied.get(area_id, (None, None))
        ramp = self._ramps.get(area_id)
        if ramp is not None and self._soiled(view):
            self._ramps.pop(area_id, None)  # not a usable sample
            return
        if preset == PRESET_COMFORT and target:
            if ramp is None and view.temperature < target - 1.0:
                if self._soiled(view):
                    return
                self._ramps[area_id] = _Ramp(
                    start_temperature=view.temperature,
                    start_min=_minutes(view),
                    target=target,
                )
            elif ramp is not None and view.temperature >= ramp.target - 0.3:
                duration_h = (_minutes(view) - ramp.start_min) / 60
                delta = view.temperature - ramp.start_temperature
                if duration_h > 0.05 and delta >= 1.0:
                    rate = round(delta / duration_h, 2)
                    if 0.2 <= rate <= 20:  # plausibility gate (plan open point 3)
                        self.coord.note_learned(area_id, "reheat_rate", rate)
                self._ramps.pop(area_id, None)
        elif ramp is not None and view.temperature < ramp.start_temperature:
            self._ramps.pop(area_id, None)  # ramp abandoned

    def _vent_phase(self, view: AreaView, thermostats: list[str]) -> str | None:
        """Venting state machine (D-2026-36).

        ``None`` — normal operation (no contacts, or the window has been
        closed and the resume buffer elapsed: anti-thrash is cleared so the
        ladder re-asserts immediately); ``"wait"`` — open but inside the
        open buffer; ``"open"`` — vented long enough for the eco step-back;
        ``"closing"`` — just closed, the setback holds during the resume
        buffer. Areas without window contacts always get ``None``.
        """
        # per-opening assignments first — when shading is off the heating
        # is the only editor surface for them (D-2026-45)
        contacts = [
            *(
                w.contact
                for w in self.coord.config.areas[view.area_id].windows
                if w.contact
            ),
            *self.role(view.area_id, ROLE_WINDOW_CONTACT),
            *self.role(view.area_id, ROLE_DOOR_CONTACT),
        ]
        area_id = view.area_id
        if not contacts or view.now is None:
            self._vent_states.pop(area_id, None)
            return None
        states = self.coord.hass.states
        window_open = any(
            (st := states.get(entity)) is not None and st.state == "on"
            for entity in contacts
        )
        st = self._vent_states.get(area_id)
        if window_open:
            if st is None or not st["open"]:
                st = self._vent_states[area_id] = {"open": True, "since": view.now}
            if (view.now - st["since"]) >= timedelta(
                minutes=view.bound("window_open_wait_min")
            ):
                return "open"
            return "wait"
        if st is None:
            return None  # never vented since boot — nothing to resume
        if st["open"]:
            st.update(open=False, since=view.now)
        if (view.now - st["since"]) >= timedelta(
            minutes=view.bound("window_resume_wait_min")
        ):
            self._vent_states.pop(area_id, None)
            # the setback may be minutes old — let the ladder re-assert now
            self._unlock(area_id, thermostats)
            return None
        return "closing"

    def _soiled(self, view: AreaView) -> bool:
        """True while a window is vented or a human holds the room."""
        if view.override:
            return True
        states = self.coord.hass.states
        for entity_id in self.role(view.area_id, ROLE_WINDOW_CONTACT):
            state = states.get(entity_id)
            if state is not None and state.state == "on":
                return True
        return False


def _minutes(view: AreaView) -> float:
    now = view.now
    return now.hour * 60 + now.minute if now else 0.0
