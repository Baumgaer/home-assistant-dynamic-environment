"""Fact sensors: resolved modes, occupancy duration, lux, learned rates,
the cleaning state and plan (D-2026-97) and the diagnostics pair that
lays the whole decision state bare."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import ClassVar

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, DOMAIN_TASKS, MODE_MANUAL, MODE_REGISTRY, ROLE_CLEANER
from .coordinator import DynamicEnvironmentCoordinator
from .domains.heating import LADDER_ORDER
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
        HouseHypotheticalModeSensor(coord),
        HouseDiagnosticsSensor(coord),
        CleaningQueueSensor(coord),
    ]
    for area_id in coord.config.live_areas():
        entities.extend(
            [
                AreaLuxSensor(coord, area_id),
                AreaTemperatureSensor(coord, area_id),
                AreaModeSensor(coord, area_id),
                AreaHeatingPresetSensor(coord, area_id),
                OccupiedForSensor(coord, area_id),
                AwayForSensor(coord, area_id),
                AwayInSensor(coord, area_id),
                ReheatRateSensor(coord, area_id),
                DirtSensor(coord, area_id),
                LastCleanSensor(coord, area_id),
                NextAttemptSensor(coord, area_id),
                CleaningStateSensor(coord, area_id),
                HypotheticalModeSensor(coord, area_id),
                AreaDiagnosticsSensor(coord, area_id),
            ]
        )
    # every robot the floors name carries its own plan on its own device
    # (D-2026-138), next to the sensors the robot reports itself
    for cleaner in sorted(
        {
            floor.cleaner
            for floor in coord.config.global_.floors.values()
            if floor.cleaner
        }
    ):
        entities.append(CleanerPlanSensor(coord, cleaner))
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


class HypotheticalModeSensor(DEEntityBase, SensorEntity):
    """The mode Auto would make of this room right now (D-2026-120/121).

    Not the bare machine word but the day's face: *Morgen* through the
    wake bands, *Aktiv* on the bright plateau, *Abend* on the descent,
    *Ambiente* at the curve's floor — and *Energiespar* for a room long
    empty and actually running its setback. A room where somebody
    actually sleeps quotes its own night: *Schlafen* (D-2026-124).
    Every room quotes the same
    theory, so the state stands honestly beside the room's own select:
    actual *Manual* or *Focus* versus what the moment would have made
    of itself. ``source`` names the decider, ``base`` the unrefined
    resolution behind the face.
    """

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options: ClassVar[list[str]] = [m for m in MODE_REGISTRY if m != MODE_MANUAL]
    _attr_icon = "mdi:auto-mode"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:hypothetical",
            "hypothetical_mode",
            area_id,
            "hypothetical",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def native_value(self) -> str:
        return self.coord.areas[self._area_id].hypothetical_mode

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "source": self.coord.house.hypothetical_source,
            "base": self.coord.house.hypothetical_base,
        }


class HouseHypotheticalModeSensor(DEEntityBase, SensorEntity):
    """The same face-of-the-moment theory at house level (D-2026-120) —
    the house select shows *Auto*; this shows what Auto currently
    means."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options: ClassVar[list[str]] = [m for m in MODE_REGISTRY if m != MODE_MANUAL]
    _attr_icon = "mdi:auto-mode"

    def __init__(self, coord: DynamicEnvironmentCoordinator) -> None:
        super().__init__(
            coord,
            "house:hypothetical",
            "house_hypothetical_mode",
            "house_mode",
            "hypothetical",
        )

    @property
    def native_value(self) -> str:
        return self.coord.house.hypothetical_mode

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "source": self.coord.house.hypothetical_source,
            "base": self.coord.house.hypothetical_base,
        }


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


class AreaTemperatureSensor(DEEntityBase, SensorEntity):
    """The room's observed temperature (D-2026-126) — the number the
    heating reads, shown honestly instead of buried in the diagnostics
    text. Only rooms with a temperature source ever report."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:temperature",
            "temperature",
            area_id,
            "temperature",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def native_value(self) -> float | None:
        value = self.coord.areas[self._area_id].temperature
        return round(value, 1) if value is not None else None


class AreaModeSensor(DEEntityBase, SensorEntity):
    """The mode the room actually lives in (D-2026-126). The select is
    the will, the hypothetical sensor is the theory — this is reality:
    whatever the resolution house → room → transit produced, profile
    and rule demands included."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options: ClassVar[list[str]] = list(MODE_REGISTRY)
    _attr_icon = "mdi:shape"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord, f"{area_id}:mode", "mode", area_id, "mode", area_id=area_id
        )
        self._area_id = area_id

    @property
    def native_value(self) -> str:
        return self.coord.areas[self._area_id].mode


class AreaHeatingPresetSensor(DEEntityBase, SensorEntity):
    """What the heating ladder demands of this room right now
    (D-2026-126) — the honest answer to "why is it cold?". Distinct
    from the device's reported preset: anti-thrash may still be
    throttling, a human hold outranks the demand entirely (then the
    demand reads empty)."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options: ClassVar[list[str]] = list(LADDER_ORDER)
    _attr_icon = "mdi:radiator"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:heating_preset",
            "heating_preset",
            area_id,
            "heating",
            "preset",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def native_value(self) -> str | None:
        return self.coord.areas[self._area_id].preset_wanted


class AwayForSensor(DEEntityBase, SensorEntity):
    """Continuous absence in minutes (D-2026-126) — the mirror of
    ``occupied_for``: how long the room has been standing empty."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_icon = "mdi:timer-sand"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:away_for",
            "away_for",
            area_id,
            "away",
            "for",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def native_value(self) -> float | None:
        value = self.coord.areas[self._area_id].away_min
        return round(value, 1) if value is not None else None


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


def _tasks(coord: DynamicEnvironmentCoordinator):
    """The cleaning controller, while it exists (D-2026-94)."""
    from .domains.tasks import TasksController

    controller = next((c for c in coord.controllers if c.domain == DOMAIN_TASKS), None)
    return controller if isinstance(controller, TasksController) else None


class DirtSensor(DEEntityBase, SensorEntity):
    """How dirty this room is right now, 0-100 % (D-2026-177).

    The accumulation since the last honest clean — settling dust plus
    weighed use — made visible: a dashboard can see *why* the robot
    spared the kitchen today (use under its minimum) and *why* it rode
    uninvited once the maximum was past. The scheduler's own
    thresholds decide the cleaning; this sensor only explains it."""

    _attr_native_unit_of_measurement = "%"
    _attr_icon = "mdi:blur"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:dirt",
            "dirt",
            area_id,
            "dirt",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def native_value(self) -> int:
        rt = self.coord.areas.get(self._area_id)
        return rt.dirt if rt is not None else 0


class LastCleanSensor(DEEntityBase, SensorEntity):
    """When this room was last sent to be cleaned (D-2026-94).

    The dispatch-time day mark (D-2026-85) made visible: it stamps when
    the robot leaves, not when it docks — a failed attempt stamps too,
    which is exactly what tells a dashboard that the last send did not
    happen long ago without the room ever getting clean."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:robot-vacuum"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:last_clean",
            "last_clean",
            area_id,
            "last",
            "clean",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def native_value(self) -> datetime | None:
        tasks = _tasks(self.coord)
        return tasks.last_clean_for(self._area_id) if tasks else None


class NextAttemptSensor(DEEntityBase, SensorEntity):
    """When the next cleaning attempt is due (D-2026-94).

    Only while a failed attempt has a retry pending — a room that is
    clean, or one that was given up on, shows nothing rather than a
    misleading time."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:clock-alert-outline"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:next_attempt",
            "next_attempt",
            area_id,
            "next",
            "attempt",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def native_value(self) -> datetime | None:
        tasks = _tasks(self.coord)
        return tasks.next_attempt_for(self._area_id) if tasks else None


class CleaningStateSensor(DEEntityBase, SensorEntity):
    """What the robot does in this room right now (D-2026-97):
    ``cleaning``, ``paused`` or ``idle``.

    Successor of the ``…_cleaning`` binary sensor (D-2026-71), which
    could only answer yes or no — a paused run (D-2026-97) needs a
    third state. Per-room dispatch lights exactly that one room, a
    whole-house run every room its robot serves; ``paused`` shows while
    a run serving this room waits, whether ``pause_clean`` or a hand on
    the robot stopped it. ``cleaning`` begins with the dispatch, not
    with the robot's first metre (D-2026-141) — leaving the dock
    belongs to the run — and ``preparing`` shows while the household
    is asked to clear the way."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options: ClassVar[list[str]] = ["cleaning", "paused", "preparing", "idle"]
    _attr_icon = "mdi:robot-vacuum"

    def __init__(self, coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        super().__init__(
            coord,
            f"{area_id}:cleaning_state",
            "cleaning",
            area_id,
            "cleaning",
            area_id=area_id,
        )
        self._area_id = area_id

    @property
    def native_value(self) -> str:
        tasks = _tasks(self.coord)
        if tasks is not None:
            if tasks.is_paused(self._area_id):
                return "paused"
            if tasks.is_cleaning(self._area_id):
                return "cleaning"
            if tasks.is_preparing(self._area_id):
                return "preparing"
        return "idle"


class CleaningQueueSensor(DEEntityBase, SensorEntity):
    """The cleaning plan at a glance (D-2026-97): the rooms the hand
    has scheduled, in the order they will run.

    The state names them in order — running room first, then what
    waits behind it — and the ``queue`` attribute carries the same list
    as ``{area_id, room, state}`` entries with ``state`` one of
    ``running``, ``paused``, ``preparing`` or ``queued``; the running
    room also carries the robot's cleaning percentage where its device
    meters one (D-2026-140). Only what was
    *told* to go shows up: the calendar's open bookings run behind the
    hand queue and are not planned here."""

    _attr_icon = "mdi:format-list-numbered"

    def __init__(self, coord: DynamicEnvironmentCoordinator) -> None:
        super().__init__(
            coord, "house:cleaning_queue", "cleaning_queue", "cleaning", "queue"
        )

    def _plan(self) -> list[dict]:
        tasks = _tasks(self.coord)
        return tasks.cleaning_plan() if tasks else []

    @property
    def native_value(self) -> str:
        plan = self._plan()
        if not plan:
            return "idle"
        text = " → ".join(row["room"] for row in plan)
        return (text[:252] + "…") if len(text) > 255 else text

    @property
    def extra_state_attributes(self) -> dict:
        return {"queue": self._plan()}


def _cleaner_device(hass: HomeAssistant, cleaner: str) -> dr.DeviceEntry | None:
    """The robot's own device (D-2026-138), for an entity that should
    live on it. Devices belong to one config entry each, so this goes
    through ``Entity.device_entry`` — claiming the robot's identifiers
    would only grow a same-named shadow device. None when the robot is
    not registered yet; a reload attaches the plan later."""
    entry = er.async_get(hass).async_get(cleaner)
    if entry is None or entry.device_id is None:
        return None
    return dr.async_get(hass).async_get(entry.device_id)


class CleanerPlanSensor(DEEntityBase, SensorEntity):
    """What one robot still has on its schedule (D-2026-138): the
    cleaning plan's entries that resolve to this cleaner — the rooms
    running, preparing or queued for it — shown as the robot's own
    "cleaning planned" sensor on the robot's device.

    The house-wide ``…_cleaning_queue`` says what the household told
    the robots; this one answers for a single machine: whoever stands
    at the robot's card sees which rooms are waiting for it."""

    _attr_icon = "mdi:robot-vacuum"

    def __init__(self, coord: DynamicEnvironmentCoordinator, cleaner: str) -> None:
        slug = cleaner.split(".", 1)[-1]
        super().__init__(
            coord,
            f"cleaner_plan:{cleaner}",
            "cleaner_plan",
            "cleaning",
            "plan",
            slug,
        )
        self._cleaner = cleaner
        device = _cleaner_device(coord.hass, cleaner)
        if device is not None:
            self.device_entry = device

    def _plan(self) -> list[dict]:
        tasks = _tasks(self.coord)
        if not tasks:
            return []
        return [
            row
            for row in tasks.cleaning_plan()
            if self._cleaner in tasks.role(row["area_id"], ROLE_CLEANER)
        ]

    @property
    def native_value(self) -> str:
        plan = self._plan()
        if not plan:
            return "idle"
        text = " → ".join(row["room"] for row in plan)
        return (text[:252] + "…") if len(text) > 255 else text

    @property
    def extra_state_attributes(self) -> dict:
        return {"cleaner": self._cleaner, "plan": self._plan()}


def _live_reading(hass, entity_id: str) -> dict:
    """What the device physically reports right now — the actual side of
    the target/actual pair (D-2026-68)."""
    state = hass.states.get(entity_id)
    if state is None:
        return {"is": None}
    out: dict = {"is": state.state}
    attrs = state.attributes
    kind = entity_id.split(".", 1)[0]
    if kind == "cover" and isinstance(attrs.get("current_position"), int):
        out["position"] = attrs["current_position"]
    elif kind == "light" and isinstance(attrs.get("brightness"), int):
        out["brightness_pct"] = round(attrs["brightness"] / 255 * 100)
    elif kind == "climate":
        out["temperature"] = attrs.get("temperature")
    return out


def should_summary(coord, area_id: str) -> str:
    """One quotable line: what the integration currently wants here.

    Reads the desired ledger every command stamps (D-2026-68) — covers
    in their own closing degrees, lights by on/off, heating by setpoint
    — so the target state is visible without parsing verdicts.
    """
    rt = coord.areas[area_id]
    counts = {"down": 0, "up": 0, "partly": 0}
    lights = {"on": 0, "off": 0}
    heat: list[str] = []
    extra = 0
    for entry in rt.desired.values():
        domain = entry.get("domain")
        want = entry.get("want") or {}
        if domain == "shading":
            closing = entry.get("closing")
            if not isinstance(closing, int):
                counts["partly"] += 1
            elif closing >= 90:
                counts["down"] += 1
            elif closing <= 10:
                counts["up"] += 1
            else:
                counts["partly"] += 1
        elif domain == "lighting":
            service = str(entry.get("service", ""))
            if want.get("on") is False or service.endswith("turn_off"):
                lights["off"] += 1
            else:
                lights["on"] += 1
        elif domain == "heating":
            if want.get("temperature") is not None:
                heat.append(f"{float(want['temperature']):g}°")
            elif want.get("preset"):
                heat.append(str(want["preset"]))
            else:
                extra += 1
        else:
            extra += 1
    parts: list[str] = []
    covers = sum(counts.values())
    if covers:
        buckets = {w: n for w, n in counts.items() if n}
        if len(buckets) == 1:
            word = next(iter(buckets))
            parts.append(f"{covers} cover{'s' if covers != 1 else ''} {word}")
        else:
            parts.append(
                f"{covers} covers "
                + " ".join(f"{n} {word}" for word, n in buckets.items())
            )
    if lights["on"] and lights["off"]:
        parts.append(f"{lights['on']} lights on, {lights['off']} off")
    elif lights["on"]:
        parts.append(f"{lights['on']} light{'s' if lights['on'] != 1 else ''} on")
    elif lights["off"]:
        parts.append(f"{lights['off']} light{'s' if lights['off'] != 1 else ''} off")
    if heat:
        parts.append("heat " + "/".join(sorted(set(heat))))
    if extra:
        parts.append(f"{extra} more")
    return " · ".join(parts) if parts else "nothing demanded"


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
        now = dt_util.now()
        return {
            "mode": house.mode,
            "mode_source": house.source,
            "elevation": house.elevation,
            "azimuth": house.azimuth,
            "weather_state": house.weather_state,
            "outdoor_lux": house.outdoor_lux,
            "outdoor_uv": house.outdoor_uv,
            "outdoor_temperature": house.outdoor_temperature,
            "energy_price": house.energy_price,
            "at_home": house.at_home,
            "people_home": house.people_home,
            "security_mode": house.security_mode,
            "night_rest": in_window(
                minutes_of(now), *self.coord.config.global_.night_rest
            ),
            "manual_release_h": self.coord.config.global_.manual_release_h,
            # what the mode theory currently means per room: the mode Auto
            # resolved to there and the target the rooms now demand (D-2026-68)
            "rooms": {
                area_id: {
                    "mode": rt.mode,
                    "should": should_summary(self.coord, area_id),
                }
                for area_id, rt in sorted(self.coord.areas.items())
            },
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
        # the target, not one rolling verdict: what the integration demands
        # of this room right now (D-2026-68) — the verdicts live in the
        # ``decisions`` attribute
        return should_summary(self.coord, self._area_id)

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
                # the calm release (D-2026-149): the return is due but
                # waits for the automation's next movement of its kind
                "waiting": entity_id in rt.held_pending,
            }
        # target and actual per device, side by side (D-2026-68): ``want`` is
        # the last command on the wire, ``closing`` reads it in the
        # integration's own counting, ``is``/``position`` what the device
        # physically reports — a mismatch here is the bug worth reporting
        should = {
            entity_id: {**entry, **_live_reading(coord.hass, entity_id)}
            for entity_id, entry in sorted(rt.desired.items())
        }
        return {
            "decisions": rt.debug,
            "should": should,
            "world": {
                "mode": rt.mode,
                "occupied": rt.occupied,
                "presence_known": rt.presence_known,
                "occupied_for_min": rt.presence_min,
                "away_in_min": rt.away_in_min,
                "people_in_room": rt.people_in_room,
                "sleeping": rt.sleeping,
                "wake_held": rt.wake_held,
                "wake_released": rt.wake_released,
                "auto_night": rt.auto_night,
                "consideration": rt.consideration,
                "lux": round(rt.lux) if rt.lux is not None else None,
                "temperature": rt.temperature,
                "preset": rt.preset_current,
                "override": rt.override_active(dt_util.now()),
            },
            "held": held,
            "house": {
                "mode": coord.house.mode,
                "elevation": coord.house.elevation,
                "azimuth": coord.house.azimuth,
                "weather": coord.house.weather_state,
            },
        }
