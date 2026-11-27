"""Binary facts: occupancy, rücksicht and override windows per area."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import DynamicEnvironmentCoordinator
from .entities import DEEntityBase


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
                BereichsBelegt(coord, area_id),
                Rücksicht(coord, area_id),
                Override(coord, area_id),
            ]
        )
    async_add_entities(entities)


class BereichsBelegt(DEEntityBase, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(coord, f"{area_id}:belegt", area_id, "belegt")
        self._area_id = area_id

    @property
    def is_on(self) -> bool:
        return self.coord.areas[self._area_id].belegt


class Rücksicht(DEEntityBase, BinarySensorEntity):
    _attr_icon = "mdi:sleep"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(coord, f"{area_id}:rücksicht", area_id, "rücksicht")
        self._area_id = area_id

    @property
    def is_on(self) -> bool:
        return self.coord.areas[self._area_id].ruecksicht.aktiv


class Override(DEEntityBase, BinarySensorEntity):
    _attr_icon = "mdi:hand-back-right"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(coord, f"{area_id}:override", area_id, "manueller", "eingriff")
        self._area_id = area_id

    @property
    def is_on(self) -> bool:
        rt = self.coord.areas[self._area_id]
        return rt.override_aktiv(datetime.now())
