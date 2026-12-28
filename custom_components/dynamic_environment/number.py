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
from .units import to_display, to_stored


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
        # temperature bounds speak the instance's unit system (D-2026-101,
        # read once at setup — changing the unit system reloads anyway);
        # the stored canon underneath stays Celsius
        self._temp = spec.temp
        self._delta = spec.temp == "delta"
        self._pct = spec.pct
        if spec.temp:
            self._unit = coord.hass.config.units.temperature_unit
            self._attr_native_unit_of_measurement = self._unit
            self._attr_native_min_value = to_display(spec.min, self._unit, self._delta)
            self._attr_native_max_value = to_display(spec.max, self._unit, self._delta)
            # a step is a difference whatever the bound is
            self._attr_native_step = to_display(spec.step, self._unit, True)
        else:
            # a fraction bound speaks percent on the dashboard too
            # (D-2026-168) — the stored canon underneath stays a factor
            self._attr_native_min_value = (
                round(spec.min * 100, 4) if spec.pct else spec.min
            )
            self._attr_native_max_value = (
                round(spec.max * 100, 4) if spec.pct else spec.max
            )
            self._attr_native_step = (
                round(spec.step * 100, 4) if spec.pct else spec.step
            )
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
        if self._temp:
            return to_display(value, self._unit, self._delta)
        if self._pct:
            return round(value * 100, 2)
        return value

    async def async_set_native_value(self, value: float) -> None:
        if self._mirror and self.coord.shading_shows_open(self._area_id):
            value = 100 - value
        value = max(
            self._attr_native_min_value, min(value, self._attr_native_max_value)
        )
        if self._temp:
            value = to_stored(value, self._unit, self._delta)
        if self._pct:
            value = round(value / 100, 6)

        def apply(cfg) -> None:  # cfg: HouseConfig
            cfg.areas[self._area_id].bounds[self._bound] = value

        try:
            self.coord.store.mutate(apply)
        except ConfigError as err:
            raise ValueError(str(err)) from err
