"""Auto-discovery: every entity of a room takes part by default.

The room's device view is synthesized, not wired (D-2026-74/75/76):
one pass over the state machine buckets every entity whose Home
Assistant area is a configured room into roles, dashboard groups,
window covers and zones. The opt-out list is the only way back, and
per-entity decisions (``entities``: role, light type, zone) always
outrank what discovery proposes. A floor's robot serves every room on
that floor (D-2026-94); the coordinator reads the outcome every tick
through the room's ``auto``/``dashboard``/``auto_windows`` views.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import (
    DOMAIN,
    DOMAIN_HEATING,
    DOMAIN_LIGHTING,
    DOMAIN_NOTIFICATIONS,
    DOMAIN_SHADING,
    DOMAIN_TASKS,
    ROLE_AMBIENT_LIGHT,
    ROLE_CLEANER,
    ROLE_CLEANING_CALENDAR,
    ROLE_MAIN_LIGHT,
    ROLE_NIGHT_LIGHT,
    ROLE_NONE,
    ROLE_OUTLET,
    ROLE_REGISTRY,
    ROLE_SPEAKER,
    ROLE_TASK_LIGHT,
    ROLE_THERMOSTATS,
)
from .models import AreaConfig, HouseConfig, WindowConfig, ZoneConfig, ZoneLight

#: domains auto-discovery ever looks at (D-2026-75) — everything else in
#: an area (person, weather, notify, …) is handled by explicit config
AUTO_DOMAINS = frozenset(
    {
        "binary_sensor",
        "climate",
        "cover",
        "fan",
        "light",
        "media_player",
        "sensor",
        "switch",
        "vacuum",
    }
)
#: cover device classes that are no window blind — the night blackout
#: never touches these through auto-discovery (D-2026-75). Curtains and
#: shades are window coverings and stay in.
AUTO_COVER_EXCLUDED = frozenset({"awning", "damper", "door", "gate", "garage_door"})
#: a lamp's light type decides which lighting role it auto-joins
LIGHT_TYPE_ROLE = {
    "main": ROLE_MAIN_LIGHT,
    "ambient": ROLE_AMBIENT_LIGHT,
    "task": ROLE_TASK_LIGHT,
    "night": ROLE_NIGHT_LIGHT,
}


def demoted(area: AreaConfig | None) -> frozenset[str]:
    """Entities of *area* retired to plain facts (D-2026-105)."""
    if area is None:
        return frozenset()
    return frozenset(e for e, conf in area.entities.items() if conf.role == ROLE_NONE)


def apply_auto(hass: HomeAssistant, cfg: HouseConfig) -> None:
    """Fill the runtime auto-discovery views (D-2026-74/75/76).

    Every entity whose Home Assistant area is a configured room takes
    part in that room by default — the opt-out list is the only way
    back, ``entities`` holds per-entity decisions (role, light type,
    zone). Covers the openings never mention black out with the night
    rest at their defaults; zones are synthesized per room from the
    global definitions; a floor's robot serves all rooms on it.

    Cheap enough for registry events and config changes: one pass over
    the state machine, registry lookups only for entities of domains
    the integration might want.
    """
    if not cfg.areas:
        return
    registry = er.async_get(hass)
    devices = dr.async_get(hass)

    def area_of(entity_id: str) -> str | None:
        entry = registry.async_get(entity_id)
        if entry is None:
            return None
        if entry.area_id:
            return entry.area_id
        if entry.device_id and (dev := devices.async_get(entry.device_id)):
            return dev.area_id
        return None

    # floor per configured room (rooms without a floor join the
    # standard floor "" — D-2026-178)
    areas_reg = ar.async_get(hass)
    floor_of: dict[str, str | None] = {}
    for area_id in cfg.areas:
        reg_area = areas_reg.async_get_area(area_id)
        if reg_area is not None:
            floor_of[area_id] = getattr(reg_area, "floor_id", None)
        else:
            floor_of[area_id] = None

    # bucket every entity whose area is a configured room, device
    # class read from the live state (the registry is only the fallback)
    members: dict[str, dict[str, tuple[str | None, bool]]] = {}
    for state in hass.states.async_all():
        entity_id = state.entity_id
        if entity_id.split(".", 1)[0] not in AUTO_DOMAINS:
            continue
        reg_entry = registry.async_get(entity_id)
        if reg_entry is not None and reg_entry.platform in ("group", DOMAIN):
            # helper groups aggregate devices (D-2026-125) — even
            # one that sits in the room is no lamp to drive; the
            # house works on devices, an explicit assignment can
            # still promote an aggregate on purpose. Own entities
            # are reports, never evidence (D-2026-133): the room's
            # ``occupied`` sensor lives on the room's controller
            # device and carries the occupancy class — discovered
            # as a presence source it would read the room empty
            # forever and earn every Eco setback from nothing
            continue
        area_id = area_of(entity_id)
        if area_id is None or area_id not in cfg.areas:
            continue
        # device class: the live state first (real sensors report it),
        # then the registry override/original (test fakes, renamed
        # classes) — the earlier of these that says something wins
        devclass = state.attributes.get("device_class")
        if not devclass and reg_entry is not None:
            devclass = reg_entry.device_class or reg_entry.original_device_class
        # entities the registry filed under a settings or diagnostic
        # category report about their own hardware — a motion
        # sensor's chip temperature, a router's CPU — they may
        # never pose as the room's facts (D-2026-153)
        junk = reg_entry is not None and reg_entry.entity_category is not None
        members.setdefault(area_id, {})[entity_id] = (devclass, junk)

    # one robot per floor (D-2026-76): the declared one wins, else the
    # first vacuum found on that floor serves it. Rooms without a floor
    # form the *standard floor* (D-2026-178): "" is the floor id no
    # registry can ever mint, so floorless rooms share one robot exactly
    # like a floor's rooms do — no household should have to invent a
    # floor just to give a room its robot
    one_robot: dict[str, str] = {
        fid: floor.cleaner for fid, floor in cfg.global_.floors.items() if floor.cleaner
    }
    for area_id, entity_ids in members.items():
        fid = floor_of.get(area_id) or ""
        if fid in one_robot:
            continue
        gone = demoted(cfg.areas.get(area_id))
        robot = next(
            (
                e
                for e in sorted(entity_ids)
                if e.startswith("vacuum.") and e not in gone
            ),
            None,
        )
        if robot:
            one_robot[fid] = robot

    for area_id, area in cfg.live_areas().items():
        entity_ids = members.get(area_id, {})
        enabled = set(cfg.enabled_domains(area_id))
        buckets: dict[str, list[str]] = {}
        dash: dict[str, list[str]] = {}
        windows: list[WindowConfig] = []
        owned = {w.cover for w in area.windows if w.cover}
        for entity_id, (devclass, junk) in sorted(entity_ids.items()):
            if not area.participates(entity_id):
                continue
            forced = area.entities.get(entity_id)
            if forced is not None and forced.role == ROLE_NONE:
                # explicitly a plain fact — not even auto-discovery
                # may claim it (a fake lamp HA declared a light)
                continue
            if forced is not None and forced.role:
                # the user moved this entity to a role of their choice
                buckets.setdefault(forced.role, []).append(entity_id)
                continue
            domain = entity_id.split(".", 1)[0]
            if domain == "light":
                if DOMAIN_LIGHTING in enabled:
                    light_type = forced.light_type if forced else "main"
                    buckets.setdefault(
                        LIGHT_TYPE_ROLE.get(light_type, ROLE_MAIN_LIGHT), []
                    ).append(entity_id)
                else:
                    # an unarmed controller leaves the lamp to the
                    # dashboard: the group is a handle for cards,
                    # not a controller (D-2026-154)
                    dash.setdefault("light", []).append(entity_id)
            elif domain == "climate":
                if DOMAIN_HEATING in enabled:
                    buckets.setdefault(ROLE_THERMOSTATS, []).append(entity_id)
            elif domain == "cover":
                # blackout by default, sun shading at the stored
                # direction — explicit openings always outrank
                if (
                    DOMAIN_SHADING in enabled
                    and devclass not in AUTO_COVER_EXCLUDED
                    and entity_id not in owned
                ):
                    windows.append(
                        WindowConfig(
                            id=f"auto_{entity_id.split('.', 1)[1]}",
                            cover=entity_id,
                            kind=forced.kind if forced else "window",
                        )
                    )
                elif (
                    DOMAIN_SHADING not in enabled
                    and devclass not in AUTO_COVER_EXCLUDED
                ):
                    # the same dashboard hand as for lamps: a room
                    # without shading still shows its covers
                    # (D-2026-154)
                    dash.setdefault("cover", []).append(entity_id)
            elif domain == "media_player":
                if DOMAIN_NOTIFICATIONS in enabled:
                    buckets.setdefault(ROLE_SPEAKER, []).append(entity_id)
            else:
                for role, spec in ROLE_REGISTRY.items():
                    if not (
                        devclass
                        and devclass in spec.device_classes
                        and domain in spec.entity_prefixes
                    ):
                        continue
                    if spec.fact:
                        # perception is unconditional (D-2026-153):
                        # a fact role joins its room whatever the
                        # room's controllers were armed for — only
                        # hardware self-reports stay out
                        if junk:
                            continue
                    elif not any(d in enabled for d in spec.domains):
                        continue  # actor roles stay a domain's choice
                    buckets.setdefault(role, []).append(entity_id)
        # the robot belongs to the floor (D-2026-94): the floor's
        # declared robot wins, then a vacuum found in the room, then
        # the house's only robot — a one-robot home needs no floors.
        # A room without a floor resolves through the standard floor
        # (D-2026-178), which holds the first vacuum found in any
        # floorless room.
        # A legacy per-room ``cleaner`` role entry (pre-floor configs)
        # is the last fallback and only survives as such: as soon as
        # another source resolves, the leftover leaves the role view
        if DOMAIN_TASKS in enabled:
            robot = one_robot.get(floor_of.get(area_id) or "")
            legacy = False
            if robot is None:
                gone = demoted(area)
                robot = next(
                    (
                        e
                        for e in sorted(entity_ids)
                        if e.startswith("vacuum.") and e not in gone
                    ),
                    None,
                )
            if robot is None and len(set(one_robot.values())) == 1:
                robot = next(iter(one_robot.values()))
            if robot is None:
                robot = next(iter(area.roles.get(ROLE_CLEANER, [])), None)
                legacy = robot is not None
            if robot is not None and not legacy:
                buckets.setdefault(ROLE_CLEANER, []).append(robot)
            if not legacy:
                area.roles.pop(ROLE_CLEANER, None)
            # a floor calendar triggers the whole floor; the room's own
            # calendar role entry always wins (D-2026-76)
            floor = cfg.global_.floors.get(floor_of.get(area_id) or "")
            if (
                floor is not None
                and floor.cleaning_calendar
                and not area.roles.get(ROLE_CLEANING_CALENDAR)
            ):
                buckets.setdefault(ROLE_CLEANING_CALENDAR, []).append(
                    floor.cleaning_calendar
                )
        # zones: what the house's zone library says lives in this room
        zones: dict[str, ZoneConfig] = {}
        for name, gz in cfg.global_.zones.items():
            if area_id not in gz.rooms:
                continue
            zones[name] = ZoneConfig(
                presence=list(gz.presence),
                lights=[
                    ZoneLight(entity=eid, type=conf.light_type)
                    for eid, conf in sorted(area.entities.items())
                    if conf.zone == name
                    and conf.role not in (ROLE_NONE, ROLE_OUTLET)
                    and area.participates(eid)
                    and eid.split(".", 1)[0] in ("light", "switch", "fan")
                ],
                sleep=gz.sleep,
            )
        area.auto = buckets
        area.dashboard = dash
        area.auto_windows = windows
        area.floor = floor_of.get(area_id) or ""
        area.zones = zones
