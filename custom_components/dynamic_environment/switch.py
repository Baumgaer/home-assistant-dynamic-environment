"""Domain enable switches per area (plan §10 step 7)."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, V1_DOMAINS
from .coordinator import DynamicEnvironmentCoordinator
from .entities import DEEntityBase, async_precreate


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coord: DynamicEnvironmentCoordinator = hass.data[DOMAIN]["entries"][entry.entry_id]
    entities = [
        DomainSwitch(coord, area_id, domain)
        for area_id in coord.config.live_areas()
        for domain in V1_DOMAINS
    ]
    async_precreate(hass, entry, "switch", entities)
    async_add_entities(entities)


class DomainSwitch(DEEntityBase, SwitchEntity):
    """``switch.dynamic_environment_<area>_<domain>``."""

    def __init__(
        self, coord: DynamicEnvironmentCoordinator, area_id: str, domain: str
    ) -> None:
        super().__init__(
            coord,
            f"{area_id}:domain:{domain}",
            f"domain_{domain}",
            area_id,
            domain,
            area_id=area_id,
        )
        self._area_id = area_id
        self._domain = domain

    @property
    def is_on(self) -> bool:
        return self.coord.config.areas[self._area_id].domain_enabled(self._domain)

    async def async_turn_on(self, **kwargs) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set(False)

    async def _set(self, value: bool) -> None:
        def apply(cfg) -> None:  # cfg: HouseConfig
            cfg.areas[self._area_id].domains[self._domain] = value

        self.coord.store.mutate(apply)
