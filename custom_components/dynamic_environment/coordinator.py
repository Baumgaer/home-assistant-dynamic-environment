"""Coordinator: world model, subscriptions, tick pipeline, mode resolution.

The only module that translates between Home Assistant state and the pure
engine (decisions D-2026-07). One tick: refresh facts → resolve modes →
evaluate rules → dispatch intents/releases to domain controllers → notify
entity listeners.
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceNotFound
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_added_domain,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .conditions import evaluate
from .const import (
    ACTIVE_FACTOR,
    BOUNDS,
    CLASS_INHABITED,
    CLASS_TRANSIT,
    DIRT_CARPET_FACTOR,
    DIRT_CLASS_WEIGHT,
    DIRT_PET_FACTOR,
    DIRT_USAGE_HOURS,
    DOMAIN,
    DOMAIN_HEATING,
    DOMAIN_LIGHTING,
    DOMAIN_NOTIFICATIONS,
    DOMAIN_SHADING,
    DOMAIN_TASKS,
    FACT_AREA_AWAY_IN,
    FACT_AREA_CLASS,
    FACT_AREA_CONSIDERATION,
    FACT_AREA_DERIVED,
    FACT_AREA_DIRT,
    FACT_AREA_LUX,
    FACT_AREA_MODE,
    FACT_AREA_OCCUPIED,
    FACT_AREA_OCCUPIED_FOR,
    FACT_AREA_OVERRIDE,
    FACT_AREA_PEOPLE,
    FACT_AREA_PRESET,
    FACT_AREA_SLEEPING,
    FACT_AREA_TEMP,
    FACT_AT_HOME,
    FACT_ENERGY_PRICE,
    FACT_HOUSE_MODE,
    FACT_SECURITY,
    INTERACTION_WINDOW_S,
    MODE_ACTIVE,
    MODE_AMBIENCE,
    MODE_AUTO,
    MODE_AWAY,
    MODE_DERIVE,
    MODE_ECO,
    MODE_EVENING,
    MODE_FOLLOW,
    MODE_MORNING,
    MODE_SLEEP,
    MORNING_TAIL_MIN,
    NOISE_BY_KIND,
    NOISE_DEFAULT,
    NOISE_LOUD,
    NOISE_QUIET,
    NOISE_SILENT,
    PERIODIC_TICK_MIN,
    ROLE_AMBIENT_LIGHT,
    ROLE_BLINDS,
    ROLE_CLEANER,
    ROLE_CLEANING_CALENDAR,
    ROLE_ILLUMINANCE,
    ROLE_MAIN_LIGHT,
    ROLE_NIGHT_LIGHT,
    ROLE_NONE,
    ROLE_OUTLET,
    ROLE_PRESENCE,
    ROLE_REGISTRY,
    ROLE_SPEAKER,
    ROLE_TASK_LIGHT,
    ROLE_TEMPERATURE,
    ROLE_THERMOSTATS,
    TICK_DEBOUNCE_S,
    V1_DOMAINS,
)
from .domains import build_controllers
from .domains.base import AreaView, DomainController, HouseView
from .engine import modes as modes_engine
from .engine.circadian import NOON, day_factor
from .engine.graph import Graph, GraphEdge
from .engine.persons import BedInfo, PersonAwakeState
from .engine.rules import DictFacts
from .engine.smoothing import median
from .engine.timeutil import in_window, minutes_of, minutes_until, wake_band
from .groups import async_sync_groups
from .models import AreaConfig as AreaConfigT
from .models import (
    HouseConfig,
    WindowConfig,
    ZoneConfig,
    ZoneLight,
    cover_counts_from_open,
)
from .rules_runtime import Intent, RulesRuntime
from .runtime import AreaRuntime, HouseRuntime
from .store import ConfigStore

_LOGGER = logging.getLogger(__name__)

#: minutes a wake band's end waits for an armed alarm's ring to arrive
#: (D-2026-143): a band ending at eight and an alarm ringing at eight
#: are a race — the ring's signal can trail the tick that ends the band
#: by seconds, and the blinds must not be up before the alarm spoke
ALARM_OVERLAP_MIN = 2


def _band_over(info: dict, now_min: int, band: tuple[int, int] | None) -> bool:
    """Has the wake band ended — does the morning hold (D-2026-24/143)?

    The band's end releases whatever still lies there — but an armed
    alarm that has not spoken yet may have its ring trailing the band's
    last minute by seconds, and it is owed the short overlap before the
    morning takes over; silence yields when the overlap runs out.
    """
    if band is None or now_min < band[1]:
        return False
    return not (info.get("alarm_pending") and now_min <= band[1] + ALARM_OVERLAP_MIN)


def _alarm_rang_at(state: str, now: datetime, window: timedelta) -> datetime | None:
    """The moment a timestamp alarm has just run past (D-2026-148)?

    Phones and Echos report the next alarm as a ``timestamp`` sensor and
    never let Home Assistant see them ring — as a plain state such a
    clock can never be *on*. Once the reported moment lies in the past
    the alarm has spoken as surely as an "on" sensor ever said it, and
    the episode begins at the reported moment, not at the tick that
    first noticed it. Only a moment inside the given window speaks: a
    stale timestamp belongs to a night nobody is watching any more, and
    silence stays silence.
    """
    rung = dt_util.parse_datetime(state)
    if rung is None:
        return None
    if rung.tzinfo is None:
        rung = dt_util.as_local(rung)
    return rung if rung <= now < rung + window else None


#: domains auto-discovery ever looks at (D-2026-75) — everything else in
#: an area (person, weather, notify, …) is handled by explicit config
_AUTO_DOMAINS = frozenset(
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
_AUTO_COVER_EXCLUDED = frozenset({"awning", "damper", "door", "gate", "garage_door"})
#: a lamp's light type decides which lighting role it auto-joins
_LIGHT_TYPE_ROLE = {
    "main": ROLE_MAIN_LIGHT,
    "ambient": ROLE_AMBIENT_LIGHT,
    "task": ROLE_TASK_LIGHT,
    "night": ROLE_NIGHT_LIGHT,
}


def _demoted(area) -> frozenset[str]:
    """Entities of *area* retired to plain facts (D-2026-105)."""
    if area is None:
        return frozenset()
    return frozenset(e for e, conf in area.entities.items() if conf.role == ROLE_NONE)


ON_STATES = ("on", "occupied", "detected", "true")
PASSABLE_STATES = ("on", "open", "opening")
BLOCKED_STATES = ("off", "closed", "closing")

#: bus events that say "someone operated a device": the standardized
#: ``event`` domain (event entities — Zigbee2MQTT, ZHA remotes, Shelly,
#: ESPHome, input_button, …) plus the legacy remote-button families
#: (D-2026-103). A seen press lets an automation-driven lighting flip
#: read as a hand — what an automation flips on its own schedule (night
#: scenes, presence simulation) is a still not a hand.
_INTERACTION_EVENTS = frozenset(
    {
        "event",
        "zha:action",
        "zha:button_short_press",
        "zha:button_double_press",
        "zha:button_triple_press",
        "zha:button_long_press",
        "zha:button_long_release",
        "zha:remote_button_short_press",
        "zha:remote_button_double_press",
        "zha:remote_button_long_press",
        "zha:remote_button_long_release",
        "deconz_event",
        "hue_event",
        "shelly:click",
        "shelly:double_click",
        "shelly:long_click",
        "esphome:click",
        "esphome:double_click",
        "esphome:long_press",
        "homematic.keypress",
        "homematicip_cloud.keypress",
        "tasmota:action",
    }
)

#: entity kinds a human hand can hold, mapped to their domain (D-2026-32)
_MANUAL_DOMAINS = {"light": "lighting", "cover": "shading", "climate": "heating"}

#: HA weather states → the canonical ``weather.state`` fact (rules vocabulary).
WEATHER_MAP = {
    "sunny": "sunny",
    "clear": "sunny",
    "clear-night": "sunny",
    "partlycloudy": "partlycloudy",
    "cloudy": "cloudy",
    "overcast": "cloudy",
    "fog": "fog",
    "rainy": "rain",
    "pouring": "rain",
    "drizzle": "rain",
    "lightning-rainy": "rain",
    "lightning": "storm",
    "snowy": "snow",
    "snowy-rainy": "snow",
    "windy": "wind",
    "windy-variant": "wind",
    "exceptional": "other",
}


def _state_on(state: str | None) -> bool | None:
    if state is None or state in ("unknown", "unavailable"):
        return None
    return state in ON_STATES


def _state_float(state: str | None) -> float | None:
    try:
        return float(state)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


class DynamicEnvironmentCoordinator:
    """Owns the runtime world model for one config entry."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, store: ConfigStore
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.store = store
        self.house = HouseRuntime()
        self._mode_davor: str | None = None  # last house mode, for mode scripts
        #: last mode per area — the rooms' own mode scripts fire on the
        #: room *entering* a mode (D-2026-111)
        self._area_mode_before: dict[str, str] = {}
        #: per-gate-list condition clocks (D-2026-44 matured through
        #: the full condition stack, D-2026-111): context → path → since
        self._cond_clocks: dict[str, dict[str, datetime]] = {}
        self.areas: dict[str, AreaRuntime] = {}
        self.rules = RulesRuntime()
        self.controllers: list[DomainController] = build_controllers(self)
        self._listeners: set[Callable[[], None]] = set()
        self._our_contexts: deque[str] = deque(maxlen=512)
        #: last seen button press on the bus (D-2026-103) — the moment an
        #: automation-driven lighting flip may still read as a hand
        self._last_interaction: datetime | None = None
        #: (controller domain, area) of the dispatch currently running —
        #: every service call issued under it is logged against it (D-2026-86)
        self._action_ctx: tuple[str, str | None] | None = None
        self._removals: list[Callable[[], None]] = []
        self._debounce_handle: Any = None
        self._ticking = False
        self._dirty = False
        #: registry edits (new devices, area moves, new floors) ask the
        #: next tick to re-run auto-discovery (D-2026-75)
        self._auto_stale = False
        self._watched: frozenset[str] = frozenset()
        self._bed_areas: dict[str, str | None] = {}
        #: person entity → (when its alarm first rang, was it heard);
        #: the snooze runs from the onset and outlives the ringing
        #: itself (D-2026-117)
        self._alarm_at: dict[str, tuple[datetime, bool]] = {}
        self._flip_times: dict[str, datetime] = {}  # area → last presence flip
        # auto night streak clocks (D-2026-131): area → streak start times
        self._sleep_clocks: dict[str, dict[str, datetime]] = {}
        # collective night (D-2026-134): the latch; who may wake the house
        # is the room classes' word alone since D-2026-149 — no timer
        self._house_night: bool = False
        #: the calm release (D-2026-149): whether the house was asleep
        #: on the previous tick — the very tick it woke is still quiet,
        #: so a hold never moves alone in the moment of waking
        self._slept_last: bool = False
        #: which kinds of device the automation itself commanded during
        #: the current tick (D-2026-149) — pending releases ride these
        self._wave: set[str] = set()
        #: mixed rooms' player streaks (D-2026-149/150): area → since — a
        #: radio may watch over its own room, but only a player that stays
        self._watch_since: dict[str, datetime] = {}
        self._learned_flush: dict[str, float] = {}
        #: holds + manually selected modes survive restarts (D-2026-53):
        #: a hand on a device stays a hand, a hand on a mode stays put
        self._store_manual = Store(hass, 1, f"{DOMAIN}_manual_{entry.entry_id}")
        self._manual_saved: dict | None = None
        #: the blackout's "closed for the night" latches survive restarts
        #: (D-2026-73): a restart during the morning must resume the opening
        #: instead of sleeping through the whole day
        self._store_latch = Store(hass, 1, f"{DOMAIN}_night_{entry.entry_id}")
        self._latch_saved: dict | None = None
        self.night_latches: dict[str, bool] = {}
        #: unique_ids the entity platforms actually provide this setup —
        #: anything of ours left in the registry afterwards is stale (D-2026-27)
        self.provided_unique_ids: set[str] = set()

    # ------------------------------------------------------------------ setup
    @property
    def config(self) -> HouseConfig:
        return self.store.config

    def _materialize_areas(self) -> None:
        """Every HA area is a managed room by default (D-2026-77).

        Areas the user never configured get the editor's default room:
        all controllers on, every device in — the opt-out is the room's
        ``enabled`` flag, not the absence of an entry. Idempotent; runs
        at setup and whenever the config changes so a freshly created
        HA area acts after the next reload without a single click.
        """
        cfg = self.config
        for ha_area in ar.async_get(self.hass).async_list_areas():
            if ha_area.id in cfg.areas:
                continue
            cfg.areas[ha_area.id] = AreaConfigT(
                area_id=ha_area.id,
                domains=dict.fromkeys(V1_DOMAINS, True),
            )

    async def async_setup(self) -> None:
        self._materialize_areas()
        self._seed_dust_clocks()
        self._rebuild_runtime()
        await self._restore_manual()
        await self._restore_latches()
        # rulesets are read from disk — keep that off the event loop
        await self.hass.async_add_executor_job(
            self.rules.load, str(self.hass.config.path())
        )
        self._sync_ruleset_issue()
        await self._async_subscribe()
        await self._tick()

    def _sync_ruleset_issue(self) -> None:
        """Surface broken user rulesets as a repairs issue (P6 polish)."""
        _LOGGER.debug("sync ruleset issue: errors=%s", self.rules.errors)
        if self.rules.errors:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                "ruleset_errors",
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key="ruleset_errors",
                translation_placeholders={
                    "errors": "\n".join(f"- {e}" for e in self.rules.errors)
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, "ruleset_errors")

    def config_changed(self, _config: HouseConfig) -> None:
        """Store listener: config layout changed → rebuild + re-evaluate."""
        self._materialize_areas()
        self._rebuild_runtime()
        self.hass.async_create_task(self._resubscribe_and_tick())

    async def _resubscribe_and_tick(self) -> None:
        await self._async_subscribe()
        await self._tick()

    def _rebuild_runtime(self) -> None:
        self._apply_auto()
        cfg = self.config
        new: dict[str, AreaRuntime] = {}
        for area_id, area in cfg.live_areas().items():
            old = self.areas.get(area_id)
            rt = old or AreaRuntime(area_id)
            if rt.select_value == rt.mode and old is None:
                rt.select_value = (
                    MODE_DERIVE if area.area_class == CLASS_TRANSIT else MODE_FOLLOW
                )
            rt.zone_occupied = dict.fromkeys(area.zones, False)
            new[area_id] = rt
        self.areas = new
        registry = er.async_get(self.hass)
        devices = dr.async_get(self.hass)

        def _area_of(entity_id: str) -> str | None:
            entry = registry.async_get(entity_id)
            if entry is None:
                return None
            if entry.area_id:
                return entry.area_id
            if entry.device_id and (dev := devices.async_get(entry.device_id)):
                return dev.area_id
            return None

        self._bed_areas = {
            bed.entity: _area_of(bed.entity)
            for person in cfg.global_.persons
            for bed in person.bed_sides
            if bed.entity not in cfg.global_.excluded_entities
        }

    # ------------------------------------------------------------ auto roles
    def _apply_auto(self) -> None:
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
        cfg = self.config
        if not cfg.areas:
            return
        registry = er.async_get(self.hass)
        devices = dr.async_get(self.hass)

        def area_of(entity_id: str) -> str | None:
            entry = registry.async_get(entity_id)
            if entry is None:
                return None
            if entry.area_id:
                return entry.area_id
            if entry.device_id and (dev := devices.async_get(entry.device_id)):
                return dev.area_id
            return None

        # floor per configured room (rooms without a floor keep their own)
        areas_reg = ar.async_get(self.hass)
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
        for state in self.hass.states.async_all():
            entity_id = state.entity_id
            if entity_id.split(".", 1)[0] not in _AUTO_DOMAINS:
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
        # first vacuum found on that floor serves it
        one_robot: dict[str, str] = {
            fid: floor.cleaner
            for fid, floor in cfg.global_.floors.items()
            if floor.cleaner
        }
        for area_id, entity_ids in members.items():
            fid = floor_of.get(area_id)
            if not fid or fid in one_robot:
                continue
            gone = _demoted(cfg.areas.get(area_id))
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
                            _LIGHT_TYPE_ROLE.get(light_type, ROLE_MAIN_LIGHT), []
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
                        and devclass not in _AUTO_COVER_EXCLUDED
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
                        and devclass not in _AUTO_COVER_EXCLUDED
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
            # A legacy per-room ``cleaner`` role entry (pre-floor configs)
            # is the last fallback and only survives as such: as soon as
            # another source resolves, the leftover leaves the role view
            if DOMAIN_TASKS in enabled:
                robot = one_robot.get(floor_of.get(area_id) or "")
                legacy = False
                if robot is None:
                    gone = _demoted(area)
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

    # ------------------------------------------------------------ subscriptions
    def _compute_watched(self) -> frozenset[str]:
        cfg = self.config
        watched = {"sun.sun"}
        g = cfg.global_
        excluded = set(g.excluded_entities)
        watched.update(p.person for p in g.persons if p.person not in excluded)
        watched.update(
            p.alarm for p in g.persons if p.alarm and p.alarm not in excluded
        )
        watched.update(
            b.entity for p in g.persons for b in p.bed_sides if b.entity not in excluded
        )
        if g.weather_entity:
            watched.add(g.weather_entity)
        if g.outdoor_lux_entity:
            watched.add(g.outdoor_lux_entity)
        if g.security_entity:
            watched.add(g.security_entity)
        for area in cfg.live_areas().values():
            # global exceptions never register interest (D-2026-26)
            watched.update(e for e in area.membership if e not in excluded)
            # role view = explicit + auto-discovered (D-2026-75): every
            # role with any member, from either layer, must be watched
            for name in set(area.roles) | set(area.auto):
                watched.update(area.role(name))
            for zone in area.zones.values():
                watched.update(e for e in zone.presence if e not in excluded)
                watched.update(
                    light.entity
                    for light in zone.lights
                    if light.entity not in excluded
                )
            # the openings' own devices — a hand on a window blind must
            # register even when the cover lives in no role (D-2026-53)
            for window in area.all_windows():
                for ent in (window.cover, window.contact):
                    if ent and ent not in excluded:
                        watched.add(ent)
        watched.update(e.sensor for e in cfg.edges if e.sensor)
        return frozenset(e for e in watched if "." in e)

    async def _async_subscribe(self) -> None:
        for remove in self._removals:
            remove()
        self._removals.clear()
        watched = self._compute_watched()
        self._watched = watched
        if watched:
            self._removals.append(
                async_track_state_change_event(
                    self.hass, sorted(watched), self._on_state_event
                )
            )
        # every button press the bus ever reports, for the hand
        # correlation of automation-driven flips (D-2026-103)
        for event_type in sorted(_INTERACTION_EVENTS):
            self._removals.append(
                self.hass.bus.async_listen(event_type, self._note_interaction)
            )
        self._removals.append(
            async_track_state_added_domain(self.hass, ["light"], self._on_state_event)
        )
        # entities that get their *first* state only after setup — the
        # normal boot order in a real house — must also be seen by
        # auto-discovery (D-2026-75)
        self._removals.append(
            async_track_state_added_domain(
                self.hass, sorted(_AUTO_DOMAINS), self._on_auto_state_added
            )
        )
        # auto-discovery follows the registries: an entity assigned to a
        # configured area, an area moved to a floor or a new floor must
        # re-shape the auto views — the debounced tick then also re-
        # subscribes if the watched set changed (D-2026-75)
        from homeassistant.helpers import area_registry, floor_registry

        self._removals.append(
            self.hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED, self._on_registry_event
            )
        )
        self._removals.append(
            self.hass.bus.async_listen(
                dr.EVENT_DEVICE_REGISTRY_UPDATED, self._on_registry_event
            )
        )
        self._removals.append(
            self.hass.bus.async_listen(
                area_registry.EVENT_AREA_REGISTRY_UPDATED, self._on_registry_event
            )
        )
        self._removals.append(
            self.hass.bus.async_listen(
                floor_registry.EVENT_FLOOR_REGISTRY_UPDATED, self._on_registry_event
            )
        )
        self._removals.append(
            async_track_time_interval(
                self.hass,
                self._on_periodic,
                timedelta(minutes=PERIODIC_TICK_MIN),
            )
        )

    async def async_shutdown(self) -> None:
        for controller in self.controllers:
            controller.shutdown()
        for remove in self._removals:
            remove()
        self._removals.clear()
        if self._debounce_handle is not None:
            self._debounce_handle()
            self._debounce_handle = None

    def async_shutdown_sync(self) -> None:
        """Sync variant for entry.async_on_unload."""
        for controller in self.controllers:
            controller.shutdown()
        for remove in self._removals:
            remove()
        self._removals.clear()
        if self._debounce_handle is not None:
            self._debounce_handle()
            self._debounce_handle = None

    async def force_recompute(self) -> None:
        await self._tick()

    def request_reapply(self) -> None:
        """Show the household what its saved configuration means now
        (D-2026-99): every controller forgets what it last sent and the
        shading blackout re-travels its latched *closes* — a freshly
        saved night position shows at once. Latched opens never
        re-travel (D-2026-162): by day the cover's place is no longer
        the night's business, and the sun path re-asserts its own
        target on its line. The next tick then re-asserts the current
        targets instead of waiting for the next event to notice the
        change. Manual holds and venting keep their say; only the
        automation's own re-assertion is armed.
        """
        for controller in self.controllers:
            controller.reassert()
        self._schedule_tick()

    # ------------------------------------------------------------------ events
    @callback
    def _on_periodic(self, _now: datetime) -> None:
        self._schedule_tick()

    @callback
    def _on_registry_event(self, _event: Event) -> None:
        """Registry edits re-run auto-discovery on the debounced tick."""
        if not self.config.areas:
            return  # an unconfigured entry never needs auto views
        self._auto_stale = True
        self._schedule_tick()

    @callback
    def _on_auto_state_added(self, _event: Event) -> None:
        """A first state is as good as a registry edit for discovery."""
        self._auto_stale = True
        self._schedule_tick()

    @callback
    def _on_state_event(self, event: Event) -> None:
        new = event.data.get("new_state")
        if new is None or new.state in ("unknown", "unavailable"):
            return
        self._track_override(event)
        if event.data["entity_id"] in self._watched:
            self._schedule_tick()

    @callback
    def _note_interaction(self, event: Event) -> None:
        """Someone operated a device — a button, a dial, a scene pad
        (D-2026-103). The moment is remembered briefly; its only job is
        to tell an automation-driven lighting flip apart from an
        automation acting on its own."""
        self._last_interaction = dt_util.now()

    @callback
    def _track_override(self, event: Event) -> None:
        """A hand on a controlled device holds *that device* (D-2026-32).

        The hold lasts until the room is seen empty (where presence is
        measured), until the device is given back through the
        ``release_override`` service (D-2026-53) — and at the latest
        ``manual_release_h`` hours after the *last* hand on it, so the
        house takes even sensor-less rooms' devices back someday
        (D-2026-62).
        """
        entity_id = event.data["entity_id"]
        old = event.data.get("old_state")
        if old is None or old.state in ("unknown", "unavailable"):
            # entity just paired/restored, or the first report of a device
            # that had not announced itself — a device reporting is not a
            # hand operating it (D-2026-53)
            return
        kind = entity_id.split(".", 1)[0]
        domain = _MANUAL_DOMAINS.get(kind)
        if domain is None and kind in ("switch", "fan"):
            # a promoted device — the plug lamp (D-2026-102) — is its
            # controller's kind: a hand works it like any lamp (D-2026-103)
            domain = self._promoted_kind(entity_id)
        if domain is None:
            return
        if event.context.id in self._our_contexts:
            return
        if event.context.parent_id is not None and event.context.user_id is None:
            # automation-driven, not a human hand — with one exception
            # (D-2026-103): a smart switch behind an automation reaches
            # the lamp through an automation, and the context cannot
            # tell a button press from a night scene. What *can* tell
            # them is the press itself on the bus: only a flip that
            # closely follows a seen interaction is a hand — and only
            # a real flip of a lighting device (attribute trims are
            # adaptive lighting, and blinds answer other automations
            # legitimately).
            new = event.data["new_state"]
            if domain != DOMAIN_LIGHTING or old.state == new.state:
                return
            recent = (
                self._last_interaction is not None
                and (dt_util.now() - self._last_interaction).total_seconds()
                <= INTERACTION_WINDOW_S
            )
            if not recent:
                return
        for area_id, area in self.config.live_areas().items():
            if (
                area.controlled_by(entity_id)
                and area.participates(entity_id)
                and area.domain_enabled(domain)
            ):
                rt = self.areas[area_id]
                is_new = entity_id not in rt.held
                if self._held_controller(entity_id) == "shading":
                    # which way did this hand turn the cover (D-2026-157)?
                    # only the device's own reports decide — the last
                    # hand on it names the direction, repeated fiddling
                    # re-names it like the timer restarts
                    shading = self._controller_for(DOMAIN_SHADING)
                    if shading and shading.hand_down(old, event.data.get("new_state")):
                        rt.held_down.add(entity_id)
                    else:
                        rt.held_down.discard(entity_id)
                # a hand on the device voids whatever the house wanted
                # from it (D-2026-68) — the ledger stays silent until the
                # next command re-stamps it
                rt.desired.pop(entity_id, None)
                # the auto-release timer counts from the last hand on the
                # device, so repeated fiddling keeps it held (D-2026-62)
                rt.held[entity_id] = dt_util.now()
                # a room already reading occupied proves where the
                # operator stands — the hold is confirmed at once, so
                # leaving right away still ends it (D-2026-81)
                if rt.occupied:
                    rt.held_seen.add(entity_id)
                if is_new:
                    _LOGGER.debug("manual hold on %s (%s)", entity_id, area_id)
                    self._persist_manual()
                    self._schedule_tick()
                return

    def _promoted_kind(self, entity_id: str) -> str | None:
        """Which controller drives this foreign-domain device (D-2026-103).

        A plug promoted into a lighting role — or into a zone, whose
        lamps follow the person — is the lighting's lamp; the role view
        has already digested the promotion, so this only asks it. Only
        the lighting promotes across domains today.
        """
        for area in self.config.live_areas().values():
            for role in _LIGHT_TYPE_ROLE.values():
                if entity_id in area.role(role):
                    return DOMAIN_LIGHTING
            for zone in area.zones.values():
                if any(light.entity == entity_id for light in zone.lights):
                    return DOMAIN_LIGHTING
        return None

    def _schedule_tick(self) -> None:
        if self._ticking:
            self._dirty = True
            return
        if self._debounce_handle is not None:
            return

        async def fire(_now: datetime) -> None:
            self._debounce_handle = None
            await self._tick()

        self._debounce_handle = async_call_later(self.hass, TICK_DEBOUNCE_S, fire)

    # ------------------------------------------------------------------- tick
    async def _tick(self) -> None:
        if self._ticking:
            self._dirty = True
            return
        self._ticking = True
        try:
            if self._auto_stale:
                # the registries moved — re-shape the auto views first and
                # re-subscribe when the watched set changed with them
                self._auto_stale = False
                self._apply_auto()
                if self._compute_watched() != self._watched:
                    await self._async_subscribe()
                # and the groups follow the house live (D-2026-156): a
                # lamp whose integration joins late, or a device the
                # owner placed into a room after this setup, must not
                # make its group wait for the next reload — the sync is
                # idempotent and swallows its own failures
                await async_sync_groups(self.hass, self)
            while True:
                self._dirty = False
                now = dt_util.now()
                self._wave = set()  # what the automation moves this tick (D-2026-149)
                self._refresh_house_facts(now)
                for area_rt in self.areas.values():
                    self._refresh_area_facts(area_rt, now)
                self._resolve_modes(now)
                self._release_holds(now)  # the night's gate sees this tick (D-2026-147)
                scopes = self._build_scopes(now)
                intents, releases = self.rules.evaluate(
                    now_min=minutes_of(now),
                    scopes=scopes,
                    domain_enabled=self._domain_enabled,
                )
                for area_rt in self.areas.values():
                    area_rt.debug.clear()  # controllers re-note every tick
                    # a domain that stopped deciding also stops wanting
                    # (D-2026-68): prune entries it no longer stands behind
                    area_rt.noted_last, area_rt.noted = area_rt.noted, set()
                    area_rt.desired = {
                        e: d
                        for e, d in area_rt.desired.items()
                        if d["domain"] in area_rt.noted_last
                    }
                await self._dispatch(now, intents, releases)
                self._ride_wave()  # waiting holds join the wave (D-2026-149)
                self._flush_learned()
                if not self._dirty:
                    break
            # the calm release reads this on the next tick: the tick a
            # house wakes on is still a quiet one (D-2026-149)
            self._slept_last = self._house_night or self.house.mode == MODE_SLEEP
        finally:
            for controller in self.controllers:
                controller.tick_finished()
            self._ticking = False
        for listener in list(self._listeners):
            listener()

    def _refresh_house_facts(self, now: datetime) -> None:
        st = self.hass.states
        house = self.house
        at_home = 0
        for person in self.config.global_.persons:
            if person.person in self.config.global_.excluded_entities:
                continue  # global exception (D-2026-26)
            if st.get(person.person) and st.get(person.person).state == "home":
                at_home += 1
        house.people_home = at_home
        house.at_home = at_home > 0
        sun = st.get("sun.sun")
        if sun:
            house.elevation = _state_float(sun.attributes.get("elevation"))
            house.azimuth = _state_float(sun.attributes.get("azimuth"))
        weather = self.config.global_.weather_entity
        if weather and (ws := st.get(weather)):
            if ws.state not in ("unknown", "unavailable"):
                house.weather_state = WEATHER_MAP.get(ws.state, "other")
            house.outdoor_temperature = _state_float(ws.attributes.get("temperature"))
            house.outdoor_uv = _state_float(ws.attributes.get("uv_index"))
            # brightness follows its own source (D-2026-169): weather
            # services disagree on whether they report it at all, so
            # the house may pair a precise sky with another entity's
            # light — and the brightness stays alive across dialects
            house.outdoor_lux = self._read_outdoor_lux(
                st, self.config.global_.outdoor_lux_entity, weather
            )
        sec = self.config.global_.security_entity
        if sec and (ss := st.get(sec)):
            house.security_mode = (
                self.security_mapped_mode(ss.state)
                if ss.state not in ("unknown", "unavailable")
                else None
            )
        else:
            house.security_mode = None

    def _read_outdoor_lux(
        self, st: dict, preferred: str | None, weather
    ) -> float | None:
        """The sun's outdoor brightness, in whichever dialect it arrives.

        The configured brightness entity answers first — a light sensor
        speaks its numeric state, a weather entity carries brightness
        as an attribute. A silent one falls back to the weather entity's
        own attribute, met.no's or the generic name alike (the
        household's weather.com entity simply has no brightness to
        give, which is what the separate entity is for).
        """

        def read(eid: str | None):
            if not eid or not (ent := st.get(eid)):
                return None
            if (
                ent.state not in ("unknown", "unavailable")
                and (v := _state_float(ent.state)) is not None
            ):
                return v
            for attr in ("illuminance", "forecast_home_illuminance"):
                if (v := _state_float(ent.attributes.get(attr))) is not None:
                    return v
            return None

        if preferred is not None and (v := read(preferred)) is not None:
            return v
        return read(weather)

    def security_mapped_mode(self, raw_state: str) -> str | None:
        """Map the configured security entity state to a house mode."""
        g = self.config.global_
        if raw_state == g.security_armed_state:
            return "Away"
        if raw_state in ("armed_home", "armed_night"):
            return "Sleep"
        return None

    @staticmethod
    def _held_controller(entity_id: str) -> str:
        """Which kind of device a held entity is (D-2026-144/149).

        The calm release speaks in kinds: a waiting hold rides along
        when the automation moves this kind anyway. An unclaimed device
        type belongs to no kind and only ever goes back at a mode page
        of the awake house — unknown may not mean careless.
        """
        return {
            "light": "lighting",
            "cover": "shading",
            "climate": "heating",
        }.get(entity_id.split(".", 1)[0], "")

    def _holds_quiet(self, rt: AreaRuntime) -> bool:
        """Would a release-move be heard right now (D-2026-149)?

        The night itself, a room tucked into its own night and — by
        the house's own word — the very tick it woke on are all quiet:
        a device given back in one of these moments moves alone, and
        the household is better off letting it ride along later.
        The whole rule is the calm release's own (D-2026-149/152): with
        ``calm_release`` off the house never hushes a due return.
        """
        if not self.config.global_.calm_release:
            return False
        return self._slept_last or self.house.mode == MODE_SLEEP or rt.consideration

    def _entity_noise(self, area_id: str, entity_id: str) -> str:
        """How loud one device's return-move is (D-2026-152).

        The device sheet may name a class for a single device; without
        it the kind decides — a lamp is silent, a valve quiet, a blind
        loud — and an unknown kind defaults to loud: unknown may not
        mean careless.
        """
        area = self.config.areas.get(area_id)
        if area is not None:
            conf = area.entities.get(entity_id)
            if conf is not None and conf.noise:
                return conf.noise
        return NOISE_BY_KIND.get(self._held_controller(entity_id), NOISE_DEFAULT)

    def _room_keeps_night(self, rt: AreaRuntime) -> bool:
        """Is the night being kept *in this room* (D-2026-152)?

        A measured sleeper, a room tucked into its own night, someone
        still sleeping there — and the house's own word for a room
        where people live: an inhabited room in a sleeping house is a
        bedroom, sensors or not. Transit and mixed rooms let the night
        pass; nobody's sleep answers for them.
        """
        if rt.sleeping or rt.auto_night or rt.consideration:
            return True
        area = self.config.areas.get(rt.area_id)
        return area is not None and area.area_class == CLASS_INHABITED

    def _may_speak(
        self, rt: AreaRuntime, entity_id: str, now: datetime, *, left: bool = False
    ) -> bool:
        """May this device's return be heard right now (D-2026-152)?

        The classes of the night: *silent* devices (lamps) always go
        back — a lamp at its target makes no noise. *Quiet* ones
        (valves) go back wherever no night is kept; a room that keeps
        its night only forfeits them to the night floor, and the
        heating probe decides whether fetching them would actually
        warm the room. *Loud* ones (blinds, cleaners) wait for their
        kind's wave (D-2026-149) — with two exceptions the household
        named (D-2026-157): a cover of a room that just proved itself
        **empty** and keeps no night returns like any ordinary hour
        (whoever left it could have closed it by hand and trusted the
        house instead), and a hand *seen closing* a cover of a room
        whose emptiness nobody measures may be **finished** by the
        night itself — down only, together with the night's own pass,
        never opening, never in a room that keeps its night.
        Callers ask inside :meth:`_holds_quiet`, where something is
        quiet by definition.
        """
        noise = self._entity_noise(rt.area_id, entity_id)
        if noise == NOISE_SILENT:
            return True
        if noise == NOISE_QUIET:
            if not self._room_keeps_night(rt):
                return True
            if self._held_controller(entity_id) != "heating":
                return False
            floor = self.config.global_.night_floor
            if rt.temperature is not None and rt.temperature < floor:
                # room health outranks the quiet: the mould line from
                # the energy consultations is the one noise the
                # household outranks — but only if the automation
                # would truly heat, not merely let a valve click
                heating = self._controller_for(DOMAIN_HEATING)
                return bool(heating) and heating.would_warm(
                    self.area_view(rt.area_id, now)
                )
        elif (
            noise == NOISE_LOUD
            and self._held_controller(entity_id) == "shading"
            and not self._room_keeps_night(rt)
        ):
            # the hush of the night protects sleep, not empty rooms
            # and not the house's own economy (D-2026-157) — rooms
            # that keep their night keep this calm untouched
            if left:
                return True  # the room just proved itself empty
            if entity_id in rt.held_down:
                # the night may finish a hand that was already
                # closing this cover — if the night truly pulls
                shading = self._controller_for(DOMAIN_SHADING)
                return bool(shading) and shading.night_pulls(
                    self.area_view(rt.area_id, now), entity_id
                )
        return False

    def _split_release(
        self,
        rt: AreaRuntime,
        entities: Iterable[str],
        now: datetime,
        *,
        left: bool = False,
    ) -> tuple[list[str], list[str]]:
        """Sort a due return into (speak, wait) — D-2026-152's table.

        With nothing quiet about the moment, everything speaks (the
        eager hand-back of D-2026-82); otherwise each device is asked
        what its return would cost the household. ``left`` says the
        room just emptied itself — presence's own proof that nobody
        is there to be woken (D-2026-157).
        """
        ents = sorted(entities)
        if not self._holds_quiet(rt):
            return ents, []
        speak = [e for e in ents if self._may_speak(rt, e, now, left=left)]
        return speak, [e for e in ents if e not in set(speak)]

    def _release_holds(self, now: datetime) -> None:
        """Auto-release: after ``manual_release_h`` hours without a hand
        on it the device goes back to the house — for a room without
        presence sensorry this is the only release it ever sees
        (D-2026-62). What a due release never does is move a device
        alone (D-2026-149): while the house is quiet the hold only
        marks itself *waiting*, and the device goes back at the next
        moment the automation moves its kind anyway, or at the next
        mode page of the awake house. The noise classes (D-2026-152)
        refine which returns that spares: a lamp goes back at once, a
        valve wherever nobody sleeps — and below the night floor even
        a waiting valve in a sleeping room comes back on its own,
        because a cold room outweighs one click. The night's
        controller list (D-2026-143/144) retired long ago — the class
        table knows every kind, so no list is needed.

        A decision the mode rules over, not a fact feeding them (D-2026-147):
        this pass runs *after* :meth:`_resolve_modes`, so the night it
        honours is the one of this very tick. The waiting list is
        re-asked every tick *the night lasts*: a room that stops
        keeping its night (or cools under the floor) collects its
        valves back without waiting for a wave — an awake house still
        fetches waits by wave and page alone (D-2026-149).
        """
        cfg = self.config
        hours = cfg.global_.manual_release_h
        horizon = now - timedelta(hours=hours) if hours else None
        calm = cfg.global_.calm_release
        for rt in self.areas.values():
            if not rt.held:
                continue
            due = sorted(
                {
                    e
                    for e, since in rt.held.items()
                    if horizon is not None and since <= horizon
                }
                | set(rt.held_pending)  # re-asked, see below
            )
            if not due:
                continue
            quiet = self._holds_quiet(rt)
            speak, wait = [], []
            for ent in due:
                if ent in rt.held_pending:
                    # a waiting hold is re-asked only while the night
                    # lasts (D-2026-152): a room that stops keeping its
                    # night, or cools under the floor, collects its
                    # valves — but an awake house still fetches waiting
                    # holds by wave or page alone (D-2026-149). With the
                    # calm release off, nothing keeps anything waiting
                    if not calm or (quiet and self._may_speak(rt, ent, now)):
                        speak.append(ent)
                    else:
                        wait.append(ent)
                elif not quiet or self._may_speak(rt, ent, now):
                    speak.append(ent)
                else:
                    wait.append(ent)
            if wait:
                rt.held_pending.update(wait)  # the pin stands, the hour waits
            if speak:
                for ent in speak:
                    rt.held.pop(ent, None)
                    rt.held_seen.discard(ent)
                    rt.held_pending.discard(ent)
                    rt.held_down.discard(ent)
                self._release_memory(rt.area_id, speak)
                _LOGGER.debug(
                    "auto-released holds in %s after %s h: %s",
                    rt.area_id,
                    hours,
                    speak,
                )
            if speak or wait:
                self._persist_manual()  # a wait must outlive a restart

    def _ride_wave(self) -> None:
        """Waiting releases join the automation's own movement (D-2026-149).

        A hold that fell due while the house was quiet goes back the
        moment the automation commands devices of its kind anyway — the
        hand-back itself however is *silent* (D-2026-151): the device
        returns to the automation where the hand left it, and only the
        next plan — the morning, the next dusk, the next demand — moves
        it. A re-assert at release would be a lone errand of its own,
        dressed up as riding along.
        """
        if not self._wave:
            return
        for rt in self.areas.values():
            if not rt.held_pending:
                continue
            riding = sorted(
                e for e in rt.held_pending if self._held_controller(e) in self._wave
            )
            for ent in riding:
                rt.held.pop(ent, None)
                rt.held_pending.discard(ent)
                rt.held_seen.discard(ent)
                rt.held_down.discard(ent)
            if riding:
                self._release_memory(rt.area_id, riding, quietly=True)
                self._persist_manual()
                _LOGGER.debug(
                    "released %d waiting holds with the house's own wave in %s: %s",
                    len(riding),
                    rt.area_id,
                    riding,
                )

    def _refresh_area_facts(self, rt: AreaRuntime, now: datetime) -> None:
        cfg = self.config
        area = cfg.areas.get(rt.area_id)
        if area is None:
            return
        st = self.hass.states

        on_values = []
        for entity_id in area.role(ROLE_PRESENCE):
            state = _state_on(st.get(entity_id).state if st.get(entity_id) else None)
            if state is not None:
                on_values.append(state)
        zone_values = {}
        zone_seen = False
        for name, zone in area.zones.items():
            z = [
                _state_on(st.get(e).state if st.get(e) else None)
                for e in zone.presence
                if area.participates(e)
            ]
            zone_seen = zone_seen or any(v is not None for v in z)
            zone_values[name] = any(v for v in z if v is not None)
        rt.zone_occupied = zone_values
        # unknown is not absence (D-2026-128): a room counts as
        # measurably empty only while at least one presence source
        # actually reports — no sensors, or only unavailable ones, keep
        # the room in ignorance, where Auto stays on the schedule's face
        was_known = rt.presence_known
        presence_known = bool(on_values) or zone_seen
        rt.presence_known = presence_known
        occupied = any(on_values) or any(zone_values.values())
        # the dirt witness banks the room's use the moment it empties
        # (D-2026-174): the episode just measured joins the persisted
        # total, and live presence counts on top of it every tick
        if rt.occupied and not occupied:
            span = (now - self._flip_times.get(rt.area_id, now)).total_seconds() / 60
            area = self.config.areas.get(rt.area_id)
            if span > 0 and area is not None:
                total = area.learned.get("dirt_occ_min", 0.0) + span
                area.learned["dirt_occ_min"] = total
                self.note_learned(rt.area_id, "dirt_occ_min", total)
        last_flip = self._flip_times.get(rt.area_id)
        if (
            occupied != rt.occupied
            or last_flip is None
            or (presence_known and not was_known)
        ):
            # the clock also restarts when knowledge returns: the dark
            # minutes were measured by nobody (D-2026-128)
            self._flip_times[rt.area_id] = now
            last_flip = now
        rt.occupied = occupied
        # a holder presence has seen is a holder that can leave: while
        # the room reads occupied, every current hold is confirmed
        # (D-2026-81)
        if occupied and rt.held:
            unseen = set(rt.held) - rt.held_seen
            if unseen:
                rt.held_seen.update(unseen)
                _LOGGER.debug("presence confirms the holders in %s", rt.area_id)
        # leaving the room releases every *confirmed* manual hold
        # (D-2026-32) — but only where presence has actually *been seen*
        # empty, and only for holds presence confirmed since the hand
        # (D-2026-81): an operator the sensors never saw would otherwise
        # be handed back to the house seconds after touching the switch.
        # A room without presence sensorry is never seen empty at all,
        # and one whose sensors have not reported yet (restart warm-up)
        # must not discard a freshly restored hold either (D-2026-53)
        if not occupied and (on_values or zone_seen) and rt.held:
            released = sorted(
                e for e in rt.held if e in rt.held_seen and e not in rt.held_pending
            )
            if released:
                speak, wait = self._split_release(rt, released, now, left=True)
                if wait:
                    # the calm release (D-2026-149): a room emptying in
                    # the quiet hands its holds to the waiting list —
                    # what the class table spares goes back with the
                    # next wave, not alone; a room that keeps no night
                    # however speaks here (D-2026-157), its emptiness
                    # is the proof the hush exists to protect nobody
                    rt.held_pending.update(wait)
                    self._persist_manual()
                if speak:
                    for ent in speak:
                        rt.held.pop(ent, None)
                        rt.held_seen.discard(ent)
                        rt.held_down.discard(ent)
                    self._release_memory(rt.area_id, speak)
                    self._persist_manual()
                    _LOGGER.debug("released holds in %s: %s", rt.area_id, speak)
        duration = (now - last_flip).total_seconds() / 60
        rt.presence_min = duration if occupied else None
        rt.away_min = (
            duration if presence_known and not occupied else None  # D-2026-128
        )
        # the room's dirt, recomputed every tick (D-2026-174) — use and
        # dust, the dirtier one rules; see ``_dirt_percent``
        rt.dirt = self._dirt_percent(rt.area_id, rt.presence_min or 0.0, now)

        lux_raw = [
            _state_float(st.get(e).state if st.get(e) else None)
            for e in area.role(ROLE_ILLUMINANCE)
        ]
        lux_values = [v for v in lux_raw if v is not None]
        if lux_values:
            rt.lux = rt.smoother.update(median(lux_values))

        thermostats = area.role(ROLE_THERMOSTATS)
        if thermostats and (ts := st.get(thermostats[0])):
            rt.preset_current = ts.attributes.get("preset_mode") or ts.state
            rt.temperature = _state_float(ts.attributes.get("current_temperature"))
            target = _state_float(ts.attributes.get("temperature"))
            if (
                target is not None
                and target >= 15
                and not area.has_bound("comfort_temp")
                and (rt.comfort_temp is None or target > rt.comfort_temp)
            ):
                rt.comfort_temp = target
                self.note_learned(rt.area_id, "comfort_temp", target)
        if rt.temperature is None:
            # no valve answers for this room — plain thermometers still
            # say what is (D-2026-153): the median of the room's own
            # temperature sensors feeds the fact, the diagnostics
            # sensor and the night floor's probe alike
            temps = [
                v
                for v in (
                    _state_float(st.get(e).state if st.get(e) else None)
                    for e in area.role(ROLE_TEMPERATURE)
                )
                if v is not None
            ]
            if temps:
                rt.temperature = round(median(temps), 1)

        rt.people_in_room = min(self.house.people_home, 2) if rt.occupied else 0

        # wake state per bed side in this area, plus the night-end
        # derivation (D-2026-24): sleep zones, alarm entities, bedrooms
        bed_sides: list[BedInfo] = []
        sleeping = False
        sleepers: list[dict] = []  # per-person wake facts (D-2026-60)
        zone_bed = False  # an occupied sleep zone is a bed for everyone
        zone_dark = False  # a sleep zone nobody can currently read (D-2026-129)
        bed_dark_any = False  # any bed witness of this room stays dark
        for name, zone in area.zones.items():
            if not zone.sleep:
                continue
            if rt.zone_occupied.get(name):
                # "someone sleeps here" without a person-bound bed side
                bed_sides.append(BedInfo(occupied=True, awake=False))
                sleeping = True
                zone_bed = True
            else:
                readings = [
                    _state_on(st.get(e).state if st.get(e) else None)
                    for e in zone.presence
                    if area.participates(e)
                ]
                if readings and all(v is None for v in readings):
                    # dark is not empty — the night may still run here
                    zone_dark = True
        away_candidates: list[float] = []
        now_min = minutes_of(now)
        for person in cfg.global_.persons:
            if not area.participates(person.person):
                continue  # global exception (D-2026-26)
            alarm_armed = bool(person.alarm and area.participates(person.alarm))
            alarm_on = False
            alarm_state = st.get(person.alarm) if alarm_armed else None
            if alarm_state is not None:
                alarm_on = bool(_state_on(alarm_state.state))
            snooze = timedelta(minutes=person.alarm_snooze_min)
            # a clock that speaks in moments (D-2026-148): phone and Echo
            # alarms report the next alarm as a timestamp and never ring —
            # once that moment has passed the alarm has spoken, and the
            # snooze begins at the moment it was set for, not at the tick
            # that happened to be watching
            rang_at: datetime | None = None
            if alarm_state is not None and not alarm_on:
                rang_at = _alarm_rang_at(
                    alarm_state.state,
                    now,
                    snooze + timedelta(minutes=ALARM_OVERLAP_MIN),
                )
            # alarm snooze (D-2026-117): the first ring starts a grace
            # window that outlives the ringing itself — while it runs
            # the alarm is *respected* and the night holds, past the
            # wake band's end too. A window that runs out in silence was
            # heard: the bed's awake state begins, one verdict per ring
            # and in every area alike. The morning decision itself keeps
            # speaking band and still-ringing alarm, exactly as before.
            ring = self._alarm_at.get(person.person)  # (onset, heard)
            alarm_grace = alarm_heard = alarm_up = False
            if alarm_on or rang_at is not None:
                if ring is None or (ring[1] and now >= ring[0] + snooze):
                    # the first ring of this episode — the snooze starts
                    ring = self._alarm_at[person.person] = (rang_at or now, False)
                if now < ring[0] + snooze:
                    alarm_grace = True
                else:
                    alarm_up = True  # still ringing past its snooze — up
            elif ring is not None:
                if now >= ring[0] + snooze:
                    if not ring[1]:
                        self._alarm_at[person.person] = (ring[0], True)
                        alarm_heard = True
                else:
                    alarm_grace = True  # the window outlives the ringing
            belongs_here = person.bedroom == rt.area_id
            bed_occupied = False
            side_dark = False  # a dark side proves neither way (D-2026-129)
            for bed in person.bed_sides:
                if self._bed_areas.get(bed.entity) != rt.area_id:
                    continue
                belongs_here = True
                key = f"{person.person}:{bed.name}"
                state = st.get(bed.entity)
                side = _state_on(state.state if state else None)
                side_occupied = bool(side)
                ws = rt.awake.get(key)
                if ws is None:
                    ws = rt.awake[key] = PersonAwakeState()
                if side is not None:
                    # only a reading updates the side — going dark neither
                    # empties the bed nor puts anyone back into it
                    ws.update(
                        bed_occupied=side_occupied,
                        motion=rt.occupied or alarm_up,
                        now_min=now_min,
                    )
                else:
                    side_dark = True
                if alarm_up or alarm_heard:
                    ws.awake = True  # the alarm's day verdict — they are up
                bed_sides.append(BedInfo(occupied=side_occupied, awake=ws.awake))
                if side_occupied and not ws.awake:
                    sleeping = True
                    bed_occupied = True
            bed_dark_any = bed_dark_any or side_dark
            person_state = st.get(person.person)
            info = {
                "person": person,
                "belongs": belongs_here,
                "home": person_state is not None and person_state.state == "home",
                "alarm_an": alarm_up,
                "alarm_grace": alarm_grace,
                "bed_sensor": bed_occupied
                or zone_bed
                or zone_dark
                or side_dark
                or (belongs_here and bool(person.bed_sides)),
                "in_bed": bed_occupied or zone_bed,
                # a bed that reports nothing (D-2026-129): the night is
                # neither witnessed nor over — only the band may end it
                "bed_dark": side_dark or zone_dark,
                # armed and silent (D-2026-143): the ring may still be
                # on its way — the band's end owes it the overlap
                "alarm_pending": alarm_armed and ring is None,
            }
            sleepers.append(info)
            if not belongs_here:
                continue
            # the person's wake band is the "coming home" horizon
            # (D-2026-61/90): waking counts as arriving, so the room
            # preheats towards the band's end and goes comfort the
            # moment the night is over
            band = wake_band(person.wake_times, now.date())
            # the morning's proof (D-2026-130): this night ended
            # *measurably* - an alarm that rang and ran out, a bed
            # read empty, a side woken to movement, or the band's own
            # end. A day nothing could hold on knows no morning and
            # proves nothing
            ring_now = self._alarm_at.get(person.person)
            alarm_done = bool(
                ring_now
                and ring_now[0].date() == now.date()
                and (ring_now[1] or now >= ring_now[0] + snooze)
            )
            side_awake = any(
                (ws := rt.awake.get(f"{person.person}:{side.name}")) is not None
                and ws.awake
                for side in person.bed_sides
                if self._bed_areas.get(side.entity) == rt.area_id
            )
            info["night_over"] = (
                alarm_done
                or side_awake
                or _band_over(info, now_min, band)
                or (info["bed_sensor"] and not info["in_bed"] and not info["bed_dark"])
            )
            if not info["home"]:
                if band is not None:
                    away_candidates.append(minutes_until(band[0], now))  # absent
            elif self._awake(info, now_min, band):
                away_candidates.append(0.0)  # night over — they are up
            elif band is not None:
                away_candidates.append(minutes_until(band[1], now))
        # wake-up gate (D-2026-60): a bedroom morning holds the blackout
        # closed while any sleeper's night could still go on. Persons not
        # bound to this area fall back to the household — most homes
        # never fill in the bedroom field.
        has_bedroom = any(i["belongs"] for i in sleepers) or any(
            zone.sleep for zone in area.zones.values()
        )
        wake_held = False
        if has_bedroom:
            persons = [i for i in sleepers if i["belongs"] and i["home"]]
            if not persons and any(i["home"] for i in sleepers):
                persons = [i for i in sleepers if i["home"]]
            for info in persons:
                band = wake_band(info["person"].wake_times, now.date())
                if not self._awake(info, now_min, band):
                    wake_held = True
                    break
        rt.wake_held = wake_held
        # the morning's release (D-2026-130): a bedroom asks its
        # openings for a personal waiting - a fixed up time, the +6°
        # wish - and that waiting falls the moment the gate has fallen
        # AND somebody's night has a proof. A day nothing could hold
        # on knows no morning; rooms without sleepers keep their
        # triggers as configured. Only the shading reads this - the
        # dark floor (-6°) is its own, unlosable condition
        released = False
        if has_bedroom and not wake_held:
            releasers = [i for i in sleepers if i["belongs"] and i["home"]] or [
                i for i in sleepers if i["home"]
            ]
            released = any(i["night_over"] for i in releasers)
        rt.wake_released = released
        # the room's own way into the night (D-2026-131)
        self._auto_night_update(rt, now, bed_sides, bed_dark_any)
        rt.sleeping = sleeping
        # consideration (D-2026-136) is no longer its own state machine -
        # it is the room's night that has not ended: somebody measured in
        # bed, a morning the wake logic still holds shut (the wake band is
        # the natural end, no cap needed), or a room that tucked itself
        # in. The very predicate the room's hypothetical face quotes as
        # Sleep: what the sensor shows, the domains honour. No bed sensor
        # required - the band rules alone - and no setting: the wake
        # window the house already has is the whole configuration.
        rt.consideration = sleeping or wake_held or rt.auto_night
        rt.away_in_min = min(away_candidates) if away_candidates else None

        rt.promoted = modes_engine.update_mixed_promotion(
            _as_mode_state(rt, area),
            promote_min=area.promote_after_min,
            demote_min=area.demote_after_min,
        )

    @staticmethod
    def _player_watches(area, st, entity: str) -> bool:
        """Is this player a person in the room (D-2026-134)? Playing
        counts; a declared sleep aid plays *for* sleep and never does
        (D-2026-131)."""
        conf = area.entities.get(entity)
        if conf is not None and conf.sleep_aid:
            return False
        s = st.get(entity)
        return s is not None and s.state == "playing"

    def _collective_night_facts(self, now: datetime) -> tuple[int, set[str]]:
        """Who sleeps and who is up, for the collective night
        (D-2026-134/150).

        A *sleeper* is an inhabited room living its Sleep - mixed and
        transit rooms are never bedrooms. An *awake* room (the returned
        set) lives its own moment while the house sleeps, and wakes its
        room alone - never the household (D-2026-150). Whether a room
        is up answers the room's class alone: an inhabited room is up
        with measured presence **or** a player running in it; a mixed
        room only while it is genuinely lived in - promoted presence,
        or a player that has carried the room for as long as presence
        would need (where no presence witness exists, the radio is the
        witness - but a witness who stays, not a doorbell); a transit
        room is never up beyond its own derived glow, a passage is a
        passage however long it takes. A room that sleeps with a reason
        of its own, one with someone measured in bed and one whose
        morning the wake logic still holds shut are never *up* - the
        sleeping do not wake themselves. Unknown is never occupied
        (D-2026-128).
        """
        st = self.hass.states
        sleepers = 0
        awake: set[str] = set()
        for area_id, area in self.config.live_areas().items():
            rt = self.areas.get(area_id)
            if rt is None:
                continue
            # a sleeper is a bedroom with a reason of its *own* to sleep
            # - its hand's pick or its auto night - never one merely
            # following the house: the house's night may not feed on the
            # rooms it put to sleep, or it would latch forever
            own_sleep = rt.select_value == MODE_SLEEP or rt.auto_night
            if area.area_class == CLASS_INHABITED and own_sleep:
                sleepers += 1
                self._watch_since.pop(area_id, None)
                continue
            if (
                area.area_class == CLASS_TRANSIT
                or own_sleep
                or rt.sleeping
                or rt.wake_held
            ):
                self._watch_since.pop(area_id, None)
                continue
            players = area.role(ROLE_SPEAKER)
            playing = any(self._player_watches(area, st, e) for e in players)
            if not (rt.occupied or playing):
                self._watch_since.pop(area_id, None)
                continue
            if area.area_class == CLASS_INHABITED:
                awake.add(area_id)
                continue
            # mixed: lived in counts, passing does not (D-2026-149)
            if playing:
                since = self._watch_since.setdefault(area_id, now)
                stayed = (now - since).total_seconds() / 60 >= area.promote_after_min
            else:
                self._watch_since.pop(area_id, None)
                stayed = False
            if rt.promoted or stayed:
                awake.add(area_id)
        return sleepers, awake

    def _night_latch_update(self, sleepers: int) -> None:
        """The collective night's latch (D-2026-134/150).

        Entry: bedrooms sleep, and the house goes to bed with them.
        Release: the last sleeper gets up - and nobody else (D-2026-150).
        Whoever is up elsewhere no longer hands the house back; they
        live their own room (the area pass reads the *awake* set), and
        the household's sleep is the bedrooms' affair alone. The latch
        is thus a genuine latch: it opens with the night it latched on.
        """
        if self._house_night:
            if sleepers == 0:
                self._house_night = False
        elif sleepers:
            self._house_night = True

    def _resolve_modes(self, now: datetime) -> None:
        cfg = self.config
        source = modes_engine.HouseSourceState(
            select_value=self.house.select_value,
            alarm_mode=self.house.security_mode,
            time_profiles=self._live_profiles(now),
            at_home=self.house.at_home,
        )
        self.house.mode, self.house.source = modes_engine.resolve_house_mode(
            source, now
        )
        # collective night (D-2026-134/150): the house goes to bed with
        # its bedrooms and gets up with them - whoever is up elsewhere
        # lives their own room (the awake set, applied below). A bedroom
        # counts with a reason of its own (its pick, its auto night -
        # both fresh this pass). A higher source (a hand, the alarm, a
        # profile, an empty house) stands above the night and unwinds
        # the latch.
        sleepers, awake = self._collective_night_facts(now)
        if (
            cfg.global_.house_night
            and self.house.source == "presence"
            and self.house.mode == MODE_AUTO
        ):
            self._night_latch_update(sleepers)
        else:
            self._house_night = False
        if self._house_night:
            self.house.mode, self.house.source = MODE_SLEEP, "night"
        # hypothetical mode (D-2026-120): what Auto would decide right
        # now — the house select's word and every room's own pick are
        # not asked; alarm, time and presence rule alone. One theory,
        # quoted by the house and by every room's sensor, so an actual
        # Manual or Focus in a room always stands beside what the
        # system would have made of the moment.
        self.house.hypothetical_mode, self.house.hypothetical_source = (
            modes_engine.resolve_house_mode(
                modes_engine.HouseSourceState(
                    select_value=modes_engine.MODE_AUTO,
                    alarm_mode=source.alarm_mode,
                    time_profiles=source.time_profiles,
                    at_home=source.at_home,
                ),
                now,
            )
        )
        # the hypothetical theory knows the collective night too — and
        # it knows it as Auto knows it: latched (D-2026-120/143/150). A
        # sound sleeper is not measurable at 04:45, and whoever is up
        # elsewhere lives their own room, not a new house day — a theory
        # that denied the night the house is still living in would
        # answer exactly the debugging question wrong. Bedrooms sleep,
        # the theory sleeps with them
        if (
            cfg.global_.house_night
            and self.house.hypothetical_source == "presence"
            and self.house.hypothetical_mode == MODE_AUTO
            and (self._house_night or sleepers > 0)
        ):
            self.house.hypothetical_mode = MODE_SLEEP
            self.house.hypothetical_source = "night"
        # sleep gate (D-2026-42): a still-running bedroom speaker, say,
        # defers the time/alarm-driven switch into Sleep; entering Sleep by
        # hand is never blocked. Once the gate clears the switch happens —
        # the gates speak the full condition stack (D-2026-111). The gate
        # belongs to Auto's decision, so it defers the hypothetical theory
        # too — from the very same reading, one per pass (D-2026-120).
        # The collective night (D-2026-134) is Auto's decision as well:
        # the house gate defers it at the door like time and alarm.
        real_sleep = self.house.mode == "Sleep" and self.house.source in (
            "time",
            "alarm",
            "night",
        )
        hypo_sleep = (
            self.house.hypothetical_mode == "Sleep"
            and self.house.hypothetical_source in ("time", "alarm", "night")
        )
        if real_sleep or hypo_sleep:
            held = self._gates_hold("house", cfg.global_.sleep_gate, now)
            if held:
                if real_sleep:
                    self.house.mode = "Auto" if self.house.at_home else "Away"
                    self.house.source = "gate"
                if hypo_sleep:
                    self.house.hypothetical_mode = (
                        "Auto" if self.house.at_home else "Away"
                    )
                    self.house.hypothetical_source = "gate"
        # the invariant of the moment (D-2026-121): where the theory
        # says Auto, the day still wears a face — the wake ramp, the
        # bright plateau, the warm descent, the ambient hours — and the
        # sensor names that face, never the bare machine word. No rank
        # table is consulted; the wake bands and the circadian curve
        # already configured decide everything.
        self.house.hypothetical_base = self.house.hypothetical_mode
        if self.house.hypothetical_base == MODE_AUTO:
            self.house.hypothetical_mode = self._day_invariant(now)
        # mode scripts (D-2026-41): fire on *entering* a mode — whatever
        # walked us in, including Auto's own progression through the day.
        # The first dispatch after setup/reload only records the baseline.
        if self._mode_davor is not None and self.house.mode != self._mode_davor:
            self._fire_mode_scripts(self.house.mode)
        self._mode_davor = self.house.mode
        # house-level away timer (D-2026-87): the heating absence ladder
        # counts continuous Away minutes, persisted so a restart cannot
        # reset a day trip back into the quick-trip grace
        away_now = self.house.mode == MODE_AWAY
        if away_now and self.house.away_since is None:
            self.house.away_since = now
            self._persist_away_since()
        elif not away_now and self.house.away_since is not None:
            self.house.away_since = None
            self._persist_away_since()
        area_states = []
        for area_id, rt in self.areas.items():
            area = cfg.areas[area_id]
            st = _as_mode_state(rt, area)
            area_states.append(st)
        derived = modes_engine.derive_transit_mode(area_states, self.house.mode)
        for st in area_states:
            rt = self.areas[st.area_id]
            rt.mode = modes_engine.resolve_area_mode(st, self.house.mode)
            area = cfg.areas[st.area_id]
            if area.area_class == CLASS_TRANSIT and rt.select_value == MODE_DERIVE:
                rt.mode = derived
            # auto night (D-2026-131): a room that tucked itself in
            # lives its Sleep - only while its select still follows the
            # house; a hand's pick outranks it, Manual and Away stand
            # above the house
            if (
                rt.auto_night
                and rt.select_value in (MODE_FOLLOW, MODE_DERIVE)
                and self.house.mode not in (modes_engine.MODE_MANUAL, MODE_AWAY)
            ):
                rt.mode = MODE_SLEEP
            # the watcher lives their own room (D-2026-150): the house's
            # night is the bedrooms' affair - whoever is up elsewhere
            # does not wake the household, they wake *their* room. It
            # lives Auto's own face of the moment - lights, warmth, the
            # hour's calm - until it gives up and follows the house back
            # into the night
            if (
                self._house_night
                and st.area_id in awake
                and rt.select_value in (MODE_FOLLOW, MODE_DERIVE)
            ):
                rt.mode = self._day_invariant(now)
            # the room's face of the moment (D-2026-121): the house
            # theory — except a room that is still living its night
            # simply *is* Schlafen: somebody measured in bed, or a
            # morning the wake logic is still holding shut (D-2026-129:
            # a dark bed during the band is night, not morning) — and a
            # room long empty and actually running its setback simply
            # *is* Energiespar — the setback only where presence
            # actually reads empty (D-2026-128: away_min stays None in
            # ignorance)
            rt.hypothetical_mode = self.house.hypothetical_mode
            if self._house_night and st.area_id in awake:
                # the room's theory is the moment it is living (D-2026-150)
                rt.hypothetical_mode = self._day_invariant(now)
            elif rt.sleeping or rt.wake_held or rt.auto_night:
                rt.hypothetical_mode = MODE_SLEEP
            elif (
                self.house.hypothetical_base == MODE_AUTO
                and not rt.occupied
                # the setback's delay is earned by a witness reading
                # empty - never by a zero delay outrunning ignorance
                # itself (D-2026-128/132: away_min is None in ignorance,
                # and "no delay" means "at once when measured", not
                # "always when unmeasured")
                and rt.away_min is not None
                and rt.away_min >= area.bound("eco_delay_min")
            ):
                rt.hypothetical_mode = MODE_ECO
            # the room's own mode scripts (D-2026-111): a room enters a
            # mode when the house carries it there or when its own
            # override walks it in; the first pass only records the
            # baseline, like the house's
            before = self._area_mode_before.get(st.area_id)
            if before is not None and rt.mode != before:
                # the situation turned a page (D-2026-115): what the hand
                # arranged belonged to the old mode — its devices go back
                # to the house into the new one. Entering *Manual* is no
                # such page: the hand that picked Manual meant "keep it
                # this way" (D-2026-113) — the holds stand. A room that
                # spoke its own word never gets carried anywhere: its
                # resolved mode only changes by its own pick, which
                # already released — this arm just never fires there.
                if rt.held and rt.mode != modes_engine.MODE_MANUAL:
                    overdue = sorted(rt.held)
                    speak, wait = self._split_release(rt, overdue, now)
                    if wait:
                        # the calm page (D-2026-149): a mode turning
                        # toward sleep, or the very tick the house woke
                        # on, must not move spared devices alone — they
                        # wait for their kind's next wave or a later
                        # page of the awake house
                        rt.held_pending.update(wait)
                    if speak:
                        self._hand_back(
                            rt, speak, f"mode {before} → {rt.mode} (D-2026-115)"
                        )
                self._fire_mode_scripts(rt.mode, area.mode_scripts, st.area_id)
            self._area_mode_before[st.area_id] = rt.mode

    def _live_profiles(self, now: datetime) -> tuple[tuple[str, str, str], ...]:
        """The time profiles whose conditions bite right now (D-2026-122).

        Every profile speaks in every pass — ``when`` and ``unless``
        stacks are evaluated whatever the outcome, so their ``for_min``
        leaves mature like the sleep gate's — and one reading serves
        reality and the hypothetical theory alike. A bare profile is
        always live inside its window; order and window matching stay
        the engine's business.
        """
        live: list[tuple[str, str, str]] = []
        for i, p in enumerate(self.config.global_.time_profiles):
            wanted = (
                self._gates_hold(f"profile[{i}].when", p.when, now) if p.when else True
            )
            blocked = (
                self._gates_hold(f"profile[{i}].unless", p.unless, now)
                if p.unless
                else False
            )
            if wanted and not blocked:
                live.append((p.start, p.end, p.mode))
        return tuple(live)

    def _day_invariant(self, now: datetime) -> str:
        """The face Auto is wearing right now (D-2026-121).

        Everything it reads is configured already: the persons' wake
        bands say *Morgen* — from band start to their end plus an
        hour of coffee — and the circadian curve says the bright
        plateau (*Aktiv*), the warm descent (*Abend*) and the ambient
        hours at its floor. The descent only exists after noon; the
        rising hours before the wake bands keep the ambient face.
        One honest label per moment, no rank table.
        """
        now_min = minutes_of(now)
        for person in self.config.global_.persons:
            band = wake_band(person.wake_times, now.date())
            if band and band[0] <= now_min <= band[1] + MORNING_TAIL_MIN:
                return MODE_MORNING
        factor = day_factor(now.hour + now.minute / 60.0)
        if factor >= ACTIVE_FACTOR:
            return MODE_ACTIVE
        if factor > 0 and now.hour >= NOON:
            return MODE_EVENING
        return MODE_AMBIENCE

    @staticmethod
    def _awake(info: dict, now_min: int, band: tuple[int, int] | None) -> bool:
        """Is this sleeper's night provably over? (D-2026-60/90)

        - there is a bed sensor and the bed reads *measurably* empty ->
          up, whenever that happens — rising early is never punished. A
          dark sensor is not an empty bed (D-2026-129): it says nothing,
          so the alarm and the band keep carrying the night.
        - an alarm that has just been ringing is being *snoozed*
          (D-2026-117) → held. The ringing alarm is respected for its
          grace minutes, past the wake band's end too, so the blinds
          do not go up in the same second the alarm starts.
        - the alarm has rung and its snooze is over → up.
        - past the wake band's end → released, whatever still sleeps
          there: the snooze grace has run out and a long Sunday or a
          skipped alarm must not hold the blinds shut all day. An armed
          alarm that has not rung yet is owed a short overlap past the
          end — its ring can trail the band's last minute by seconds
          (D-2026-143).
        - no band for this weekday and no bed sensor → nothing can
          prove a running night, so nothing holds. A dark bed without
          a band has nothing to end it either — the night lets go.
        """
        if info["bed_sensor"] and not info["in_bed"] and not info.get("bed_dark"):
            return True
        if info["alarm_grace"]:
            return False
        if info["alarm_an"]:
            return True
        if band is None:
            return not info["bed_sensor"] or bool(info.get("bed_dark"))
        return _band_over(info, now_min, band)

    def _auto_night_update(
        self, rt: AreaRuntime, now: datetime, bed_sides: list, bed_dark: bool
    ) -> None:
        """The room's own way into the night (D-2026-131).

        Two engines share one latch. The *witness* engine tucks the
        room in while a bed reads measurably occupied for
        ``sleep_confirm_min`` — a quick fetch never accumulates. The
        *plan* engine needs no bed at all: inside the night window, a
        silence stretched over ``sleep_fallback_min`` — the room's
        speakers quiet, its night gate quiet — is plain readiness.
        Release reads measurements too: a measured-empty bed for
        ``sleep_release_min``, or the window's own end. Dark is never
        a measurement (D-2026-128/129) — it neither tucks in nor wakes.
        """
        area = self.config.areas[rt.area_id]
        if not area.auto_sleep:
            rt.auto_night = False
            self._sleep_clocks.pop(rt.area_id, None)
            return
        st = self.hass.states

        # the veto is the room's own silence only - the house-level
        # guards (a hand's Manual, an empty house) stand at the mode
        # override, not here: the clock must keep the room's word.
        # A declared sleep aid plays *for* sleep (D-2026-131): white
        # noise never vetoes the night
        veto = any(
            self._player_watches(area, st, entity) for entity in area.role(ROLE_SPEAKER)
        ) or self._gates_hold(f"area:{rt.area_id}", area.sleep_gate, now)
        clocks = self._sleep_clocks.setdefault(rt.area_id, {})

        def _streak(key: str, active: bool) -> datetime | None:
            if active:
                return clocks.setdefault(key, now)
            clocks.pop(key, None)
            return None

        def _aged(ts: datetime | None, minutes: float) -> bool:
            return ts is not None and (now - ts).total_seconds() / 60 >= minutes

        occupied = any(b.occupied for b in bed_sides)
        occ = _streak("occ", occupied)
        empty = _streak("empty", bool(bed_sides) and not occupied and not bed_dark)
        quiet = _streak("quiet", not veto)
        window = in_window(minutes_of(now), *self.config.global_.night_rest)
        if rt.auto_night:
            # the night lets go of measurements only: the bed visibly
            # empty for its minutes, or the window running out
            if not window or _aged(empty, area.sleep_release_min):
                rt.auto_night = False
        elif window and (
            _aged(quiet, area.sleep_fallback_min)
            or (quiet is not None and _aged(occ, area.sleep_confirm_min))
        ):
            rt.auto_night = True

    def _scope_entities(self, scope: dict) -> list[str]:
        """The entities one condition scope covers (D-2026-111).

        An area resolves like the editor does — the entity's own area,
        its device's as fallback; a floor covers every area on it; a
        device its own entities; a label everything the registries
        mark with it. The domain and device-class filters narrow the
        answer, the device class reading the entity's own report first
        and the registry's original class as backup.
        """
        from homeassistant.helpers import (
            area_registry,
            device_registry,
            entity_registry,
        )

        kind, sid = scope.get("kind"), scope.get("id")
        domains = scope.get("domains") or []
        classes = scope.get("device_class") or []
        ent_reg = entity_registry.async_get(self.hass)
        dev_reg = device_registry.async_get(self.hass)
        areas_on_floor: set[str] = set()
        if kind == "floor":
            areas_on_floor = {
                a.id
                for a in area_registry.async_get(self.hass).async_list_areas()
                if a.floor_id == sid
            }

        def area_of(entry) -> str | None:
            if entry.area_id:
                return entry.area_id
            dev = dev_reg.async_get(entry.device_id) if entry.device_id else None
            return dev.area_id if dev else None

        out: list[str] = []
        for entry in ent_reg.entities.values():
            if kind == "area":
                if area_of(entry) != sid:
                    continue
            elif kind == "floor":
                if area_of(entry) not in areas_on_floor:
                    continue
            elif kind == "device":
                if entry.device_id != sid:
                    continue
            elif kind == "label":
                if sid not in (entry.labels or ()):
                    continue
            else:
                return []
            eid = entry.entity_id
            if domains and eid.split(".", 1)[0] not in domains:
                continue
            if classes:
                state = self.hass.states.get(eid)
                cls = (
                    state.attributes.get("device_class") if state else None
                ) or entry.original_device_class
                if cls not in classes:
                    continue
            out.append(eid)
        return out

    def _gates_hold(self, key: str, nodes: list[dict], now: datetime) -> bool:
        """True while any gate of one condition stack is active (D-2026-42/111).

        A stack is an OR: any node that holds lets the gate bite. Every
        node is evaluated whatever the outcome — the ``for_min``
        leaves (D-2026-44) must keep maturing even while another gate
        already blocks, and leaves that stop matching lose their clock
        so the next stretch starts fresh.
        """
        if not nodes:
            return False
        clocks = self._cond_clocks.setdefault(key, {})
        matched: set[str] = set()
        said = [
            evaluate(
                node,
                self.hass.states,
                now,
                clocks,
                matched,
                f"${key}[{i}]",
                self._scope_entities,
            )
            for i, node in enumerate(nodes)
        ]
        self._cond_clocks[key] = {k: t for k, t in clocks.items() if k in matched}
        return any(said)

    def _mode_origin(self, key: str) -> dict:
        """Where a mode was entered — quoted to the script it fires.

        The house passes an empty ``area_id`` and the name ``house``; a
        room passes its own id and registered name, so one script can
        serve every room and still know whose night light it is
        lighting (D-2026-111).
        """
        if key == "house":
            return {"area_id": "", "area_name": "house"}
        from homeassistant.helpers import area_registry

        area = area_registry.async_get(self.hass).async_get_area(key)
        return {"area_id": key, "area_name": area.name if area else key}

    def _fire_mode_scripts(
        self, mode: str, scripts: list | None = None, key: str = "house"
    ) -> None:
        """Run the script bound to a just-entered mode (D-2026-41/118).

        House scripts and a room's own scripts share the mechanism.
        Entering the mode is the whole trigger — the script itself
        decides what it does and when (D-2026-118 retired the ``when``
        condition). Scripts are told the mode and where it was entered
        (``mode``, ``area_id``, ``area_name``) as call data; scenes
        take no data and stay untouched with it.
        """
        services = self.hass.services
        for ms in self.config.global_.mode_scripts if scripts is None else scripts:
            if ms.mode != mode:
                continue
            svc_domain, _, service = ms.entity.partition(".")
            if not svc_domain or not service:
                continue
            if not services.has_service(svc_domain, service):
                _LOGGER.warning("mode script %s is not callable", ms.entity)
                continue
            # the action log quotes the mode as the why (D-2026-86)
            who = "house" if key == "house" else f"room {key}"
            # scripts read the origin as call variables — scenes reject
            # unknown service data, so they keep being called bare
            data = (
                {"mode": mode, **self._mode_origin(key)}
                if svc_domain == "script"
                else {}
            )
            self.hass.async_create_task(
                self.async_issue(
                    svc_domain,
                    service,
                    data,
                    reason=f"{who} mode → {mode}: {ms.entity}",
                )
            )

    # ------------------------------------------------------------------ facts
    def bound(self, area_id: str, name: str) -> float:
        return self.config.bound(area_id, name)

    def _dirt_percent(self, area_id: str, live_min: float, now: datetime) -> int:
        """How dirty this room is right now, 0-100 (D-2026-174).

        Two witnesses, the dirtier one rules:
        *use* — the minutes lived in since the last clean (banked
        episodes plus the live span), weighed by what the room is and
        who lives in it: a hallway hauls the whole house's traffic, a
        carpet holds on, the pet's corner sheds;
        *dust* — the plain clock since the last clean, full marks at
        ``dirt_dust_days``, off at 0 days. It is what still fills an
        unvisited room: on holiday the robot rides less, never more,
        and the house still does not go to ruin. A room never cleaned
        honestly starts at full dust — nobody proved it clean.
        """
        area = self.config.areas.get(area_id)
        if area is None:
            return 0
        weight = DIRT_CLASS_WEIGHT.get(area.area_class, 1.0)
        if area.carpet:
            weight *= DIRT_CARPET_FACTOR
        if area.pet_area:
            weight *= DIRT_PET_FACTOR
        occ_min = area.learned.get("dirt_occ_min", 0.0) + live_min
        use = occ_min * weight * 100 / (DIRT_USAGE_HOURS * 60)
        last = area.learned.get("dirt_clean_at")
        dust_days = self.bound(area_id, "dirt_dust_days")
        if not last:
            dust = 100.0
        elif dust_days <= 0:
            dust = 0.0
        else:
            dust = (now.timestamp() - last) / 86400 * 100 / dust_days
        return int(min(100, max(0.0, max(use, dust))))

    def settle_dirt(self, area_id: str, when: datetime) -> None:
        """An honest clean settles the room's dirt (D-2026-174): the
        dust clock starts anew and the use it weighed is swept away."""
        area = self.config.areas.get(area_id)
        if area is None:
            return
        area.learned["dirt_occ_min"] = 0.0
        area.learned["dirt_clean_at"] = when.timestamp()
        self.note_learned(area_id, "dirt_occ_min", 0.0)
        self.note_learned(area_id, "dirt_clean_at", when.timestamp())

    def dust_due(self, area_id: str, now: datetime) -> bool:
        """Has this room's *dust* witness run past its full span (D-2026-176)?

        The plain clock alone — not the use witness: a room nobody
        touched since its last honest clean still gathers dust, and
        that alone orders a pass into the floor's next open window —
        the holiday witness the ``dirt_dust_days`` bound promises. A
        room nobody has ever proved clean is due from the first day.
        With ``dirt_dust_days`` at 0 the clock is switched off and dust
        never orders anything.
        """
        area = self.config.areas.get(area_id)
        if area is None:
            return False
        dust_days = self.bound(area_id, "dirt_dust_days")
        if dust_days <= 0:
            return False
        last = area.learned.get("dirt_clean_at")
        if not last:
            return True
        return (now.timestamp() - float(last)) / 86400 >= dust_days

    def _seed_dust_clocks(self) -> None:
        """Update-time grace for a clock that arrives knowing nothing.

        A room with no ``dirt_clean_at`` reads as fully dusty (D-2026-174)
        — true, and on the day the dust witness ships it would also
        flood the robot: every booked room would look overdue at once.
        So a room the robot was sent to before gets that dispatch as
        its starting point (D-2026-176): it does not prove the clean,
        it only says the robot was there recently, and the first honest
        settle replaces it. A room the robot has never seen keeps full
        dust — nobody has ever cleaned it.
        """
        for area_id, area in self.config.live_areas().items():
            if area.learned.get("dirt_clean_at"):
                continue
            last = area.learned.get("vacuum_end")
            if last:
                area.learned["dirt_clean_at"] = float(last)
                self.note_learned(area_id, "dirt_clean_at", float(last))

    def cover_from_open(self, cover: str) -> bool:
        """Does this device count position from the open end (0 % = open)?

        The direction the household sees (D-2026-100): the editor and
        the number entities show percentages the way this device's
        dashboard card will display them — the same verdict the shading
        converts commands with (D-2026-66).
        """
        return cover_counts_from_open(
            cover,
            (w for area in self.config.areas.values() for w in area.windows),
            self.hass.states.get(cover),
        )

    def shading_covers(self, area_id: str) -> list[str]:
        """Every cover the room's shading steers — blinds role plus the
        windows' own covers (D-2026-100: what a room's percent fields
        will actually move)."""
        area = self.config.areas.get(area_id)
        if area is None:
            return []
        covers = list(area.role(ROLE_BLINDS))
        covers += [
            w.cover for w in area.all_windows() if w.cover and w.cover not in covers
        ]
        return covers

    def shading_shows_open(self, area_id: str) -> bool:
        """Will this room's percent bounds read as opening degrees?

        True on the documented convention — a room shows the complement
        of its stored closing degrees whenever any of its covers counts
        the HA way (or none is known yet); a room of open-end-counting
        devices already displays the stored number as it stands
        (D-2026-100).
        """
        covers = self.shading_covers(area_id)
        if not covers:
            return True
        return any(not self.cover_from_open(cover) for cover in covers)

    def _domain_enabled(self, domain: str, scope_key: str) -> bool:
        if scope_key == "":
            return any(
                a.domain_enabled(domain) for a in self.config.live_areas().values()
            )
        area = self.config.areas.get(scope_key)
        return bool(area and area.domain_enabled(domain))

    def _house_facts(self) -> dict[str, Any]:
        house = self.house
        return {
            FACT_HOUSE_MODE: house.mode,
            FACT_AT_HOME: house.at_home,
            FACT_SECURITY: house.security_mode,
            "sun.elevation": house.elevation,
            "sun.azimuth": house.azimuth,
            "weather.state": house.weather_state,
            "outdoor.lux": house.outdoor_lux,
            "outdoor.uv_index": house.outdoor_uv,
            "outdoor.temperature": house.outdoor_temperature,
            FACT_ENERGY_PRICE: house.energy_price,
        }

    def _area_facts(self, rt: AreaRuntime) -> dict[str, Any]:
        area = self.config.areas[rt.area_id]
        return {
            f"{FACT_AREA_PREFIX}{FACT_AREA_MODE}": rt.mode,
            f"{FACT_AREA_PREFIX}{FACT_AREA_DERIVED}": (
                rt.mode if area.area_class == CLASS_TRANSIT else None
            ),
            f"{FACT_AREA_PREFIX}{FACT_AREA_CLASS}": area.area_class,
            f"{FACT_AREA_PREFIX}{FACT_AREA_OCCUPIED}": rt.occupied,
            f"{FACT_AREA_PREFIX}{FACT_AREA_OCCUPIED_FOR}": rt.presence_min,
            f"{FACT_AREA_PREFIX}{FACT_AREA_DIRT}": rt.dirt,
            f"{FACT_AREA_PREFIX}{FACT_AREA_LUX}": rt.lux,
            f"{FACT_AREA_PREFIX}{FACT_AREA_TEMP}": rt.temperature,
            f"{FACT_AREA_PREFIX}{FACT_AREA_PRESET}": rt.preset_current,
            f"{FACT_AREA_PREFIX}{FACT_AREA_PEOPLE}": rt.people_in_room,
            f"{FACT_AREA_PREFIX}{FACT_AREA_CONSIDERATION}": rt.consideration,
            f"{FACT_AREA_PREFIX}{FACT_AREA_SLEEPING}": rt.sleeping,
            f"{FACT_AREA_PREFIX}{FACT_AREA_OVERRIDE}": (
                rt.override_until is not None or bool(rt.held)
            ),
            f"{FACT_AREA_PREFIX}{FACT_AREA_AWAY_IN}": rt.away_in_min,
        }

    def _build_scopes(self, now: datetime) -> dict[str, DictFacts]:
        global_facts = self._house_facts()
        scopes: dict[str, DictFacts] = {"": DictFacts(dict(global_facts), {})}
        for area_id, rt in self.areas.items():
            bounds = {name: self.bound(area_id, name) for name in BOUNDS}
            scopes[area_id] = DictFacts(
                {**global_facts, **self._area_facts(rt)}, bounds
            )
        return scopes

    # -------------------------------------------------------------- dispatch
    def _house_view(self, now: datetime) -> HouseView:
        house = self.house
        return HouseView(
            mode=house.mode,
            source=house.source,
            at_home=house.at_home,
            security_mode=house.security_mode,
            elevation=house.elevation,
            azimuth=house.azimuth,
            weather_state=house.weather_state,
            outdoor_lux=house.outdoor_lux,
            outdoor_uv=house.outdoor_uv,
            outdoor_temperature=house.outdoor_temperature,
            energy_price=house.energy_price,
            people_home=house.people_home,
            night_rest=in_window(minutes_of(now), *self.config.global_.night_rest),
            now=now,
            away_min=(
                (now - house.away_since).total_seconds() / 60
                if house.away_since is not None
                else None
            ),
        )

    def area_view(self, area_id: str, now: datetime) -> AreaView:
        rt = self.areas[area_id]
        area = self.config.areas[area_id]
        return AreaView(
            area_id=area_id,
            area_class=area.area_class,
            mode=rt.mode,
            house_mode=self.house.mode,
            occupied=rt.occupied,
            occupied_for_min=rt.presence_min,
            lux=rt.lux,
            temperature=rt.temperature,
            preset_current=rt.preset_current,
            people_in_room=rt.people_in_room,
            consideration=rt.consideration,
            sleeping=rt.sleeping,
            dirt=rt.dirt,
            # the room's own night rest (D-2026-111): Sleep in the
            # room's effective mode and no night gate of the room
            # deferring it - whoever lies in bed with music running
            # is not sleeping yet. An auto night (D-2026-131) asked
            # its gate at the door: while latched, the gate no longer
            # bites - the night is already being slept
            night_rest=(
                rt.mode == MODE_SLEEP
                and (
                    rt.auto_night
                    or not self._gates_hold(f"area:{area_id}", area.sleep_gate, now)
                )
            ),
            wake_held=rt.wake_held,
            wake_released=rt.wake_released,
            override=rt.override_active(now),
            held=frozenset(rt.held),
            away_in_min=rt.away_in_min,
            reheat_rate=rt.reheat_rate,
            away_min=(
                (now - self.house.away_since).total_seconds() / 60
                if self.house.away_since is not None
                else None
            ),
            zone_occupied=dict(rt.zone_occupied),
            bounds={name: self.bound(area_id, name) for name in BOUNDS},
            now=now,
        )

    async def _dispatch(
        self,
        now: datetime,
        intents: dict[tuple[str, str], Intent],
        releases: list[tuple[Any, str, str]],
    ) -> None:
        house_view = self._house_view(now)
        for controller in self.controllers:
            domain = controller.domain
            house_intent = intents.get((domain, ""))
            if self._domain_enabled(domain, ""):
                await self._guarded(
                    controller.house_tick, house_view, house_intent, domain, "house"
                )
            for area_id in self.areas:
                if not self._domain_enabled(domain, area_id):
                    continue
                view = self.area_view(area_id, now)
                await self._guarded(
                    controller.tick,
                    view,
                    intents.get((domain, area_id)),
                    domain,
                    area_id,
                )
        for rule, scope_key, token in releases:
            controller = self._controller_for(rule.domain)
            if controller is None:
                continue
            if scope_key == "":
                await self._guarded(
                    controller.house_release, house_view, token, rule.domain, "house"
                )
            else:
                await self._guarded(
                    controller.release,
                    self.area_view(scope_key, now),
                    token,
                    rule.domain,
                    scope_key,
                )
        self._agreement_releases(now)  # the quiet hand-back (D-2026-115)

    async def _guarded(self, fn, *args: Any) -> None:
        """Run one controller call isolated: one bad area must not kill tick.

        The dispatch context it runs under is what the action log quotes
        (D-2026-86): service calls the controller issues carry its domain
        and area into the one-line INFO entry.
        """
        domain, area_id = args[-2], args[-1]
        prev = self._action_ctx
        self._action_ctx = (domain, None if area_id == "house" else area_id)
        try:
            await fn(*args[:-2])
        except Exception:  # one broken area must not stop the whole house
            _LOGGER.exception("controller %s/%s failed", domain, area_id)
        finally:
            self._action_ctx = prev

    def _controller_for(self, domain: str) -> DomainController | None:
        return next((c for c in self.controllers if c.domain == domain), None)

    # --------------------------------------------------------------- learned
    def note(self, area_id: str, domain: str, verdict: str, **facts: Any) -> None:
        """Record one controller's latest decision for the diagnostics (D-2026-65).

        The diagnostics sensors surface these verbatim, so facts stay
        JSON-simple. Successive notes of one tick merge — dict facts are
        updated key-wise so the night pass, the sun pass and the vent
        guard can each describe their share of the decision.
        """
        rt = self.areas.get(area_id)
        if rt is None:
            return
        rt.noted.add(domain)
        entry = rt.debug.setdefault(domain, {})
        entry["verdict"] = verdict
        entry["at"] = dt_util.now().isoformat(timespec="seconds")
        for key, value in facts.items():
            if isinstance(value, dict) and isinstance(entry.get(key), dict):
                entry[key].update(value)
            else:
                entry[key] = value

    def record_desired(
        self,
        controller_domain: str,
        entities: list[str],
        service_domain: str,
        service: str,
        want: dict[str, Any],
        **extra: Any,
    ) -> None:
        """Stamp what the house now wants each commanded device to be.

        The diagnostics pair surfaces this ledger as the target side of every
        device (D-2026-68): deduped re-assertions never re-issue, so the
        ledger — not the command stream — is what the integration believes
        the room should currently look like.
        """
        for entity_id in entities:
            for area_id, area in self.config.live_areas().items():
                if area.controlled_by(entity_id) and area.participates(entity_id):
                    rt = self.areas.get(area_id)
                    if rt is not None:
                        rt.desired[entity_id] = {
                            "domain": controller_domain,
                            "service": f"{service_domain}.{service}",
                            "want": want,
                            **extra,
                        }
                    break

    def note_learned(self, area_id: str, key: str, value: float) -> None:
        """Controllers report learned values (aufheiz_rate); persisted batched."""
        self._learned_flush[f"{area_id}|{key}"] = value
        if key == "reheat_rate":
            self.areas[area_id].reheat_rate = value

    def _flush_learned(self) -> None:
        if not self._learned_flush:
            return
        pending, self._learned_flush = dict(self._learned_flush), {}

        def apply(cfg: HouseConfig) -> None:
            for combo, value in pending.items():
                area_id, _, key = combo.partition("|")
                area = cfg.areas.get(area_id)
                if area is not None:
                    area.learned[key] = value

        try:
            # silent: learned values are runtime state persisted as a
            # side effect — a full config-change fan-out here can feed the
            # tick that flushed it back into a loop (storm guard)
            self.store.mutate(apply, notify=False)
            # the silent write hands out a freshly parsed config object,
            # and *parse* cannot know the runtime views — without this
            # re-application the auto-discovered roles and floor links
            # would vanish with every learned flush (D-2026-75/94); the
            # pass is idempotent and as cheap as the registry-event one
            self._apply_auto()
        except Exception:
            _LOGGER.exception("could not persist learned values")

    # --------------------------------------------------------------- helpers
    def comfort_temp(self, area_id: str) -> float | None:
        rt = self.areas.get(area_id)
        if rt is None:
            return None
        if rt.comfort_temp is None:
            rt.comfort_temp = self.config.areas[area_id].learned.get("comfort_temp")
        return rt.comfort_temp

    def empty_minutes(self, area_id: str) -> float | None:
        rt = self.areas.get(area_id)
        return rt.away_min if rt else None

    def graph(self) -> Graph:
        edges = tuple(
            GraphEdge(sensor=e.sensor, between=tuple(e.between))
            for e in self.config.edges
        )
        barrier_states = {}
        for edge in self.config.edges:
            if edge.sensor is None:
                continue  # an unwatched passage never blocks (D-2026-171)
            state = self.hass.states.get(edge.sensor)
            if state is not None and state.state not in ("unknown", "unavailable"):
                blocked = state.state in BLOCKED_STATES
                barrier_states[edge.sensor] = not blocked
        return Graph(
            areas=tuple(self.areas), edges=edges, barrier_states=barrier_states
        )

    # ----------------------------------------------------------- write paths
    def async_set_select(self, area_id: str | None, value: str) -> None:
        """Select entities write their value; re-resolve immediately.

        Picking a mode by hand is the human handing the picked scope
        back over (D-2026-82): every manual hold in that scope ends with
        the pick, so the devices return to the automatic rhythm without
        a separate ``release_override``. The scope is what the select
        actually rules (D-2026-113): the one area on a room select, the
        rooms that follow the house on the house select — a room that
        spoke its own word (its own mode, its own ``Manual``) keeps its
        holds, they are not the house's to give back. Only ``Manual``
        keeps the holds standing anyway: there the house is told to
        keep its hands off.
        """
        if area_id is None:
            self.house.select_value = value
        else:
            self.areas[area_id].select_value = value
        if value != modes_engine.MODE_MANUAL:
            if area_id is None:
                for aid, rt in self.areas.items():
                    if rt.select_value in (
                        modes_engine.MODE_FOLLOW,
                        modes_engine.MODE_DERIVE,
                    ):
                        self.release_holds(None, aid)
            else:
                self.release_holds(None, area_id)
        self._persist_manual()
        self._schedule_tick()

    def open_override(self, area_id: str, minutes: float) -> None:
        self.areas[area_id].override_until = dt_util.now() + timedelta(minutes=minutes)
        self._schedule_tick()

    def clear_override(self, area_id: str) -> None:
        rt = self.areas.get(area_id)
        if rt is not None:
            rt.override_until = None
            rt.held.clear()
            rt.held_down.clear()
            rt.held_pending.clear()
            self._persist_manual()

    def clear_mode_override(self, area_id: str) -> None:
        """Close the timed mode window only — manual holds stand.

        Lighting calls this when an area goes empty: the room's mode
        override should lapse, but a hand on a device is nobody else's
        to give back — D-2026-32 keeps holds until the empty-release
        gate in :meth:`_refresh_area_facts` or ``release_override``.
        """
        rt = self.areas.get(area_id)
        if rt is not None and rt.override_until is not None:
            rt.override_until = None
            self._persist_manual()

    def release_holds(self, entity_ids: list[str] | None, area_id: str | None) -> int:
        """``release_override`` service: the human gives the device back.

        Without ``entity_ids`` every hold in the area (default: all areas)
        is released; an area release also closes an explicit override
        window (D-2026-32).
        """
        released_by_area: dict[str, list[str]] = {}
        for aid, rt in self.areas.items():
            if area_id is not None and aid != area_id:
                continue
            if entity_ids is None:
                released_by_area[aid] = sorted(rt.held)
                rt.held.clear()
                rt.held_seen.clear()
                rt.held_down.clear()
                rt.held_pending.clear()  # a human's word needs no wave
                if area_id is not None:
                    rt.override_until = None
            else:
                for ent in entity_ids:
                    if ent in rt.held:
                        rt.held.pop(ent)
                        rt.held_seen.discard(ent)
                        rt.held_pending.discard(ent)
                        rt.held_down.discard(ent)
                        released_by_area.setdefault(aid, []).append(ent)
        if released_by_area:
            for aid, entity_ids in released_by_area.items():
                self._release_memory(aid, entity_ids)
            self._persist_manual()
            self._schedule_tick()
        return sum(len(v) for v in released_by_area.values())

    def _hand_back(self, rt: AreaRuntime, entity_ids: list[str], why: str) -> None:
        """Give manual holds back to the house (D-2026-115).

        The devices re-assert from scratch (``_release_memory``); an
        explicit ``set_override`` window stands though — that window is
        the human's stated time fence, and only a human (or a mode
        *pick*, which is one) takes it down. A waiting hold
        (D-2026-149) that agrees to be handed back leaves the waiting
        list with the hold itself.
        """
        for ent in entity_ids:
            rt.held.pop(ent, None)
            rt.held_seen.discard(ent)
            rt.held_pending.discard(ent)
            rt.held_down.discard(ent)
        self._release_memory(rt.area_id, entity_ids)
        self._persist_manual()
        _LOGGER.debug("handed back in %s — %s: %s", rt.area_id, why, entity_ids)

    def _agreement_releases(self, now: datetime) -> None:
        """The quiet hand-back of agreement (D-2026-115).

        Where the house currently wants *exactly* what a held device
        reports, the hand is over — nobody is surprised by a release
        that moves nothing. Each controller answers for its own held
        entities (:meth:`DomainController.held_agreements`); the probes
        run right after the regular ticks, on the same fresh view.
        """
        for area_id, rt in self.areas.items():
            if not rt.held:
                continue
            view = self.area_view(area_id, now)
            agreed: set[str] = set()
            for controller in self.controllers:
                if not self._domain_enabled(controller.domain, area_id):
                    continue
                try:
                    agreed.update(controller.held_agreements(view))
                except Exception:
                    _LOGGER.exception(
                        "agreement probe failed for %s in %s",
                        controller.domain,
                        area_id,
                    )
            agreed &= set(rt.held)
            if agreed:
                self._hand_back(
                    rt,
                    sorted(agreed),
                    "the house wants what the device reports (D-2026-115)",
                )

    def _release_memory(
        self, area_id: str, entity_ids: list[str], quietly: bool = False
    ) -> None:
        """Controllers must forget dedup/anti-thrash for given devices.

        ``quietly`` asks for the calm hand-back (D-2026-151): forget the
        caches but arm nothing that would move a device on its way back.
        """
        for controller in self.controllers:
            controller.release_entities(entity_ids, area_id, quietly=quietly)

    # --------------------------------------------------- manual-state store
    def _persist_manual(self) -> None:
        """Save holds and manually selected modes (D-2026-53).

        A hand on a device stays a hand across restarts — at most for
        the global ``manual_release_h`` window (D-2026-62) — and a
        manually selected mode stands until the user changes it, exactly
        as the README promises. Writes are rare (human operations) and
        coalesced by content.
        """
        snap = {
            "holds": {
                aid: {ent: since.isoformat() for ent, since in sorted(rt.held.items())}
                for aid, rt in self.areas.items()
                if rt.held
            },
            # a release that fell due in the quiet survives the restart
            # waiting (D-2026-149) — it must not be paid back with a
            # solo move the moment the integration wakes up
            "pending": {
                aid: sorted(rt.held_pending)
                for aid, rt in self.areas.items()
                if rt.held_pending
            },
            # which held cover the last hand was seen closing
            # (D-2026-157) — the night finishes those hands across a
            # restart too, so a wait outlives the boot that ends it
            "holds_down": {
                aid: sorted(rt.held_down & set(rt.held))
                for aid, rt in self.areas.items()
                if rt.held_down
            },
            "house_mode": self.house.select_value,
            "area_modes": {aid: rt.select_value for aid, rt in self.areas.items()},
        }
        if snap == self._manual_saved:
            return
        self._manual_saved = snap
        self.hass.async_create_task(self._store_manual.async_save(snap))

    def set_night_latch(self, key: str, closed: bool) -> None:
        """Persist a night latch across restarts (D-2026-73/91).

        Both decisions are worth saving: *closed* so a restart at dawn
        resumes the morning opening, and *open* so the rhythm does not
        re-command a cover it opened on every later tick. Absence means
        "no decision yet" — the state a fresh boot starts in, where a
        due trigger (not a memory) is what grants the move.
        """
        self.night_latches[key] = bool(closed)
        self._save_runtime()

    def forget_night_latch(self, key: str) -> None:
        """Drop the decision entirely — a human or rule owns the cover."""
        self.night_latches.pop(key, None)
        self._save_runtime()

    def _persist_away_since(self) -> None:
        """Store the Away entry instant (D-2026-87) with the other bookkeeping."""
        self._save_runtime()

    def _save_runtime(self) -> None:
        """Persist the runtime bookkeeping snapshot (latches + away timer)."""
        snap = {
            "latches": dict(sorted(self.night_latches.items())),
            "away_since": (
                self.house.away_since.timestamp() if self.house.away_since else None
            ),
        }
        if snap == self._latch_saved:
            return
        self._latch_saved = snap
        self.hass.async_create_task(self._store_latch.async_save(snap))

    async def _restore_latches(self) -> None:
        saved = await self._store_latch.async_load() or {}
        latches = saved.get("latches") or {}
        # both decisions restore (D-2026-91); old files only ever held True
        self.night_latches = {
            k: bool(v) for k, v in latches.items() if isinstance(v, bool)
        }
        away = saved.get("away_since")
        # an Away that started while HA slept keeps counting (D-2026-87);
        # the first tick clears it again once someone is home
        self.house.away_since = (
            dt_util.utc_from_timestamp(away) if isinstance(away, (int, float)) else None
        )
        self._latch_saved = {
            "latches": dict(self.night_latches),
            "away_since": away if isinstance(away, (int, float)) else None,
        }

    async def _restore_manual(self) -> None:
        """Re-apply the saved manual state; stale entries fall away."""
        data = await self._store_manual.async_load()
        self._manual_saved = None
        if not data:
            return
        hm = data.get("house_mode")
        if isinstance(hm, str) and hm in modes_engine.house_options():
            self.house.select_value = hm
        cfg = self.config
        for aid, entity_ids in (data.get("holds") or {}).items():
            rt = self.areas.get(aid)
            area = cfg.areas.get(aid)
            if rt is None or area is None:
                continue
            # new stores hold {entity: iso}; older ones a bare list, whose
            # entries get a fresh auto-release lease from now (D-2026-62)
            items = (
                entity_ids.items()
                if isinstance(entity_ids, dict)
                else [(e, None) for e in entity_ids]
            )
            for ent, stamp in items:
                domain = _MANUAL_DOMAINS.get(str(ent).split(".", 1)[0])
                if (
                    domain
                    and area.controlled_by(ent)
                    and area.participates(ent)
                    and area.domain_enabled(domain)
                ):
                    try:
                        since = datetime.fromisoformat(stamp)
                    except (TypeError, ValueError):
                        since = dt_util.now()
                    if since.tzinfo is None:
                        # stores written before the dt_util fix were naive
                        since = since.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
                    rt.held[ent] = since
        # waiting releases (D-2026-149) come back with their holds:
        # a release that fell due before the restart keeps waiting —
        # it never turns into a lone first move after boot
        for aid, ents in (data.get("pending") or {}).items():
            rt = self.areas.get(aid)
            if rt is None or not isinstance(ents, list):
                continue
            rt.held_pending.update(e for e in ents if e in rt.held)
        # the direction of a saved hand (D-2026-157) survives with its
        # hold — but only for holds that themselves survived the
        # staleness rules above; a restored hold without a saved
        # direction is no one's direction, and the night spares it
        for aid, ents in (data.get("holds_down") or {}).items():
            rt = self.areas.get(aid)
            if rt is not None and isinstance(ents, list):
                rt.held_down = {e for e in ents if isinstance(e, str) and e in rt.held}
        for aid, val in (data.get("area_modes") or {}).items():
            area = cfg.areas.get(aid)
            rt = self.areas.get(aid)
            if area is None or rt is None or not isinstance(val, str):
                continue
            options = (
                modes_engine.transit_options()
                if area.area_class == CLASS_TRANSIT
                else modes_engine.room_options()
            )
            if val in options or val == modes_engine.MODE_MANUAL:
                rt.select_value = val
        self._manual_saved = None
        self._persist_manual()  # self-heals entries the config outgrew

    async def async_issue(
        self,
        domain: str,
        service: str,
        payload: dict[str, Any],
        reason: str | None = None,
    ) -> Context | None:
        """Fire a service call attributed to the integration (no override).

        Every command that really leaves the house gets exactly one INFO
        line — the action log (D-2026-86): what fires at which entities
        with which values, decided by which domain for which area, and
        the domain's own verdict as the why. Ticks that change nothing
        stay silent; so do commands dedup swallowed upstream.
        """
        ctx = Context()
        self._our_contexts.append(ctx.id)
        # what this tick's automation moves (D-2026-149): waiting holds
        # of these kinds ride along instead of erranding alone
        target = payload.get("entity_id")
        for one in [target] if isinstance(target, str) else (target or []):
            kind = self._held_controller(str(one))
            if kind:
                self._wave.add(kind)
        try:
            await self.hass.services.async_call(
                domain, service, payload, context=ctx, blocking=False
            )
        except ServiceNotFound:
            # a whole domain gone (all lights removed) must not break the tick
            _LOGGER.debug("service %s.%s not available", domain, service)
            return None
        _LOGGER.info("action: %s", self._action_line(domain, service, payload, reason))
        return ctx

    def _action_line(
        self, domain: str, service: str, payload: dict[str, Any], reason: str | None
    ) -> str:
        """Everything one executed action is, in one line (D-2026-86)."""
        target = payload.get("entity_id")
        entities = target if isinstance(target, list) else [target]
        entity_ids = ",".join(str(e) for e in entities if e is not None) or "-"
        values = " ".join(
            f"{key}={str(value)[:60]}"
            for key, value in sorted(payload.items())
            if key != "entity_id"
        )
        who, area_id = self._action_ctx or (None, None)
        if self._action_ctx is not None and area_id is None:
            area_id = self._action_area(entities)
        why = reason
        if why is None and who is not None and area_id is not None:
            rt = self.areas.get(area_id)
            if rt is not None:
                why = rt.debug.get(who, {}).get("verdict")
        who_part = f" [{who}/{area_id or 'house'}]" if who else ""
        values_part = f" {values}" if values else ""
        why_part = f" — {why}" if why else ""
        return f"{domain}.{service} → {entity_ids}{values_part}{who_part}{why_part}"

    def _action_area(self, entities: list[Any]) -> str | None:
        """The first configured area that commands one of these entities."""
        for area_id, area in self.config.live_areas().items():
            if any(
                isinstance(e, str) and area.controlled_by(e) and area.participates(e)
                for e in entities
            ):
                return area_id
        return None

    async def async_reload_rules(self) -> list[str]:
        await self.hass.async_add_executor_job(
            self.rules.load, str(self.hass.config.path())
        )
        self._sync_ruleset_issue()
        await self._tick()
        return list(self.rules.errors)

    # -------------------------------------------------------------- listeners
    def async_subscribe(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(listener)

        def remove() -> None:
            self._listeners.discard(listener)

        return remove

    def notify_listeners(self) -> None:
        for listener in list(self._listeners):
            listener()


FACT_AREA_PREFIX = "area."


def _as_mode_state(rt: AreaRuntime, area: AreaConfigT) -> modes_engine.AreaModeState:
    return modes_engine.AreaModeState(
        area_id=rt.area_id,
        area_class=area.area_class,
        select_value=rt.select_value,
        occupied=rt.occupied,
        presence_min=rt.presence_min,
        away_min=rt.away_min,
        promoted=rt.promoted,
    )
