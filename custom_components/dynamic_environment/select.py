"""Mode selects: house level + one per area (plan §2, §10)."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CLASS_TRANSIT, DOMAIN, MODE_MANUAL
from .coordinator import DynamicEnvironmentCoordinator
from .engine.modes import house_options, room_options, transit_options
from .entities import DEEntityBase, async_precreate


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coord: DynamicEnvironmentCoordinator = hass.data[DOMAIN]["entries"][entry.entry_id]
    entities: list[SelectEntity] = [HouseModeSelect(coord)]
    for area_id in coord.config.live_areas():
        entities.append(AreaModeSelect(coord, area_id))
    async_precreate(hass, entry, "select", entities)
    async_add_entities(entities)


class HouseModeSelect(DEEntityBase, SelectEntity):
    """``select.dynamic_environment_house_mode``."""

    _attr_icon = "mdi:home-floor-a"

    def __init__(self, coord: DynamicEnvironmentCoordinator) -> None:
        super().__init__(coord, "house:mode", "house_mode", "house_mode")
        self._attr_options = house_options()

    @property
    def current_option(self) -> str:
        return self.coord.house.select_value

    async def async_select_option(self, option: str) -> None:
        if option not in self._attr_options:
            raise ValueError(option)
        self.coord.async_set_select(None, option)


class AreaModeSelect(DEEntityBase, SelectEntity):
    """Per-area mode select with the class-dependent sentinel option."""

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord, f"{area_id}:mode", "area_mode", area_id, "mode", area_id=area_id
        )
        self._area_id = area_id
        area_class = coord.config.areas[area_id].area_class
        options = transit_options() if area_class == CLASS_TRANSIT else room_options()
        self._attr_options = list(options)
        if MODE_MANUAL not in self._attr_options:  # defensive: always selectable
            self._attr_options.append(MODE_MANUAL)

    @property
    def current_option(self) -> str:
        return self.coord.areas[self._area_id].select_value

    async def async_select_option(self, option: str) -> None:
        if option not in self._attr_options:
            raise ValueError(option)
        self.coord.async_set_select(self._area_id, option)
