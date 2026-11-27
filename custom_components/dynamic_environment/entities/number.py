"""Bound number entities (``schranken``) for the enabled domains per area."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from ..const import BOUNDS, BOUNDS_BY_DOMAIN, CONF_LEARNED  # noqa: F401
from ..coordinator import DynamicEnvironmentCoordinator
from ..models import ConfigError
from . import DEEntityBase


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coord: DynamicEnvironmentCoordinator = hass.data["dynamic_environment"]["entries"][
        entry.entry_id
    ]
    entities: list[NumberEntity] = []
    for area_id, area in coord.config.areas.items():
        for domain in (d for d in area.domains if area.domain_enabled(d)):
            for bound_name in BOUNDS_BY_DOMAIN.get(domain, ()):
                entities.append(Schranke(coord, area_id, bound_name))
    async_add_entities(entities)


class Schranke(DEEntityBase, NumberEntity):
    """One bound; writes go through the store and persist instantly."""

    _attr_mode = NumberMode.BOX

    def __init__(
        self, coord: DynamicEnvironmentCoordinator, area_id: str, bound: str
    ) -> None:
        spec = BOUNDS[bound]
        super().__init__(coord, f"{area_id}:schranke:{bound}", area_id, bound)
        self._area_id = area_id
        self._bound = bound
        self._attr_native_min_value = spec.min
        self._attr_native_max_value = spec.max
        self._attr_native_step = spec.step
        self._attr_native_unit_of_measurement = spec.unit

    @property
    def native_value(self) -> float:
        return self.coord.bound(self._area_id, self._bound)

    async def async_set_native_value(self, value: float) -> None:
        value = max(
            self._attr_native_min_value, min(value, self._attr_native_max_value)
        )

        def apply(cfg) -> None:  # cfg: HouseConfig
            cfg.areas[self._area_id].schranken[self._bound] = value

        try:
            self.coord.store.mutate(apply)
        except ConfigError as err:
            raise ValueError(str(err)) from err
