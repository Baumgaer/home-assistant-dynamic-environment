"""Typed configuration model for Dynamic Environment.

The config entry stores its whole configuration as a JSON-serializable dict
(``entry.data``). This module is the *only* place that knows the layout:
``parse()`` validates and converts to dataclasses, ``dump()`` converts back.
Config flow, coordinator and entities always go through these dataclasses —
no ad-hoc dict access anywhere else.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import voluptuous as vol

from .const import (
    ALL_DOMAINS,
    AREA_CLASSES,
    BOUNDS,
    CLASS_INHABITED,
    CONF_AREAS,
    CONF_AUFENTHALT_HOCH_MIN,
    CONF_AUFENTHALT_RUECK_MIN,
    CONF_BOUNDS,
    CONF_CLASS,
    CONF_CONSIDERATION_MAX_MIN,
    CONF_DOMAINS,
    CONF_EDGES,
    CONF_GLOBAL,
    CONF_GRAPH,
    CONF_KANAL_FREIGABE,
    CONF_LEARNED,
    CONF_MEMBERSHIP,
    CONF_NIGHT_REST,
    CONF_PERSONS,
    CONF_ROLES,
    CONF_SECURITY_ARMED_STATE,
    CONF_SECURITY_ENTITY,
    CONF_SPEAKER_DATA,
    CONF_SPEAKER_SERVICE,
    CONF_TIME_PROFILES,
    CONF_WEATHER_ENTITY,
    CONF_ZONES,
    CONFIG_VERSION,
    DEFAULT_AUFENTHALT_HOCH_MIN,
    DEFAULT_AUFENTHALT_RUECK_MIN,
    DEFAULT_CONSIDERATION_MAX_MIN,
    DEFAULT_NIGHT_REST,
    DEFAULT_SPEAKER_DATA,
    DEFAULT_SPEAKER_SERVICE,
    KANAL_FREIGABE_DEFAULT,
    MODE_REGISTRY,
    PERSON_CONF_BETT_SEITEN,
    PERSON_CONF_PERSON,
    PERSON_CONF_WECKZEIT,
    PERSON_CONF_WECKZEIT_WOCHE,
    ROLE_REGISTRY,
    URGENCY_LEVELS,
)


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
class PersonConfig:
    """One configured person with wake-time defaults."""

    person: str  # person.* entity id
    wake_time: str = "07:00"  # HH:MM
    wake_time_weekend: str = "08:30"
    betten: list[BedSide] = field(default_factory=list)


@dataclass(slots=True)
class ZoneConfig:
    """A sub-area zone (lighting zones) inside an area."""

    presence: list[str] = field(default_factory=list)
    lampen: list[str] = field(default_factory=list)


@dataclass(slots=True)
class AreaConfig:
    """Everything configured for one HA area."""

    area_id: str
    area_class: str = CLASS_INHABITED
    domains: dict[str, bool] = field(default_factory=dict)
    membership: list[str] = field(default_factory=list)
    roles: dict[str, list[str]] = field(default_factory=dict)
    zones: dict[str, ZoneConfig] = field(default_factory=dict)
    bounds: dict[str, float] = field(default_factory=dict)
    #: learned values persisted back into entry.data (e.g. reheat_rate)
    learned: dict[str, float] = field(default_factory=dict)
    #: ``mixed`` hysteresis (minutes)
    promote_after_min: int = DEFAULT_AUFENTHALT_HOCH_MIN
    demote_after_min: int = DEFAULT_AUFENTHALT_RUECK_MIN

    def domain_enabled(self, domain: str) -> bool:
        return bool(self.domains.get(domain, False))

    def bound(self, name: str) -> float:
        """Value of a bound, falling back to its registry default."""
        if name in self.bounds:
            return self.bounds[name]
        return BOUNDS[name].default

    def role(self, role: str) -> list[str]:
        return self.roles.get(role, [])


@dataclass(slots=True)
class Edge:
    """One graph connection: a door/passage sensor between >= 2 areas."""

    sensor: str
    between: list[str]

    def __post_init__(self) -> None:
        if len(self.between) < 2:
            raise ConfigError(f"Edge {self.sensor}: needs at least two areas")


@dataclass(slots=True)
class TimeProfile:
    """House mode time profile entry (``time`` source)."""

    start: str  # HH:MM
    end: str  # HH:MM
    mode: str


@dataclass(slots=True)
class GlobalConfig:
    """House-wide configuration."""

    weather_entity: str | None = None
    security_entity: str | None = None
    security_armed_state: str = "armed_away"
    persons: list[PersonConfig] = field(default_factory=list)
    time_profiles: list[TimeProfile] = field(default_factory=list)
    night_rest: tuple[str, str] = DEFAULT_NIGHT_REST
    consideration_max_min: int = DEFAULT_CONSIDERATION_MAX_MIN
    channel_grants: dict[str, dict[str, str]] = field(
        default_factory=lambda: {k: dict(v) for k, v in KANAL_FREIGABE_DEFAULT.items()}
    )
    speaker_service: str = DEFAULT_SPEAKER_SERVICE
    speaker_data: dict[str, Any] = field(
        default_factory=lambda: dict(DEFAULT_SPEAKER_DATA)
    )


@dataclass(slots=True)
class HouseConfig:
    """Root of the configuration tree (mirrors ``entry.data``)."""

    version: int = CONFIG_VERSION
    global_: GlobalConfig = field(default_factory=GlobalConfig)
    areas: dict[str, AreaConfig] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)

    # -- helpers ------------------------------------------------------------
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

_PERSON_SCHEMA = vol.Schema(
    {
        vol.Required(PERSON_CONF_PERSON): _ENTITY_ID,
        vol.Optional(PERSON_CONF_WECKZEIT, default="07:00"): _HHMM,
        vol.Optional(PERSON_CONF_WECKZEIT_WOCHE, default="08:30"): _HHMM,
        vol.Optional(PERSON_CONF_BETT_SEITEN, default=list): [_BED_SCHEMA],
    }
)

_ZONE_SCHEMA = vol.Schema(
    {
        vol.Optional("presence", default=list): [_ENTITY_ID],
        vol.Optional("lampen", default=list): [_ENTITY_ID],
    }
)

_AREA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CLASS): vol.In(AREA_CLASSES),
        vol.Optional(CONF_DOMAINS, default=dict): {vol.In(ALL_DOMAINS): bool},
        vol.Optional(CONF_MEMBERSHIP, default=list): [str],
        vol.Optional(CONF_ROLES, default=dict): {
            vol.In(ROLE_REGISTRY): [str],
        },
        vol.Optional(CONF_ZONES, default=dict): {_zone_key: _ZONE_SCHEMA},
        vol.Optional(CONF_BOUNDS, default=dict): {vol.In(BOUNDS): vol.Coerce(float)},
        vol.Optional(CONF_LEARNED, default=dict): {str: vol.Coerce(float)},
        vol.Optional(
            CONF_AUFENTHALT_HOCH_MIN, default=DEFAULT_AUFENTHALT_HOCH_MIN
        ): int,
        vol.Optional(
            CONF_AUFENTHALT_RUECK_MIN, default=DEFAULT_AUFENTHALT_RUECK_MIN
        ): int,
    }
)

_EDGE_SCHEMA = vol.Schema(
    {
        vol.Required("sensor"): _ENTITY_ID,
        vol.Required("between"): [str],
    }
)

_PROFILE_SCHEMA = vol.Schema(
    {
        vol.Required("start"): _HHMM,
        vol.Required("end"): _HHMM,
        vol.Required("mode"): vol.In(MODE_REGISTRY),
    }
)

_GLOBAL_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_WEATHER_ENTITY): vol.Any(None, _ENTITY_ID),
        vol.Optional(CONF_SECURITY_ENTITY): vol.Any(None, _ENTITY_ID),
        vol.Optional(CONF_SECURITY_ARMED_STATE, default="armed_away"): str,
        vol.Optional(CONF_PERSONS, default=list): [_PERSON_SCHEMA],
        vol.Optional(CONF_TIME_PROFILES, default=list): [_PROFILE_SCHEMA],
        vol.Optional(CONF_NIGHT_REST, default=list(DEFAULT_NIGHT_REST)): vol.All(
            [str], vol.Length(2, 2)
        ),
        vol.Optional(
            CONF_CONSIDERATION_MAX_MIN, default=DEFAULT_CONSIDERATION_MAX_MIN
        ): vol.Range(min=5, max=720),
        vol.Optional(CONF_KANAL_FREIGABE, default=dict): {
            str: {vol.In(("push", "speaker")): vol.In(URGENCY_LEVELS)},
        },
        vol.Optional(CONF_SPEAKER_SERVICE, default=DEFAULT_SPEAKER_SERVICE): str,
        vol.Optional(CONF_SPEAKER_DATA, default=dict): {
            str: vol.Any(str, int, float, bool)
        },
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
def parse(raw: dict[str, Any]) -> HouseConfig:
    """Validate *raw* (entry.data) and build the typed tree.

    Raises :class:`ConfigError` with all voluptuous messages on failure.
    """
    try:
        data = HOUSE_CONFIG_SCHEMA(raw)
    except vol.Invalid as err:
        raise ConfigError(str(err)) from err

    version = data["version"]
    if version != CONFIG_VERSION:
        raise ConfigError(f"unsupported config version {version}")

    g = data[CONF_GLOBAL]
    global_ = GlobalConfig(
        weather_entity=g.get(CONF_WEATHER_ENTITY),
        security_entity=g.get(CONF_SECURITY_ENTITY),
        security_armed_state=g[CONF_SECURITY_ARMED_STATE],
        persons=[
            PersonConfig(
                person=p[PERSON_CONF_PERSON],
                wake_time=p[PERSON_CONF_WECKZEIT],
                wake_time_weekend=p[PERSON_CONF_WECKZEIT_WOCHE],
                betten=[
                    BedSide(name=b["name"], side=b["side"], entity=b["entity"])
                    for b in p[PERSON_CONF_BETT_SEITEN]
                ],
            )
            for p in g[CONF_PERSONS]
        ],
        time_profiles=[
            TimeProfile(start=p["start"], end=p["end"], mode=p["mode"])
            for p in g[CONF_TIME_PROFILES]
        ],
        night_rest=(g[CONF_NIGHT_REST][0], g[CONF_NIGHT_REST][1]),
        consideration_max_min=g[CONF_CONSIDERATION_MAX_MIN],
        channel_grants=(
            {k: dict(v) for k, v in g[CONF_KANAL_FREIGABE].items()}
            or {k: dict(v) for k, v in KANAL_FREIGABE_DEFAULT.items()}
        ),
        speaker_service=g[CONF_SPEAKER_SERVICE],
        speaker_data=dict(g[CONF_SPEAKER_DATA]),
    )

    areas: dict[str, AreaConfig] = {}
    for area_id, a in data[CONF_AREAS].items():
        areas[area_id] = AreaConfig(
            area_id=area_id,
            area_class=a[CONF_CLASS],
            domains=dict(a[CONF_DOMAINS]),
            membership=list(a[CONF_MEMBERSHIP]),
            roles={k: list(v) for k, v in a[CONF_ROLES].items()},
            zones={
                name: ZoneConfig(presence=list(z["presence"]), lampen=list(z["lampen"]))
                for name, z in a[CONF_ZONES].items()
            },
            bounds=dict(a[CONF_BOUNDS]),
            learned=dict(a[CONF_LEARNED]),
            promote_after_min=a[CONF_AUFENTHALT_HOCH_MIN],
            demote_after_min=a[CONF_AUFENTHALT_RUECK_MIN],
        )

    edges = [
        Edge(sensor=e["sensor"], between=list(e["between"]))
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
            CONF_SECURITY_ENTITY: config.global_.security_entity,
            CONF_SECURITY_ARMED_STATE: config.global_.security_armed_state,
            CONF_PERSONS: [
                {
                    PERSON_CONF_PERSON: p.person,
                    PERSON_CONF_WECKZEIT: p.wake_time,
                    PERSON_CONF_WECKZEIT_WOCHE: p.wake_time_weekend,
                    PERSON_CONF_BETT_SEITEN: [
                        {"name": b.name, "side": b.side, "entity": b.entity}
                        for b in p.betten
                    ],
                }
                for p in config.global_.persons
            ],
            CONF_TIME_PROFILES: [
                {"start": p.start, "end": p.end, "mode": p.mode}
                for p in config.global_.time_profiles
            ],
            CONF_NIGHT_REST: list(config.global_.night_rest),
            CONF_CONSIDERATION_MAX_MIN: config.global_.consideration_max_min,
            CONF_KANAL_FREIGABE: {
                k: dict(v) for k, v in config.global_.channel_grants.items()
            },
            CONF_SPEAKER_SERVICE: config.global_.speaker_service,
            CONF_SPEAKER_DATA: dict(config.global_.speaker_data),
        },
        CONF_AREAS: {
            area_id: {
                CONF_CLASS: a.area_class,
                CONF_DOMAINS: dict(a.domains),
                CONF_MEMBERSHIP: list(a.membership),
                CONF_ROLES: {k: list(v) for k, v in a.roles.items()},
                CONF_ZONES: {
                    name: {"presence": list(z.presence), "lampen": list(z.lampen)}
                    for name, z in a.zones.items()
                },
                CONF_BOUNDS: dict(a.bounds),
                CONF_LEARNED: dict(a.learned),
                CONF_AUFENTHALT_HOCH_MIN: a.promote_after_min,
                CONF_AUFENTHALT_RUECK_MIN: a.demote_after_min,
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
                errors.append(f"graph edge {edge.sensor}: unknown area '{area}'")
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
        for zone_name, zone in area.zones.items():
            if area.area_class == "transit" and (zone.lampen or zone.presence):
                errors.append(
                    f"area '{area_id}': transit areas must not define "
                    f"zones ('{zone_name}')"
                )
    if errors:
        raise ConfigError("; ".join(errors))
