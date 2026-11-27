"""Mode selects: house level + one per area (plan §2, §10)."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from ..const import CLASS_TRANSIT, MODE_MANUELL
from ..coordinator import DynamicEnvironmentCoordinator
from ..engine.modes import house_options, room_options, transit_options
from . import DEEntityBase


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coord: DynamicEnvironmentCoordinator = hass.data["dynamic_environment"]["entries"][
        entry.entry_id
    ]
    entities: list[SelectEntity] = [HausModus(coord)]
    for area_id in coord.config.areas:
        entities.append(RaumModus(coord, area_id))
    async_add_entities(entities)


class HausModus(DEEntityBase, SelectEntity):
    """``select.dynamic_environment_hausmodus``."""

    _attr_icon = "mdi:home-floor-a"

    def __init__(self, coord: DynamicEnvironmentCoordinator) -> None:
        super().__init__(coord, "haus:modus", "hausmodus")
        self._attr_options = house_options()

    @property
    def current_option(self) -> str:
        return self.coord.house.select_value

    async def async_select_option(self, option: str) -> None:
        if option not in self._attr_options:
            raise ValueError(option)
        self.coord.async_set_select(None, option)


class RaumModus(DEEntityBase, SelectEntity):
    """Per-area mode select with the class-dependent sentinel option."""

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(coord, f"{area_id}:modus", area_id, "modus")
        self._area_id = area_id
        klass = coord.config.areas[area_id].klasse
        options = transit_options() if klass == CLASS_TRANSIT else room_options()
        self._attr_options = list(options)
        if MODE_MANUELL not in self._attr_options:  # defensive: always selectable
            self._attr_options.append(MODE_MANUELL)

    @property
    def current_option(self) -> str:
        return self.coord.areas[self._area_id].select_value

    async def async_select_option(self, option: str) -> None:
        if option not in self._attr_options:
            raise ValueError(option)
        self.coord.async_set_select(self._area_id, option)
