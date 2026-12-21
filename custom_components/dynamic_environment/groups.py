"""Dashboard groups (D-2026-125).

The integration already knows which lamps belong to a room, which
blinds, and who opted out — so the dashboard does not have to be told
twice. On every setup the house maintains its helper groups: one
light group and one cover group per room (from the first member on —
the dashboard anchors on the group, and a group that already exists
is how a room grows a second lamp without a card redesign), plus the
house-wide aggregates.

The groups are ordinary Home Assistant helpers, walked into existence
through the very config flow the UI dialog uses — which keeps them
normal citizens: editable in the interface, visible to automations,
with a real brightness or position slider. Ownership is marked with a
unique id of ours, so a later sync finds exactly what it made:
membership follows the configuration, groups retire when a room does
(or when ``auto_groups`` goes off), and a user's own groups are never
touched.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ENTITIES
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import area_registry, floor_registry
from homeassistant.helpers import entity_registry as er

from .const import (
    DOMAIN,
    ROLE_AMBIENT_LIGHT,
    ROLE_BLINDS,
    ROLE_MAIN_LIGHT,
    ROLE_NIGHT_LIGHT,
    ROLE_TASK_LIGHT,
)

if TYPE_CHECKING:
    from .coordinator import DynamicEnvironmentCoordinator
    from .models import AreaConfig

_LOGGER = logging.getLogger(__name__)

#: the core integration whose config flow creates helpers
_GROUP_INTEGRATION = "group"

#: the roles whose lamps count as a room's lights
_LIGHT_ROLES = (
    ROLE_MAIN_LIGHT,
    ROLE_AMBIENT_LIGHT,
    ROLE_TASK_LIGHT,
    ROLE_NIGHT_LIGHT,
)

#: helper titles by server language — a helper's title is what the
#: dashboard shows, so it speaks the house's language
_TITLES: dict[str, dict[str, str]] = {
    "de": {"light": "Lampen", "cover": "Rollos"},
    "en": {"light": "Lights", "cover": "Blinds"},
}
_AGGREGATE_TITLES: dict[str, dict[str, str]] = {
    "de": {"light": "Alle Lampen", "cover": "Alle Rollos"},  # english-ok: titles
    "en": {"light": "All Lights", "cover": "All Blinds"},
}


@dataclass(frozen=True, slots=True)
class GroupPlan:
    """One group the house wants: identity, kind, title, members."""

    #: stable identity inside our unique-id namespace (survives renames)
    key: str
    #: "light" or "cover" — the helper's domain
    group_type: str
    #: helper title, in the house's language
    name: str
    members: tuple[str, ...]


def _owned(
    hass: HomeAssistant, coord: DynamicEnvironmentCoordinator
) -> dict[str, ConfigEntry]:
    """The group helpers this house created, keyed by their plan key."""
    needle = f"{DOMAIN}:{coord.entry.entry_id}:group:"
    owned: dict[str, ConfigEntry] = {}
    for entry in hass.config_entries.async_entries(_GROUP_INTEGRATION):
        uid = entry.unique_id or ""
        if uid.startswith(needle):
            owned[uid.removeprefix(needle)] = entry
    return owned


def _configured_members(area: AreaConfig) -> dict[str, list[str]]:
    """Devices the owner named for this room by hand (D-2026-155).

    A configured lamp or cover is the room's device even when Home
    Assistant never placed it inside the area — a lamp that waits to be
    clamped is configured, real and wanted on the dashboard, and only
    invisible to registry-based discovery. Decisions by name still
    outrank presence: opt-outs, retired facts and devices the owner
    moved to another role stay out of the group.
    """
    found: dict[str, list[str]] = {"light": [], "cover": []}

    def offer(entity_id: str) -> None:
        kind = entity_id.split(".", 1)[0]
        if kind not in found or not area.participates(entity_id):
            return
        if area.retired(entity_id):
            return
        conf = area.entities.get(entity_id)
        role = conf.role if conf is not None else ""
        if role and (
            role not in _LIGHT_ROLES if kind == "light" else role != ROLE_BLINDS
        ):
            return  # the owner moved this device somewhere else
        found[kind].append(entity_id)

    for entity_id in area.entities:
        offer(entity_id)
    for zone in area.zones.values():
        for zone_light in zone.lights:
            offer(zone_light.entity)
    return found


def _room_members(
    coord: DynamicEnvironmentCoordinator, area_id: str
) -> dict[str, list[str]]:
    """The room's lamps and blinds, opt-outs and retired entities gone.

    ``area.role`` already filters exclusions and opt-outs; and since
    D-2026-154 a switched-off domain contributes its devices too — the
    group is a dashboard handle, not a controller (D-2026-125 was
    always about giving cards a grip), so a room that armed no lighting
    still groups its lamps: whatever auto-discovery found in the area
    and whatever the owner configured for the room (D-2026-155). What
    a room withholds it withholds by name: opt-outs, retired facts and
    the room master switch (D-2026-77) still leave a group unbuilt or
    empty.
    """
    area = coord.config.areas[area_id]
    lights: list[str] = []
    for role in _LIGHT_ROLES:
        lights.extend(area.role(role))
    lights.extend(area.dashboard.get("light", []))
    covers: list[str] = list(area.role(ROLE_BLINDS))
    covers.extend(
        w.cover
        for w in area.all_windows()
        if w.cover is not None and area.participates(w.cover)
    )
    covers.extend(area.dashboard.get("cover", []))
    configured = _configured_members(area)
    lights.extend(configured["light"])
    covers.extend(configured["cover"])
    return {"light": sorted(set(lights)), "cover": sorted(set(covers))}


def desired_groups(
    hass: HomeAssistant, coord: DynamicEnvironmentCoordinator
) -> list[GroupPlan]:
    """Every group the current configuration asks for.

    A group is born with its first member — a one-lamp room gets its
    group too, because the dashboard references groups by entity id:
    the group is the handle a card survives the second lamp with.
    Only a room without a single member of a kind goes without; an
    empty aggregate has nothing to aggregate. Above the rooms stand the
    floors (D-2026-155) and above them the house aggregates ("All
    Lights", "All Blinds").
    """
    language = (hass.config.language or "en").split("-")[0]
    titles = _TITLES.get(language, _TITLES["en"])
    aggregates = _AGGREGATE_TITLES.get(language, _AGGREGATE_TITLES["en"])
    areas = area_registry.async_get(hass)
    floors_reg = floor_registry.async_get(hass)
    plans: list[GroupPlan] = []
    house: dict[str, set[str]] = {"light": set(), "cover": set()}
    by_floor: dict[str, dict[str, set[str]]] = {}
    for area_id, area in sorted(coord.config.live_areas().items()):
        members = _room_members(coord, area_id)
        ha_area = areas.async_get_area(area_id)
        display = (
            ha_area.name
            if ha_area is not None and ha_area.name
            else area_id.replace("_", " ").title()
        )
        for kind in ("light", "cover"):
            found = members[kind]
            house[kind].update(found)
            if area.floor:
                by_floor.setdefault(area.floor, {}).setdefault(kind, set()).update(
                    found
                )
            if not found:
                continue
            plans.append(
                GroupPlan(
                    key=f"{area_id}|{kind}",
                    group_type=kind,
                    name=f"{display} {titles[kind]}",
                    members=tuple(found),
                )
            )
    # floors aggregate their rooms' groups (D-2026-155) — one title may
    # be spoken once: a floor sharing its room's name yields no second
    # group, attribution elsewhere rides titles (D-2026-125)
    taken = {plan.name for plan in plans}
    for floor_id in sorted(by_floor):
        floor = floors_reg.async_get_floor(floor_id)
        floor_name = (
            floor.name
            if floor is not None and floor.name
            else floor_id.replace("_", " ").title()
        )
        for kind in ("light", "cover"):
            found = sorted(by_floor[floor_id].get(kind, set()))
            name = f"{floor_name} {titles[kind]}"
            if not found or name in taken:
                continue
            taken.add(name)
            plans.append(
                GroupPlan(
                    key=f"floor|{floor_id}|{kind}",
                    group_type=kind,
                    name=name,
                    members=tuple(found),
                )
            )
    for kind in ("light", "cover"):
        if not house[kind]:
            continue
        plans.append(
            GroupPlan(
                key=f"house|{kind}",
                group_type=kind,
                name=aggregates[kind],
                members=tuple(sorted(house[kind])),
            )
        )
    return plans


async def _create_group(
    hass: HomeAssistant, our_entry_id: str, plan: GroupPlan
) -> None:
    """Walk the helper-creation flow exactly as the UI dialog does."""
    flow = await hass.config_entries.flow.async_init(
        _GROUP_INTEGRATION, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"next_step_id": plan.group_type}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": plan.name, CONF_ENTITIES: list(plan.members)}
    )
    if result.get("type") != "create_entry":
        raise RuntimeError(f"group flow for '{plan.name}' ended in {result}")
    # the flow leaves the entry unmarked; the unique id says whose it is
    entry: ConfigEntry = result["result"]
    hass.config_entries.async_update_entry(
        entry, unique_id=f"{DOMAIN}:{our_entry_id}:group:{plan.key}"
    )


async def _update_group(
    hass: HomeAssistant, entry: ConfigEntry, members: tuple[str, ...]
) -> None:
    """Walk the helper-edit flow; finishing it reloads the helper.

    Surviving members keep the order the user gave them (the dialog
    offers a reorderable list), new ones join at the end.
    """
    current = list(entry.options.get(CONF_ENTITIES, []))
    wanted = set(members)
    kept = [e for e in current if e in wanted]
    kept += sorted(wanted - set(kept))
    if kept == current:
        return
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    if flow.get("type") == "form" and flow.get("step_id") == "init":
        flow = await hass.config_entries.options.async_configure(
            flow["flow_id"], user_input=None
        )
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {CONF_ENTITIES: kept}
    )
    if result.get("type") not in ("create_entry", "abort"):
        raise RuntimeError(f"group options flow ended in {result}")


def _watch_group_areas(
    hass: HomeAssistant, coord: DynamicEnvironmentCoordinator, names: dict[str, str]
) -> None:
    """Let freshly created groups find their room's dashboard.

    Helper entities arrive without a room; each of ours is placed into
    the room its plan names, the moment it is created. The plan title
    is the handle in that moment — the entry's own mark may still be
    in flight — and the title came from our plan, so attribution is
    exact and single-use. Aggregate groups stay house-level: they
    belong to no room in particular.
    """
    hub = hass.data[DOMAIN].setdefault("group_watch", {"names": {}, "stop": None})
    known = hub["names"].setdefault(coord.entry.entry_id, {})
    known.update(names)

    @callback
    def placed(event: Event) -> None:
        registry = er.async_get(hass)
        data = event.data
        for one in data if isinstance(data, list) else [data]:
            if one.get("action") != "create":
                continue
            reg_entry = registry.async_get(one["entity_id"])
            if reg_entry is None or reg_entry.config_entry_id is None:
                continue
            group = hass.config_entries.async_get_entry(reg_entry.config_entry_id)
            if group is None:
                continue
            key = known.pop(str(group.options.get("name", "")), None)
            if key is None:
                continue
            needle = f"{DOMAIN}:{coord.entry.entry_id}:group:"
            if not (group.unique_id or "").startswith(needle):
                # the entity beat our mark — carry it over here
                hass.config_entries.async_update_entry(
                    group, unique_id=f"{needle}{key}"
                )
            area_id, _, _kind = key.partition("|")
            if area_id == "house" or reg_entry.area_id == area_id:
                continue
            if area_registry.async_get(hass).async_get_area(area_id) is None:
                continue
            registry.async_update_entity(reg_entry.entity_id, area_id=area_id)

    if hub["stop"] is None:
        unsub = hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, placed)

        @callback
        def stop() -> None:
            hub["names"].clear()
            hub["stop"] = None
            unsub()

        hub["stop"] = stop
        coord.entry.async_on_unload(stop)


async def async_sync_groups(
    hass: HomeAssistant, coord: DynamicEnvironmentCoordinator
) -> None:
    """Bring the house's groups to what the configuration says.

    Dashboard sugar, so it never breaks the house: every failure is
    logged and passed over.
    """
    try:
        owned = _owned(hass, coord)
        if not coord.config.global_.auto_groups:
            for entry in owned.values():  # switched off — sweep ours away
                await hass.config_entries.async_remove(entry.entry_id)
            return
        desired = desired_groups(hass, coord)
        _watch_group_areas(hass, coord, {plan.name: plan.key for plan in desired})
        for plan in desired:
            entry = owned.pop(plan.key, None)
            try:
                if entry is None:
                    await _create_group(hass, coord.entry.entry_id, plan)
                else:
                    await _update_group(hass, entry, plan.members)
            except Exception:
                # one group must not cost the rest
                _LOGGER.warning(
                    "group '%s' could not be synced", plan.name, exc_info=True
                )
        for entry in owned.values():  # the config moved on; the group retires
            await hass.config_entries.async_remove(entry.entry_id)
    except Exception:
        # dashboard sugar never breaks the house
        _LOGGER.warning("dashboard groups could not be synced", exc_info=True)
