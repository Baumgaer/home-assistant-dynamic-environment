"""Shading controller — rule intents plus config-driven auto shading (§5, D-2026-20).

Positions use Home Assistant semantics: 0 = fully open, 100 = fully closed.
Rule intents win while they are active and move the ``blinds`` role covers.
When no intent owns the area, the *windows* configured for it shade
themselves from the sun: a window engages when the sun actually hits its
glass (its azimuth sector, positive elevation) AND the weather positively
reports sun (D-2026-50 — unknown or missing weather never shades), and
the closing scales with room brightness between ``shade_lux_min`` (no
shading needed → open) and ``shade_lux_max`` (full target), clamped to the
window's ``pos_min``..``pos_max``. Without an illuminance sensor only a
plain ``sunny`` sky may shade on the sun alone — "partlycloudy" is not
evidence of need when nothing measures the room — and then at half
demand, so an unmeasured room is shaded moderately, never fully closed
(D-2026-54). Blinds-role covers get
the config-driven *night rest* (D-2026-21): closed from dusk to dawn unless
``night_blind_position`` is 0. Every room — bedrooms included, no
exceptions (D-2026-47) — starts closing at civil twilight (tunable via
``night_blinds_at_dusk``), and the morning opening waits while someone
in the room is still asleep: blinds that are down stay down. While a
window contact is open every shade cover pins to ``vent_position``
instead of fighting the ventilation, and an open
door contact pins them fully open — the automation never traps anyone
(D-2026-37). Other guards: never in a manual override or Manual house mode,
never re-send an unchanged position.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..const import (
    DOMAIN_SHADING,
    MODE_MANUAL,
    ROLE_BLINDS,
    ROLE_DOOR_CONTACT,
    ROLE_WINDOW_CONTACT,
)
from .base import AreaView, DomainController, HouseView

if TYPE_CHECKING:
    from ..models import WindowConfig
    from ..rules_runtime import Intent

RETURN_POSITION = {"open": 0, "closed": 100}

#: below this the sun only grazes the glass — not worth moving anything
SUN_MIN_ELEVATION = 2.0
#: night rest (D-2026-21): blinds close once the sun sinks below …
NIGHT_CLOSE_ELEVATION = -4.0
#: … non-bedroom rooms already close at civil twilight (D-2026-38) …
NIGHT_DUSK_ELEVATION = -1.0
#: … and stay closed until it rises above this again (deep dusk → civil dawn)
NIGHT_OPEN_ELEVATION = 2.0
#: weather states that put real sun on a facade
SUNNY_STATES = frozenset({"sunny", "partlycloudy"})
#: no illuminance sensor in the room → only this exact sky may shade on
#: the sun alone (D-2026-50: never shade on missing or hedged evidence),
#: and then only at half demand — an unmeasured room gets moderate
#: shading, never the full closing (D-2026-54)
NO_LUX_SKY = "sunny"
NO_LUX_FACTOR = 0.5


class ShadingController(DomainController):
    """Position actuator: intent path first, sun-driven window path second."""

    domain = DOMAIN_SHADING

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._house: HouseView | None = None
        # venting state (D-2026-37): area → set of pinned covers
        self._vent: dict[str, list[str]] = {}

    async def house_tick(self, view: HouseView, intent: Intent | None) -> None:
        # stash for the per-area auto pass; ``tick`` runs after this in
        # every dispatch (see coordinator._dispatch)
        self._house = view

    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        if await self._vent_guard(view):
            return  # venting owns the covers until the contacts close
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
                await self._positions(covers, int(intent.action["position"]))
            return
        await self._auto_shade(view)
        await self._night_rest(view)

    async def release(self, view: AreaView, token: str) -> None:
        position = RETURN_POSITION.get(token)
        if position is None:
            return
        # the real world moved (release says so) — the dedup cache must
        # not swallow the forced re-send
        covers = self.role(view.area_id, ROLE_BLINDS)
        self.purge_entity_cache(covers)
        await self._positions(covers, position)

    # ------------------------------------------------------------ auto path
    async def _auto_shade(self, view: AreaView) -> None:
        area = self.coord.config.areas[view.area_id]
        house = self._house
        if not area.windows or house is None or house.azimuth is None:
            return
        if view.override or view.house_mode == MODE_MANUAL:
            return
        factor = self._brightness_factor(view, house)
        targets: dict[str, int] = {}
        for window in area.windows:
            if window.cover is None:
                continue  # contact-only opening, nothing to move (D-2026-45)
            if not area.participates(window.cover):
                continue  # global exception (D-2026-26)
            if window.cover in view.held:
                continue  # a human moved this cover — until release (D-2026-32)
            if not window.shading:
                continue  # this opening opted out of sun shading (D-2026-51)
            if self._sun_hits(window, house):
                target = (
                    window.position
                    if window.position is not None
                    else view.bound("shade_position")
                )
                value = max(
                    window.pos_min, min(float(round(factor * target)), window.pos_max)
                )
                value = int(value)
            else:
                value = 0
            # one cover behind several windows → the most closed wins
            targets[window.cover] = max(targets.get(window.cover, 0), value)
        for cover, position in sorted(targets.items()):
            await self._positions([cover], position)

    def _brightness_factor(self, view: AreaView, house: HouseView) -> float:
        """0…1 closing demand from room brightness (D-2026-20 coupling).

        No illuminance sensor: the sky report is the only witness left, so
        it must say ``sunny`` outright — a hedged ``partlycloudy`` without
        a measured room never shades (D-2026-50).
        """
        if view.lux is None:
            return NO_LUX_FACTOR if house.weather_state == NO_LUX_SKY else 0.0
        low = view.bound("shade_lux_min")
        high = view.bound("shade_lux_max")
        if view.lux <= low or high <= low:
            return 0.0 if view.lux <= low else 1.0
        return min(1.0, (view.lux - low) / (high - low))

    @staticmethod
    def _sun_hits(window: WindowConfig, house: HouseView) -> bool:
        if house.elevation is None:
            return False
        lo = SUN_MIN_ELEVATION if window.elev_min is None else window.elev_min
        hi = 90.0 if window.elev_max is None else window.elev_max
        if not lo <= house.elevation <= hi:
            return False  # outside the window's sun band (D-2026-26)
        if house.weather_state not in SUNNY_STATES:
            return False  # sun must be positively reported (D-2026-50)
        delta = abs(((house.azimuth - window.azimuth + 540) % 360) - 180)
        return delta <= window.sector / 2

    # ---------------------------------------------------------- night rest
    async def _night_rest(self, view: AreaView) -> None:
        """Night rest for blinds-role covers — the former night_rest rule (D-2026-21).

        Close at deep dusk (``NIGHT_CLOSE_ELEVATION``), hold through the
        twilight band, open again at civil dawn. ``night_blind_position``
        sets the closing position; 0 disables the baseline. Covers are the
        blinds role plus the area's windows whose night rest is switched
        on (D-2026-51) —
        a room shaded purely through windows still blacks out at night
        (D-2026-26: the editor no longer assigns blinds roles at all).
        Every room closes at civil twilight — no room-type exceptions
        (D-2026-47): the privacy reason applies the moment the sun is
        down, tunable via ``night_blinds_at_dusk``. The morning open is
        deferred while ``view.sleeping`` holds: nobody is woken by a
        blind that decides dawn has arrived (D-2026-47).
        """
        covers = self._night_covers(view)
        house = self._house
        if not covers or house is None or house.elevation is None:
            return
        position = int(view.bound("night_blind_position"))
        if position <= 0:
            return
        if view.override or view.house_mode == MODE_MANUAL:
            return
        close_at = NIGHT_CLOSE_ELEVATION
        if view.bound("night_blinds_at_dusk") >= 1:
            close_at = NIGHT_DUSK_ELEVATION
        if house.elevation <= close_at:
            want = True
        elif house.elevation >= NIGHT_OPEN_ELEVATION:
            if view.sleeping:
                return  # still asleep — the blinds stay down (D-2026-47)
            want = False
        else:
            return  # twilight band: hold whatever the last decision was
        closed = self.remember(view.area_id, "nacht")
        if closed is want or (closed is None and not want):
            return  # unchanged, or no dusk decision yet → never open blindly
        if await self._positions(covers, position if want else 0):
            self.mark(view.area_id, "nacht", want)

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
            for w in area.windows
            if w.cover is not None
            and area.participates(w.cover)
            and (w.shading or w.night)
            and w.cover not in covers
            and w.cover not in view.held
        ]
        return covers

    def _night_covers(self, view: AreaView) -> list[str]:
        """Covers the night rest blacks out — blinds role + night windows."""
        area = self.coord.config.areas[view.area_id]
        covers = [c for c in self.role(view.area_id, ROLE_BLINDS) if c not in view.held]
        covers += [
            w.cover
            for w in area.windows
            if w.cover is not None
            and area.participates(w.cover)
            and w.night
            and w.cover not in covers
            and w.cover not in view.held
        ]
        return covers

    async def _vent_guard(self, view: AreaView) -> bool:
        """Venting owns the covers (D-2026-37).

        An open *door* contact pins every shade cover fully open — the
        automation must never trap anyone. An open *window* pins them at
        ``vent_position`` instead of letting the sun or night path grind
        against the ventilation. When the last contact closes the dedup
        cache and the blackout flag are cleared so the normal paths
        re-assert from scratch. Manual holds (D-2026-32) are never pinned.
        """
        covers = self._shade_covers(view)
        door = self._contact_on(view.area_id, "door")
        window = self._contact_on(view.area_id, "window")
        if not (door or window) or not covers:
            if self._vent.pop(view.area_id, None):
                self.purge_entity_cache(covers)
                self.forget(view.area_id, "nacht")
            return False
        self._vent[view.area_id] = covers
        await self._positions(covers, 0 if door else int(view.bound("vent_position")))
        self.forget(view.area_id, "nacht")  # blackout re-asserts after venting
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
        return await self.issue(
            "cover",
            "set_cover_position",
            entity_id=covers,
            position=position,
        )
