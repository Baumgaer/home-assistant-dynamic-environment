"""Fact sensors: resolved modes, occupancy duration, lux, learned rates,
and the diagnostics pair that lays the whole decision state bare."""

from __future__ import annotations

from datetime import datetime, timedelta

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
from .engine.timeutil import in_window, minutes_of
from .entities import DEEntityBase, async_precreate


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coord: DynamicEnvironmentCoordinator = hass.data[DOMAIN]["entries"][entry.entry_id]
    entities: list[SensorEntity] = [
        HouseSourceSensor(coord),
        HouseDiagnosticsSensor(coord),
    ]
    for area_id, area in coord.config.areas.items():
        entities.extend(
            [
                AreaLuxSensor(coord, area_id),
                OccupiedForSensor(coord, area_id),
                AwayInSensor(coord, area_id),
                ReheatRateSensor(coord, area_id),
                AreaDiagnosticsSensor(coord, area_id),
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


class HouseDiagnosticsSensor(DEEntityBase, SensorEntity):
    """The raw world the automation acts on — one copy-pasteable entity.

    The state names the sun and sky the house currently believes in; the
    attributes hold every house-level fact (mode, presence, weather,
    price, night rest, the hand-control window) so a support request can
    simply quote this entity instead of guessing (D-2026-65).
    """

    _attr_icon = "mdi:sun-clock"

    def __init__(self, coord: DynamicEnvironmentCoordinator) -> None:
        super().__init__(
            coord,
            "house:diagnostics",
            "house_diagnostics",
            "house",
            "diagnostics",
        )

    @property
    def native_value(self) -> str:
        house = self.coord.house
        if house.elevation is None or house.azimuth is None:
            return "no sun position"
        return (
            f"sun {house.elevation:+.1f}° · az {house.azimuth:.0f}°"
            f" · {house.weather_state or 'no sky report'}"
        )

    @property
    def extra_state_attributes(self) -> dict:
        house = self.coord.house
        now = datetime.now()
        return {
            "mode": house.mode,
            "mode_source": house.source,
            "elevation": house.elevation,
            "azimuth": house.azimuth,
            "weather_state": house.weather_state,
            "outdoor_lux": house.outdoor_lux,
            "outdoor_temperature": house.outdoor_temperature,
            "energy_price": house.energy_price,
            "at_home": house.at_home,
            "people_home": house.people_home,
            "security_mode": house.security_mode,
            "night_rest": in_window(
                minutes_of(now), *self.coord.config.global_.night_rest
            ),
            "manual_release_h": self.coord.config.global_.manual_release_h,
        }


class AreaDiagnosticsSensor(DEEntityBase, SensorEntity):
    """Every controller's latest decision for one room (D-2026-65).

    The state shows the newest verdict of the tick; the attributes carry
    all domain verdicts with their facts, the room's world-model slice
    and the manual holds with the exact moment the auto-release of
    D-2026-62 will hand each device back to the house.
    """

    _attr_icon = "mdi:stethoscope"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:diagnostics",
            "diagnostics",
            area_id,
            "diagnostics",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def native_value(self) -> str:
        rt = self.coord.areas[self._area_id]
        latest = ("", "idle")
        for entry in rt.debug.values():
            if entry.get("at", "") >= latest[0]:
                latest = (entry.get("at", ""), entry.get("verdict", "idle"))
        return latest[1][:255]

    @property
    def extra_state_attributes(self) -> dict:
        coord = self.coord
        rt = coord.areas[self._area_id]
        hours = coord.config.global_.manual_release_h
        held = {}
        for entity_id, last_hand in rt.held.items():
            release_at = last_hand + timedelta(hours=hours) if hours else None
            held[entity_id] = {
                "last_hand": last_hand.isoformat(timespec="seconds"),
                "releases_at": (
                    release_at.isoformat(timespec="seconds") if release_at else None
                ),
            }
        return {
            "decisions": rt.debug,
            "world": {
                "mode": rt.mode,
                "occupied": rt.occupied,
                "occupied_for_min": rt.presence_min,
                "away_in_min": rt.away_in_min,
                "people_in_room": rt.people_in_room,
                "sleeping": rt.sleeping,
                "wake_held": rt.wake_held,
                "consideration": rt.consideration.active,
                "lux": round(rt.lux) if rt.lux is not None else None,
                "temperature": rt.temperature,
                "preset": rt.preset_current,
                "override": rt.override_active(datetime.now()),
            },
            "held": held,
            "house": {
                "mode": coord.house.mode,
                "elevation": coord.house.elevation,
                "azimuth": coord.house.azimuth,
                "weather": coord.house.weather_state,
            },
        }
