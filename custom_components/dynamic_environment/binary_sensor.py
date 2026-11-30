"""Binary facts: occupancy, consideration and override windows per area."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import DynamicEnvironmentCoordinator
from .entities import DEEntityBase, async_precreate


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coord: DynamicEnvironmentCoordinator = hass.data[DOMAIN]["entries"][entry.entry_id]
    entities: list[BinarySensorEntity] = []
    for area_id in coord.config.areas:
        entities.extend(
            [
                AreaOccupiedSensor(coord, area_id),
                Consideration(coord, area_id),
                Sleeping(coord, area_id),
                Override(coord, area_id),
            ]
        )
    async_precreate(hass, entry, "binary_sensor", entities)
    async_add_entities(entities)


class AreaOccupiedSensor(DEEntityBase, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:occupied",
            "occupied",
            area_id,
            "occupied",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def is_on(self) -> bool:
        return self.coord.areas[self._area_id].occupied


class Consideration(DEEntityBase, BinarySensorEntity):
    _attr_icon = "mdi:sleep"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:consideration",
            "consideration",
            area_id,
            "consideration",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def is_on(self) -> bool:
        return self.coord.areas[self._area_id].consideration.active


class Sleeping(DEEntityBase, BinarySensorEntity):
    """Someone sleeps in this area (D-2026-24)."""

    _attr_icon = "mdi:bed"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:sleeping",
            "sleeping",
            area_id,
            "sleeping",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def is_on(self) -> bool:
        return self.coord.areas[self._area_id].sleeping


class Override(DEEntityBase, BinarySensorEntity):
    """A human has taken over this room (D-2026-52).

    On while a timed mode override runs or any entity is manually held;
    ``held_entities`` names exactly which ones a dashboard can badge.
    """

    _attr_icon = "mdi:hand-back-right"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:override",
            "override",
            area_id,
            "manual",
            "override",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def is_on(self) -> bool:
        rt = self.coord.areas[self._area_id]
        return rt.override_active(datetime.now()) or bool(rt.held)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The entities a manual move parked out of the automation.

        A hand on a configured cover or thermostat holds it until the
        room empties (D-2026-32); dashboards can ask
        ``state_attr('binary_sensor.dynamic_environment_<room>_manual_override',
        'held_entities')`` for the exact list.
        """
        return {"held_entities": sorted(self.coord.areas[self._area_id].held)}
