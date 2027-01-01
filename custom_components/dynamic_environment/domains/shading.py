"""Shading controller — rule intents plus config-driven auto shading (§5, D-2026-20).

Positions use Home Assistant semantics: 0 = fully open, 100 = fully closed.
Rule intents win while they are active and move the ``blinds`` role covers.
When no intent owns the area, the *windows* configured for it shade
themselves from the sun: a window engages when the sun actually hits its
glass (its azimuth sector, positive elevation) AND the weather positively
reports sun (D-2026-50 — unknown or missing weather never shades), and
the closing scales with room brightness between ``shade_lux_min`` (no
shading needed → open) and ``shade_lux_max`` (full target). The window's
``pos_min``..``pos_max`` are hard travel limits: every position this
integration commands — sun, night rest, vent pin, rules, releases — is
clamped into them (D-2026-84). Without an illuminance sensor only a
plain ``sunny`` sky may shade on the sun alone — "partlycloudy" is not
evidence of need when nothing measures the room — and then at half
demand, so an unmeasured room is shaded moderately, never fully closed
(D-2026-54). A room may lift that hedge (D-2026-160):
``shade_partlycloudy`` lets a hedged sky bear witness too, at the same
hedged strength. Blinds-role covers get
the config-driven *night rest* (D-2026-21): closed while the room's
night condition holds unless ``night_blind_position`` is 0. The room
picks that rhythm itself — down at dusk, dark or the global night rest,
up at dawn, morning light or the night rest's end (D-2026-89) — and
every opening either follows it or sets its own triggers (D-2026-60).
While the house's night rest is open a *bedroom* stays night
(D-2026-185): no trigger of its own — dawn, morning light, a fixed
hour — opens anything until the window itself has run out. That
darkness binds the bedrooms alone: rooms nobody sleeps in keep their
own rhythm and may rise through the night rest.
The morning opening waits in every room — bedrooms included, no
exceptions (D-2026-47) — while someone in it is still asleep: blinds
that are down stay down. While a
window contact is open every shade cover pins to ``vent_position``
(per-opening override included, D-2026-88)
instead of fighting the ventilation, and an open
door contact pins them fully open — the automation never traps anyone
(D-2026-37). Other guards: never in a manual override or under
``Manual`` — the room's own or the house's, never re-send an unchanged
position, and never chase the readings:
the sun path moves with dead band, boot respect and a weather-settle so
blinds stop jerking up and down between two commands (D-2026-58).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from ..const import (
    DOMAIN_HEATING,
    DOMAIN_SHADING,
    GLARE_MAX_ELEVATION,
    HEAT_SEASON_OUTDOOR_C,
    MODE_ACTIVE,
    MODE_FILM,
    MODE_MORNING,
    ROLE_BLINDS,
    ROLE_DOOR_CONTACT,
    ROLE_WINDOW_CONTACT,
    WINTER_SHADE_FACTOR,
)
from ..engine.timeutil import in_window, minutes_of
from ..models import cover_counts_from_open
from .base import AreaView, DomainController, HouseView

if TYPE_CHECKING:
    from ..models import WindowConfig
    from ..rules_runtime import Intent

RETURN_POSITION = {"open": 0, "closed": 100}

#: below this the sun only grazes the glass — not worth moving anything
SUN_MIN_ELEVATION = 2.0
#: anti-thrash for the sun path (D-2026-58): the shade target must not
#: chase every lux wiggle or cloud flicker — corrections inside the dead
#: band are absorbed, and a weather-caused release only opens a cover once
#: the sun has positively stayed away for a while. A geometric release
#: (the sun genuinely left the window's sector) is deterministic and opens
#: immediately. Manual, vent, release and night-rest commands bypass this.
SHADE_DEADBAND = 10  # percent points a re-target must clear to move
SHADE_OPEN_SETTLE = timedelta(minutes=15)  # sunless must persist before opening
#: the direct-sun line for a facade sensor (D-2026-163): a vertical wall
#: in direct sun reads far above this even at low elevation, an overcast
#: day stays below it at noon — the mid-point is deliberately generous,
#: the sensor only ever has to answer "sun on this wall, yes or no"
SUN_SENSOR_DIRECT_LUX = 10000.0
#: cover states that mean "a commanded move is still running"
COVER_MOVING = ("opening", "closing")
#: night rest (D-2026-21): blinds close once the sun sinks below …
#: D-2026-91: "when dark" is the *start* of true darkness — the moment
#: the last light of civil twilight fades, i.e. the sun a full 6° down.
NIGHT_CLOSE_ELEVATION = -6.0
#: … non-bedroom rooms already close at civil twilight (D-2026-38) …
NIGHT_DUSK_ELEVATION = -1.0
#: … and stay closed until the sun rises back to this in the morning.
#: "At dawn" means the *start* of dawn (D-2026-91): the first grey
#: light is the sun at -6°, the mirror of the dark line — the sun's
#: direction decides which of the two a given crossing means (a
#: climbing sun opens, a sinking one closes), so a room mixing dusk-
#: close with dawn-open lifts at first light instead of waiting for
#: the evening's dusk line to clear — the lesson of one December
#: morning report (D-2026-72 had already moved this off +2°).
NIGHT_OPEN_ELEVATION = -6.0
#: "in the morning light" opens even later than dawn (D-2026-60)
NIGHT_MORNING_ELEVATION = 6.0
#: weather states that put real sun on a facade
SUNNY_STATES = frozenset({"sunny", "partlycloudy"})
#: no illuminance sensor in the room → only this exact sky may shade on
#: the sun alone (D-2026-50: never shade on missing or hedged evidence),
#: and then only at half demand — an unmeasured room gets moderate
#: shading, never the full closing (D-2026-54)
NO_LUX_SKY = "sunny"
NO_LUX_FACTOR = 0.5


def _time_state(start: str, end: str, now_min: int) -> bool | None:
    """Where *now* sits inside a time pair (D-2026-64/92).

    ``True`` inside, ``False`` outside, ``None`` for a zero-width pair.
    ``in_window`` reads ``start == end`` as *all day* — right for mode
    profiles, fatal for a blackout schedule: a half-filled pair would
    then close the cover every hour of the day. A zero-width pair
    therefore never fires at all — neither down nor up — and the
    opening simply behaves as if on its other trigger.
    """
    if start == end:
        return None
    return in_window(now_min, start, end)


def _schedule_window(window: WindowConfig, now_min: int) -> bool | None:
    """The ``time`` blackout state of an opening (D-2026-64)."""
    return _time_state(window.down_time, window.up_time, now_min)


def _area_time_window(area, now_min: int) -> bool | None:
    """The room rhythm's own night hours (D-2026-92) — same zero-width
    guard as an opening's pair."""
    return _time_state(area.night_down_time, area.night_up_time, now_min)


@dataclass(slots=True)
class _ShadeMove:
    """Anti-thrash memory for one sun-driven cover (D-2026-58).

    ``target`` is the last position the sun path asked for (None until the
    first real command), ``dark_since`` when a weather-only denial of the
    sun started for this cover.
    """

    target: int | None = None
    dark_since: datetime | None = None
    #: a manual hold just released — the next computed position is
    #: asserted even when it only holds, opening included (D-2026-32
    #: lifecycle, D-2026-82); a blackout-owned cover never gets it
    assert_next: bool = False


class ShadingController(DomainController):
    """Position actuator: intent path first, sun-driven window path second."""

    domain = DOMAIN_SHADING

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._house: HouseView | None = None
        # venting state (D-2026-37): area → set of pinned covers
        self._vent: dict[str, list[str]] = {}
        # sun-path anti-thrash memory (D-2026-58): cover → _ShadeMove
        self._shade: dict[str, _ShadeMove] = {}
        # the sun's trend (D-2026-91): last notable elevation + whether
        # it is climbing — the night rhythm's direction of decision
        self._prev_elev: float | None = None
        self._rising: bool = False
        # one re-assert round after an editor save (D-2026-99): the
        # blackout re-travels latched *closes* this tick only — latched
        # opens never re-travel (D-2026-162)
        self._reassert_once = False
        #: rooms currently living their film (D-2026-123) — the covers
        #: lie dark until the mode ends
        self._film: dict[str, bool] = {}

    def _film_covers(self, view: AreaView) -> list[str]:
        """Every cover the room owns — blinds role and window covers."""
        area = self.coord.config.areas[view.area_id]
        return sorted(
            set(self.role(view.area_id, ROLE_BLINDS))
            | {
                w.cover
                for w in area.all_windows()
                if w.cover is not None and area.participates(w.cover)
            }
        )

    def reassert(self) -> None:
        super().reassert()
        for mem in self._shade.values():
            mem.assert_next = True
        self._reassert_once = True

    def tick_finished(self) -> None:
        self._reassert_once = False

    def _sun_rising(self, house: HouseView) -> bool:
        """Is the sun climbing? (D-2026-91, boot question fixed D-2026-106)

        The night rhythm reads elevation *pairs* (close at dusk, open
        at dawn) — without a direction the lines collide at every
        twilight. A trend of 0.03° filters the sun entity's jitter.

        The first reading after boot must not merely compare the next
        rising and setting instants: after sunset the next sunrise
        still lies before the next sunset, so that comparison called
        the entire night "climbing" — a reload at nightfall (an update,
        an editor save, whose re-assert D-2026-99 arms) then reopened
        freshly latched blackouts until the real trend corrected it
        minutes later. The sun turns at *solar* midnight and *solar*
        noon, not at the horizon: it climbs from midnight to noon and
        rests from noon to midnight. Which half of that arc now is
        follows from the imminent event (a setting due first means the
        sun is up), and the turn lies at the midpoint of the two
        events bracketing the current half — the older of the pair
        lying a day back. A morning boot still opens at once; an
        evening or night boot now holds, as it always should have.
        """
        elev = house.elevation
        if elev is None:
            return False
        if self._prev_elev is None:
            self._prev_elev = elev
            now = house.now
            sun = self.coord.hass.states.get("sun.sun")
            attrs = getattr(sun, "attributes", None) or {}
            rising, setting = attrs.get("next_rising"), attrs.get("next_setting")
            try:
                rise_at = datetime.fromisoformat(str(rising))
                set_at = datetime.fromisoformat(str(setting))
            except (TypeError, ValueError):  # a sun entity that speaks its own format
                self._rising = False
            else:
                if now is None:
                    self._rising = False
                elif set_at < rise_at:
                    # the sun sets next — day; the turn behind was solar
                    # noon, midway between this morning's rising (the
                    # next one's, a day back) and this evening's setting
                    morning = rise_at - timedelta(days=1)
                    self._rising = now < morning + (set_at - morning) / 2
                else:
                    # the sun rises next — night; the turn behind was
                    # solar midnight, between today's setting (the next
                    # one's, a day back) and tomorrow morning's rising
                    evening = set_at - timedelta(days=1)
                    self._rising = now > evening + (rise_at - evening) / 2
            return self._rising
        if abs(elev - self._prev_elev) >= 0.03:
            self._rising = elev > self._prev_elev
            self._prev_elev = elev
        return self._rising

    async def house_tick(self, view: HouseView, intent: Intent | None) -> None:
        # stash for the per-area auto pass; ``tick`` runs after this in
        # every dispatch (see coordinator._dispatch)
        self._house = view

    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        if view.held:
            self.note(
                view.area_id,
                "held by hand — awaiting release",
                held=sorted(view.held),
            )
        if await self._vent_guard(view):
            return  # venting owns the covers until the contacts close
        if view.manual:
            # the room's own Manual, or the house's — the blackout and
            # the sun path keep their hands off (docs/modes/manual.md)
            self.note(view.area_id, "Manual mode — shading idle")
            return
        if intent is not None:
            # manual holds win even over rules (D-2026-32) — a device the
            # human touched stays theirs until release or an empty room
            covers = [
                c for c in self.role(view.area_id, ROLE_BLINDS) if c not in view.held
            ]
            if not covers:
                return
            self.forget(view.area_id, "nacht")  # rule owns the blinds now
            if "position" in intent.action:
                position = int(intent.action["position"])
                self.note(view.area_id, f"rule → position {position}")
                await self._positions(covers, position)
            else:
                self.note(view.area_id, "rule active (no position)")
            return
        if view.mode == MODE_FILM:
            # Kino wills the room dark (D-2026-123): while the mode
            # holds, the room's covers go down and neither the night
            # rhythm nor the sun paths get a word — held covers keep
            # their claim and the vent guard above outranks everything.
            # _positions respects the world already lying there, so
            # re-asking each tick is silence, not travel.
            self._film[view.area_id] = True
            covers = [
                c
                for c in self._film_covers(view)
                if c not in view.held and not self._blackout_owns(view, c)
            ]
            if covers:
                # fully shut (D-2026-84 clamps)
                await self._positions(covers, 100)
            self.note(view.area_id, "film — the room stays dark")
            return
        if self._film.pop(view.area_id, False):
            # the film ended — the covers go back to the house's
            # rhythm, opening included (the give-back of D-2026-82)
            for cover in self._film_covers(view):
                self._shade.setdefault(cover, _ShadeMove()).assert_next = True
        await self._night_rest(view)
        if view.mode in (MODE_ACTIVE, MODE_MORNING):
            # Aktiv and Morgen keep the blinds where they are (D-2026-121):
            # the bright plateau and the morning ramp do not want the
            # sun's closing hand — the night rhythm keeps its say, and so
            # does the vent guard above
            self.note(view.area_id, "sun shading silenced by mode")
            return
        await self._auto_shade(view)  # after the blackout so a dusk tick
        # never closes and re-opens the same cover in one pass (D-2026-58)

    async def release(self, view: AreaView, token: str) -> None:
        position = RETURN_POSITION.get(token)
        if position is None:
            return
        # the real world moved (release says so) — the dedup cache must
        # not swallow the forced re-send, and neither may the anti-thrash
        # memory (D-2026-58)
        covers = self.role(view.area_id, ROLE_BLINDS)
        self.purge_entity_cache(covers)
        for cover in covers:
            self._shade.pop(cover, None)
        await self._positions(covers, position)

    def release_entities(
        self, entity_ids: list[str], area_id: str, quietly: bool = False
    ) -> None:
        """Devices came back from a manual hold (D-2026-32, D-2026-81/82).

        Giving a device back means *back into the automatic flow*
        (D-2026-82): the house re-asserts its currently computed target
        — opening included, because a cover with no demand has open as
        its baseline and the human's leftover position does not survive
        the release. One exception: a blackout still owning the cover
        re-arms its latch instead, so the blackout — not the sun path —
        takes the device back: the down trigger that is still true
        closes it again on the next schedule/baseline pass (D-2026-81).

        A *quiet* hand-back (D-2026-151) is the calm release's version:
        the device goes back exactly where the hand left it, armed with
        nothing. A re-assert would be the release's own travel — the
        very lone errand through the sleeping house the wait existed to
        prevent — and against a closing ceiling it even reads as an
        opening. The next plan moves the device, the hand-back never.
        """
        super().release_entities(entity_ids, area_id, quietly=quietly)
        if quietly:
            for cover in entity_ids:
                self._shade.pop(cover, None)  # forget the dedup, arm nothing
            return
        blinds = set(self.role(area_id, ROLE_BLINDS))
        for cover in entity_ids:
            if self.remember(area_id, f"nacht:{cover}") is True or (
                cover in blinds and self.remember(area_id, "nacht") is True
            ):
                # the dark still owns this cover — re-arm the latch so
                # the blackout, not the sun path, takes the device back
                self.forget(area_id, f"nacht:{cover}")
                if cover in blinds:
                    self.forget(area_id, "nacht")
                self._shade.pop(cover, None)
                continue
            mem = self._shade.get(cover)
            if mem is None:
                mem = self._shade[cover] = _ShadeMove()
            mem.assert_next = True

    # ------------------------------------------------- the night's completing hand
    def hand_down(self, old_state: Any, new_state: Any) -> bool:
        """Did this cover's own reports move it *toward closed*?

        A hand on a cover arrives as the cover's own state change, and
        whether it closed the cover depends on how the device counts
        (D-2026-66) — the same table every command is addressed in.
        Where positions speak they decide; while a cover is still
        travelling its direction word does. Nothing to compare, nothing
        seen: that hand is no one's direction, and the night will not
        act in its name (D-2026-157).
        """
        if old_state is None or new_state is None:
            return False
        from_open = self._counts_from_open(new_state.entity_id)
        old_p = (getattr(old_state, "attributes", None) or {}).get("current_position")
        new_p = (getattr(new_state, "attributes", None) or {}).get("current_position")

        def reported(value: Any) -> bool:
            return isinstance(value, (int, float)) and not isinstance(value, bool)

        if reported(old_p) and reported(new_p) and new_p != old_p:
            # the number is the travel: it decides in the device's
            # own counting direction
            return new_p > old_p if from_open else new_p < old_p
        # equal numbers (or none): the direction word is the travel —
        # a cover reporting *closing* under a hand was closed by it
        return new_state.state == "closing"

    def night_pulls(self, view: AreaView, entity_id: str) -> bool:
        """May the night complete a downward hand on this cover (D-2026-157)?

        The question is the night's own, asked with the night's own
        oracle: the room's rhythm must currently *want closed* (the same
        verdict the blackout pass and the agreement probe share,
        D-2026-115), the cover must stand more open than that closing
        position — so the completion can only travel down, never open
        a thing — and no vent may own the cover (D-2026-37: over an
        open window no blind falls). A cover that reports no position
        is not moved on a guess: unknown may not mean careless.
        """
        house = self._house
        if house is None or house.elevation is None or view.manual or view.override:
            return False
        if self._vent.get(view.area_id):
            return False
        if entity_id not in self.role(view.area_id, ROLE_BLINDS):
            return False
        target = self._hard_limit(entity_id, int(view.bound("night_blind_position")))
        if target <= 0:
            return False  # blackout disabled — the night wants nothing
        want, _ = self._night_decision(view, house)
        if want is not True:
            return False
        state = self.coord.hass.states.get(entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            return False
        pos = (getattr(state, "attributes", None) or {}).get("current_position")
        if not isinstance(pos, (int, float)) or isinstance(pos, bool):
            return False
        closing = pos if self._counts_from_open(entity_id) else 100 - pos
        return closing < target

    # ------------------------------------------------------------ agreement
    def held_agreements(self, view: AreaView) -> list[str]:
        """Held covers the house currently wants exactly as they stand go
        back unseen (D-2026-115).

        The wish is the ordinary one, night outranking the sun
        (D-2026-81): the room's rhythm over its blinds, each opening's
        own trigger over its cover, the sun demand for everything else —
        and where a rhythm has no word, a latch still owns what it
        claimed. While the room vents there is no fair comparison — the
        house speaks through vent pins that deliberately *ignore* held
        covers — so the probe keeps quiet until the contacts close.
        """
        if view.manual or view.override or self._vent.get(view.area_id):
            return []
        area = self.coord.config.areas[view.area_id]
        candidates = set(self.role(view.area_id, ROLE_BLINDS)) | {
            w.cover
            for w in area.all_windows()
            if w.cover is not None and area.participates(w.cover)
        }
        held = [c for c in sorted(candidates) if c in view.held]
        if not held:
            return []
        house = self._house
        if house is None:
            return []
        want: dict[str, int] = {}
        if (
            house.azimuth is not None
            and area.windows
            and view.mode not in (MODE_ACTIVE, MODE_MORNING)
        ):
            for cover, (value, _hit, _geo) in self._sun_targets(view, house).items():
                want[cover] = value
        position = int(view.bound("night_blind_position"))
        if position > 0 and house.elevation is not None and house.now is not None:
            blinds = set(self.role(view.area_id, ROLE_BLINDS))
            verdict, _why = self._night_decision(view, house)
            if verdict is None and self.remember(view.area_id, "nacht") is True:
                verdict = True  # the dark still owns these covers
            if verdict is not None:
                for cover in blinds:
                    want[cover] = position if verdict else 0
            # every other opening's own rhythm (D-2026-60/89): its word
            # steers its cover the same way the room's steers the blinds
            now_min = minutes_of(house.now)
            rising = self._sun_rising(house)
            for window in area.all_windows():
                cover = window.cover
                if (
                    cover is None
                    or not window.night
                    or not area.participates(cover)
                    or cover in blinds
                ):
                    continue
                down = self._down_now(view, window, house, now_min)
                up = self._up_now(view, window, house, now_min)
                if self._rest_holds_bedroom(view, house):
                    # D-2026-185: the night rest is the bedroom's wish
                    opener: bool | None = True
                elif down and not (up and rising):
                    opener = True
                elif up and not view.wake_held:
                    opener = False
                elif self.remember(view.area_id, f"nacht:{cover}") is True:
                    opener = True  # this opening's own latch holds it down
                else:
                    continue
                want[cover] = position if opener else 0
        out = []
        for cover in held:
            if cover not in want:
                continue
            limited = self._hard_limit(cover, want[cover])
            device = limited if self._counts_from_open(cover) else 100 - limited
            if self._at_target(cover, device):
                out.append(cover)
        return out

    # ------------------------------------------------------------ auto path
    def _sun_is_money(self, view: AreaView, house: HouseView) -> bool:
        """Does the sun earn more as heat than as shade right now
        (D-2026-158)?

        Three facts decide. The room heats itself — a room without
        the heating domain wants no heat and shades as ever. The
        outdoor temperature says heating season — the weather entity
        is the season sensor, and a house without one knows no winter
        and shades as today. And the room itself has not overheated:
        the heating ladder knows its target, and a room that has
        climbed past the margin needs no free heat — that is the
        summer path returning inside a winter day.
        """
        area = self.coord.config.areas[view.area_id]
        if not area.domain_enabled(DOMAIN_HEATING):
            return False
        if (
            house.outdoor_temperature is None
            or house.outdoor_temperature >= HEAT_SEASON_OUTDOOR_C
        ):
            return False
        heating = self.coord._controller_for(DOMAIN_HEATING)
        return not (heating is not None and heating.too_warm(view))

    def _sun_targets(
        self, view: AreaView, house: HouseView
    ) -> dict[str, tuple[int, bool, bool]]:
        """The sun path's pure closing demand — computed over every
        window, held covers included (D-2026-115: the house's wish does
        not stop existing because a hand is answering it).

        The winter economy (D-2026-158, softened by D-2026-161) rides
        along: where the room wants the sun as heat, every hit's demand
        stands attenuated to half — the flags keep reporting the sun
        honestly and a winter noon still earns a softened shade —
        unless the low sun blinds an occupied room (the sector the sun
        hits is the sector that blinds) or the room has overheated,
        which both shade at full summer demand.

        cover → (most-closed wanted position, sun hits, could hit
        weather-permitting, was sunlit via any window).
        """
        area = self.coord.config.areas[view.area_id]
        factor = self._brightness_factor(view, house)
        # the winter economy (D-2026-158): where the room wants the sun
        # as heat, the sun path stands down — unless the low sun blinds
        # a person or the room has simply overheated
        winter = self._sun_is_money(view, house)
        glare = (
            view.occupied
            and house.elevation is not None
            and house.elevation <= GLARE_MAX_ELEVATION
        )
        targets: dict[str, tuple[int, bool, bool]] = {}
        for window in area.all_windows():
            if window.cover is None:
                continue  # contact-only opening, nothing to move (D-2026-45)
            if not area.participates(window.cover):
                continue  # global exception (D-2026-26)
            if not window.shading:
                continue  # this opening opted out of sun shading (D-2026-51)
            geo = self._sun_in_band(window, house)
            measured = self._facade_sun(window) if geo else None
            hit = (
                measured
                if measured is not None
                else geo and house.weather_state in SUNNY_STATES
            )
            if hit:
                base = (
                    window.position
                    if window.position is not None
                    else view.bound("shade_position")
                )
                # a measured direct hit is full witness (D-2026-163):
                # neither the sky's hedge nor the room's dimmer caps it
                # — the room darkens *because* the blind lowered, and a
                # witness that fades with what it justifies is no witness
                depth = 1.0 if measured else factor
                value = max(
                    window.pos_min, min(float(round(depth * base)), window.pos_max)
                )
                value = int(value)
                if winter and not glare:
                    # the sun is heating this room (D-2026-161): the
                    # demand does not go silent, it stands attenuated —
                    # a winter noon still earns a softened shade, only
                    # half as eager as the summer one
                    value = round(value * WINTER_SHADE_FACTOR)
            else:
                value = 0
            # one cover behind several windows → the most closed wins
            wanted, had_hit, had_geo = targets.get(window.cover, (0, False, False))
            targets[window.cover] = (
                max(wanted, value),
                had_hit or hit,
                had_geo or geo,
            )
        return targets

    async def _auto_shade(self, view: AreaView) -> None:
        area = self.coord.config.areas[view.area_id]
        house = self._house
        if not area.windows or house is None or house.azimuth is None:
            return
        if view.override or view.manual:
            return  # the tick gate already stands down; this guards direct calls
        factor = self._brightness_factor(view, house)
        targets = self._sun_targets(view, house)
        self.note(
            view.area_id,
            f"sun: closing demand {factor:.2f} (sky {house.weather_state})"
            + (
                " — winter: shade softened for the heat"
                if self._sun_is_money(view, house)
                else ""
            ),
            sun={
                cover: {"want": value, "hit": hit, "geo": geo}
                for cover, (value, hit, geo) in targets.items()
            },
        )
        for cover, (value, hit, geo) in sorted(targets.items()):
            if cover in view.held:
                continue  # a human moved this cover — until release (D-2026-32)
            await self._shade_move(cover, value, hit, geo, view, house)

    async def _shade_move(
        self,
        cover: str,
        value: int,
        hit: bool,
        geo: bool,
        view: AreaView,
        house: HouseView,
    ) -> None:
        """Anti-thrash gate for one sun-path move (D-2026-58).

        The user complaint this answers: blinds jerked up and down — close,
        open, close — because every lux wiggle and cloud minute produced a
        fresh command, and because the sun path kept issuing "open" for a
        cover the night rest had just closed. The rules:

        The rules (D-2026-58, D-2026-81/82):

        - While a blackout owns this cover, the sun path never moves it —
          darkness outranks the sun, whatever its own memory says. This
          is what makes a release into darkness close the cover again
          instead of opening it (D-2026-81).
        - Otherwise the computed target is the target: a release re-
          asserts it, opening included (D-2026-82) — a cover with no
          demand belongs fully open, and giving a device back means
          returning to the house's rhythm, not parking it where the
          human left it.
        - Without an assertion the sun path only ever releases what it
          closed itself — the first observation after boot commands
          nothing, and a position no demand moved stays untouched (same
          respect as the night rest has always had).
        - A cover still moving from the last command is left alone.
        - Re-targets inside the dead band never move hardware.
        - A *weather*-caused release (the sky only temporarily denies the
          sun although the geometry fits) must persist for
          ``SHADE_OPEN_SETTLE`` before opening — a passing cloud never
          raises the blind. A *geometric* release is deterministic and
          opens right away.
        """
        mem = self._shade.get(cover)
        if mem is None:
            mem = self._shade[cover] = _ShadeMove()

        def gate(reason: str) -> None:
            self.note(view.area_id, f"sun {cover}: {reason}", moves={cover: reason})

        if hit:
            mem.dark_since = None
        current = mem.target or 0
        if self._blackout_owns(view, cover):
            mem.target = 0
            mem.assert_next = False
            gate("blackout owns this cover — darkness outranks the sun")
            return
        if value == current and not mem.assert_next:
            # nothing moved the target and nothing demands a re-assert —
            # a fresh memory (boot) sits at 0, so booting in daylight
            # stays silent here too
            gate(f"holding {mem.target}")
            return
        state = self.coord.hass.states.get(cover)
        if state is not None and state.state in COVER_MOVING:
            gate("cover still moving — decide when it stops")
            return  # commanded move still running — decide when it stops
        if value == 0:
            # the sun path releases a close it made itself (D-2026-58/60)
            now = view.now or house.now
            if geo and not hit and not mem.assert_next and now is not None:
                # only the sky denies the sun — the release must persist
                if mem.dark_since is None:
                    mem.dark_since = now
                if now - mem.dark_since < SHADE_OPEN_SETTLE:
                    gate(
                        "cloud release — settling before opening "
                        f"(since {mem.dark_since:%H:%M})"
                    )
                    return
        elif abs(value - current) < SHADE_DEADBAND and not mem.assert_next:
            gate(f"dead band — {value} vs current {current}")
            return  # wiggle inside the dead band — hardware stays put
        if await self._positions([cover], value):
            gate(f"→ position {value}")
            mem.target = value
            mem.dark_since = None
            mem.assert_next = False

    def _blackout_owns(self, view: AreaView, cover: str) -> bool:
        """Does a blackout decision still hold this cover down? (D-2026-81)

        The latch alone decides — independent of what the sun path's own
        memory says, so a release can never talk the sun path into
        opening a cover the dark has claimed.
        """
        return self.remember(view.area_id, f"nacht:{cover}") is True or (
            self.remember(view.area_id, "nacht") is True
            and cover in self.role(view.area_id, ROLE_BLINDS)
        )

    def _brightness_factor(self, view: AreaView, house: HouseView) -> float:
        """0…1 closing demand from room brightness (D-2026-20 coupling).

        No illuminance sensor: the sky report is the only witness left, so
        it must say ``sunny`` outright — a hedged ``partlycloudy`` without
        a measured room never shades (D-2026-50). The room may lift that
        hedge (D-2026-160): ``shade_partlycloudy`` lets the hedged sky
        bear witness too, at the same hedged strength.
        """
        if view.lux is None:
            witness = (
                SUNNY_STATES
                if self.coord.config.areas[view.area_id].shade_partlycloudy
                else (NO_LUX_SKY,)
            )
            return NO_LUX_FACTOR if house.weather_state in witness else 0.0
        low = view.bound("shade_lux_min")
        high = view.bound("shade_lux_max")
        if view.lux <= low or high <= low:
            return 0.0 if view.lux <= low else 1.0
        return min(1.0, (view.lux - low) / (high - low))

    def _facade_sun(self, window: WindowConfig) -> bool | None:
        """Does this opening's own facade sensor report direct sun now?
        (D-2026-163)

        ``None`` — no sensor configured, or no readable value — leaves the
        decision to the sky report, the old path. A reading decides on
        its own: at or above the direct-sun line the wall is lit and the
        window shades at full witness, below it the window does not —
        even when the weather entity believes the sky is clear. The
        value is read raw from the state machine: a witness must be as
        fresh as the tick that trusts it, not smoothed behind it.
        """
        if not window.sun_sensor:
            return None
        state = self.coord.hass.states.get(window.sun_sensor)
        if state is None:
            return None
        try:
            lux = float(state.state)
        except (TypeError, ValueError):
            return None
        return lux >= SUN_SENSOR_DIRECT_LUX

    @staticmethod
    def _sun_in_band(window: WindowConfig, house: HouseView) -> bool:
        """Geometric sun hit only (D-2026-58): band and sector, sky aside.

        Splitting geometry from weather is what tells a deterministic
        release (sun left the sector) apart from a cloud minute.
        """
        if house.elevation is None:
            return False
        lo = SUN_MIN_ELEVATION if window.elev_min is None else window.elev_min
        hi = 90.0 if window.elev_max is None else window.elev_max
        if not lo <= house.elevation <= hi:
            return False  # outside the window's sun band (D-2026-26)
        delta = abs(((house.azimuth - window.azimuth + 540) % 360) - 180)
        return delta <= window.sector / 2

    # ---------------------------------------------------------- night rest
    async def _night_rest(self, view: AreaView) -> None:
        """Blackout pass: the room's rhythm plus per-opening schedules.

        ``night_blind_position`` is the closing position for both paths;
        0 disables the whole blackout. Blinds-role covers follow the
        room's night rhythm — ``night_down_at`` and ``night_up_at`` say
        when the night is (D-2026-89, replacing the elevation-paired
        baseline and its dusk toggle, D-2026-21/38/72) — and the
        ``view.sleeping`` fact defers the morning opening (D-2026-47).
        Every configured opening follows its own down/up trigger, or
        *follows* the room (D-2026-60/89): dusk, dark, the global night
        rest or an exact time close it; dawn, morning light, the night
        rest's end or an exact time open it — and in bedrooms the
        wake-up gate defers every one of those opens: while an alarm
        could still ring or someone is still in bed, the opening stays
        closed. Which trigger wins is the sun's direction (D-2026-91):
        while it sinks or rests the down trigger rules — the moment
        the dark condition is true the privacy decision wins — and
        while it climbs the up trigger rules on its own line, so a
        room that closes at dusk still opens at the first grey light.
        An open window or door overrides both paths independently via
        the vent guard (D-2026-37).
        """
        house = self._house
        if house is None or house.elevation is None:
            self.note(view.area_id, "blackout idle — no sun position")
            return
        position = int(view.bound("night_blind_position"))
        if position <= 0:
            self.note(view.area_id, "blackout disabled — night position 0")
            return
        if view.override or view.manual:
            self.note(view.area_id, "blackout idle — override / Manual mode")
            return
        await self._blackout_baseline(view, house, position)
        await self._opening_schedule(view, house, position)

    def _night_decision(
        self, view: AreaView, house: HouseView
    ) -> tuple[bool | None, str]:
        """The room's night rhythm speaks: close (True), open (False) or
        no word of its own (None — the last decision stays).

        The verdict is shared by the blackout pass and the agreement
        probe (D-2026-115); the wording belongs to the note, the *why*
        rides along so both speak the same sentence. While the sun
        sinks or rests the down condition rules — otherwise every
        evening close would open again an hour later at the dawn line
        (D-2026-91) — and while it climbs the up trigger rules on its
        own line, dawn meaning dawn (D-2026-47/73 keeping the sleeper
        and the wake-up window covered).
        """
        area = self.coord.config.areas[view.area_id]
        if self._rest_holds_bedroom(view, house):
            # the night rest IS the bedroom's night (D-2026-185): dawn,
            # morning light or a fixed hour open nothing here until the
            # window itself has run out — the sleeper's night is the
            # household's declaration, not the sun's suggestion
            return True, "night: the night rest holds the bedroom — closing"
        time_holds = _area_time_window(area, minutes_of(house.now))
        down = self._down_word(area.night_down_at, house, time_holds, view.night_rest)
        up = self._up_word(
            area.night_up_at,
            house,
            time_holds,
            not view.night_rest,
            view.wake_released,
        )
        if down and not (up and self._sun_rising(house)):
            return True, f"night: {area.night_down_at} holds — closing"
        if up:
            if view.sleeping:
                return None, (
                    f"night: {area.night_up_at} due but someone sleeps — staying closed"
                )
            if view.wake_held:
                return None, (
                    f"night: {area.night_up_at} due but the wake-up"
                    " window holds — staying closed"
                )
            return False, f"night: {area.night_up_at} — opening"
        return None, (
            f"night: neither {area.night_down_at} nor {area.night_up_at}"
            " — holding the last decision"
        )

    async def _blackout_baseline(
        self, view: AreaView, house: HouseView, position: int
    ) -> None:
        """The room's night rhythm over blinds-role covers (D-2026-21).

        The room itself decides when the night is: ``night_down_at``
        (dusk, dark, the global night rest, an exact time) closes,
        ``night_up_at`` (dawn, morning light, the night rest's end, an
        exact time) opens — D-2026-89 turned the old elevation pairing
        and its ``night_blinds_at_dusk`` toggle into this explicit pick
        and D-2026-91/92 made it directional and given a clock. While
        the sun sinks the down condition wins, while it climbs the up
        condition does; the morning opening stays deferred while
        ``view.sleeping`` reports sleepers (D-2026-47) or
        ``view.wake_held`` holds this bedroom's morning (D-2026-73).
        """
        covers = [c for c in self.role(view.area_id, ROLE_BLINDS) if c not in view.held]
        if not covers:
            return
        area = self.coord.config.areas[view.area_id]
        time_holds = _area_time_window(area, minutes_of(house.now))
        down = self._down_word(area.night_down_at, house, time_holds, view.night_rest)
        up = self._up_word(
            area.night_up_at,
            house,
            time_holds,
            not view.night_rest,
            view.wake_released,
        )
        rising = self._sun_rising(house)
        closed = self.remember(view.area_id, "nacht")
        facts = {
            "night": {
                "elevation": (
                    round(house.elevation, 1) if house.elevation is not None else None
                ),
                "rising": rising,
                "down": area.night_down_at,
                "up": area.night_up_at,
                "down_now": down,
                "up_now": up,
                "released": view.wake_released,
                "latch": closed,
                "covers": covers,
            }
        }
        want, why = self._night_decision(view, house)
        if want is None:
            # the rhythm has no word of its own — someone sleeps, the
            # wake-up window holds, or no trigger speaks at all: the
            # last decision stays (D-2026-47/73/91), and ``why`` says
            # which of them it was
            self.note(view.area_id, why, **facts)
            return
        if closed is want and not (want and self._reassert_once):
            # A latched close may be re-travelled by a save (D-2026-99:
            # the freshly saved night position should show at once) — a
            # latched open never is (D-2026-162): by day the cover's
            # place is no longer the night's business, whatever sits
            # there — the sun's shade or a position the hand left.
            self.note(view.area_id, f"{why} — unchanged, idle", **facts)
            return
        if await self._positions(covers, position if want else 0):
            self.note(view.area_id, f"{why} → {position if want else 0}", **facts)
            self.mark(view.area_id, "nacht", want)
            for cover in covers:
                self._shade.pop(cover, None)

    async def _opening_schedule(
        self, view: AreaView, house: HouseView, position: int
    ) -> None:
        """One down/up latch per configured opening (D-2026-60).

        The latch lives under ``night_lights:<cover>``. While the sun sinks
        the down condition wins whenever it holds, while it climbs the
        up condition has the say (D-2026-91); an up condition only
        opens once the wake-up gate has released this area, and a due
        up condition opens even without any earlier close decision —
        the permission is the trigger, not the memory of a move.
        """
        area = self.coord.config.areas[view.area_id]
        now_min = minutes_of(house.now)
        rising = self._sun_rising(house)
        report: dict[str, dict] = {}
        verdict = "schedule: holding"
        for window in area.all_windows():
            cover = window.cover
            if cover is None or not window.night or not area.participates(cover):
                continue  # contact-only or opted out (D-2026-51)
            closed = self.remember(view.area_id, f"nacht:{cover}")
            down_trig = window.down_at
            up_trig = window.up_at
            if down_trig == "follow":
                down_trig = area.night_down_at  # the room's rhythm (D-2026-89)
            if up_trig == "follow":
                up_trig = area.night_up_at
            entry: dict = {
                "down": down_trig,
                "down_now": False,
                "up": up_trig,
                "up_now": False,
                "latch": closed,
                "dir": self._direction_word(cover),
            }
            report[cover] = entry
            if cover in view.held:
                entry["held"] = True
                continue  # a human owns it until release (D-2026-32)
            if cover in self.role(view.area_id, ROLE_BLINDS):
                entry["by_baseline"] = True
                continue  # the baseline already steers this cover
            down = self._down_now(view, window, house, now_min)
            up = self._up_now(view, window, house, now_min)
            entry["down_now"] = down
            entry["up_now"] = up and not view.wake_held
            if view.wake_released:
                entry["released"] = True
            if self._rest_holds_bedroom(view, house):
                # the night rest rules the bedroom's night (D-2026-185):
                # its cover stays closed whatever the triggers say
                want: bool = True
                verdict = (
                    f"schedule: {cover} closing — the night rest holds the bedroom"
                )
            elif down and not (up and rising):
                # the sun's direction decides the winner (D-2026-91)
                want = True
                verdict = f"schedule: {cover} closing — {down_trig}"
            elif up and not view.wake_held:
                want = False
                verdict = f"schedule: {cover} opening — {up_trig}"
            else:
                if up:
                    entry["wake_held"] = True
                    verdict = f"schedule: {cover} up due — wake-up gate defers"
                continue  # neither trigger speaks — hold
            if closed is want and not (want and self._reassert_once):
                # a save re-travels a latched close (the fresh night
                # position, D-2026-99) but never a latched open
                # (D-2026-162) — see the blackout baseline
                entry["idle"] = "unchanged"
                continue  # the latch already knows this decision
            if await self._positions([cover], position if want else 0):
                entry["acted"] = position if want else 0
                self.note(
                    view.area_id,
                    f"{verdict} → {position if want else 0}",
                    schedule=report,
                )
                self.mark(view.area_id, f"nacht:{cover}", want)
                # the blackout asserted a real position — the sun path
                # restarts its anti-thrash memory from there (D-2026-58)
                self._shade.pop(cover, None)
        if report:
            self.note(view.area_id, verdict, schedule=report)

    @staticmethod
    def _rest_holds_bedroom(view: AreaView, house: HouseView) -> bool:
        """Does the house's night rest hold this bedroom shut (D-2026-185)?

        While the night rest window is open, a bedroom stays night —
        whatever its down/up triggers say, the sun included: the
        household declared the night, and only the window's own end
        lifts the hold. Rooms nobody sleeps in keep their rhythm: their
        blinds may rise through the night rest, a bedroom's may not."""
        return view.bedroom and house.night_rest

    def _down_now(
        self, view: AreaView, window: WindowConfig, house: HouseView, now_min: int
    ) -> bool:
        """Does this opening's down trigger hold right now? (D-2026-60)

        ``follow`` inherits the room's night rhythm — its trigger word
        *and*, when that word is ``time``, the room's night hours
        (D-2026-89/92)."""
        area = self.coord.config.areas[view.area_id]
        trig = window.down_at
        if trig == "follow":
            trig = area.night_down_at
            time_holds = _area_time_window(area, now_min)
        else:
            time_holds = _schedule_window(window, now_min)
        return self._down_word(trig, house, time_holds, view.night_rest)

    def _up_now(
        self, view: AreaView, window: WindowConfig, house: HouseView, now_min: int
    ) -> bool:
        """Does this opening's up trigger hold right now? (D-2026-60)

        ``follow`` inherits the room's night rhythm (D-2026-89/92); the
        wake-up gate is applied by the caller — it defers every
        flavour of up trigger alike.
        """
        area = self.coord.config.areas[view.area_id]
        trig = window.up_at
        if trig == "follow":
            trig = area.night_up_at
            time_holds = _area_time_window(area, now_min)
        else:
            time_holds = _schedule_window(window, now_min)
        return self._up_word(
            trig, house, time_holds, not view.night_rest, view.wake_released
        )

    @staticmethod
    def _down_word(
        trig: str, house: HouseView, time_holds: bool | None, night_holds: bool
    ) -> bool:
        """One down trigger evaluated; "time" reads its own night hours."""
        if trig == "dusk":
            return house.elevation is not None and (
                house.elevation <= NIGHT_DUSK_ELEVATION
            )
        if trig == "dark":
            return house.elevation is not None and (
                house.elevation <= NIGHT_CLOSE_ELEVATION
            )
        if trig == "night_rest":
            # the room's own night rest (D-2026-111): its effective mode
            # is Sleep — whose entry the house gates and the room's own
            # night gates (the D-2026-42 doctrine) can defer — resolved
            # per area into ``night_holds``
            return night_holds
        return time_holds is True

    @staticmethod
    def _up_word(
        trig: str,
        house: HouseView,
        time_holds: bool | None,
        night_over: bool,
        released: bool = False,
    ) -> bool:
        """One up trigger evaluated; "time" reads its own night hours.

        D-2026-130 rides along with ``released`` — the room's morning
        proved out (an alarm rang, a bed read empty, a band ran out):
        the +6° wish, spoken for the sleeper, relaxes to dawn, and a
        fixed hour falls — but never into the dark, which no alarm can
        switch on."""
        if trig == "dawn":
            return house.elevation is not None and (
                house.elevation >= NIGHT_OPEN_ELEVATION
            )
        if trig == "morning":
            floor = NIGHT_OPEN_ELEVATION if released else NIGHT_MORNING_ELEVATION
            return house.elevation is not None and house.elevation >= floor
        if trig == "night_rest":
            return night_over
        if time_holds is False:
            return True
        # the morning itself may strike the fixed hour early (D-2026-130)
        # - but the dark floor stays the sun's, not anyone's to waive
        return (
            bool(released)
            and house.elevation is not None
            and (house.elevation >= NIGHT_OPEN_ELEVATION)
        )

    # ---------------------------------------------------------- vent guard
    def _shade_covers(self, view: AreaView) -> list[str]:
        """Every cover shading may move in this area (manual holds aside).

        A window's cover counts when it takes part in sun shading *or*
        the night rest (D-2026-51) — an opening that opted out of both is
        left completely alone.
        """
        area = self.coord.config.areas[view.area_id]
        covers = [c for c in self.role(view.area_id, ROLE_BLINDS) if c not in view.held]
        covers += [
            w.cover
            for w in area.all_windows()
            if w.cover is not None
            and area.participates(w.cover)
            and (w.shading or w.night)
            and w.cover not in covers
            and w.cover not in view.held
        ]
        return covers

    def _forget_blackout(self, view: AreaView, covers: list[str]) -> None:
        """Drop every blackout latch of this area (D-2026-60).

        The area-wide flag drives blinds-role covers, a ``night_lights:<cover>``
        latch each scheduled opening; both must forget so the paths
        re-assert from the real world after venting.
        """
        self.forget(view.area_id, "nacht")
        for cover in covers:
            self.forget(view.area_id, f"nacht:{cover}")

    async def _vent_guard(self, view: AreaView) -> bool:
        """Venting owns the covers (D-2026-37).

        An open *door* contact pins every shade cover fully open — the
        automation must never trap anyone. An open *window* pins them at
        ``vent_position`` instead of letting the sun or night path grind
        against the ventilation. When the last contact closes the dedup
        cache and the blackout latches are cleared so the normal paths
        re-assert from scratch. Manual holds (D-2026-32) are never pinned.
        """
        covers = self._shade_covers(view)
        door = self._contact_on(view.area_id, "door")
        window = self._contact_on(view.area_id, "window")
        if not (door or window) or not covers:
            if self._vent.pop(view.area_id, None):
                self.purge_entity_cache(covers)
                for cover in covers:
                    self._shade.pop(cover, None)  # anti-thrash restarts too
                self._forget_blackout(view, covers)
            return False
        self._vent[view.area_id] = covers
        if door:
            # a door means crossing — fully open wins over every vent pin,
            # the per-opening ones included (D-2026-37/88)
            self.note(view.area_id, "vented — door open, covers pinned fully open")
            await self._positions(covers, 0)
        else:
            # the room's vent pin, plus every opening's own pin where the
            # window declares one (D-2026-88)
            area = self.coord.config.areas[view.area_id]
            room = int(view.bound("vent_position"))
            own = {
                w.cover: int(w.vent_position)
                for w in area.all_windows()
                if w.cover in covers
                and w.vent_position is not None
                and w.kind == "window"
            }
            groups: dict[int, list[str]] = {room: [c for c in covers if c not in own]}
            for cover, value in own.items():
                groups.setdefault(value, []).append(cover)
            self.note(
                view.area_id,
                f"vented — window open, pinned at {room}"
                + (f" — own pins {own}" if own else ""),
            )
            for value, group in sorted(groups.items()):
                if group:
                    await self._positions(group, value)
        self._forget_blackout(view, covers)  # blackout re-asserts after venting
        return True

    def _contacts(self, area_id: str, kind: str) -> list[str]:
        """The area's opening contacts of one kind (D-2026-45).

        The per-opening assignment leads; the flat ``window_contact`` /
        ``door_contact`` roles stay as the legacy fallback so older
        configs keep working untouched.
        """
        area = self.coord.config.areas[area_id]
        out = [w.contact for w in area.windows if w.contact and w.kind == kind]
        role = ROLE_DOOR_CONTACT if kind == "door" else ROLE_WINDOW_CONTACT
        out += [e for e in self.role(area_id, role) if e not in out]
        return out

    def _contact_on(self, area_id: str, kind: str) -> bool:
        states = self.coord.hass.states
        for entity_id in self._contacts(area_id, kind):
            state = states.get(entity_id)
            if state is not None and state.state == "on":
                return True
        return False

    async def _positions(self, covers: list[str], position: int) -> bool:
        """One closing demand, each cover addressed in its own counting
        direction (D-2026-66) and inside its own travel limits (D-2026-84).

        The integration decides everywhere in closing degrees — 0 means
        fully open, 100 fully shut, and every configured percentage
        ("night position", "never closed further than" …) speaks it too.
        Home Assistant covers however count from the closed end (0 % is
        closed), so those receive the complement; the legacy bridges
        that count from the open end receive it unchanged. Which kind a
        cover is gets resolved per command: explicit setting first, then
        the end stop the cover itself reports, then the documented
        Home Assistant convention.
        """
        groups: dict[int, list[str]] = {}
        for cover in covers:
            limited = self._hard_limit(cover, position)
            device = limited if self._counts_from_open(cover) else 100 - limited
            if self._at_target(cover, device):
                continue  # the world already stands where the house wants it
            groups.setdefault(device, []).append(cover)
        delivered = True
        for device, group in groups.items():
            if not await self.issue(
                "cover",
                "set_cover_position",
                entity_id=group,
                position=device,
            ):
                delivered = False
        return delivered

    def _at_target(self, cover: str, device: int) -> bool:
        """Does the device's own report already sit at the target (D-2026-107)?

        Re-asserts — a manual hold releasing at dawn or twelve hours, a
        reload that cleared the dedup, a boot into darkness — respect
        the physical world (D-2026-82), and that includes the world
        *already being where the demand wants it*. A blind reporting its
        end stop needs no second push; the push is an audible travel in
        a room where nobody wanted anything changed. Only the device's
        own report counts: where nothing observed the position, the
        command still goes out.
        """
        state = self.coord.hass.states.get(cover)
        if state is None or state.state in ("unknown", "unavailable"):
            return False
        if self._counts_from_open(cover):
            closed, opened = 100, 0
        else:
            closed, opened = 0, 100
        pos = (getattr(state, "attributes", None) or {}).get("current_position")
        reported = isinstance(pos, (int, float)) and not isinstance(pos, bool)
        if device == closed and state.state == "closed":
            return True
        # "open" only proves the fully open end stop when nothing reports
        # a number — a cover at 20 % is HA-"open" and nowhere near up,
        # and it must still receive the morning push (office, 2026-12-11)
        if device == opened and state.state == "open" and not reported:
            return True
        # mid positions: the reported number counts like the wire only
        # while the verdict came from the reports themselves — a declared
        # mode that contradicts them keeps every command going out
        if self._direction_declared(cover):
            return False
        if reported:
            return float(pos) == float(device)
        return False

    def _direction_declared(self, cover: str) -> bool:
        """Is the cover's counting mode stated rather than auto-learned?"""
        return any(
            getattr(w, "cover_position_mode", "auto") != "auto"
            for area in self.coord.config.areas.values()
            for w in area.all_windows()
            if w.cover == cover
        )

    def _hard_limit(self, cover: str, position: int) -> int:
        """Clamp a closing demand into the cover's travel limits (D-2026-84).

        ``pos_min``/``pos_max`` ("never more open than", "never more closed
        than") are hard bounds on *every* position the integration commands
        for this cover — sun shading, night rest, vent pin, rule intents
        and releases alike, not just the sun path. Several openings sharing
        one cover intersect their bounds; an impossible intersection keeps
        the more-open bound so the cover is never driven past the tighter
        of the two ceilings.
        """
        lo, hi = 0, 100
        for area in self.coord.config.areas.values():
            for window in area.all_windows():
                if window.cover == cover:
                    lo = max(lo, int(window.pos_min))
                    hi = min(hi, int(window.pos_max))
        if lo > hi:
            return hi
        return max(lo, min(position, hi))

    def _counts_from_open(self, cover: str) -> bool:
        """Does this device count position from the open end (0 % = open)?

        The shared verdict (D-2026-66) — the same one the editor and
        the number entities use to show percentages the way this
        device's dashboard card will (D-2026-100).
        """
        return cover_counts_from_open(
            cover,
            (w for area in self.coord.config.areas.values() for w in area.windows),
            self.coord.hass.states.get(cover),
        )

    def _direction_word(self, cover: str) -> str:
        return "0=open" if self._counts_from_open(cover) else "0=closed"

    def _want_extra(
        self, domain: str, service: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Cover positions enter the ledger in the integration's own
        counting too, not just mirrored on the wire (D-2026-68)."""
        if domain == "cover" and service == "set_cover_position":
            position = payload.get("position")
            target = payload.get("entity_id")
            cover = target[0] if isinstance(target, list) else target
            if isinstance(position, int) and isinstance(cover, str):
                from_open = self._counts_from_open(cover)
                return {
                    "closing": position if from_open else 100 - position,
                    "dir": "0=open" if from_open else "0=closed",
                }
        return {}
