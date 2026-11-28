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

from .const import CLASS_TRANSIT, DOMAIN
from .coordinator import DynamicEnvironmentCoordinator
from .entities import DEEntityBase, async_precreate


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coord: DynamicEnvironmentCoordinator = hass.data[DOMAIN]["entries"][entry.entry_id]
    entities: list[SensorEntity] = [HouseSourceSensor(coord)]
    for area_id, area in coord.config.areas.items():
        entities.extend(
            [
                AreaLuxSensor(coord, area_id),
                OccupiedForSensor(coord, area_id),
                AwayInSensor(coord, area_id),
                ReheatRateSensor(coord, area_id),
            ]
        )
        if area.area_class == CLASS_TRANSIT:
            entities.append(DerivedModeSensor(coord, area_id))
    async_precreate(hass, entry, "sensor", entities)
    async_add_entities(entities)


class HouseSourceSensor(DEEntityBase, SensorEntity):
    """Which source currently decides the house mode (debug aid)."""

    _attr_icon = "mdi:source-branch"

    def __init__(self, coord: DynamicEnvironmentCoordinator) -> None:
        super().__init__(
            coord, "house:source", "house_mode_source", "house_mode", "source"
        )

    @property
    def native_value(self) -> str:
        return self.coord.house.source


class DerivedModeSensor(DEEntityBase, SensorEntity):
    """The derived mode of a transit area (read-only twin of the select)."""

    _attr_icon = "mdi:call-split"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:derived",
            "derived_mode",
            area_id,
            "derived",
            "mode",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def native_value(self) -> str:
        return self.coord.areas[self._area_id].mode


class AreaLuxSensor(DEEntityBase, SensorEntity):
    """Smoothed room illuminance (legacy ``geglaettet`` successor)."""

    _attr_device_class = SensorDeviceClass.ILLUMINANCE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "lx"  # UnitOfIlluminance removed in 2026.x

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord, f"{area_id}:lux", "lux", area_id, "lux", area_id=area_id
        )
        self._area_id = area_id

    @property
    def native_value(self) -> float | None:
        value = self.coord.areas[self._area_id].lux
        return round(value) if value is not None else None


class OccupiedForSensor(DEEntityBase, SensorEntity):
    """Continuous presence in minutes (``occupied_for_min`` fact)."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_icon = "mdi:timer-outline"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:occupied_for",
            "occupied_for",
            area_id,
            "occupied",
            "for",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def native_value(self) -> float | None:
        value = self.coord.areas[self._area_id].presence_min
        return round(value, 1) if value is not None else None


class AwayInSensor(DEEntityBase, SensorEntity):
    """Minutes until the earliest expected presence (reheat driver)."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_icon = "mdi:alarm-check"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:away_in",
            "away_in",
            area_id,
            "away",
            "in",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def native_value(self) -> float | None:
        value = self.coord.areas[self._area_id].away_in_min
        return round(value, 1) if value is not None else None


class ReheatRateSensor(DEEntityBase, SensorEntity):
    """Learned heating rate K/h (plan §6), ``unknown`` until first ramp."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = f"K/{UnitOfTime.HOURS}"
    _attr_icon = "mdi:thermometer-chevron-up"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:reheat_rate",
            "reheat_rate",
            area_id,
            "reheat_rate",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def native_value(self) -> float | None:
        return self.coord.areas[self._area_id].reheat_rate
