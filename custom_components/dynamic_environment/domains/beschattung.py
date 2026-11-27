"""Shading controller — applies rule intents to roller shutters (plan §5).

Positions use Home Assistant semantics: 0 = fully open, 100 = fully closed.
The controller itself is deliberately dumb (blend logic lives in rulesets);
its guards are: never move while a window contact in the area is open, and
never re-send an unchanged position.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..const import DOMAIN_BESCHATTUNG, ROLE_FENSTERKONTAKT, ROLE_ROLLADEN
from .base import AreaView, DomainController, HouseView

if TYPE_CHECKING:
    from ..rules_runtime import Intent

ZURUECK_POSITION = {"offen": 0, "zu": 100}


class BeschattungController(DomainController):
    """Position actuator with window-contact guard."""

    domain = DOMAIN_BESCHATTUNG

    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        if intent is None or not self.role(view.area_id, ROLE_ROLLADEN):
            return
        if self._fenster_offen(view.area_id):
            return  # do not grind the rolladen of a vented room
        if "position" in intent.action:
            await self._position(view.area_id, int(intent.action["position"]))

    async def release(self, view: AreaView, token: str) -> None:
        position = ZURUECK_POSITION.get(token)
        if position is None:
            return
        self.forget(view.area_id, "position")  # force re-send
        await self._position(view.area_id, position)

    def _fenster_offen(self, area_id: str) -> bool:
        states = self.coord.hass.states
        for entity_id in self.role(area_id, ROLE_FENSTERKONTAKT):
            state = states.get(entity_id)
            if state is not None and state.state == "on":
                return True
        return False

    async def _position(self, area_id: str, position: int) -> None:
        key = (area_id, "position")
        if self._letzte_befehle.get(key) == position:
            return
        self._letzte_befehle[key] = position
        await self.coord.async_issue(
            "cover",
            "set_cover_position",
            entity_id=self.role(area_id, ROLE_ROLLADEN),
            position=position,
        )

    async def house_tick(self, view: HouseView, intent: Intent | None) -> None:
        return None
