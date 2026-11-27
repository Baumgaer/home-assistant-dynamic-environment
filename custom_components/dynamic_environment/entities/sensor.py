"""Fact sensors: resolved modes, occupancy duration, lux, learned rates."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from ..const import CLASS_TRANSIT
from ..coordinator import DynamicEnvironmentCoordinator
from . import DEEntityBase


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coord: DynamicEnvironmentCoordinator = hass.data["dynamic_environment"]["entries"][
        entry.entry_id
    ]
    entities: list[SensorEntity] = [HausQuelle(coord)]
    for area_id, area in coord.config.areas.items():
        entities.extend(
            [
                BereichsLux(coord, area_id),
                BelegtSeit(coord, area_id),
                ErwaertetAb(coord, area_id),
                Aufheizrate(coord, area_id),
            ]
        )
        if area.klasse == CLASS_TRANSIT:
            entities.append(AbgeleiteterModus(coord, area_id))
    async_add_entities(entities)


class HausQuelle(DEEntityBase, SensorEntity):
    """Which source currently decides the house mode (debug aid)."""

    _attr_icon = "mdi:source-branch"

    def __init__(self, coord: DynamicEnvironmentCoordinator) -> None:
        super().__init__(coord, "haus:quelle", "hausmodus", "quelle")

    @property
    def native_value(self) -> str:
        return self.coord.house.quelle


class AbgeleiteterModus(DEEntityBase, SensorEntity):
    """The derived mode of a transit area (read-only twin of the select)."""

    _attr_icon = "mdi:call-split"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord, f"{area_id}:abgeleitet", area_id, "abgeleiteter", "modus"
        )
        self._area_id = area_id

    @property
    def native_value(self) -> str:
        return self.coord.areas[self._area_id].mode


class BereichsLux(DEEntityBase, SensorEntity):
    """Smoothed room illuminance (legacy ``geglaettet`` successor)."""

    _attr_device_class = SensorDeviceClass.ILLUMINANCE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "lx"  # UnitOfIlluminance removed in 2026.x

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(coord, f"{area_id}:lux", area_id, "lux")
        self._area_id = area_id

    @property
    def native_value(self) -> float | None:
        value = self.coord.areas[self._area_id].lux
        return round(value) if value is not None else None


class BelegtSeit(DEEntityBase, SensorEntity):
    """Continuous presence in minutes (``belegt_seit_min`` fact)."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_icon = "mdi:timer-outline"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(coord, f"{area_id}:belegt_seit", area_id, "belegt", "seit")
        self._area_id = area_id

    @property
    def native_value(self) -> float | None:
        value = self.coord.areas[self._area_id].praesenz_min
        return round(value, 1) if value is not None else None


class ErwaertetAb(DEEntityBase, SensorEntity):
    """Minutes until the earliest expected presence (reheat driver)."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_icon = "mdi:alarm-check"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(coord, f"{area_id}:erwartet_ab", area_id, "erwartet", "ab")
        self._area_id = area_id

    @property
    def native_value(self) -> float | None:
        value = self.coord.areas[self._area_id].erwartet_ab_min
        return round(value, 1) if value is not None else None


class Aufheizrate(DEEntityBase, SensorEntity):
    """Learned heating rate K/h (plan §6), ``unknown`` until first ramp."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = f"K/{UnitOfTime.HOURS}"
    _attr_icon = "mdi:thermometer-chevron-up"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(coord, f"{area_id}:aufheizrate", area_id, "aufheizrate")
        self._area_id = area_id

    @property
    def native_value(self) -> float | None:
        return self.coord.areas[self._area_id].aufheizrate
