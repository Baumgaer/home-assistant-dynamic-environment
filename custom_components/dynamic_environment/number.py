"""Bound number entities (``bounds``) for the enabled domains per area."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import BOUNDS, BOUNDS_BY_DOMAIN, COVER_PERCENT_BOUNDS, DOMAIN
from .coordinator import DynamicEnvironmentCoordinator
from .entities import DEEntityBase, async_precreate
from .models import ConfigError


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coord: DynamicEnvironmentCoordinator = hass.data[DOMAIN]["entries"][entry.entry_id]
    entities: list[NumberEntity] = []
    for area_id, area in coord.config.live_areas().items():
        for domain in (d for d in area.domains if area.domain_enabled(d)):
            for bound_name in BOUNDS_BY_DOMAIN.get(domain, ()):
                entities.append(Bound(coord, area_id, bound_name))
    async_precreate(hass, entry, "number", entities)
    async_add_entities(entities)


class Bound(DEEntityBase, NumberEntity):
    """One bound; writes go through the store and persist instantly."""

    _attr_mode = NumberMode.BOX

    def __init__(
        self, coord: DynamicEnvironmentCoordinator, area_id: str, bound: str
    ) -> None:
        spec = BOUNDS[bound]
        super().__init__(
            coord,
            f"{area_id}:bound:{bound}",
            f"bound_{bound}",
            area_id,
            bound,
            area_id=area_id,
        )
        self._area_id = area_id
        self._bound = bound
        self._mirror = bound in COVER_PERCENT_BOUNDS
        self._attr_native_min_value = spec.min
        self._attr_native_max_value = spec.max
        self._attr_native_step = spec.step
        self._attr_native_unit_of_measurement = spec.unit

    @property
    def native_value(self) -> float:
        value = self.coord.bound(self._area_id, self._bound)
        # dashboard parity (D-2026-100): shading percents show as the
        # room's own cover cards will count them — the complement for
        # HA-conventioned covers, the stored number untouched for
        # devices that count from the open end
        if self._mirror and self.coord.shading_shows_open(self._area_id):
            return 100 - value
        return value

    async def async_set_native_value(self, value: float) -> None:
        if self._mirror and self.coord.shading_shows_open(self._area_id):
            value = 100 - value
        value = max(
            self._attr_native_min_value, min(value, self._attr_native_max_value)
        )

        def apply(cfg) -> None:  # cfg: HouseConfig
            cfg.areas[self._area_id].bounds[self._bound] = value

        try:
            self.coord.store.mutate(apply)
        except ConfigError as err:
            raise ValueError(str(err)) from err
