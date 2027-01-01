"""Static registries, defaults and keys for Dynamic Environment.

Everything that defines the *shape* of the system lives here: mode registry,
area classes, domain catalog, role definitions, bound defaults and the entity
naming scheme. Runtime state never lives in this module — see coordinator.py.

Language note (D-2026-19): mode names, area classes, roles, domain ids and
rule-DSL keywords are English-first identifiers; code, comments and
docstrings are English as well. German exists only in the translation layer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

DOMAIN: Final = "dynamic_environment"

# ---------------------------------------------------------------------------
# Config entry data schema version (bump on incompatible layout changes)
# ---------------------------------------------------------------------------
CONFIG_VERSION: Final = 1

# Top-level keys inside ConfigEntry.data
CONF_GLOBAL: Final = "global"
CONF_AREAS: Final = "areas"
CONF_GRAPH: Final = "graph"

# Keys of the ``global`` mapping
CONF_WEATHER_ENTITY: Final = "weather_entity"
#: optional second source of the sun's outdoor brightness (D-2026-169):
#: a light sensor or a weather entity that reports it, for skies whose
#: service stays silent about brightness (weather.com does)
CONF_OUTDOOR_LUX_ENTITY: Final = "outdoor_lux_entity"
CONF_SECURITY_ENTITY: Final = "security_entity"
CONF_SECURITY_ARMED_STATE: Final = "security_armed_state"
CONF_PERSONS: Final = "persons"
#: house-wide zone definitions (D-2026-74) — lamps join a zone from their
#: own entity settings, so a zone is no longer owned by one room
CONF_ZONES: Final = "zones"
#: per-floor configuration, keyed by the Home Assistant floor id (D-2026-76)
CONF_FLOORS: Final = "floors"

# Keys of an ``areas.<id>`` mapping
CONF_CLASS: Final = "class"
CONF_DOMAINS: Final = "domains"
#: room master switch (D-2026-77): a disabled room keeps its settings
#: but leaves the runtime entirely
CONF_ENABLED: Final = "enabled"
CONF_MEMBERSHIP: Final = "membership"
CONF_ROLES: Final = "roles"
CONF_WINDOWS: Final = "windows"
#: per-entity opt-out settings (D-2026-75): role / light type / zone
CONF_ENTITIES: Final = "entities"
#: entities the human switched off for this room (D-2026-75) — the area's
#: entities take part by default, this list is the exception
CONF_OPT_OUT: Final = "opt_out"
CONF_BOUNDS: Final = "bounds"
CONF_LEARNED: Final = "learned"

# Keys of the ``graph`` mapping
CONF_EDGES: Final = "edges"

# ---------------------------------------------------------------------------
# Modes
# ---------------------------------------------------------------------------
MODE_AUTO: Final = "Auto"
MODE_ECO: Final = "Eco"
MODE_AWAY: Final = "Away"
MODE_SLEEP: Final = "Sleep"
MODE_MORNING: Final = "Morning"
MODE_EVENING: Final = "Evening"
MODE_ACTIVE: Final = "Active"
MODE_FOCUS: Final = "Focus"
MODE_FILM: Final = "Film"
MODE_AMBIENCE: Final = "Ambience"
MODE_PARTY: Final = "Party"
MODE_HOLIDAY: Final = "Holiday"
MODE_MANUAL: Final = "Manual"

# Sentinel of the room select: inherit from house resolution.
MODE_FOLLOW: Final = "Follow house"
# Sentinel of the transit-area select: derive purely from other areas.
MODE_DERIVE: Final = "Auto (derive)"

#: How long the Morgen invariant holds past the wake band's end
#: (D-2026-121) — the coffee is not drunk at the last alarm beep.
MORNING_TAIL_MIN: Final = 60
#: Circadian factor at or above which the day counts as bright
#: enough for the Aktiv invariant (D-2026-121).
ACTIVE_FACTOR: Final = 0.5


@dataclass(frozen=True, slots=True)
class ModeSpec:
    """One entry of the mode registry."""

    name: str
    rank: int | None
    #: Offered on the house-level select.
    house_selectable: bool = True
    #: Offered on room/transit selects (besides the inherit sentinel).
    room_selectable: bool = True


#: Activity rank drives transit derivation ("most active mode wins").
#: Away shares the lowest rank with Sleep: both mean "house is at
#: rest"; the tie-break rule is documented in docs/decisions.md (D-2026-02).
#: The day's ramps — Morning and Evening (D-2026-121) — rank with the
#: quiet faces they are; Aktiv sits between Auto and Focus, its bright
#: plateau. The rank table is transit derivation's private business:
#: the hypothetical mode sensor never consults it.
MODE_REGISTRY: Final[dict[str, ModeSpec]] = {
    spec.name: spec
    for spec in (
        ModeSpec(MODE_AWAY, rank=0),
        ModeSpec(MODE_SLEEP, rank=0),
        ModeSpec(MODE_HOLIDAY, rank=0),
        ModeSpec(MODE_ECO, rank=1),
        ModeSpec(MODE_MORNING, rank=1, house_selectable=False),
        ModeSpec(MODE_AUTO, rank=2),
        ModeSpec(MODE_EVENING, rank=2),
        ModeSpec(MODE_ACTIVE, rank=3),
        ModeSpec(MODE_FOCUS, rank=4, house_selectable=False),
        ModeSpec(MODE_FILM, rank=4, house_selectable=False),
        ModeSpec(MODE_AMBIENCE, rank=5, house_selectable=False),
        ModeSpec(MODE_PARTY, rank=6, house_selectable=False),
        ModeSpec(MODE_MANUAL, rank=None, house_selectable=True, room_selectable=True),
    )
}

HOUSE_MODE_OPTIONS: Final[tuple[str, ...]] = (
    MODE_AUTO,
    MODE_ACTIVE,
    MODE_EVENING,
    MODE_ECO,
    MODE_AWAY,
    MODE_HOLIDAY,
    MODE_SLEEP,
    MODE_MANUAL,
)

#: Priority of house-mode sources; first active source wins.
#: ``Manual`` freezes resolution entirely. Alarmo is an optional bridge and
#: ships disabled (the reference instance has no Alarmo — see decisions D-2026-04).
HOUSE_MODE_SOURCES: Final[tuple[str, ...]] = (
    "manual",
    "alarm",
    "time",
    "presence",
    "night",
)

#: Time-profile entry: {from, to, mode} on the house level.
CONF_TIME_PROFILES: Final = "time_profiles"

#: scripts fired when the house *enters* a mode (D-2026-41):
#: [{mode, entity}] — also for modes Auto walks into on its own.
CONF_MODE_SCRIPTS: Final = "mode_scripts"

#: conditions that keep the house out of Sleep while they hold (D-2026-42):
#: [{entity, state}] — e.g. a bedroom speaker that is still playing.
CONF_SLEEP_GATE: Final = "sleep_gate"
#: the room goes to bed on its own (D-2026-131)
CONF_AUTO_SLEEP: Final = "auto_sleep"
CONF_SLEEP_CONFIRM_MIN: Final = "sleep_confirm_min"
CONF_SLEEP_FALLBACK_MIN: Final = "sleep_fallback_min"
CONF_SLEEP_RELEASE_MIN: Final = "sleep_release_min"

#: the house goes to bed with its bedrooms (D-2026-134): when only
#: sleeping inhabited rooms stay occupied, Auto says Sleep. Opt-in.
CONF_HOUSE_NIGHT: Final = "house_night"

# ---------------------------------------------------------------------------
# Area classes
# ---------------------------------------------------------------------------
CLASS_INHABITED: Final = "inhabited"
CLASS_MIXED: Final = "mixed"
CLASS_TRANSIT: Final = "transit"

AREA_CLASSES: Final[tuple[str, ...]] = (CLASS_INHABITED, CLASS_MIXED, CLASS_TRANSIT)

#: Defaults for the ``mixed`` promotion hysteresis (minutes).
DEFAULT_PROMOTE_AFTER_MIN: Final = 10
DEFAULT_DEMOTE_AFTER_MIN: Final = 15

CONF_PROMOTE_AFTER_MIN: Final = "promote_after_min"
CONF_DEMOTE_AFTER_MIN: Final = "demote_after_min"
CONF_NIGHT_DOWN_AT: Final = "night_down_at"  # the room's night rhythm (D-2026-89)
CONF_NIGHT_UP_AT: Final = "night_up_at"
CONF_NIGHT_DOWN_TIME: Final = "night_down_time"  # the rhythm's exact times (D-2026-92)
CONF_NIGHT_UP_TIME: Final = "night_up_time"
#: a room lights its ambient lamps through the evening while the house
#: lives in Holiday — the optional presence simulation (D-2026-123)
CONF_PRESENCE_SIM: Final = "presence_sim"
#: the room lets a partly cloudy sky witness sun shading even without an
#: illuminance sensor measuring it (D-2026-160) — D-2026-50's hedge off
CONF_SHADE_PARTLYCLOUDY: Final = "shade_partlycloudy"
# the room's cleaning announcement (D-2026-94) — the message the robot
# sends before an attempt, its urgency and the lead it then waits
CONF_PREP_MESSAGE: Final = "prep_message"
CONF_PREP_URGENCY: Final = "prep_urgency"
CONF_PREP_LEAD_MIN: Final = "prep_lead_min"
# the room's ask when the robot cannot get in (D-2026-95)
CONF_BLOCKED_MESSAGE: Final = "blocked_message"
# the room's dirt witnesses (D-2026-177): a carpeted room and a room
# with the pet's bed or feeding corner gather dirt faster than traffic
# alone would explain, and so does a room where the household cooks
# or eats — and a dining kitchen does both, so these two are witnesses of
# their own (D-2026-187)
CONF_CARPET: Final = "carpet"
CONF_PET_AREA: Final = "pet_area"
CONF_COOK_AREA: Final = "cook_area"
CONF_EAT_AREA: Final = "eat_area"
#: legacy: the either/or select a dining kitchen could not speak (D-2026-187)
CONF_MEAL_AREA: Final = "meal_area"
#: what the room's people do that soils beyond their footsteps
MEAL_EAT: Final = "eat"
MEAL_COOK: Final = "cook"

# ---------------------------------------------------------------------------
# Domains (controller catalog)
# ---------------------------------------------------------------------------
DOMAIN_LIGHTING: Final = "lighting"
DOMAIN_SHADING: Final = "shading"
DOMAIN_HEATING: Final = "heating"
DOMAIN_TASKS: Final = "tasks"
DOMAIN_NOTIFICATIONS: Final = "notifications"

#: Enabled in v1 (order used by UI lists).
V1_DOMAINS: Final[tuple[str, ...]] = (
    DOMAIN_LIGHTING,
    DOMAIN_SHADING,
    DOMAIN_HEATING,
    DOMAIN_TASKS,
    DOMAIN_NOTIFICATIONS,
)

#: Planned for v2 — accepted by the config model but without controllers.
V2_DOMAINS: Final[tuple[str, ...]] = ("ventilation", "media", "energie")

ALL_DOMAINS: Final[tuple[str, ...]] = V1_DOMAINS + V2_DOMAINS

# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------
#: explicit "this entity is a plain fact" — suppresses auto-discovery
#: even for entities whose type would auto-join a controller, e.g. a
#: lamp Home Assistant mislabelled as a light (D-2026-105)
ROLE_NONE: Final = "none"
#: a switch that is really a socket — the truth label Home Assistant
#: could not read from a missing outlet device class. Like ROLE_NONE it
#: belongs to no controller; it only tells the household what stands
#: there (D-2026-109)
ROLE_OUTLET: Final = "outlet"
ROLE_MAIN_LIGHT: Final = "main_light"
ROLE_AMBIENT_LIGHT: Final = "ambient_light"
ROLE_TASK_LIGHT: Final = "task_light"
ROLE_NIGHT_LIGHT: Final = "night_light"
ROLE_PRESENCE: Final = "presence"
ROLE_ILLUMINANCE: Final = "illuminance"
ROLE_TEMPERATURE: Final = "temperature"
ROLE_BLINDS: Final = "blinds"
ROLE_WINDOW_CONTACT: Final = "window_contact"
ROLE_DOOR_CONTACT: Final = "door_contact"
ROLE_THERMOSTATS: Final = "thermostats"
ROLE_CLEANER: Final = "cleaner"
ROLE_CLEANING_CALENDAR: Final = "cleaning_calendar"
ROLE_POWER_SENSOR: Final = "power_sensor"
ROLE_CONTACT: Final = "contact"
ROLE_SPEAKER: Final = "speaker"
ROLE_PUSH_TARGET: Final = "push_target"

#: light types a zone light can take (D-2026-26); each behaves like the
#: same-named lighting role inside the room's looks
LIGHT_TYPES: Final = ("main", "ambient", "task", "night")
#: zone light type → the lighting role whose look behaviour it joins
LIGHT_TYPE_ROLE: Final = {
    "main": ROLE_MAIN_LIGHT,
    "ambient": ROLE_AMBIENT_LIGHT,
    "task": ROLE_TASK_LIGHT,
    "night": ROLE_NIGHT_LIGHT,
}

#: per-opening blackout schedule triggers (D-2026-60): *down* when the
#: sky reaches dusk or full dark, when the global night rest starts or at
#: an exact time; *up* at dawn, in the morning light, when the night rest
#: ends or at an exact time — all of them deferable by the wake-up gate.
#: "follow" (the default) inherits the room's night rhythm (D-2026-89);
#: the room itself speaks the same vocabulary without "follow" and
#: without "time" — exact clock times stay a per-opening precision
SHADE_DOWN_TRIGGERS: Final = ("follow", "dusk", "dark", "night_rest", "time")
SHADE_UP_TRIGGERS: Final = ("follow", "dawn", "morning", "night_rest", "time")
NIGHT_DOWN_TRIGGERS: Final = ("dusk", "dark", "night_rest", "time")
NIGHT_UP_TRIGGERS: Final = ("dawn", "morning", "night_rest", "time")
#: per-cover position counting direction (D-2026-66): "auto" learns from
#: the end stops the cover reports, "open_zero" is the legacy counting
#: (0 % = fully open), "closed_zero" the Home Assistant standard
#: (0 % = fully closed)
SHADE_POSITION_MODES: Final = ("auto", "open_zero", "closed_zero")


@dataclass(frozen=True, slots=True)
class RoleSpec:
    """One entry of the role registry."""

    name: str
    #: Domains that consume this role.
    domains: tuple[str, ...]
    #: Entity-domain prefixes offered during discovery (hint for the flow).
    entity_prefixes: tuple[str, ...] = ()
    #: Device classes that make an entity a discovery candidate.
    device_classes: tuple[str, ...] = ()
    #: Show a picker for this role in its controller group. False = the
    #: group's first-class UI (zones, openings) already owns the decision;
    #: the role survives only as a hidden override (D-2026-46).
    ui: bool = True
    #: Perception, not action (D-2026-153): a fact role is discovered
    #: wherever its sensor lives, no matter which controllers the room
    #: switched on — what *is* a room interests the world model and the
    #: dashboards even while no controller acts on it. Actor roles stay
    #: domain-gated: the house only moves what the owner armed.
    fact: bool = False


ROLE_REGISTRY: Final[dict[str, RoleSpec]] = {
    spec.name: spec
    for spec in (
        RoleSpec(ROLE_MAIN_LIGHT, (DOMAIN_LIGHTING,), ("light",), ui=False),
        RoleSpec(ROLE_AMBIENT_LIGHT, (DOMAIN_LIGHTING,), ("light",), ui=False),
        RoleSpec(ROLE_TASK_LIGHT, (DOMAIN_LIGHTING,), ("light",), ui=False),
        RoleSpec(ROLE_NIGHT_LIGHT, (DOMAIN_LIGHTING,), ("light",), ui=False),
        RoleSpec(
            ROLE_PRESENCE,
            (DOMAIN_LIGHTING, DOMAIN_HEATING, DOMAIN_TASKS, DOMAIN_NOTIFICATIONS),
            ("binary_sensor", "sensor"),
            ("motion", "occupancy", "presence"),
            ui=False,
            fact=True,
        ),
        RoleSpec(
            ROLE_ILLUMINANCE,
            (DOMAIN_LIGHTING, DOMAIN_SHADING),
            ("sensor",),
            ("illuminance",),
            ui=False,
            fact=True,
        ),
        # a room's temperature is a fact long before any valve answers
        # for it (D-2026-153): it lights the diagnostics sensor, feeds
        # the night floor's probe and any later heat demand — and it
        # ignores the device-class impostors, because discovery skips
        # entities the registry filed under a settings or diagnostic
        # category (a motion sensor's self-reported chip temperature
        # reports about itself, never about the room)
        RoleSpec(
            ROLE_TEMPERATURE,
            (DOMAIN_HEATING,),
            ("sensor",),
            ("temperature",),
            ui=False,
            fact=True,
        ),
        RoleSpec(ROLE_BLINDS, (DOMAIN_SHADING,), ("cover",), ui=False),
        RoleSpec(
            ROLE_WINDOW_CONTACT,
            (DOMAIN_SHADING, DOMAIN_HEATING),
            ("binary_sensor",),
            ("window",),
            ui=False,
        ),
        RoleSpec(
            ROLE_DOOR_CONTACT,
            (DOMAIN_SHADING, DOMAIN_HEATING),
            ("binary_sensor",),
            ("door", "garage_door", "opening"),
            ui=False,
        ),
        RoleSpec(ROLE_THERMOSTATS, (DOMAIN_HEATING,), ("climate",)),
        # the robot belongs to the floor (D-2026-94) — no room picker
        RoleSpec(ROLE_CLEANER, (DOMAIN_TASKS,), ("vacuum",), ui=False),
        RoleSpec(ROLE_CLEANING_CALENDAR, (DOMAIN_TASKS,), ("calendar",)),
        RoleSpec(
            ROLE_POWER_SENSOR,
            (),  # dead weight kept only so old configs still load (D-2026-46)
            ("sensor",),
            ("power", "energy"),
            ui=False,
        ),
        RoleSpec(
            ROLE_CONTACT,
            (),  # dead weight kept only so old configs still load (D-2026-46)
            ("switch", "binary_sensor", "sensor"),
            ui=False,
        ),
        RoleSpec(ROLE_SPEAKER, (DOMAIN_NOTIFICATIONS,), ("media_player",)),
        RoleSpec(ROLE_PUSH_TARGET, (DOMAIN_NOTIFICATIONS,), ("notify",)),
    )
}


def roles_for_domain(domain: str) -> tuple[str, ...]:
    """All role names consumed by *domain*, in registry order."""
    return tuple(name for name, spec in ROLE_REGISTRY.items() if domain in spec.domains)


def active_roles() -> dict[str, RoleSpec]:
    """Roles some controller consumes — domainless ones are legacy (D-2026-46)."""
    return {name: spec for name, spec in ROLE_REGISTRY.items() if spec.domains}


# ---------------------------------------------------------------------------
# Bounds (number entities) — defaults per domain
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class BoundSpec:
    """Definition of one bound (number entity)."""

    name: str
    domain: str
    default: float
    min: float
    max: float
    step: float = 1.0
    unit: str | None = None
    #: Temperature bound: stored canon is Celsius, presentation follows
    #: the instance's unit system (D-2026-101). "abs" = a temperature,
    #: "delta" = a difference (which scales but never shifts: 2 °C are
    #: 3.6 °F, not 35.6 °F); "" = not a temperature.
    temp: str = ""
    #: Offer this bound in the editor. False = the calendar or another
    #: first-class setting owns the decision (D-2026-46: the cleaning
    #: window is calendar days now); the bound still works as an entity.
    ui: bool = True
    #: Editor sub-heading this bound sits under (D-2026-139): controllers
    #: with many bounds cluster them into titled groups. Empty = the
    #: plain comfort-ranges section, as before.
    group: str = ""
    #: Fraction bound (D-2026-168): the stored canon is a factor 0..1,
    #: every surface speaks percent — the editor, the number entity and
    #: the unit shown. A ratio nobody can read at a glance ("0.9?")
    #: becomes the percentage the household would type anyway (90 %).
    pct: bool = False


BOUNDS: Final[dict[str, BoundSpec]] = {
    spec.name: spec
    for spec in (
        # -- lighting ---------------------------------------------------------
        # grouped in the editor (D-2026-139): when lamps act, how bright
        # they get, what stays quiet at night and on a pass-through
        BoundSpec("lux_min", DOMAIN_LIGHTING, 45, 0, 100000, group="daylight"),
        BoundSpec("lux_max", DOMAIN_LIGHTING, 100, 0, 100000, group="daylight"),
        BoundSpec(
            "dim_min_pct", DOMAIN_LIGHTING, 30, 0, 100, unit="%", group="brightness"
        ),
        BoundSpec(
            "dim_max_pct", DOMAIN_LIGHTING, 100, 10, 100, unit="%", group="brightness"
        ),
        BoundSpec(
            "ambient_drop_pct",
            DOMAIN_LIGHTING,
            45,
            0,
            95,
            unit="%",
            group="brightness",
        ),
        BoundSpec(
            "night_dim_cap", DOMAIN_LIGHTING, 20, 0, 100, unit="%", group="night"
        ),
        BoundSpec(
            "consideration_dim_pct",
            DOMAIN_LIGHTING,
            12,
            0,
            100,
            unit="%",
            group="night",
        ),
        BoundSpec(
            "transit_dim_frac",
            DOMAIN_LIGHTING,
            0.9,
            0.1,
            1.0,
            step=0.05,
            unit="%",
            pct=True,
            group="night",
        ),  # D-2026-21, percent display D-2026-168
        # -- shading ----------------------------------------------------
        BoundSpec("shade_position", DOMAIN_SHADING, 40, 0, 100, unit="%"),
        BoundSpec("shade_lux_min", DOMAIN_SHADING, 2000, 0, 100000, unit="lx"),
        BoundSpec("shade_lux_max", DOMAIN_SHADING, 20000, 0, 200000, unit="lx"),
        BoundSpec(
            "night_blind_position", DOMAIN_SHADING, 100, 0, 100, unit="%"
        ),  # 0 disables night rest (D-2026-21)
        # "night_blinds_at_dusk" retired with D-2026-89 — the room's
        # night rhythm picks (night_down_at) replaced this toggle, and
        # the loader migrates the old bound
        BoundSpec(
            "vent_position",
            DOMAIN_SHADING,
            20,
            0,
            100,
            unit="%",
        ),  # blinds pin here while a window is venting (D-2026-37)
        # "wake_window_min" retired with D-2026-90 — every person's wake
        # times carry their own from-to band now, so no room-wide slack
        # is needed; the loader strips the old bound
        # -- heating ---------------------------------------------------------
        # grouped in the editor (D-2026-139): the levels themselves, when
        # they step back, and how the room warms up again
        BoundSpec(
            "comfort_temp",
            DOMAIN_HEATING,
            21.0,
            5,
            30,
            step=0.5,
            unit="°C",
            temp="abs",
            group="temps",
        ),
        BoundSpec(
            "eco_delta",
            DOMAIN_HEATING,
            2.0,
            0,
            10,
            step=0.5,
            unit="°C",
            temp="delta",
            group="temps",
        ),
        BoundSpec(
            "eco_deep_delta",
            DOMAIN_HEATING,
            5.0,
            0,
            10,
            step=0.5,
            unit="°C",
            temp="delta",
            group="temps",
        ),
        BoundSpec(
            "sleep_delta",
            DOMAIN_HEATING,
            2.5,
            0,
            10,
            step=0.5,
            unit="°C",
            temp="delta",
            group="temps",
        ),
        BoundSpec(
            "frost_min",
            DOMAIN_HEATING,
            5.0,
            0,
            15,
            step=0.5,
            unit="°C",
            temp="abs",
            group="temps",
        ),
        BoundSpec(
            "consideration_delta",
            DOMAIN_HEATING,
            1.0,
            0,
            5,
            step=0.5,
            unit="°C",
            temp="delta",
            group="temps",
        ),
        BoundSpec("eco_deep_min", DOMAIN_HEATING, 60, 0, 1440, unit="min", group="eco"),
        BoundSpec("eco_delay_min", DOMAIN_HEATING, 30, 0, 240, unit="min", group="eco"),
        BoundSpec(
            "quick_trip_min", DOMAIN_HEATING, 30, 0, 240, unit="min", group="eco"
        ),
        BoundSpec(
            "preset_hold_min", DOMAIN_HEATING, 30, 0, 240, unit="min", group="eco"
        ),
        BoundSpec(
            "setback_hysteresis_k",
            DOMAIN_HEATING,
            0.5,
            0,
            5,
            step=0.1,
            unit="°C",
            temp="delta",
            group="eco",
        ),
        BoundSpec("max_changes_per_day", DOMAIN_HEATING, 12, 0, 96, group="eco"),
        BoundSpec(
            "resume_buffer_min",
            DOMAIN_HEATING,
            20,
            0,
            240,
            unit="min",
            group="reheat",
        ),
        BoundSpec(
            "reheat_lead_min", DOMAIN_HEATING, 45, 0, 240, unit="min", group="reheat"
        ),  # floor for the return-expected reheat (D-2026-21); 0 = learned only
        # venting buffers (D-2026-36): how long a window must stay open
        # before the heating steps back — and how long it waits after
        # closing before it heats up again; quick cross-ventilations then
        # never touch the setpoint at all
        BoundSpec(
            "window_open_wait_min",
            DOMAIN_HEATING,
            5,
            0,
            120,
            unit="min",
            group="reheat",
        ),
        BoundSpec(
            "window_resume_wait_min",
            DOMAIN_HEATING,
            5,
            0,
            120,
            unit="min",
            group="reheat",
        ),
        # -- tasks ----------------------------------------------------------
        BoundSpec("max_runtime", DOMAIN_TASKS, 120, 5, 480, unit="min"),
        # dirt decides (D-2026-177): the dirt level a booked room must
        # reach before the robot is worth sending (the appointment's
        # permission), the level that orders a pass even without an
        # appointment, the simulated use of a room whose presence nobody
        # measures, and the two halves of the use gate — an episode of
        # at least this many minutes, then at least this many minutes
        # empty — which only rooms with presence sensors must pass
        BoundSpec("dirt_min", DOMAIN_TASKS, 50, 0, 100, unit="%"),
        BoundSpec("dirt_max", DOMAIN_TASKS, 90, 0, 100, unit="%"),
        BoundSpec("dirt_sim_min", DOMAIN_TASKS, 45, 0, 360, unit="min"),
        BoundSpec("clean_use_min", DOMAIN_TASKS, 10, 0, 180, unit="min"),
        BoundSpec("clean_calm_min", DOMAIN_TASKS, 5, 0, 180, unit="min"),
        # how far a room may be cleaned ahead of its own event when the
        # robot rides past anyway (0 = never ahead)
        BoundSpec("early_clean_lead", DOMAIN_TASKS, 3, 0, 12, unit="h"),
        # -- notifications --------------------------------------------------
        BoundSpec("ducking_level", DOMAIN_NOTIFICATIONS, 25, 0, 100, unit="%"),
        BoundSpec("notify_volume_max_pct", DOMAIN_NOTIFICATIONS, 60, 0, 100, unit="%"),
        BoundSpec("max_announce_per_hour", DOMAIN_NOTIFICATIONS, 6, 0, 60),
    )
}

BOUNDS_BY_DOMAIN: Final[dict[str, tuple[str, ...]]] = {
    domain: tuple(b.name for b in BOUNDS.values() if b.domain == domain)
    for domain in ALL_DOMAINS
}

#: Shading percent bounds whose numbers the household reads back from
#: cover cards: the dashboard entity (and the editor) show these in the
#: counting direction of the room's own covers (D-2026-100) — the value
#: on the slider is the number the cover card will show. Devices that
#: count from the open end need no mirroring; the HA-conventioned ones
#: show the complement of the stored closing degree (D-2026-66).
COVER_PERCENT_BOUNDS: Final[frozenset[str]] = frozenset(
    {"shade_position", "night_blind_position", "vent_position"}
)

#: Global (not per-area) bounds/defaults
DEFAULT_CONSIDERATION_MAX_MIN: Final = 120
CONF_CONSIDERATION_MAX_MIN: Final = "consideration_max_min"

#: Hours a hand on a device keeps it: after this many hours without a new
#: manual move the device is given back to the house (D-2026-62). It is
#: the last exit though, not the usual one — a hold usually ends earlier,
#: silently the moment the house wants what the device already reports,
#: or when the room's mode turns a page (D-2026-115). 0 disables the
#: window (holds until agreement, a mode turn or ``release_override``).
DEFAULT_MANUAL_RELEASE_H: Final = 8
CONF_MANUAL_RELEASE_H: Final = "manual_release_h"
#: the calm release switch (D-2026-149/152): a due return waits through
#: the household's sleep as quietly as its class allows; off returns
#: every device at its due moment
CONF_CALM_RELEASE: Final = "calm_release"
#: the room-health floor (D-2026-152): below it the mould risk of a
#: cold room outweighs the night's quiet and a waiting valve is fetched
#: back; house-wide on purpose — how much a building cools is its own
#: nature, and 16 is the mould line from the energy consultations
CONF_NIGHT_FLOOR: Final = "night_floor"
DEFAULT_NIGHT_FLOOR: Final = 16.0

# Noise classes (D-2026-152): how loud a held device's return-move is
# where people sleep. Silent never waits, quiet waits only where night
# is being kept, loud always waits for its kind's wave.
NOISE_SILENT: Final = "silent"
NOISE_QUIET: Final = "quiet"
NOISE_LOUD: Final = "loud"
NOISE_LEVELS: Final[tuple[str, ...]] = (NOISE_SILENT, NOISE_QUIET, NOISE_LOUD)
NOISE_DEFAULT: Final = NOISE_LOUD
#: the classes the house knows itself — a lamp at its target is silence,
#: a valve clicks softly, a blind grinds; anything the house does not
#: know (cleaners, media) defaults to loud: unknown may not mean careless
NOISE_BY_KIND: Final[dict[str, str]] = {
    "lighting": NOISE_SILENT,
    "heating": NOISE_QUIET,
    "shading": NOISE_LOUD,
}

# Dirt decides (D-2026-177): a room's dirt accumulates from its last
# honest clean — a settling dust baseline that fills an untouched room
# to full in two weeks, plus the use on top: occupied minutes weighed
# by what the room is (a hallway carries the whole house's dust on its
# way through) and by what lives, lies and is cooked in it (carpet, the
# pet's corner, the kitchen, the dining table — cooking and dining are
# separate witnesses and add up, D-2026-187). A room whose presence
# nobody measures lives the household's average life instead — the
# scheduler never waits for use it can only guess at. However deep the
# witnesses stack, the accumulation never runs faster than a hundred
# points a day: the fullest-dirty room is a day old at the earliest
# (D-2026-187).
DIRT_DUST_FULL_DAYS: Final = 14.0
DIRT_USAGE_HOURS: Final = 8.0
#: the floor's fastest honest fill — dust and use together may not
#: outrun this (D-2026-187: all witnesses on still needs a whole day)
DIRT_MAX_RATE: Final = 100.0
DIRT_CLASS_WEIGHT: Final[dict[str, float]] = {
    CLASS_INHABITED: 1.0,
    CLASS_MIXED: 2.0,
    CLASS_TRANSIT: 3.0,
}
DIRT_CARPET_FACTOR: Final = 1.5
DIRT_PET_FACTOR: Final = 2.0
#: a kitchen soils the floor beyond its people, a dining room at least
#: around meal time (D-2026-177); a room that is both carries both
#: weights (D-2026-187)
DIRT_COOK_FACTOR: Final = 2.0
DIRT_EAT_FACTOR: Final = 1.4
#: dirt points that count as even — inside the band, the shorter way
#: decides the order of the journey (workflow efficiency, D-2026-170)
DIRT_TIE_BAND: Final = 10

# Winter sun economy (D-2026-158): a heated room is paid by the sun in
# winter and robbed by it in summer — the shading path answers to the
# heat. The weather entity's outdoor temperature is the season sensor
# (no calendar), and the sun's elevation tells glare (low, at eye
# level) from mere brightness (high, floods without blinding).
#: below this outdoor temperature the house counts as heating season
HEAT_SEASON_OUTDOOR_C: Final = 15.0
#: a room at least this far above its ladder's target has no use for
#: free sun heat anymore — the shading path may close against the sun
OVERHEAT_MARGIN_K: Final = 0.5
#: at this elevation or lower the sun sits at eye level — for an
#: occupied room it blinds, and blinding outranks the heating economy
GLARE_MAX_ELEVATION: Final = 30.0
#: how much of the summer closing demand a heating-season room keeps
#: (D-2026-161): winter does not cancel shading, it softens it — the
#: room still gets a shade against a glaring noon, only half as eager,
#: so the free warmth keeps flowing
WINTER_SHADE_FACTOR: Final = 0.5

#: Notification channel grants per mode (plan §7): minimum urgency per channel,
#: ``nie`` blocks the channel entirely. Missing modes fall back to _FALLBACK.
#: Urgency ladder. ``nie`` sits above every urgency so a closed channel can
#: never be reached; an unknown grant value falls back to the same (closed).
URGENCY_LEVELS: Final = {"info": 0, "warning": 1, "critical": 2, "off": 99}
CHANNEL_GRANTS_DEFAULT: Final = {
    MODE_AUTO: {"push": "info", "speaker": "info"},
    MODE_ECO: {"push": "info", "speaker": "off"},
    MODE_FOCUS: {"push": "warning", "speaker": "off"},
    MODE_AMBIENCE: {"push": "info", "speaker": "info"},
    MODE_PARTY: {"push": "info", "speaker": "info"},
    MODE_SLEEP: {"push": "critical", "speaker": "off"},
    MODE_AWAY: {"push": "info", "speaker": "off"},
    MODE_HOLIDAY: {"push": "info", "speaker": "off"},
    MODE_FILM: {"push": "info", "speaker": "off"},
    MODE_MANUAL: {"push": "warning", "speaker": "off"},
}
CHANNEL_GRANTS_FALLBACK: Final = {"push": "info", "speaker": "off"}
CONF_CHANNEL_GRANTS: Final = "channel_grants"
#: Service used to deliver speaker announcements (default: Alexa announce).
CONF_SPEAKER_SERVICE: Final = "speaker_service"
DEFAULT_SPEAKER_SERVICE: Final = "notify.alexa_media"
CONF_SPEAKER_DATA: Final = "speaker_data"
DEFAULT_SPEAKER_DATA: Final = {"type": "announce"}

#: Night window used by tasks night_rest and notification stillzeit.
DEFAULT_NIGHT_REST: Final = ("22:30", "06:30")
#: auto night (D-2026-131): minutes a measured bed must stay occupied
#: before the room tucks itself in; how long the room's silence (no
#: veto anywhere) must hold to tuck in without a bed witness; and how
#: long a measured-empty bed must hold before the night lets go again
DEFAULT_SLEEP_CONFIRM_MIN: Final = 5
DEFAULT_SLEEP_FALLBACK_MIN: Final = 30
DEFAULT_SLEEP_RELEASE_MIN: Final = 25
CONF_NIGHT_REST: Final = "night_rest"

#: entities the user opted out of the framework although their HA area
#: assigns them to a configured room (D-2026-26, global exceptions)
CONF_EXCLUDED_ENTITIES: Final = "excluded_entities"

#: whether the house keeps its own dashboard groups alive: helper
#: entries for each room's lamps and blinds plus the house-wide
#: aggregates (D-2026-125)
CONF_AUTO_GROUPS: Final = "auto_groups"
DEFAULT_AUTO_GROUPS: Final = True

# ---------------------------------------------------------------------------
# Persons
# ---------------------------------------------------------------------------
#: Keys of one entry in ``global.persons``
PERSON_CONF_PERSON: Final = "person"
PERSON_CONF_WAKE_TIMES: Final = "wake_times"  # the person's wake bands (D-2026-90)
# retired with D-2026-90 — the loader migrates these into wake_times
PERSON_CONF_WAKE_TIME: Final = "wake_time"
PERSON_CONF_WAKE_TIME_WEEKEND: Final = "wake_time_weekend"
PERSON_CONF_BED_SIDES: Final = "bed_sides"  # [{name, side, entity}]
PERSON_CONF_ALARM: Final = "alarm"  # alarm-clock entity, on = person is up
#: minutes the house keeps the night after the alarm first rings — the
#: snooze during which a ringing alarm is still respected (D-2026-117)
PERSON_CONF_ALARM_SNOOZE: Final = "alarm_snooze_min"
PERSON_CONF_BEDROOM: Final = "bedroom"  # area id where this person sleeps

# ---------------------------------------------------------------------------
# Entity naming scheme (docs/PLAN.md §11)
# ---------------------------------------------------------------------------
#: Every entity keeps the entity_id prefix ``dynamic_environment_<area>_<trait>``
#: for greppability and collision-safety (D-2026-06). The *display* name is
#: separate: translated per trait with an ``{area}`` placeholder (D-2026-22).
ENTITY_NAME_PREFIX: Final = "dynamic_environment"


def technical_name(*parts: str) -> str:
    """Build the entity_id-driving name from lowercase parts (D-2026-06)."""
    return " ".join((ENTITY_NAME_PREFIX, *parts))


# Unique ids (stable across renames) --------------------------------------
UID_HOUSE_MODE: Final = "house_mode"


def uid_area_mode(area_id: str) -> str:
    return f"{area_id}:mode"


def uid_area_bound(area_id: str, bound: str) -> str:
    return f"{area_id}:bound:{bound}"


def uid_area_domain_switch(area_id: str, domain: str) -> str:
    return f"{area_id}:domain:{domain}"


def uid_area_fact(area_id: str, fact: str) -> str:
    return f"{area_id}:fakt:{fact}"


def uid_global(fact: str) -> str:
    return f"global:{fact}"


# ---------------------------------------------------------------------------
# Services (registered in __init__.py, documented in services.yaml)
# ---------------------------------------------------------------------------
SERVICE_RELOAD: Final = "reload"
SERVICE_RECOMPUTE: Final = "recompute"
SERVICE_EXPORT: Final = "export"
SERVICE_IMPORT: Final = "import"
SERVICE_NOTIFY: Final = "notify"
SERVICE_SET_OVERRIDE: Final = "set_override"
SERVICE_RELEASE_OVERRIDE: Final = "release_override"
SERVICE_SCHEDULE_CLEAN: Final = "schedule_clean"
SERVICE_UNSCHEDULE_CLEAN: Final = "unschedule_clean"
SERVICE_PAUSE_CLEAN: Final = "pause_clean"
SERVICE_RESUME_CLEAN: Final = "resume_clean"

# ---------------------------------------------------------------------------
# House facts (global fact keys used by the rule engine)
# ---------------------------------------------------------------------------
FACT_HOUSE_MODE: Final = "house.mode"
FACT_AT_HOME: Final = "house.at_home"
FACT_SECURITY: Final = "house.security"
FACT_ENERGY_PRICE: Final = "energy_price"

# Area fact keys (suffix; access via ``area.<key>`` in rules)
FACT_AREA_MODE: Final = "mode"
FACT_AREA_DERIVED: Final = "derived_mode"
FACT_AREA_CLASS: Final = "class"
FACT_AREA_OCCUPIED: Final = "occupied"
FACT_AREA_OCCUPIED_FOR: Final = "occupied_for_min"
#: how dirty the room is right now, 0-100 (D-2026-174)
FACT_AREA_DIRT: Final = "dirt"
FACT_AREA_LUX: Final = "lux"
FACT_AREA_TEMP: Final = "temperature"
FACT_AREA_PRESET: Final = "preset"
FACT_AREA_PEOPLE: Final = "people_in_room"
FACT_AREA_CONSIDERATION: Final = "consideration"
FACT_AREA_SLEEPING: Final = "sleeping"
FACT_AREA_OVERRIDE: Final = "override"
FACT_AREA_AWAY_IN: Final = "away_in_min"

# ---------------------------------------------------------------------------
# Misc runtime constants
# ---------------------------------------------------------------------------
#: Batch window for state-change driven recomputation (seconds).
TICK_DEBOUNCE_S: Final = 1.0
#: Periodic tick for time-driven logic (minutes).
PERIODIC_TICK_MIN: Final = 1
#: How briefly a seen button press may precede an automation-driven
#: lighting flip for that flip to read as a human hand (D-2026-103).
INTERACTION_WINDOW_S: Final = 5.0

#: Storage folder below the HA config dir for user rulesets and exports.
DATA_DIR: Final = "dynamic_environment"
RULESETS_USER_DIR: Final = "rulesets-user"

#: Signal names on the HA dispatcher
SIGNAL_CONFIG_CHANGED: Final = f"{DOMAIN}_config_changed"
SIGNAL_AREAS_UPDATED: Final = f"{DOMAIN}_areas_updated"
