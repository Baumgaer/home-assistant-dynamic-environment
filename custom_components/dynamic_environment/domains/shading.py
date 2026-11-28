"""Shading controller — rule intents plus config-driven auto shading (§5, D-2026-20).

Positions use Home Assistant semantics: 0 = fully open, 100 = fully closed.
Rule intents win while they are active and move the ``blinds`` role covers.
When no intent owns the area, the *windows* configured for it shade
themselves from the sun: a window engages when the sun actually hits its
glass (its azimuth sector, positive elevation, sun-friendly weather), and
the closing scales with room brightness between ``shade_lux_min`` (no
shading needed → open) and ``shade_lux_max`` (full target), clamped to the
window's ``pos_min``..``pos_max``. Global guards: never move while a window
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
            if not self.role(view.area_id, ROLE_BLINDS):
                return
            if self._window_open(view.area_id):
                return  # do not grind the blinds of a vented room
            if "position" in intent.action:
                await self._positions(
                    self.role(view.area_id, ROLE_BLINDS),
                    int(intent.action["position"]),
                )
            return
        await self._auto_shade(view)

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
        if house.elevation is None or house.elevation < SUN_MIN_ELEVATION:
            return False
        if house.weather_state is not None and house.weather_state not in SUNNY_STATES:
            return False
        delta = abs(((house.azimuth - window.azimuth + 540) % 360) - 180)
        return delta <= window.sector / 2

    # ----------------------------------------------------------- intent path
    def _window_open(self, area_id: str) -> bool:
        states = self.coord.hass.states
        for entity_id in self.role(area_id, ROLE_WINDOW_CONTACT):
            state = states.get(entity_id)
            if state is not None and state.state == "on":
                return True
        return False

    async def _positions(self, covers: list[str], position: int) -> None:
        await self.issue(
            "cover",
            "set_cover_position",
            entity_id=covers,
            position=position,
        )
