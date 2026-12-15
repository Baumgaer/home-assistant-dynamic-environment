"""Dynamic Environment integration for Home Assistant.

See docs/PLAN.md for the architecture. This module wires the config entry
lifecycle and the domain services; logic lives in engine/, domains/,
entities/ and coordinator.py.
"""

from __future__ import annotations

import logging
from datetime import datetime
from functools import partial
from pathlib import Path

import voluptuous as vol
import yaml
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryNotReady, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import (
    DATA_DIR,
    DOMAIN,
    DOMAIN_TASKS,
    RULESETS_USER_DIR,
    SERVICE_EXPORT,
    SERVICE_IMPORT,
    SERVICE_NOTIFY,
    SERVICE_PAUSE_CLEAN,
    SERVICE_RECOMPUTE,
    SERVICE_RELEASE_OVERRIDE,
    SERVICE_RELOAD,
    SERVICE_RESUME_CLEAN,
    SERVICE_SCHEDULE_CLEAN,
    SERVICE_SET_OVERRIDE,
    SERVICE_UNSCHEDULE_CLEAN,
)
from .coordinator import DynamicEnvironmentCoordinator
from .editor import APPLY_AFTER_SAVE_S, async_setup_editor, consume_editor_save
from .groups import async_sync_groups
from .models import ConfigError
from .store import ConfigStore

_LOGGER = logging.getLogger(__name__)


def _prune_area_devices(
    hass: HomeAssistant, entry: ConfigEntry, coord: DynamicEnvironmentCoordinator
) -> None:
    """Drop per-room controller devices whose area left the config (D-2026-27).

    Runs on every setup, before the platforms recreate the current set —
    covers removed areas whichever way the config changed.
    """
    from homeassistant.helpers import device_registry as dr

    devices = dr.async_get(hass)
    # disabled rooms are not live (D-2026-77) — their device goes too
    keep = {(DOMAIN, f"area:{area_id}") for area_id in coord.config.live_areas()}
    for dev in dr.async_entries_for_config_entry(devices, entry.entry_id):
        own_area_ids = any(
            kind == DOMAIN and key.startswith("area:") for kind, key in dev.identifiers
        )
        if not own_area_ids:
            continue
        if not dev.identifiers & keep:
            devices.async_remove_device(dev.id)


def _prune_stale_entries(
    hass: HomeAssistant, entry: ConfigEntry, coord: DynamicEnvironmentCoordinator
) -> None:
    """Remove registry entries of ours that no platform provided (D-2026-27).

    A controller switched off in the editor (or an area removed through
    YAML/services) must not leave orphan ``unavailable`` entities behind —
    the platforms book every unique id they create in this setup; anything
    of ours in the registry that is not on that list is stale.
    """
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    needle = f"{DOMAIN}:{entry.entry_id}:"
    for entity_id, reg_entry in list(registry.entities.items()):
        if reg_entry.config_entry_id != entry.entry_id:
            continue
        uid = reg_entry.unique_id or ""
        if uid.startswith(needle) and uid not in coord.provided_unique_ids:
            registry.async_remove(entity_id)


def _place_area_devices(
    hass: HomeAssistant, entry: ConfigEntry, coord: DynamicEnvironmentCoordinator
) -> None:
    """Put each room device inside its HA area (D-2026-27).

    ``DeviceInfo`` cannot carry an ``area_id`` (it is a post-creation
    field), so the entity platforms create the devices and this step
    places them — making each room show as a device on its own dashboard.
    """
    from homeassistant.helpers import area_registry as area_registry
    from homeassistant.helpers import device_registry as dr

    devices = dr.async_get(hass)
    areas = area_registry.async_get(hass)
    for area_id in coord.config.live_areas():
        if areas.async_get_area(area_id) is None:
            continue
        dev = devices.async_get_device_by_identifier(
            (DOMAIN, f"area:{area_id}"), entry.entry_id
        )
        if dev is not None and dev.area_id != area_id:
            devices.async_update_device(dev.id, area_id=area_id)


PLATFORMS = [
    Platform.SELECT,
    Platform.NUMBER,
    Platform.SWITCH,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]

_DATA: str = "entries"
_SERVICES: str = "services_registered"


def _coordinator(hass: HomeAssistant) -> DynamicEnvironmentCoordinator:
    """The single entry's coordinator (personal system by design)."""
    for coord in hass.data[DOMAIN][_DATA].values():
        return coord
    raise ConfigEntryNotReady("dynamic_environment entry not set up")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    try:
        store = ConfigStore(hass, entry)
    except ConfigError as err:
        raise ConfigEntryNotReady(f"invalid configuration: {err}") from err
    coord = DynamicEnvironmentCoordinator(hass, entry, store)
    store.add_listener(coord.config_changed)
    try:
        await coord.async_setup()
    except ConfigError as err:
        raise ConfigEntryNotReady(f"invalid configuration: {err}") from err
    entry.async_on_unload(coord.async_shutdown_sync)

    hass.data.setdefault(DOMAIN, {_DATA: {}, _SERVICES: False})
    hass.data[DOMAIN][_DATA][entry.entry_id] = coord
    _prune_area_devices(hass, entry, coord)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _prune_stale_entries(hass, entry, coord)
    _place_area_devices(hass, entry, coord)
    await async_sync_groups(hass, coord)
    _async_register_services(hass)
    entry.async_on_unload(partial(_drop_services, hass))
    await async_setup_editor(hass)
    # The editor panel deliberately survives entry reloads: it is an
    # instance-level UI (saving a configuration reloads the entry, and the
    # user should stay on the panel). Without a configured entry it just
    # shows its "no entry" status.
    if consume_editor_save(entry.entry_id):
        # the save pressed "apply" (D-2026-99): with setup finished, the
        # house re-asserts what the saved configuration asks for — the
        # household sees the change while editing it
        def _apply_saved(_now: datetime) -> None:
            coord.request_reapply()

        entry.async_on_unload(async_call_later(hass, APPLY_AFTER_SAVE_S, _apply_saved))
    for error in coord.rules.errors:
        _LOGGER.warning("ruleset problem: %s", error)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN][_DATA].pop(entry.entry_id, None)
    return unload_ok


# ---------------------------------------------------------------------------
# Services (registered once, operate on the single entry)
# ---------------------------------------------------------------------------
_ALL_SERVICES = (
    SERVICE_RELOAD,
    SERVICE_RECOMPUTE,
    SERVICE_EXPORT,
    SERVICE_IMPORT,
    SERVICE_NOTIFY,
    SERVICE_SET_OVERRIDE,
    SERVICE_RELEASE_OVERRIDE,
    SERVICE_SCHEDULE_CLEAN,
    SERVICE_UNSCHEDULE_CLEAN,
    SERVICE_PAUSE_CLEAN,
    SERVICE_RESUME_CLEAN,
)


def _drop_services(hass: HomeAssistant) -> None:
    for name in _ALL_SERVICES:
        if hass.services.has_service(DOMAIN, name):
            hass.services.async_remove(DOMAIN, name)
    hass.data[DOMAIN][_SERVICES] = False


def _async_register_services(hass: HomeAssistant) -> None:
    data = hass.data.setdefault(DOMAIN, {_DATA: {}, _SERVICES: False})
    if data[_SERVICES]:
        return
    data[_SERVICES] = True

    async def handle_reload(call: ServiceCall) -> None:
        coord = _coordinator(hass)
        errors = await coord.async_reload_rules()
        notification = (
            f"Rulesets reloaded, {len(errors)} errors - see the log."
            if errors
            else "Rulesets reloaded."
        )
        hass.async_create_task(
            hass.services.async_call(
                "persistent_notification",
                "create",
                {"title": "Dynamic Environment", "message": notification},
                blocking=False,
            )
        )

    async def handle_recompute(call: ServiceCall) -> None:
        await _coordinator(hass).force_recompute()

    async def handle_export(call: ServiceCall) -> None:
        coord = _coordinator(hass)
        stamp = dt_util.now().strftime("%Y%m%d_%H%M%S")
        target = Path(hass.config.path(DATA_DIR)) / f"export_{stamp}.yaml"
        user_rules: dict[str, str] = {}
        user_dir = Path(hass.config.path(DATA_DIR, RULESETS_USER_DIR))

        def write_export() -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            if user_dir.is_dir():
                for path in sorted(user_dir.glob("*.yaml")):
                    user_rules[path.name] = path.read_text("utf-8")
            payload = {
                "exported": dt_util.now().isoformat(timespec="seconds"),
                "configuration": dict(coord.entry.data),
                "user_rulesets": user_rules,
            }
            target.write_text(
                yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), "utf-8"
            )

        await hass.async_add_executor_job(write_export)
        _LOGGER.info("export written to %s", target)

    async def handle_import(call: ServiceCall) -> None:
        path = Path(call.data["file"])
        if not path.is_absolute():
            path = Path(hass.config.path(DATA_DIR)) / call.data["file"]
        raw = await hass.async_add_executor_job(path.read_text, "utf-8")
        payload = yaml.safe_load(raw)
        config = payload["configuration"]
        store = _coordinator(hass).store
        store.replace(config)
        user_rules = payload.get("user_rulesets") or {}
        if user_rules:
            user_dir = Path(hass.config.path(DATA_DIR, RULESETS_USER_DIR))

            def write_rules() -> None:
                user_dir.mkdir(parents=True, exist_ok=True)
                for name, text in user_rules.items():
                    (user_dir / name).write_text(text, "utf-8")

            await hass.async_add_executor_job(write_rules)
            await _coordinator(hass).async_reload_rules()

    def _cleaning_controller(coord: DynamicEnvironmentCoordinator):
        tasks = coord._controller_for(DOMAIN_TASKS)
        if tasks is None:
            raise ServiceValidationError("cleaning is not configured for this house")
        return tasks

    def _cleaning_area(coord: DynamicEnvironmentCoordinator, area_id: str) -> None:
        if area_id not in coord.config.live_areas():
            raise ServiceValidationError(f"unknown area '{area_id}'")
        if not coord.config.areas[area_id].domain_enabled(DOMAIN_TASKS):
            raise ServiceValidationError(
                f"cleaning is switched off for area '{area_id}'"
            )

    def _cleaning_areas(
        coord: DynamicEnvironmentCoordinator, area_ids: list[str]
    ) -> None:
        for area_id in area_ids:
            _cleaning_area(coord, area_id)

    async def handle_schedule_clean(call: ServiceCall) -> None:
        """Queue rooms for cleaning (D-2026-97): they run in the order
        given, ahead of the calendar's bookings — one call may name
        several rooms at once."""
        coord = _coordinator(hass)
        _cleaning_areas(coord, call.data["area_id"])
        await _cleaning_controller(coord).async_schedule_rooms(call.data["area_id"])
        await coord.force_recompute()

    async def handle_unschedule_clean(call: ServiceCall) -> None:
        """Take rooms off the plan (D-2026-97) — queued ones leave the
        queue, a running one is sent home; without the rooms field
        every running room stops and the queue stays."""
        coord = _coordinator(hass)
        area_ids = call.data.get("area_id") or None
        if area_ids is not None:
            _cleaning_areas(coord, area_ids)
        await _cleaning_controller(coord).async_unschedule_rooms(area_ids)
        await coord.force_recompute()

    async def handle_pause_clean(call: ServiceCall) -> None:
        """Pause running rooms (D-2026-97): the booking waits, the
        run's clocks stand still; without the rooms field every
        running room pauses."""
        coord = _coordinator(hass)
        area_ids = call.data.get("area_id") or None
        if area_ids is not None:
            _cleaning_areas(coord, area_ids)
        await _cleaning_controller(coord).async_pause_rooms(area_ids)
        await coord.force_recompute()

    async def handle_resume_clean(call: ServiceCall) -> None:
        """Send paused rooms on (D-2026-97); without the rooms field
        every paused room resumes."""
        coord = _coordinator(hass)
        area_ids = call.data.get("area_id") or None
        if area_ids is not None:
            _cleaning_areas(coord, area_ids)
        await _cleaning_controller(coord).async_resume_rooms(area_ids)
        await coord.force_recompute()

    async def handle_notify(call: ServiceCall) -> None:
        coord = _coordinator(hass)
        controller = coord._controller_for("notifications")
        if controller is None:
            return
        await controller.async_notify(
            call.data["message"],
            urgency=call.data.get("urgency", "warning"),
            title=call.data.get("title"),
        )

    async def handle_override(call: ServiceCall) -> None:
        coord = _coordinator(hass)
        coord.open_override(call.data["area"], float(call.data["minutes"]))

    async def handle_release_override(call: ServiceCall) -> None:
        coord = _coordinator(hass)
        entity_ids = call.data.get("entity_id")
        if isinstance(entity_ids, str):
            entity_ids = [entity_ids]
        coord.release_holds(entity_ids, call.data.get("area"))

    hass.services.async_register(DOMAIN, SERVICE_RELOAD, handle_reload)
    hass.services.async_register(DOMAIN, SERVICE_RECOMPUTE, handle_recompute)
    hass.services.async_register(DOMAIN, SERVICE_EXPORT, handle_export)
    hass.services.async_register(
        DOMAIN,
        SERVICE_IMPORT,
        handle_import,
        vol.Schema({vol.Required("file"): str}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_NOTIFY,
        handle_notify,
        vol.Schema(
            {
                vol.Required("message"): str,
                vol.Optional("urgency", default="warning"): vol.In(
                    ["info", "warning", "critical"]
                ),
                vol.Optional("title"): str,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_OVERRIDE,
        handle_override,
        vol.Schema(
            {
                vol.Required("area"): str,
                vol.Optional("minutes", default=90): vol.Coerce(float),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RELEASE_OVERRIDE,
        handle_release_override,
        vol.Schema(
            {
                vol.Optional("entity_id"): vol.Any(str, [str]),
                vol.Optional("area"): str,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SCHEDULE_CLEAN,
        handle_schedule_clean,
        vol.Schema({vol.Required("area_id"): vol.All(cv.ensure_list, [str])}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_UNSCHEDULE_CLEAN,
        handle_unschedule_clean,
        vol.Schema({vol.Optional("area_id"): vol.All(cv.ensure_list, [str])}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_PAUSE_CLEAN,
        handle_pause_clean,
        vol.Schema({vol.Optional("area_id"): vol.All(cv.ensure_list, [str])}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESUME_CLEAN,
        handle_resume_clean,
        vol.Schema({vol.Optional("area_id"): vol.All(cv.ensure_list, [str])}),
    )
