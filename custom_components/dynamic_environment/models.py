"""Typed configuration model for Dynamic Environment.

The config entry stores its whole configuration as a JSON-serializable dict
(``entry.data``). This module is the *only* place that knows the layout:
``parse()`` validates and converts to dataclasses, ``dump()`` converts back.
Config flow, coordinator and entities always go through these dataclasses —
no ad-hoc dict access anywhere else.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import voluptuous as vol

from .conditions import validate_condition
from .const import (
    ALL_DOMAINS,
    AREA_CLASSES,
    BOUNDS,
    CHANNEL_GRANTS_DEFAULT,
    CLASS_INHABITED,
    CONF_AREAS,
    CONF_AUTO_GROUPS,
    CONF_AUTO_SLEEP,
    CONF_BLOCKED_MESSAGE,
    CONF_BOUNDS,
    CONF_CALM_RELEASE,
    CONF_CARPET,
    CONF_CHANNEL_GRANTS,
    CONF_CLASS,
    CONF_CONSIDERATION_MAX_MIN,
    CONF_COOK_AREA,
    CONF_DEMOTE_AFTER_MIN,
    CONF_DOMAINS,
    CONF_EAT_AREA,
    CONF_EDGES,
    CONF_ENABLED,
    CONF_ENTITIES,
    CONF_EXCLUDED_ENTITIES,
    CONF_FLOORS,
    CONF_GLOBAL,
    CONF_GRAPH,
    CONF_HOUSE_NIGHT,
    CONF_LEARNED,
    CONF_MANUAL_RELEASE_H,
    CONF_MEAL_AREA,
    CONF_MEMBERSHIP,
    CONF_MODE_SCRIPTS,
    CONF_NIGHT_DOWN_AT,
    CONF_NIGHT_DOWN_TIME,
    CONF_NIGHT_FLOOR,
    CONF_NIGHT_REST,
    CONF_NIGHT_UP_AT,
    CONF_NIGHT_UP_TIME,
    CONF_OPT_OUT,
    CONF_OUTDOOR_LUX_ENTITY,
    CONF_PERSONS,
    CONF_PET_AREA,
    CONF_PREP_LEAD_MIN,
    CONF_PREP_MESSAGE,
    CONF_PREP_URGENCY,
    CONF_PRESENCE_SIM,
    CONF_PROMOTE_AFTER_MIN,
    CONF_ROLES,
    CONF_SECURITY_ARMED_STATE,
    CONF_SECURITY_ENTITY,
    CONF_SHADE_PARTLYCLOUDY,
    CONF_SLEEP_CONFIRM_MIN,
    CONF_SLEEP_FALLBACK_MIN,
    CONF_SLEEP_GATE,
    CONF_SLEEP_RELEASE_MIN,
    CONF_SPEAKER_DATA,
    CONF_SPEAKER_SERVICE,
    CONF_TIME_PROFILES,
    CONF_WEATHER_ENTITY,
    CONF_WINDOWS,
    CONF_ZONES,
    CONFIG_VERSION,
    DEFAULT_AUTO_GROUPS,
    DEFAULT_CONSIDERATION_MAX_MIN,
    DEFAULT_DEMOTE_AFTER_MIN,
    DEFAULT_MANUAL_RELEASE_H,
    DEFAULT_NIGHT_FLOOR,
    DEFAULT_NIGHT_REST,
    DEFAULT_PROMOTE_AFTER_MIN,
    DEFAULT_SLEEP_CONFIRM_MIN,
    DEFAULT_SLEEP_FALLBACK_MIN,
    DEFAULT_SLEEP_RELEASE_MIN,
    DEFAULT_SPEAKER_DATA,
    DEFAULT_SPEAKER_SERVICE,
    LIGHT_TYPES,
    MEAL_COOK,
    MEAL_EAT,
    MODE_REGISTRY,
    NIGHT_DOWN_TRIGGERS,
    NIGHT_UP_TRIGGERS,
    NOISE_LEVELS,
    PERSON_CONF_ALARM,
    PERSON_CONF_ALARM_SNOOZE,
    PERSON_CONF_BED_SIDES,
    PERSON_CONF_BEDROOM,
    PERSON_CONF_PERSON,
    PERSON_CONF_WAKE_TIME,
    PERSON_CONF_WAKE_TIME_WEEKEND,
    PERSON_CONF_WAKE_TIMES,
    ROLE_BLINDS,
    ROLE_NONE,
    ROLE_OUTLET,
    ROLE_PRESENCE,
    ROLE_REGISTRY,
    ROLE_WINDOW_CONTACT,
    SHADE_DOWN_TRIGGERS,
    SHADE_POSITION_MODES,
    SHADE_UP_TRIGGERS,
    URGENCY_LEVELS,
)
from .engine.timeutil import parse_hhmm


class ConfigError(ValueError):
    """Raised when stored/entered configuration is invalid."""


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------
@dataclass(slots=True)
class BedSide:
    """One bed side bound to a person (drives ``person_awake``)."""

    name: str
    side: str  # "left" | "right"
    entity: str  # binary_sensor.* occupied entity


@dataclass(slots=True)
class WakeTime:
    """One wake band of a person (D-2026-90).

    The days it applies to (0 = Monday … 6 = Sunday) and the from-to
    span the sleeper may surface in: before *start* the night simply
    still rules, between the two an alarm that rang or an empty bed
    ends it, and at *end* it is over whatever still lies there — the
    snooze grace the retired room-wide wake-up window used to grant.
    """

    days: list[int] = field(default_factory=lambda: [0, 1, 2, 3, 4])
    start: str = "07:00"  # HH:MM
    end: str = "08:00"  # HH:MM

    def __post_init__(self) -> None:
        if not self.days:
            raise ConfigError("wake time needs at least one weekday")
        if any(d not in range(7) for d in self.days):
            raise ConfigError(f"wake time: unknown weekday {self.days}")
        if parse_hhmm(self.end) < parse_hhmm(self.start):
            raise ConfigError(
                f"wake time {self.start} to {self.end}: 'until' is before 'from'"
            )


def default_wake_times() -> list[WakeTime]:
    """The two bands every person starts with — weekdays and the
    weekend, each with an hour of snooze grace (D-2026-90)."""
    return [
        WakeTime(days=[0, 1, 2, 3, 4], start="07:00", end="08:00"),
        WakeTime(days=[5, 6], start="08:30", end="09:30"),
    ]


@dataclass(slots=True)
class PersonConfig:
    """One configured person with wake-time defaults."""

    person: str  # person.* entity id
    #: the person's wake bands (D-2026-90) — replaces the retired
    #: ``wake_time``/``wake_time_weekend`` pair
    wake_times: list[WakeTime] = field(default_factory=default_wake_times)
    bed_sides: list[BedSide] = field(default_factory=list)
    #: alarm-clock entity (binary_sensor/alarm_control_panel/…); ``on``
    #: means the alarm went off — the person's night is over (D-2026-24)
    alarm: str = ""
    #: minutes a ringing alarm is respected before the morning begins
    #: (D-2026-117); 0 — the default — ends the night with the alarm
    #: itself, exactly as before
    alarm_snooze_min: int = 0
    #: area id of the person's bedroom; drives the night-end derivation
    #: of that area even without configured bed sides (D-2026-24)
    bedroom: str = ""


@dataclass(slots=True)
class ZoneLight:
    """A light assigned to a zone with its type (D-2026-26).

    The type decides which lighting look behaviour the lamp joins —
    the same behaviour the identically named light *role* has — so a
    zone can be configured completely without touching roles.
    """

    entity: str
    type: str = "main"  # one of const.LIGHT_TYPES

    def __post_init__(self) -> None:
        if self.type not in LIGHT_TYPES:
            raise ConfigError(f"zone light '{self.entity}': unknown type '{self.type}'")


@dataclass(slots=True)
class ZoneConfig:
    """A named corner of the house someone can be in (D-2026-74).

    Zones are defined **house-wide** (``global.zones``: presence sensors
    and the sleep flag) and lamps join one through their own entity
    settings — the same zone can therefore serve several rooms and other
    domains later. The tree the controllers read is *synthesized per
    area*: every area sees exactly the zones whose lamps or sensors sit
    in it, with the area's lights attached.
    """

    presence: list[str] = field(default_factory=list)
    lights: list[ZoneLight] = field(default_factory=list)
    #: ids of the rooms this zone lives in (D-2026-74) — the migrated
    #: per-area zone keeps its home, and the editor's zone card offers
    #: the room chips; a zone may span several rooms on purpose
    rooms: list[str] = field(default_factory=list)
    #: occupied means "someone sleeps here" — feeds consideration and the
    #: ``area.sleeping`` fact even without person bed sides (D-2026-24)
    sleep: bool = False


@dataclass(slots=True)
class EntityConfig:
    """Per-entity settings in the opt-out world (D-2026-75).

    Every entity whose Home Assistant area is a configured room takes
    part by default; this map holds what the user decided *about* it —
    a forced role (a contact that should act as a door), the light type
    or the zone a lamp joins. Unchecking an entity altogether is not
    here; that goes to :attr:`AreaConfig.opt_out`.
    """

    #: role the auto-detection would otherwise derive from the entity's
    #: domain/device class; "" keeps the auto role, ROLE_NONE makes the
    #: entity a plain fact no controller claims (D-2026-105), ROLE_OUTLET
    #: labels a switch as the socket it is (D-2026-109)
    role: str = ""
    light_type: str = "main"  # one of const.LIGHT_TYPES
    #: global zone name this lamp joins; "" = plain room light
    zone: str = ""
    #: what a cover *is* for the night rest — auto-discovered openings
    #: default to window, the entity dialog can turn one into a door
    kind: str = "window"
    #: this speaker is a sleep aid (D-2026-131): white noise plays
    #: *for* sleep — while it plays, it never vetoes the auto night
    sleep_aid: bool = False
    #: how loud this device's return-move is where people sleep
    #: (D-2026-152): "" lets its kind decide (lamp silent, valve quiet,
    #: blind loud), otherwise one of const.NOISE_LEVELS — a silent-blind
    #: motor earns *silent*, a relay-clicking valve *loud*
    noise: str = ""

    def __post_init__(self) -> None:
        if (
            self.role
            and self.role not in ROLE_REGISTRY
            and self.role not in (ROLE_NONE, ROLE_OUTLET)
        ):
            raise ConfigError(f"entity setting: unknown role '{self.role}'")
        if self.light_type not in LIGHT_TYPES:
            raise ConfigError(f"entity setting: unknown light type '{self.light_type}'")
        if self.kind not in ("window", "door"):
            raise ConfigError(f"entity setting: unknown opening kind '{self.kind}'")
        if self.noise and self.noise not in NOISE_LEVELS:
            raise ConfigError(f"entity setting: unknown noise class '{self.noise}'")


@dataclass(slots=True)
class FloorConfig:
    """One Home Assistant floor's settings (D-2026-76).

    A floor mostly means *one robot*: floors are how homes split their
    cleaning. The id is the HA floor-registry id; rooms inherit their
    floor from the area registry, so nothing here duplicates HA data.
    """

    #: the floor's vacuum; rooms on this floor are cleaned by it
    cleaner: str = ""

    #: a calendar that triggers cleaning for the whole floor — rooms
    #: without their own cleaning calendar inherit it (D-2026-76)
    cleaning_calendar: str = ""

    #: minutes to wait before the next attempt after one failed (D-2026-94)
    retry_min: int = 15

    #: dispatches per booking before the room is given up on (D-2026-94)
    attempts: int = 3

    #: minutes the robot must not take a new order after coming home
    #: (D-2026-127) — a freshly docked robot swallows dispatches and
    #: cleans the wrong room; 0 hands the next order over at once
    ready_min: int = 3


@dataclass(slots=True)
class WindowConfig:
    """One opening — a window or a door — with blind and contact.

    D-2026-20 introduced the per-window shading model; D-2026-45 turned
    it into openings: a kind (window or door) and its own contact sensor,
    with the cover optional so heating-only rooms can list them too.

    ``azimuth`` is the direction the glass faces (0 = north, clockwise);
    ``sector`` is how wide an azimuth band counts as "sun on this window"
    (90 = both sides of the wall). ``position`` overrides the area's
    ``shade_position`` bound for this window; the resulting closing is
    always clamped to ``pos_min``..``pos_max`` — hard travel limits every
    commanded position obeys: sun shading, night rest, vent pin and rule
    intents alike (D-2026-84). ``elev_min``/``elev_max``
    optionally narrow *when* the window shades to a sun-elevation band
    (D-2026-26, both set through the compass dialog).
    """

    id: str
    #: the opening's shading cover; None = contact-only (heating without
    #: shading still knows its windows and doors, D-2026-45)
    cover: str | None = None
    #: this cover is driven against the sun (D-2026-51); both flags off
    #: leaves the opening purely informational (contact-only)
    shading: bool = True
    #: this cover joins the night rest blackout (D-2026-51); with the
    #: schedule redesign the flag decides *whether* the opening follows a
    #: down/up schedule at all — the two triggers below decide when
    #: (D-2026-60)
    night: bool = True
    #: when the cover closes: "follow" (the room's rhythm, D-2026-89) |
    #: "dusk" | "dark" | "night_rest" | "time"
    #: (D-2026-60; "time" reads ``down_time``)
    down_at: str = "follow"
    #: HH:MM closing time, only used by ``down_at == "time"``
    down_time: str = "22:00"
    #: when the cover opens again: "follow" (the room's rhythm,
    #: D-2026-89) | "dawn" | "morning" | "night_rest" |
    #: "time" (D-2026-60). In bedrooms the wake-up gate (D-2026-60) can
    #: defer any of them — nobody is woken by a blind.
    up_at: str = "follow"
    #: HH:MM opening time, only used by ``up_at == "time"``
    up_time: str = "07:00"
    #: how this cover counts position (D-2026-66): "auto" learns from
    #: reported end stops, "open_zero" = legacy (0 % = open),
    #: "closed_zero" = Home Assistant standard (0 % = closed)
    cover_position_mode: str = "auto"
    azimuth: float = 180.0  # 0..359
    #: "window" pins the cover to the ventilation position while open,
    #: "door" keeps it fully open — nobody hangs blinds over a doorway
    kind: str = "window"
    #: the opening's own contact sensor; assigned per opening so the
    #: integration knows which contact belongs to which cover
    contact: str | None = None
    #: an outdoor illuminance sensor on this opening's facade (D-2026-163):
    #: when it reports, its reading alone decides whether the sun hits —
    #: a measured value at or above the direct-sun line is a full witness
    #: (no sky hedge, no lux smoothing), below it the window never shades;
    #: without a reading the sky report bears witness as before
    sun_sensor: str | None = None
    sector: float = 90.0
    position: float | None = None
    pos_min: float = 0.0
    pos_max: float = 100.0
    #: this opening's own vent pin (D-2026-88): None = the room's
    #: ``vent_position``; set it when one window should ventilate wider
    #: or narrower than its roommates
    vent_position: float | None = None
    elev_min: float | None = None
    elev_max: float | None = None

    def __post_init__(self) -> None:
        if not 0.0 <= self.azimuth < 360.0:
            raise ConfigError(f"window '{self.id}': azimuth must be 0..359")
        if not 45.0 <= self.sector <= 180.0:
            raise ConfigError(f"window '{self.id}': sector must be 45..180")
        if self.pos_min > self.pos_max:
            raise ConfigError(f"window '{self.id}': pos_min above pos_max")
        for name, value in (("elev_min", self.elev_min), ("elev_max", self.elev_max)):
            if value is not None and not -20.0 <= value <= 90.0:
                raise ConfigError(f"window '{self.id}': {name} must be -20..90")
        if (
            self.elev_min is not None
            and self.elev_max is not None
            and self.elev_min > self.elev_max
        ):
            raise ConfigError(f"window '{self.id}': elev_min above elev_max")
        if self.down_at not in SHADE_DOWN_TRIGGERS:
            raise ConfigError(f"window '{self.id}': unknown down_at '{self.down_at}'")
        if self.up_at not in SHADE_UP_TRIGGERS:
            raise ConfigError(f"window '{self.id}': unknown up_at '{self.up_at}'")
        if self.cover_position_mode not in SHADE_POSITION_MODES:
            raise ConfigError(
                f"window '{self.id}': unknown cover_position_mode "
                f"'{self.cover_position_mode}'"
            )
        for name, value in (("down_time", self.down_time), ("up_time", self.up_time)):
            try:
                parse_hhmm(value)
            except ValueError:
                raise ConfigError(
                    f"window '{self.id}': {name} {value!r} is not HH:MM"
                ) from None


def cover_counts_from_open(
    cover: str, windows: Iterable[WindowConfig], state: object
) -> bool:
    """Does this device count position from the open end (0 % = open)?

    The one verdict of the counting direction (D-2026-66): the shading
    converts commands with it, the coordinator shows the household
    percentages the way this device's dashboard card will (D-2026-100).
    An explicit setting on the opening wins; otherwise the end stop the
    cover itself reports decides — a cover at rest reports state and
    position together and the pair says which end is which ("closed at
    100" can only mean the legacy counting). Anywhere in between there
    is nothing to learn, and the documented Home Assistant semantics
    (0 % = closed) hold.
    """
    for window in windows:
        if window.cover == cover:
            if window.cover_position_mode == "open_zero":
                return True
            if window.cover_position_mode == "closed_zero":
                return False
    attributes = getattr(state, "attributes", None) or {}
    pos = attributes.get("current_position")
    if isinstance(pos, int) and pos in (0, 100):
        if getattr(state, "state", None) == "closed":
            return pos == 100
        if getattr(state, "state", None) == "open":
            return pos == 0
    return False


@dataclass(slots=True)
class AreaConfig:
    """Everything configured for one HA area.

    Since D-2026-75 the room's device world is **opt-out**: every entity
    whose Home Assistant area is this room takes part automatically
    (light, motion sensor, cover, climate, …); :attr:`opt_out` lists the
    exceptions, :attr:`entities` holds per-entity decisions. The
    ``roles`` map stays as the explicit layer — cross-area assignments
    and role overrides keep working exactly as before.
    """

    area_id: str
    area_class: str = CLASS_INHABITED
    #: room master switch (D-2026-77): every HA area is managed by
    #: default; switching it off keeps all settings but drops the room
    #: from the runtime (no entities, nothing watched)
    enabled: bool = True
    domains: dict[str, bool] = field(default_factory=dict)
    membership: list[str] = field(default_factory=list)
    roles: dict[str, list[str]] = field(default_factory=dict)
    windows: list[WindowConfig] = field(default_factory=list)
    entities: dict[str, EntityConfig] = field(default_factory=dict)
    opt_out: list[str] = field(default_factory=list)
    bounds: dict[str, float] = field(default_factory=dict)
    #: the room's night rhythm (D-2026-89): when covers with no schedule
    #: of their own close and open — windows default to following it,
    #: the blinds-role baseline always obeys it. Vocabulary: dusk/dark/
    #: night_rest/time down, dawn/morning/night_rest/time up; the time
    #: pair below marks the room's night hours for "time" (D-2026-92)
    night_down_at: str = "dusk"
    night_up_at: str = "dawn"
    #: HH:MM span the "time" triggers read — down at ``night_down_time``,
    #: up at ``night_up_time``; equal times never fire (D-2026-92)
    night_down_time: str = "22:00"
    night_up_time: str = "07:00"
    #: the sun shading's sky witness (D-2026-160): a room without an
    #: illuminance sensor normally shades on a outright ``sunny`` sky only
    #: (D-2026-50) — with this on, ``partlycloudy`` bears witness too
    shade_partlycloudy: bool = False
    #: the room's dirt witnesses (D-2026-177): carpet holds dust, the
    #: pet's bed and feeding corner shed, and a room where the household
    #: cooks or eats soils beyond its people — all weigh the room's use
    #: heavier when the scheduler asks how dirty it is. Cooking and
    #: dining are witnesses of their own: a dining kitchen carries both
    #: (D-2026-187)
    carpet: bool = False
    pet_area: bool = False
    cook_area: bool = False
    eat_area: bool = False
    #: Holiday presence simulation (D-2026-123): while the house lives
    #: in ``Holiday``, this room lights its ambient lamps through the
    #: evening — from 18:00 until the night rest begins — and goes dark
    #: when an honest evening goes quiet
    presence_sim: bool = False
    #: what the robot announces before a cleaning attempt in this room
    #: (D-2026-94); ``{room}`` stands for the room's name and an empty
    #: message means no announcement and no waiting
    prep_message: str = ""
    prep_urgency: str = "info"
    #: minutes between the announcement and the dispatch (D-2026-94)
    prep_lead_min: int = 0
    #: what the robot asks when it cannot get in (D-2026-95); ``{room}``
    #: stands for the room's name and an empty text keeps the built-in
    #: default — unlike the preparation, this one cannot go silent
    blocked_message: str = ""
    #: scripts fired when *this room* enters a mode (D-2026-111) — a
    #: room may override the house mode, so its scenes are its own:
    #: the children's night light when the room becomes Sleep
    mode_scripts: list[ModeScript] = field(default_factory=list)
    #: conditions deferring this room's night rest (D-2026-111): while
    #: any node holds, the room's night has not begun — lying in bed
    #: with music running is not sleeping yet
    sleep_gate: list[dict] = field(default_factory=list)
    #: the room goes to bed on its own (D-2026-131): inside the night
    #: window, a measured bed or the room's plain silence tucks it in
    #: unless a veto (its speaker, its night gate) says "not yet"
    auto_sleep: bool = False
    #: minutes a measured-occupied bed must hold before the room sleeps
    sleep_confirm_min: int = DEFAULT_SLEEP_CONFIRM_MIN
    #: minutes of silence (no veto) that tuck the room in without a bed
    sleep_fallback_min: int = DEFAULT_SLEEP_FALLBACK_MIN
    #: minutes a measured-empty bed must hold before the night lets go
    sleep_release_min: int = DEFAULT_SLEEP_RELEASE_MIN
    #: learned values persisted back into entry.data (e.g. reheat_rate)
    learned: dict[str, float] = field(default_factory=dict)
    #: ``mixed`` hysteresis (minutes)
    promote_after_min: int = DEFAULT_PROMOTE_AFTER_MIN
    demote_after_min: int = DEFAULT_DEMOTE_AFTER_MIN
    # -- runtime views, filled by the coordinator, never dumped -----------
    #: zones synthesized for this area from the global zone definitions
    #: (D-2026-74) — name → zone with this area's lights attached
    zones: dict[str, ZoneConfig] = field(
        default_factory=dict, repr=False, compare=False
    )
    #: auto-discovered role members (D-2026-75) — role → entities of this
    #: area's registry neighbourhood, opt-out already impossible to miss
    auto: dict[str, list[str]] = field(default_factory=dict, repr=False, compare=False)
    #: covers found in the area that no configured opening owns — they
    #: follow the night rest with default settings (D-2026-75)
    auto_windows: list[WindowConfig] = field(
        default_factory=list, repr=False, compare=False
    )
    #: devices no controller claimed but the dashboard may still
    #: aggregate (D-2026-154) — kind ("light" | "cover") → entities.
    #: Grouping is report-side like perception itself (D-2026-153): a
    #: room that armed no lighting still owns its lamps on the
    #: dashboard. Filled by auto-discovery only; controllers never
    #: read it — an unarmed controller drives nothing.
    dashboard: dict[str, list[str]] = field(
        default_factory=dict, repr=False, compare=False
    )
    #: the HA floor this area lives on, "" when it has none (D-2026-94) —
    #: that floor's cleaning settings steer the room
    floor: str = field(default="", repr=False, compare=False)
    #: global exception set injected by :func:`parse` (D-2026-26); never
    #: dumped back — the raw config keeps excluded entities where they are,
    #: only the runtime view skips them (reversible by un-excluding)
    excluded: frozenset[str] = field(
        default_factory=frozenset, repr=False, compare=False
    )

    def domain_enabled(self, domain: str) -> bool:
        return bool(self.domains.get(domain, False))

    def bound(self, name: str) -> float:
        """Value of a bound, falling back to its registry default."""
        if name in self.bounds:
            return self.bounds[name]
        return BOUNDS[name].default

    def has_bound(self, name: str) -> bool:
        """Whether the user configured this bound explicitly for the area."""
        return name in self.bounds

    def presence_sources(self) -> list[str]:
        """Every presence entity this room can see (D-2026-177) — its
        own role members plus its zones'; empty means nobody measures
        this room's use at all."""
        srcs = list(self.role(ROLE_PRESENCE))
        for zone in self.zones.values():
            srcs.extend(zone.presence)
        return srcs

    def participates(self, entity_id: str) -> bool:
        """Whether this entity may take part at all in this area.

        Global exceptions (D-2026-26) and the room's own opt-outs
        (D-2026-75) never do.
        """
        return entity_id not in self.excluded and entity_id not in self.opt_out

    def role(self, role: str) -> list[str]:
        """Members of *role*: the explicit assignments plus auto-discovery.

        Explicit entries keep priority (and order); auto-discovered
        entities follow unless the entity was opted out or the user gave
        it a different role in :attr:`entities`. A retired entity (role
        none, D-2026-105) belongs to no role at all.
        """
        out = [
            e
            for e in self.roles.get(role, [])
            if e not in self.excluded and e not in self.opt_out and not self.retired(e)
        ]
        for ent in self.auto.get(role, []):
            if ent in out or not self.participates(ent) or self.retired(ent):
                continue
            forced = self.entities.get(ent)
            if forced is not None and forced.role and forced.role != role:
                continue  # the user moved this entity to another role
            out.append(ent)
        return out

    def all_windows(self) -> list[WindowConfig]:
        """Configured openings plus the area's auto-discovered covers.

        A cover retired to fact (D-2026-105) opens nothing — the
        decision outranks even an opening built around it; the opening
        config survives and revives with the cover.
        """
        return [
            w for w in (*self.windows, *self.auto_windows) if not self.retired(w.cover)
        ]

    def retired(self, entity_id: str) -> bool:
        """True when the entity was explicitly retired to a plain fact."""
        conf = self.entities.get(entity_id)
        return conf is not None and conf.role == ROLE_NONE

    def controlled_by(self, entity_id: str) -> bool:
        """Entities the integration itself moves in this area (D-2026-53).

        Everything the role view resolves — explicit assignments and
        auto-discovery — plus the openings' covers and contacts and the
        lights owned by zones: a hand on any of them counts as manual
        operation. Opted-out entities never do — and never a retired
        fact either (D-2026-105).
        """
        if not self.participates(entity_id) or self.retired(entity_id):
            return False
        conf = self.entities.get(entity_id)
        if conf is not None and conf.role == ROLE_OUTLET:
            # the socket truth (D-2026-109): labelled, steered by no
            # controller — a flip here is an appliance or an automation,
            # never a hand against the integration
            return False
        if entity_id in self.membership:
            return True
        if any(entity_id in members for members in self.auto.values()):
            return True
        for w in self.windows:
            if entity_id in (w.cover, w.contact):
                return True
        for w in self.auto_windows:
            if entity_id in (w.cover, w.contact):
                return True
        return any(
            light.entity == entity_id
            for zone in self.zones.values()
            for light in zone.lights
        )


@dataclass(slots=True)
class Edge:
    """One graph connection between >= 2 areas, optionally watched.

    ``sensor=None`` is a passage nobody measures (D-2026-171): the
    vacuum always drives through it, and it carries sound as if open.
    """

    sensor: str | None
    between: list[str]

    def __post_init__(self) -> None:
        if len(self.between) < 2:
            raise ConfigError(
                f"Edge {self.sensor or ' → '.join(self.between)}: "
                "needs at least two areas"
            )


@dataclass(slots=True)
class TimeProfile:
    """House mode time profile entry (``time`` source).

    A profile may carry condition stacks (D-2026-122): ``when`` lets it
    speak only while one node holds, ``unless`` silences it while one
    does — the language is the condition stack's, ``for_min`` leaves
    maturing like the sleep gate's. A profile whose window contains
    now but whose conditions do not bite is simply skipped, and the
    next profile — or presence — decides.
    """

    start: str  # HH:MM
    end: str  # HH:MM
    mode: str
    when: list = field(default_factory=list)
    unless: list = field(default_factory=list)


@dataclass(slots=True)
class ModeScript:
    """Script or scene fired when the house enters ``mode`` (D-2026-41).

    One script per mode (D-2026-118): the mode's *when* is the
    integration's own decision — entering is the trigger — and what
    holds or forgoes is the script's business, not the config's. The
    ``when`` condition a row may still carry in a stored config (the
    retired D-2026-111 feature) is tolerated on load and dropped.
    """

    mode: str
    entity: str  # script.x / scene.y — called as the matching service


@dataclass(slots=True)
class GlobalConfig:
    """House-wide configuration."""

    weather_entity: str | None = None
    #: D-2026-169: where the sun's outdoor brightness comes from when
    #: the sky's own service does not report it — a light sensor (its
    #: state) or a weather entity carrying brightness as an attribute
    outdoor_lux_entity: str | None = None
    security_entity: str | None = None
    security_armed_state: str = "armed_away"
    persons: list[PersonConfig] = field(default_factory=list)
    time_profiles: list[TimeProfile] = field(default_factory=list)
    mode_scripts: list[ModeScript] = field(default_factory=list)
    #: condition stack list (conditions.py) keeping the house out of
    #: Sleep while any node holds (D-2026-42, full stack D-2026-111)
    sleep_gate: list[dict] = field(default_factory=list)
    night_rest: tuple[str, str] = DEFAULT_NIGHT_REST
    #: deprecated (D-2026-136): consideration is derived from the wake
    #: logic now and needs no cap; the key survives so stored configs
    #: keep parsing, the value rules nothing
    consideration_max_min: int = DEFAULT_CONSIDERATION_MAX_MIN
    #: the house goes to bed when only sleeping bedrooms are still
    #: occupied (D-2026-134) - off by default; a player in a room counts
    #: as a person there, so a house without presence witnesses works too
    house_night: bool = False
    #: hours a manual hold survives without a new hand on the device
    #: before the house takes it back — 0 keeps it until ``release_override``
    #: (D-2026-62)
    manual_release_h: int = DEFAULT_MANUAL_RELEASE_H
    #: the calm release switch (D-2026-149/152): while the house sleeps,
    #: a due return waits as quietly as its noise class allows; off
    #: returns every device at its due moment, wave logic and all
    calm_release: bool = True
    #: the room-health floor (D-2026-152): a waiting valve in a room
    #: that keeps the night comes back on its own below this temperature,
    #: provided the automation would actually heat — mould beats quiet
    night_floor: float = DEFAULT_NIGHT_FLOOR
    channel_grants: dict[str, dict[str, str]] = field(
        default_factory=lambda: {k: dict(v) for k, v in CHANNEL_GRANTS_DEFAULT.items()}
    )
    speaker_service: str = DEFAULT_SPEAKER_SERVICE
    speaker_data: dict[str, Any] = field(
        default_factory=lambda: dict(DEFAULT_SPEAKER_DATA)
    )
    #: entities the user opted out of the framework (D-2026-26) — the
    #: runtime skips them even though their HA area is configured
    excluded_entities: list[str] = field(default_factory=list)
    #: the house keeps its own dashboard groups alive (D-2026-125):
    #: helper entries for the rooms' lamps and blinds, plus the
    #: house-wide aggregates — recreated, updated and retired on setup
    auto_groups: bool = DEFAULT_AUTO_GROUPS
    #: house-wide zone definitions (D-2026-74); the lights live in the
    #: rooms' entity settings, so this only carries presence + sleep
    zones: dict[str, ZoneConfig] = field(default_factory=dict)
    #: per-floor settings keyed by HA floor id (D-2026-76)
    floors: dict[str, FloorConfig] = field(default_factory=dict)


@dataclass(slots=True)
class HouseConfig:
    """Root of the configuration tree (mirrors ``entry.data``)."""

    version: int = CONFIG_VERSION
    global_: GlobalConfig = field(default_factory=GlobalConfig)
    areas: dict[str, AreaConfig] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)

    # -- helpers ------------------------------------------------------------
    def live_areas(self) -> dict[str, AreaConfig]:
        """Rooms the house actually manages (D-2026-77).

        Configured *and* switched on — the only area view platforms,
        the runtime and auto-discovery ever loop over; disabled rooms
        keep their settings but participate in nothing.
        """
        return {aid: a for aid, a in self.areas.items() if a.enabled}

    def is_excluded(self, entity_id: str) -> bool:
        """Global exception (D-2026-26): entity takes part in nothing."""
        return entity_id in self.global_.excluded_entities

    def bound(self, area_id: str, name: str) -> float:
        """Bound for *area_id*; unknown areas still see registry defaults."""
        area = self.areas.get(area_id)
        if area is None:
            return BOUNDS[name].default
        return area.bound(name)

    def enabled_domains(self, area_id: str) -> list[str]:
        area = self.areas[area_id]
        return [d for d in ALL_DOMAINS if area.domain_enabled(d)]


# ---------------------------------------------------------------------------
# Voluptuous schemas for the stored dict layout
# ---------------------------------------------------------------------------
_HHMM = vol.Match(r"^\d{2}:\d{2}$")
_ENTITY_ID = vol.Match(r"^[a-z_][a-z0-9_]*\.[a-z0-9_]+$")
#: Zone names are free-form lowercase identifiers.
_zone_key = vol.Match(r"^[a-z0-9_]+$")

_BED_SCHEMA = vol.Schema(
    {
        vol.Required("name"): str,
        vol.Required("side"): vol.Any("left", "right"),
        vol.Required("entity"): _ENTITY_ID,
    }
)

_WAKE_SCHEMA = vol.Schema(
    {
        vol.Optional("days", default=[0, 1, 2, 3, 4]): vol.All(
            vol.Length(min=1), [vol.In(range(7))]
        ),
        vol.Optional("start", default="07:00"): _HHMM,
        vol.Optional("end", default="08:00"): _HHMM,
    }
)

_PERSON_SCHEMA = vol.Schema(
    {
        vol.Required(PERSON_CONF_PERSON): _ENTITY_ID,
        # the person's wake bands (D-2026-90) — the old single
        # wake_time/wake_time_weekend pair is migrated by _migrate
        vol.Optional(PERSON_CONF_WAKE_TIMES, default=default_wake_times): [
            _WAKE_SCHEMA
        ],
        vol.Optional(PERSON_CONF_BED_SIDES, default=list): [_BED_SCHEMA],
        vol.Optional(PERSON_CONF_ALARM, default=""): vol.Any("", _ENTITY_ID),
        vol.Optional(PERSON_CONF_ALARM_SNOOZE, default=0): vol.All(
            int, vol.Range(min=0, max=240)
        ),
        vol.Optional(PERSON_CONF_BEDROOM, default=""): str,
    }
)

_ZONE_LIGHT_SCHEMA = vol.Any(
    _ENTITY_ID,  # legacy plain string → type "main"
    vol.Schema(
        {
            vol.Required("entity"): _ENTITY_ID,
            vol.Optional("type", default="main"): vol.In(LIGHT_TYPES),
        }
    ),
)

#: a globally defined zone (D-2026-74): presence sensors, the rooms it
#: lives in and the sleep flag — lamps join through their own ``entities``
#: settings, never in here
_GLOBAL_ZONE_SCHEMA = vol.Schema(
    {
        vol.Optional("presence", default=list): [_ENTITY_ID],
        vol.Optional("rooms", default=list): [str],
        vol.Optional("sleep", default=False): bool,
    }
)

#: pre-D-2026-74 area zones (lights inside the zone) — read by _migrate
#: before validation, never parsed

_ENTITY_CONF_SCHEMA = vol.Schema(
    {
        vol.Optional("role", default=""): vol.Any(
            "", ROLE_NONE, ROLE_OUTLET, vol.In(ROLE_REGISTRY)
        ),
        vol.Optional("light_type", default="main"): vol.In(LIGHT_TYPES),
        vol.Optional("zone", default=""): str,
        vol.Optional("kind", default="window"): vol.In(("window", "door")),
        vol.Optional("sleep_aid", default=False): bool,
        # the noise class of D-2026-152: "" = the kind decides
        vol.Optional("noise", default=""): vol.Any("", vol.In(NOISE_LEVELS)),
    }
)

_FLOOR_SCHEMA = vol.Schema(
    {
        vol.Optional("cleaner", default=""): vol.Any("", _ENTITY_ID),
        vol.Optional("cleaning_calendar", default=""): vol.Any("", _ENTITY_ID),
        # the retry policy of D-2026-94 lives on the floor, next to the
        # robot it steers; *how* the robot cleans is its own business
        vol.Optional("retry_min", default=15): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=720)
        ),
        vol.Optional("attempts", default=3): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=10)
        ),
        vol.Optional("ready_min", default=3): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=60)
        ),
    }
)

_WINDOW_SCHEMA = vol.Schema(
    {
        vol.Required("id"): _zone_key,
        vol.Optional("cover"): vol.Any(None, vol.Match(r"^cover\.[a-z0-9_]+$")),
        vol.Optional("kind", default="window"): vol.In(("window", "door")),
        vol.Optional("shading", default=True): bool,
        vol.Optional("night", default=True): bool,
        vol.Optional("down_at", default="follow"): vol.In(SHADE_DOWN_TRIGGERS),
        vol.Optional("down_time", default="22:00"): _HHMM,
        vol.Optional("up_at", default="follow"): vol.In(SHADE_UP_TRIGGERS),
        vol.Optional("up_time", default="07:00"): _HHMM,
        vol.Optional("cover_position_mode", default="auto"): vol.In(
            SHADE_POSITION_MODES
        ),
        vol.Optional("contact"): vol.Any(
            None, vol.Match(r"^[a-z_][a-z0-9_]*\.[a-z0-9_]+$")
        ),
        vol.Optional("sun_sensor"): vol.Any(
            None, vol.Match(r"^[a-z_][a-z0-9_]*\.[a-z0-9_]+$")
        ),
        vol.Optional("azimuth", default=180.0): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=359)
        ),
        vol.Optional("sector", default=90.0): vol.All(
            vol.Coerce(float), vol.Range(min=45, max=180)
        ),
        vol.Optional("position"): vol.Any(
            None, vol.All(vol.Coerce(float), vol.Range(min=0, max=100))
        ),
        vol.Optional("pos_min", default=0.0): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=100)
        ),
        vol.Optional("pos_max", default=100.0): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=100)
        ),
        vol.Optional("vent_position"): vol.Any(
            None, vol.All(vol.Coerce(float), vol.Range(min=0, max=100))
        ),
        vol.Optional("elev_min"): vol.Any(None, vol.Coerce(float)),
        vol.Optional("elev_max"): vol.Any(None, vol.Coerce(float)),
    }
)

_MODE_SCRIPT_SCHEMA = vol.Schema(
    {
        vol.Required("mode"): vol.In(MODE_REGISTRY),
        vol.Required("entity"): _ENTITY_ID,
        # retired with D-2026-118: still accepted so a stored config
        # loads, but the loader ignores it and a save drops it
        vol.Optional("when"): validate_condition,
    }
)


def _legacy_retired(value: Any) -> None:
    """Accept a retired setting's leftover value and drop it.

    A store written before D-2026-149 may still carry keys the calm
    release buried; they may neither break loading nor survive the
    next save, so the validator takes them and answers nothing.
    """


def _one_script_per_mode(rows: list[dict]) -> list[dict]:
    """Collapse the list to one row per mode, last wins (D-2026-118).

    A stored config may still list several scripts for a mode from
    before the rule; the newest row wins and the retired ``when``
    leaves with it, so the model and every save speak the single-script
    shape.
    """
    by_mode: dict[str, dict] = {}
    for row in rows:
        by_mode[row["mode"]] = {k: v for k, v in row.items() if k != "when"}
    return list(by_mode.values())


_MODE_SCRIPTS_LIST = vol.All([_MODE_SCRIPT_SCHEMA], _one_script_per_mode)

_AREA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CLASS): vol.In(AREA_CLASSES),
        vol.Optional(CONF_ENABLED, default=True): bool,
        vol.Optional(CONF_DOMAINS, default=dict): {vol.In(ALL_DOMAINS): bool},
        vol.Optional(CONF_MEMBERSHIP, default=list): [str],
        vol.Optional(CONF_ROLES, default=dict): {
            vol.In(ROLE_REGISTRY): [str],
        },
        vol.Optional(CONF_WINDOWS, default=list): [_WINDOW_SCHEMA],
        vol.Optional(CONF_ENTITIES, default=dict): {
            _ENTITY_ID: _ENTITY_CONF_SCHEMA,
        },
        vol.Optional(CONF_OPT_OUT, default=list): [_ENTITY_ID],
        vol.Optional(CONF_BOUNDS, default=dict): {vol.In(BOUNDS): vol.Coerce(float)},
        vol.Optional(CONF_LEARNED, default=dict): {str: vol.Coerce(float)},
        vol.Optional(CONF_PROMOTE_AFTER_MIN, default=DEFAULT_PROMOTE_AFTER_MIN): int,
        vol.Optional(CONF_DEMOTE_AFTER_MIN, default=DEFAULT_DEMOTE_AFTER_MIN): int,
        vol.Optional(CONF_NIGHT_DOWN_AT, default="dusk"): vol.In(NIGHT_DOWN_TRIGGERS),
        vol.Optional(CONF_NIGHT_UP_AT, default="dawn"): vol.In(NIGHT_UP_TRIGGERS),
        # the night hours the "time" picks of the rhythm read (D-2026-92)
        vol.Optional(CONF_NIGHT_DOWN_TIME, default="22:00"): _HHMM,
        vol.Optional(CONF_NIGHT_UP_TIME, default="07:00"): _HHMM,
        # the Holiday presence simulation (D-2026-123)
        vol.Optional(CONF_PRESENCE_SIM, default=False): bool,
        # the sun shading's sky witness without a lux sensor (D-2026-160)
        vol.Optional(CONF_SHADE_PARTLYCLOUDY, default=False): bool,
        # the dirt witnesses of this room (D-2026-177, checkboxes since
        # D-2026-187 — a dining kitchen cooks and eats at once)
        vol.Optional(CONF_CARPET, default=False): bool,
        vol.Optional(CONF_PET_AREA, default=False): bool,
        vol.Optional(CONF_COOK_AREA, default=False): bool,
        vol.Optional(CONF_EAT_AREA, default=False): bool,
        # the cleaning announcement of this room (D-2026-94)
        vol.Optional(CONF_PREP_MESSAGE, default=""): str,
        vol.Optional(CONF_PREP_URGENCY, default="info"): vol.In(
            ("info", "warning", "critical")
        ),
        vol.Optional(CONF_PREP_LEAD_MIN, default=0): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=120)
        ),
        vol.Optional(CONF_BLOCKED_MESSAGE, default=""): str,
        # the room's own scripts for entering a mode (D-2026-111) —
        # a room that overrides the house mode scenes its own way
        vol.Optional(CONF_MODE_SCRIPTS, default=list): _MODE_SCRIPTS_LIST,
        # conditions that defer this room's night rest (D-2026-111):
        # while any holds, the room's night has not begun
        vol.Optional(CONF_SLEEP_GATE, default=list): [validate_condition],
        # the room goes to bed on its own (D-2026-131)
        vol.Optional(CONF_AUTO_SLEEP, default=False): bool,
        vol.Optional(
            CONF_SLEEP_CONFIRM_MIN, default=DEFAULT_SLEEP_CONFIRM_MIN
        ): vol.Range(min=1, max=120),
        vol.Optional(
            CONF_SLEEP_FALLBACK_MIN, default=DEFAULT_SLEEP_FALLBACK_MIN
        ): vol.Range(min=0, max=720),
        vol.Optional(
            CONF_SLEEP_RELEASE_MIN, default=DEFAULT_SLEEP_RELEASE_MIN
        ): vol.Range(min=5, max=240),
    }
)

_EDGE_SCHEMA = vol.Schema(
    {
        # the watching sensor is optional (D-2026-171): an unwatched
        # passage is always passable
        vol.Optional("sensor"): vol.Any(None, _ENTITY_ID),
        vol.Required("between"): [str],
    }
)

_PROFILE_SCHEMA = vol.Schema(
    {
        vol.Required("start"): _HHMM,
        vol.Required("end"): _HHMM,
        vol.Required("mode"): vol.In(MODE_REGISTRY),
        # conditions on the clock window (D-2026-122): the profile
        # speaks inside its window only when/unless the stacks say so
        vol.Optional("when", default=list): [validate_condition],
        vol.Optional("unless", default=list): [validate_condition],
    }
)

_GLOBAL_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_WEATHER_ENTITY): vol.Any(None, _ENTITY_ID),
        vol.Optional(CONF_OUTDOOR_LUX_ENTITY): vol.Any(None, _ENTITY_ID),
        vol.Optional(CONF_SECURITY_ENTITY): vol.Any(None, _ENTITY_ID),
        vol.Optional(CONF_SECURITY_ARMED_STATE, default="armed_away"): str,
        vol.Optional(CONF_PERSONS, default=list): [_PERSON_SCHEMA],
        vol.Optional(CONF_TIME_PROFILES, default=list): [_PROFILE_SCHEMA],
        vol.Optional(CONF_MODE_SCRIPTS, default=list): _MODE_SCRIPTS_LIST,
        vol.Optional(CONF_SLEEP_GATE, default=list): [validate_condition],
        vol.Optional(CONF_NIGHT_REST, default=list(DEFAULT_NIGHT_REST)): vol.All(
            [str], vol.Length(2, 2)
        ),
        # the house goes to bed with its bedrooms (D-2026-134)
        vol.Optional(CONF_HOUSE_NIGHT, default=False): bool,
        vol.Optional(
            CONF_CONSIDERATION_MAX_MIN, default=DEFAULT_CONSIDERATION_MAX_MIN
        ): vol.Range(min=5, max=720),
        vol.Optional(
            CONF_MANUAL_RELEASE_H, default=DEFAULT_MANUAL_RELEASE_H
        ): vol.Range(min=0, max=720),
        # the calm release and its room-health floor (D-2026-149/152)
        vol.Optional(CONF_CALM_RELEASE, default=True): bool,
        vol.Optional(CONF_NIGHT_FLOOR, default=DEFAULT_NIGHT_FLOOR): vol.Range(
            min=5, max=25
        ),
        # the wake timer and the night's hand-back list retired with the
        # calm release (D-2026-149): a saved store may still carry them,
        # and they are stripped from it silently on the next save
        vol.Optional("house_night_wake_min"): _legacy_retired,
        vol.Optional("night_release_controllers"): _legacy_retired,
        vol.Optional(CONF_CHANNEL_GRANTS, default=dict): {
            str: {vol.In(("push", "speaker")): vol.In(URGENCY_LEVELS)},
        },
        vol.Optional(CONF_SPEAKER_SERVICE, default=DEFAULT_SPEAKER_SERVICE): str,
        vol.Optional(CONF_SPEAKER_DATA, default=dict): {
            str: vol.Any(str, int, float, bool)
        },
        vol.Optional(CONF_EXCLUDED_ENTITIES, default=list): [_ENTITY_ID],
        vol.Optional(CONF_AUTO_GROUPS, default=DEFAULT_AUTO_GROUPS): bool,
        vol.Optional(CONF_ZONES, default=dict): {_zone_key: _GLOBAL_ZONE_SCHEMA},
        vol.Optional(CONF_FLOORS, default=dict): {str: _FLOOR_SCHEMA},
    }
)

HOUSE_CONFIG_SCHEMA = vol.Schema(
    {
        vol.Optional("version", default=CONFIG_VERSION): vol.Coerce(int),
        vol.Required(CONF_GLOBAL, default=dict): _GLOBAL_SCHEMA,
        vol.Required(CONF_AREAS, default=dict): {str: _AREA_SCHEMA},
        vol.Required(CONF_GRAPH, default=dict): {
            vol.Optional(CONF_EDGES, default=list): [_EDGE_SCHEMA]
        },
    }
)


# ---------------------------------------------------------------------------
# parse / dump
# ---------------------------------------------------------------------------
def _opt_float(value: Any) -> float | None:
    return None if value is None else float(value)


#: Bounds retired along the way — D-2026-70 dropped the hour-window trio,
#: D-2026-177 the ``dirt_dust_days`` dust clock. Config flows before then
#: materialised every
#: bound of an enabled domain into each area, so stored entry data still
#: carries these keys — *parse* drops them rather than letting setup fail
#: over names nothing reads any more (the next editor save persists the
#: cleaned bounds for good).
OBSOLETE_BOUNDS = frozenset(
    {
        "start_hour",
        "end_hour",
        "interval_hours",
        "wake_window_min",
        "dirt_dust_days",
    }
)


def _zone_key_clean(value: str) -> str:
    return re.sub(r"[^a-z0-9_]", "_", value.lower())


def _hhmm_add(value: str, minutes: int) -> str:
    """HH:MM shifted by *minutes*, clamped at the end of the day."""
    total = min(parse_hhmm(value) + minutes, 24 * 60 - 1)
    return f"{total // 60:02d}:{total % 60:02d}"


#: floor keys dropped the same day D-2026-94 shipped: the announcement
#: moved to the room and the robot keeps its cleaning/mopping to itself
_RETIRED_FLOOR_KEYS = frozenset(
    {
        "prep_lead_min",
        "notify_urgency",
        "fan_speeds",
        "mop_entity",
        "mop_modes",
    }
)


def _migrate_floors(raw: dict[str, Any]) -> dict[str, Any]:
    """Sweep the retired per-floor cleaning keys out of a stored config.

    The first cut of D-2026-94 put the preparation lead, the
    announcement urgency and per-attempt cleaning/mop modes on the
    floor; the floor keeps only the robot, its calendar and its retry
    policy now. The lead and urgency live on each room instead
    (:attr:`AreaConfig.prep_message`), and how hard the robot scrubs is
    its own decision again — so the old keys are simply dropped.
    """
    g = raw.get(CONF_GLOBAL)
    if not isinstance(g, dict) or not isinstance(g.get(CONF_FLOORS), dict):
        return raw
    floors: dict[str, Any] = {}
    dirty = False
    for fid, f in g[CONF_FLOORS].items():
        if isinstance(f, dict) and _RETIRED_FLOOR_KEYS & f.keys():
            floors[fid] = {k: v for k, v in f.items() if k not in _RETIRED_FLOOR_KEYS}
            dirty = True
        else:
            floors[fid] = f
    if not dirty:
        return raw
    return {**raw, CONF_GLOBAL: {**g, CONF_FLOORS: floors}}


def _migrate_persons(raw: dict[str, Any]) -> dict[str, Any]:
    """Turn the retired wake pair into wake bands (D-2026-90).

    ``wake_time``/``wake_time_weekend`` plus the room-wide wake-up
    window (default 60 min) become two explicit bands: weekdays and
    the weekend, each from the old wake time to an hour later — the
    snooze grace the window used to grant. A custom window bound cannot
    follow a per-person band, so the hour is what ships; it is visible
    and editable from then on.
    """
    g = raw.get(CONF_GLOBAL)
    if not isinstance(g, dict) or not isinstance(g.get(CONF_PERSONS), list):
        return raw
    dirty = False
    persons: list[Any] = []
    for p in g[CONF_PERSONS]:
        if not isinstance(p, dict) or not (
            PERSON_CONF_WAKE_TIME in p or PERSON_CONF_WAKE_TIME_WEEKEND in p
        ):
            persons.append(p)
            continue
        p = dict(p)
        if PERSON_CONF_WAKE_TIMES not in p:
            weekday = str(p.get(PERSON_CONF_WAKE_TIME, "07:00"))
            weekend = str(p.get(PERSON_CONF_WAKE_TIME_WEEKEND, "08:30"))
            p[PERSON_CONF_WAKE_TIMES] = [
                {
                    "days": [0, 1, 2, 3, 4],
                    "start": weekday,
                    "end": _hhmm_add(weekday, 60),
                },
                {
                    "days": [5, 6],
                    "start": weekend,
                    "end": _hhmm_add(weekend, 60),
                },
            ]
        p.pop(PERSON_CONF_WAKE_TIME, None)
        p.pop(PERSON_CONF_WAKE_TIME_WEEKEND, None)
        persons.append(p)
        dirty = True
    if not dirty:
        return raw
    return {**raw, CONF_GLOBAL: {**g, CONF_PERSONS: persons}}


def _migrate(raw: dict[str, Any]) -> dict[str, Any]:
    """Sweep retired keys and layouts out of stored configs before validation."""
    raw = _migrate_persons(raw)
    raw = _migrate_floors(raw)
    areas = raw.get(CONF_AREAS)
    if not isinstance(areas, dict):
        return raw
    global_raw = dict(raw.get(CONF_GLOBAL) or {})
    gzones: dict[str, Any] = {
        _zone_key_clean(str(k)): dict(v)
        for k, v in (global_raw.get(CONF_ZONES) or {}).items()
    }
    migrated: dict[str, Any] = {}
    dirty = False
    for area_id, area in areas.items():
        if not isinstance(area, dict):
            migrated[area_id] = area
            continue
        if CONF_MEAL_AREA in area:
            # D-2026-187: the either/or meal select became two
            # checkboxes — a dining kitchen cooks and eats at once, so the
            # old single choice maps onto the one witness it named
            meal = area.get(CONF_MEAL_AREA)
            area = {k: v for k, v in area.items() if k != CONF_MEAL_AREA}
            if meal == MEAL_COOK:
                area.setdefault(CONF_COOK_AREA, True)
            elif meal == MEAL_EAT:
                area.setdefault(CONF_EAT_AREA, True)
            dirty = True
        bounds = area.get(CONF_BOUNDS)
        if isinstance(bounds, dict) and "night_blinds_at_dusk" in bounds:
            # D-2026-89: the dusk toggle became the room's night rhythm —
            # 1 (close at civil twilight) is "dusk", 0 is "dark"
            area = {
                **area,
                CONF_BOUNDS: {
                    k: v for k, v in bounds.items() if k != "night_blinds_at_dusk"
                },
            }
            if CONF_NIGHT_DOWN_AT not in area:
                area[CONF_NIGHT_DOWN_AT] = (
                    "dusk" if bounds["night_blinds_at_dusk"] else "dark"
                )
            bounds = area[CONF_BOUNDS]
            dirty = True
        if isinstance(bounds, dict) and OBSOLETE_BOUNDS & bounds.keys():
            area = {
                **area,
                CONF_BOUNDS: {
                    k: v for k, v in bounds.items() if k not in OBSOLETE_BOUNDS
                },
            }
            dirty = True
        zones = area.get(CONF_ZONES)
        if isinstance(zones, dict):
            # D-2026-74: per-area zones become the house's zone library —
            # the definition (presence + sleep) goes global, every lamp
            # carries its zone and type in the room's entity settings
            # from now on. Colliding names get the area id as prefix.
            area = dict(area)
            settings = dict(area.get(CONF_ENTITIES) or {})
            for name, zone in zones.items():
                if not isinstance(zone, dict):
                    continue
                gname = _zone_key_clean(str(name))
                shape = {
                    "presence": list(zone.get("presence") or []),
                    "rooms": [area_id],
                    "sleep": bool(zone.get("sleep", False)),
                }
                if gname in gzones and gzones[gname] != shape:
                    gname = _zone_key_clean(f"{area_id}_{gname}")
                gzones[gname] = shape
                for light in zone.get("lights") or []:
                    if isinstance(light, str):
                        eid, ltype = light, "main"
                    else:
                        eid, ltype = light.get("entity"), light.get("type", "main")
                    if not eid:
                        continue
                    conf = dict(settings.get(eid) or {})
                    conf["light_type"] = ltype
                    conf["zone"] = gname
                    settings[eid] = conf
            area.pop(CONF_ZONES, None)
            if settings:
                area[CONF_ENTITIES] = settings
            dirty = True
        migrated[area_id] = area
    if not dirty:
        return raw
    out: dict[str, Any] = {**raw, CONF_AREAS: migrated}
    if gzones:
        out = {**out, CONF_GLOBAL: {**global_raw, CONF_ZONES: gzones}}
    return out


def parse(raw: dict[str, Any]) -> HouseConfig:
    """Validate *raw* (entry.data) and build the typed tree.

    Raises :class:`ConfigError` with all voluptuous messages on failure.
    """
    try:
        data = HOUSE_CONFIG_SCHEMA(_migrate(raw))
    except vol.Invalid as err:
        raise ConfigError(str(err)) from err

    version = data["version"]
    if version != CONFIG_VERSION:
        raise ConfigError(f"unsupported config version {version}")

    g = data[CONF_GLOBAL]
    global_ = GlobalConfig(
        weather_entity=g.get(CONF_WEATHER_ENTITY),
        outdoor_lux_entity=g.get(CONF_OUTDOOR_LUX_ENTITY),
        security_entity=g.get(CONF_SECURITY_ENTITY),
        security_armed_state=g[CONF_SECURITY_ARMED_STATE],
        persons=[
            PersonConfig(
                person=p[PERSON_CONF_PERSON],
                wake_times=[
                    WakeTime(
                        days=[int(d) for d in entry["days"]],
                        start=str(entry["start"]),
                        end=str(entry["end"]),
                    )
                    for entry in p[PERSON_CONF_WAKE_TIMES]
                ],
                bed_sides=[
                    BedSide(name=b["name"], side=b["side"], entity=b["entity"])
                    for b in p[PERSON_CONF_BED_SIDES]
                ],
                alarm=p[PERSON_CONF_ALARM],
                alarm_snooze_min=p[PERSON_CONF_ALARM_SNOOZE],
                bedroom=p[PERSON_CONF_BEDROOM],
            )
            for p in g[CONF_PERSONS]
        ],
        time_profiles=[
            TimeProfile(
                start=p["start"],
                end=p["end"],
                mode=p["mode"],
                when=p.get("when", []),
                unless=p.get("unless", []),
            )
            for p in g[CONF_TIME_PROFILES]
        ],
        mode_scripts=[
            ModeScript(mode=s["mode"], entity=s["entity"]) for s in g[CONF_MODE_SCRIPTS]
        ],
        # the gate list speaks the full condition stack (D-2026-111);
        # the schema has normalised legacy rows into nodes already
        sleep_gate=[dict(s) for s in g[CONF_SLEEP_GATE]],
        night_rest=(g[CONF_NIGHT_REST][0], g[CONF_NIGHT_REST][1]),
        house_night=bool(g[CONF_HOUSE_NIGHT]),
        consideration_max_min=g[CONF_CONSIDERATION_MAX_MIN],
        manual_release_h=g[CONF_MANUAL_RELEASE_H],
        calm_release=bool(g[CONF_CALM_RELEASE]),
        night_floor=float(g[CONF_NIGHT_FLOOR]),
        channel_grants=(
            {k: dict(v) for k, v in g[CONF_CHANNEL_GRANTS].items()}
            or {k: dict(v) for k, v in CHANNEL_GRANTS_DEFAULT.items()}
        ),
        speaker_service=g[CONF_SPEAKER_SERVICE],
        speaker_data=dict(g[CONF_SPEAKER_DATA]),
        excluded_entities=list(g[CONF_EXCLUDED_ENTITIES]),
        auto_groups=g[CONF_AUTO_GROUPS],
        zones={
            name: ZoneConfig(
                presence=list(z["presence"]),
                rooms=list(z["rooms"]),
                sleep=z["sleep"],
            )
            for name, z in g[CONF_ZONES].items()
        },
        floors={
            fid: FloorConfig(
                cleaner=f["cleaner"],
                cleaning_calendar=f["cleaning_calendar"],
                retry_min=f["retry_min"],
                attempts=f["attempts"],
                ready_min=f["ready_min"],
            )
            for fid, f in g[CONF_FLOORS].items()
        },
    )

    areas: dict[str, AreaConfig] = {}
    excluded = frozenset(global_.excluded_entities)
    for area_id, a in data[CONF_AREAS].items():
        areas[area_id] = AreaConfig(
            area_id=area_id,
            area_class=a[CONF_CLASS],
            enabled=a[CONF_ENABLED],
            domains=dict(a[CONF_DOMAINS]),
            membership=list(a[CONF_MEMBERSHIP]),
            roles={k: list(v) for k, v in a[CONF_ROLES].items()},
            windows=[
                WindowConfig(
                    id=w["id"],
                    cover=w.get("cover"),
                    kind=w.get("kind", "window"),
                    shading=bool(w.get("shading", True)),
                    night=bool(w.get("night", True)),
                    down_at=str(w.get("down_at", "follow")),
                    down_time=str(w.get("down_time", "22:00")),
                    up_at=str(w.get("up_at", "follow")),
                    up_time=str(w.get("up_time", "07:00")),
                    cover_position_mode=str(w.get("cover_position_mode", "auto")),
                    contact=w.get("contact"),
                    sun_sensor=w.get("sun_sensor"),
                    azimuth=float(w.get("azimuth", 180.0)),
                    sector=float(w["sector"]),
                    position=(
                        None if w.get("position") is None else float(w["position"])
                    ),
                    pos_min=float(w["pos_min"]),
                    pos_max=float(w["pos_max"]),
                    vent_position=_opt_float(w.get("vent_position")),
                    elev_min=_opt_float(w.get("elev_min")),
                    elev_max=_opt_float(w.get("elev_max")),
                )
                for w in a[CONF_WINDOWS]
            ],
            entities={
                eid: EntityConfig(
                    role=c["role"],
                    light_type=c["light_type"],
                    zone=c["zone"],
                    kind=c["kind"],
                    sleep_aid=bool(c["sleep_aid"]),
                    noise=c["noise"],
                )
                for eid, c in a[CONF_ENTITIES].items()
            },
            opt_out=list(a[CONF_OPT_OUT]),
            bounds=dict(a[CONF_BOUNDS]),
            learned=dict(a[CONF_LEARNED]),
            promote_after_min=a[CONF_PROMOTE_AFTER_MIN],
            demote_after_min=a[CONF_DEMOTE_AFTER_MIN],
            night_down_at=str(a[CONF_NIGHT_DOWN_AT]),
            night_up_at=str(a[CONF_NIGHT_UP_AT]),
            night_down_time=str(a[CONF_NIGHT_DOWN_TIME]),
            night_up_time=str(a[CONF_NIGHT_UP_TIME]),
            presence_sim=bool(a[CONF_PRESENCE_SIM]),
            shade_partlycloudy=bool(a[CONF_SHADE_PARTLYCLOUDY]),
            carpet=bool(a[CONF_CARPET]),
            pet_area=bool(a[CONF_PET_AREA]),
            cook_area=bool(a[CONF_COOK_AREA]),
            eat_area=bool(a[CONF_EAT_AREA]),
            prep_message=str(a[CONF_PREP_MESSAGE]).strip(),
            prep_urgency=str(a[CONF_PREP_URGENCY]),
            prep_lead_min=a[CONF_PREP_LEAD_MIN],
            blocked_message=str(a[CONF_BLOCKED_MESSAGE]).strip(),
            mode_scripts=[
                ModeScript(mode=s["mode"], entity=s["entity"])
                for s in a[CONF_MODE_SCRIPTS]
            ],
            sleep_gate=[dict(s) for s in a[CONF_SLEEP_GATE]],
            auto_sleep=bool(a[CONF_AUTO_SLEEP]),
            sleep_confirm_min=a[CONF_SLEEP_CONFIRM_MIN],
            sleep_fallback_min=a[CONF_SLEEP_FALLBACK_MIN],
            sleep_release_min=a[CONF_SLEEP_RELEASE_MIN],
            excluded=excluded,
        )

    edges = [
        Edge(sensor=e.get("sensor") or None, between=list(e["between"]))
        for e in data[CONF_GRAPH][CONF_EDGES]
    ]

    config = HouseConfig(version=version, global_=global_, areas=areas, edges=edges)
    _validate_semantics(config)
    return config


def dump(config: HouseConfig) -> dict[str, Any]:
    """Convert back to the stored dict layout (round-trip via entry.data)."""
    return {
        "version": config.version,
        CONF_GLOBAL: {
            CONF_WEATHER_ENTITY: config.global_.weather_entity,
            CONF_OUTDOOR_LUX_ENTITY: config.global_.outdoor_lux_entity,
            CONF_SECURITY_ENTITY: config.global_.security_entity,
            CONF_SECURITY_ARMED_STATE: config.global_.security_armed_state,
            CONF_PERSONS: [
                {
                    PERSON_CONF_PERSON: p.person,
                    PERSON_CONF_WAKE_TIMES: [
                        {"days": list(w.days), "start": w.start, "end": w.end}
                        for w in p.wake_times
                    ],
                    PERSON_CONF_BED_SIDES: [
                        {"name": b.name, "side": b.side, "entity": b.entity}
                        for b in p.bed_sides
                    ],
                    PERSON_CONF_ALARM: p.alarm,
                    PERSON_CONF_ALARM_SNOOZE: p.alarm_snooze_min,
                    PERSON_CONF_BEDROOM: p.bedroom,
                }
                for p in config.global_.persons
            ],
            CONF_TIME_PROFILES: [
                {
                    "start": p.start,
                    "end": p.end,
                    "mode": p.mode,
                    # a profile without conditions dumps without them
                    **({"when": p.when} if p.when else {}),
                    **({"unless": p.unless} if p.unless else {}),
                }
                for p in config.global_.time_profiles
            ],
            CONF_MODE_SCRIPTS: [
                {"mode": s.mode, "entity": s.entity}
                for s in config.global_.mode_scripts
            ],
            # the gate list is the condition stack itself (D-2026-111)
            CONF_SLEEP_GATE: [dict(s) for s in config.global_.sleep_gate],
            CONF_NIGHT_REST: list(config.global_.night_rest),
            CONF_HOUSE_NIGHT: config.global_.house_night,
            CONF_CONSIDERATION_MAX_MIN: config.global_.consideration_max_min,
            CONF_MANUAL_RELEASE_H: config.global_.manual_release_h,
            CONF_CALM_RELEASE: config.global_.calm_release,
            CONF_NIGHT_FLOOR: config.global_.night_floor,
            CONF_CHANNEL_GRANTS: {
                k: dict(v) for k, v in config.global_.channel_grants.items()
            },
            CONF_SPEAKER_SERVICE: config.global_.speaker_service,
            CONF_SPEAKER_DATA: dict(config.global_.speaker_data),
            CONF_EXCLUDED_ENTITIES: list(config.global_.excluded_entities),
            CONF_AUTO_GROUPS: config.global_.auto_groups,
            CONF_ZONES: {
                name: {
                    "presence": list(z.presence),
                    "rooms": list(z.rooms),
                    "sleep": z.sleep,
                }
                for name, z in config.global_.zones.items()
            },
            CONF_FLOORS: {
                fid: {
                    "cleaner": f.cleaner,
                    "cleaning_calendar": f.cleaning_calendar,
                    "retry_min": f.retry_min,
                    "attempts": f.attempts,
                    "ready_min": f.ready_min,
                }
                for fid, f in config.global_.floors.items()
            },
        },
        CONF_AREAS: {
            area_id: {
                CONF_CLASS: a.area_class,
                CONF_ENABLED: a.enabled,
                CONF_DOMAINS: dict(a.domains),
                CONF_MEMBERSHIP: list(a.membership),
                CONF_ROLES: {k: list(v) for k, v in a.roles.items()},
                CONF_WINDOWS: [
                    {
                        "id": w.id,
                        "cover": w.cover,
                        "kind": w.kind,
                        "shading": w.shading,
                        "night": w.night,
                        # the schedule must survive every dump→parse round
                        # trip — entry.data is rewritten through dump() on
                        # every learned-value persist (D-2026-67)
                        "down_at": w.down_at,
                        "down_time": w.down_time,
                        "up_at": w.up_at,
                        "up_time": w.up_time,
                        "cover_position_mode": w.cover_position_mode,
                        "contact": w.contact,
                        "sun_sensor": w.sun_sensor,
                        "azimuth": w.azimuth,
                        "sector": w.sector,
                        "position": w.position,
                        "pos_min": w.pos_min,
                        "pos_max": w.pos_max,
                        "vent_position": w.vent_position,
                        "elev_min": w.elev_min,
                        "elev_max": w.elev_max,
                    }
                    for w in a.windows
                ],
                CONF_ENTITIES: {
                    eid: {
                        "role": c.role,
                        "light_type": c.light_type,
                        "zone": c.zone,
                        "kind": c.kind,
                        "sleep_aid": c.sleep_aid,
                        "noise": c.noise,
                    }
                    for eid, c in a.entities.items()
                },
                CONF_OPT_OUT: list(a.opt_out),
                CONF_BOUNDS: dict(a.bounds),
                CONF_LEARNED: dict(a.learned),
                CONF_PROMOTE_AFTER_MIN: a.promote_after_min,
                CONF_DEMOTE_AFTER_MIN: a.demote_after_min,
                CONF_NIGHT_DOWN_AT: a.night_down_at,
                CONF_NIGHT_UP_AT: a.night_up_at,
                CONF_NIGHT_DOWN_TIME: a.night_down_time,
                CONF_NIGHT_UP_TIME: a.night_up_time,
                CONF_PRESENCE_SIM: a.presence_sim,
                CONF_SHADE_PARTLYCLOUDY: a.shade_partlycloudy,
                CONF_CARPET: a.carpet,
                CONF_PET_AREA: a.pet_area,
                CONF_COOK_AREA: a.cook_area,
                CONF_EAT_AREA: a.eat_area,
                CONF_PREP_MESSAGE: a.prep_message,
                CONF_PREP_URGENCY: a.prep_urgency,
                CONF_PREP_LEAD_MIN: a.prep_lead_min,
                CONF_BLOCKED_MESSAGE: a.blocked_message,
                CONF_MODE_SCRIPTS: [
                    {"mode": s.mode, "entity": s.entity} for s in a.mode_scripts
                ],
                CONF_SLEEP_GATE: [dict(gate) for gate in a.sleep_gate],
                CONF_AUTO_SLEEP: a.auto_sleep,
                CONF_SLEEP_CONFIRM_MIN: a.sleep_confirm_min,
                CONF_SLEEP_FALLBACK_MIN: a.sleep_fallback_min,
                CONF_SLEEP_RELEASE_MIN: a.sleep_release_min,
            }
            for area_id, a in config.areas.items()
        },
        CONF_GRAPH: {
            CONF_EDGES: [
                {"sensor": e.sensor, "between": list(e.between)} for e in config.edges
            ]
        },
    }


def _validate_semantics(config: HouseConfig) -> None:
    """Cross-field checks voluptuous cannot express."""
    errors: list[str] = []
    known = set(config.areas)
    for edge in config.edges:
        for area in edge.between:
            if area not in known:
                where = edge.sensor or " → ".join(edge.between)
                errors.append(f"graph edge {where}: unknown area '{area}'")
    for person in config.global_.persons:
        if person.bedroom and person.bedroom not in known:
            errors.append(
                f"person '{person.person}': bedroom '{person.bedroom}' "
                "is not a configured area"
            )
    for area_id, area in config.areas.items():
        for role, entities in area.roles.items():
            spec = ROLE_REGISTRY.get(role)
            if spec is None:  # pragma: no cover - schema guards this
                errors.append(f"area '{area_id}': unknown role '{role}'")
                continue
            for ent in entities:
                if ent not in area.membership and "." not in ent:
                    errors.append(
                        f"area '{area_id}' role '{role}': '{ent}' is not an entity id"
                    )
        # zones are global since D-2026-74: a lamp may only name a zone
        # the house actually defines (room membership lives on the zone)
        for eid, conf in area.entities.items():
            if conf.zone and conf.zone not in config.global_.zones:
                errors.append(
                    f"area '{area_id}': entity '{eid}' names unknown zone '{conf.zone}'"
                )
        seen_window_ids: set[str] = set()
        covers_used = set(area.role(ROLE_BLINDS)) | set(area.role(ROLE_WINDOW_CONTACT))
        for w in area.windows:
            if w.id in seen_window_ids:
                errors.append(f"area '{area_id}': duplicate window id '{w.id}'")
            seen_window_ids.add(w.id)
            if w.cover is None:
                continue
            if w.cover in covers_used:
                errors.append(
                    f"area '{area_id}': window '{w.id}' cover '{w.cover}' is "
                    f"also assigned to a manual shading role"
                )
            covers_used.add(w.cover)
    for zone_name, zone in config.global_.zones.items():
        for room in zone.rooms:
            if room not in known:
                errors.append(f"zone '{zone_name}': unknown area '{room}' in its rooms")
            elif config.areas[room].area_class == "transit":
                errors.append(
                    f"zone '{zone_name}': transit areas must not live in zones"
                )
    for fid, floor in config.global_.floors.items():
        if floor.cleaner and not floor.cleaner.startswith("vacuum."):
            errors.append(f"floor '{fid}': cleaner '{floor.cleaner}' is not a vacuum")
    if errors:
        raise ConfigError("; ".join(errors))
