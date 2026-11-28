"""Shading controller — applies rule intents to roller shutters (plan §5).

Positions use Home Assistant semantics: 0 = fully open, 100 = fully closed.
The controller itself is deliberately dumb (glare logic lives in rulesets);
its guards are: never move while a window contact in the area is open, and
never re-send an unchanged position.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..const import DOMAIN_SHADING, ROLE_BLINDS, ROLE_WINDOW_CONTACT
from .base import AreaView, DomainController, HouseView

if TYPE_CHECKING:
    from ..rules_runtime import Intent

RETURN_POSITION = {"open": 0, "closed": 100}


class ShadingController(DomainController):
    """Position actuator with window-contact guard."""

    domain = DOMAIN_SHADING

    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        if intent is None or not self.role(view.area_id, ROLE_BLINDS):
            return
        if self._fenster_offen(view.area_id):
            return  # do not grind the blinds of a vented room
        if "position" in intent.action:
            await self._position(view.area_id, int(intent.action["position"]))

    async def release(self, view: AreaView, token: str) -> None:
        position = RETURN_POSITION.get(token)
        if position is None:
            return
        # the real world moved (release says so) — the dedup cache must
        # not swallow the forced re-send
        self.purge_entity_cache(self.role(view.area_id, ROLE_BLINDS))
        await self._position(view.area_id, position)

    def _fenster_offen(self, area_id: str) -> bool:
        states = self.coord.hass.states
        for entity_id in self.role(area_id, ROLE_WINDOW_CONTACT):
            state = states.get(entity_id)
            if state is not None and state.state == "on":
                return True
        return False

    async def _position(self, area_id: str, position: int) -> None:
        await self.issue(
            "cover",
            "set_cover_position",
            entity_id=self.role(area_id, ROLE_BLINDS),
            position=position,
        )

    async def house_tick(self, view: HouseView, intent: Intent | None) -> None:
        return None
