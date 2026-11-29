"""Shading controller — rule intents plus config-driven auto shading (§5, D-2026-20).

Positions use Home Assistant semantics: 0 = fully open, 100 = fully closed.
Rule intents win while they are active and move the ``blinds`` role covers.
When no intent owns the area, the *windows* configured for it shade
themselves from the sun: a window engages when the sun actually hits its
glass (its azimuth sector, positive elevation, sun-friendly weather), and
the closing scales with room brightness between ``shade_lux_min`` (no
shading needed → open) and ``shade_lux_max`` (full target), clamped to the
window's ``pos_min``..``pos_max``. Blinds-role covers get the config-driven
*night rest* (D-2026-21): closed from deep dusk to civil dusk unless
``night_blind_position`` is 0. Global guards: never move while a window
contact in the area is open, never in a manual override or Manual house
mode, never re-send an unchanged position.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..const import DOMAIN_SHADING, MODE_MANUAL, ROLE_BLINDS, ROLE_WINDOW_CONTACT
from .base import AreaView, DomainController, HouseView

if TYPE_CHECKING:
    from ..models import WindowConfig
    from ..rules_runtime import Intent

RETURN_POSITION = {"open": 0, "closed": 100}

#: below this the sun only grazes the glass — not worth moving anything
SUN_MIN_ELEVATION = 2.0
#: night rest (D-2026-21): blinds close once the sun sinks below …
NIGHT_CLOSE_ELEVATION = -4.0
#: … and stay closed until it rises above this again (deep dusk → civil dawn)
NIGHT_OPEN_ELEVATION = 2.0
#: weather states that put real sun on a facade
SUNNY_STATES = frozenset({"sunny", "partlycloudy"})
#: no illuminance sensor in the room → shade on the sun alone
NO_LUX_FACTOR = 1.0


class ShadingController(DomainController):
    """Position actuator: intent path first, sun-driven window path second."""

    domain = DOMAIN_SHADING

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._house: HouseView | None = None

    async def house_tick(self, view: HouseView, intent: Intent | None) -> None:
        # stash for the per-area auto pass; ``tick`` runs after this in
        # every dispatch (see coordinator._dispatch)
        self._house = view

    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        if intent is not None:
            # manual holds win even over rules (D-2026-32) — a device the
            # human touched stays theirs until release or an empty room
            covers = [
                c for c in self.role(view.area_id, ROLE_BLINDS) if c not in view.held
            ]
            if not covers:
                return
            self.forget(view.area_id, "nacht")  # rule owns the blinds now
            if self._window_open(view.area_id):
                return  # do not grind the blinds of a vented room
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
        if self._window_open(view.area_id):
            return
        factor = self._brightness_factor(view)
        targets: dict[str, int] = {}
        for window in area.windows:
            if not area.participates(window.cover):
                continue  # global exception (D-2026-26)
            if window.cover in view.held:
                continue  # a human moved this cover — until release (D-2026-32)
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

    def _brightness_factor(self, view: AreaView) -> float:
        """0…1 closing demand from room brightness (D-2026-20 coupling)."""
        if view.lux is None:
            return NO_LUX_FACTOR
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
        if house.weather_state is not None and house.weather_state not in SUNNY_STATES:
            return False
        delta = abs(((house.azimuth - window.azimuth + 540) % 360) - 180)
        return delta <= window.sector / 2

    # ---------------------------------------------------------- night rest
    async def _night_rest(self, view: AreaView) -> None:
        """Night rest for blinds-role covers — the former night_rest rule (D-2026-21).

        Close at deep dusk (``NIGHT_CLOSE_ELEVATION``), hold through the
        twilight band, open again at civil dawn. ``night_blind_position``
        sets the closing position; 0 disables the baseline. Covers are the
        blinds role plus the area's configured window covers (deduped) —
        a room shaded purely through windows still blacks out at night
        (D-2026-26: the editor no longer assigns blinds roles at all).
        """
        covers = [c for c in self.role(view.area_id, ROLE_BLINDS) if c not in view.held]
        area = self.coord.config.areas[view.area_id]
        covers += [
            w.cover
            for w in area.windows
            if area.participates(w.cover)
            and w.cover not in covers
            and w.cover not in view.held
        ]
        house = self._house
        if not covers or house is None or house.elevation is None:
            return
        position = int(view.bound("night_blind_position"))
        if position <= 0:
            return
        if view.override or view.house_mode == MODE_MANUAL:
            return
        if self._window_open(view.area_id):
            return
        if house.elevation <= NIGHT_CLOSE_ELEVATION:
            want = True
        elif house.elevation >= NIGHT_OPEN_ELEVATION:
            want = False
        else:
            return  # twilight band: hold whatever the last decision was
        closed = self.remember(view.area_id, "nacht")
        if closed is want or (closed is None and not want):
            return  # unchanged, or no dusk decision yet → never open blindly
        if await self._positions(covers, position if want else 0):
            self.mark(view.area_id, "nacht", want)

    # ----------------------------------------------------------- intent path
    def _window_open(self, area_id: str) -> bool:
        states = self.coord.hass.states
        for entity_id in self.role(area_id, ROLE_WINDOW_CONTACT):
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
