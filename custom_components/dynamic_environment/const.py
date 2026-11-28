"""Static registries, defaults and keys for Dynamic Environment.

Everything that defines the *shape* of the system lives here: mode registry,
area classes, domain catalog, role definitions, bound defaults and the entity
naming scheme. Runtime state never lives in this module — see coordinator.py.

Language note: mode names, area classes, roles and domain ids are
German-first identifiers (the DSL is our own invention); code, comments and
docstrings stay English.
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
CONF_SECURITY_ENTITY: Final = "security_entity"
CONF_SECURITY_ARMED_STATE: Final = "security_armed_state"
CONF_PERSONS: Final = "persons"

# Keys of an ``areas.<id>`` mapping
CONF_CLASS: Final = "klasse"
CONF_DOMAINS: Final = "domains"
CONF_MEMBERSHIP: Final = "teilnahme"
CONF_ROLES: Final = "rollen"
CONF_ZONES: Final = "zonen"
CONF_BOUNDS: Final = "schranken"
CONF_LEARNED: Final = "gelernt"

# Keys of the ``graph`` mapping
CONF_EDGES: Final = "kanten"

# ---------------------------------------------------------------------------
# Modes
# ---------------------------------------------------------------------------
MODE_AUTO: Final = "Auto"
MODE_ENERGIESPAR: Final = "Energiespar"
MODE_ABWESENHEIT: Final = "Abwesenheit"
MODE_SCHLAFEN: Final = "Schlafen"
MODE_KONZENTRIERT: Final = "Konzentriert"
MODE_AMBIENTE: Final = "Ambiente"
MODE_PARTY: Final = "Party"
MODE_MANUELL: Final = "Manuell"

# Sentinel of the room select: inherit from house resolution.
MODE_FOLLOW: Final = "Folge Haus"
# Sentinel of the transit-area select: derive purely from other areas.
MODE_DERIVE: Final = "Auto (leiten ab)"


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
#: Abwesenheit shares the lowest rank with Schlafen: both mean "house is at
#: rest"; the tie-break rule is documented in docs/decisions.md (D-2026-02).
MODE_REGISTRY: Final[dict[str, ModeSpec]] = {
    spec.name: spec
    for spec in (
        ModeSpec(MODE_ABWESENHEIT, rank=0),
        ModeSpec(MODE_SCHLAFEN, rank=0),
        ModeSpec(MODE_ENERGIESPAR, rank=1),
        ModeSpec(MODE_AUTO, rank=2),
        ModeSpec(MODE_KONZENTRIERT, rank=3),
        ModeSpec(MODE_AMBIENTE, rank=4),
        ModeSpec(MODE_PARTY, rank=5),
        ModeSpec(MODE_MANUELL, rank=None, house_selectable=True, room_selectable=True),
    )
}

HOUSE_MODE_OPTIONS: Final[tuple[str, ...]] = (
    MODE_AUTO,
    MODE_ENERGIESPAR,
    MODE_ABWESENHEIT,
    MODE_SCHLAFEN,
    MODE_MANUELL,
)

#: Priority of house-mode sources; first active source wins.
#: ``Manuell`` freezes resolution entirely. Alarmo is an optional bridge and
#: ships disabled (the reference instance has no Alarmo — see decisions D-2026-04).
HOUSE_MODE_SOURCES: Final[tuple[str, ...]] = ("manuell", "alarm", "zeit", "anwesenheit")

#: Time-profile entry: {from, to, mode} on the house level.
CONF_TIME_PROFILES: Final = "zeitprofile"

# ---------------------------------------------------------------------------
# Area classes
# ---------------------------------------------------------------------------
CLASS_BEWOHNT: Final = "bewohnt"
CLASS_GEMISCHT: Final = "gemischt"
CLASS_TRANSIT: Final = "transit"

AREA_CLASSES: Final[tuple[str, ...]] = (CLASS_BEWOHNT, CLASS_GEMISCHT, CLASS_TRANSIT)

#: Defaults for the ``gemischt`` promotion hysteresis (minutes).
DEFAULT_AUFENTHALT_HOCH_MIN: Final = 10
DEFAULT_AUFENTHALT_RUECK_MIN: Final = 15

CONF_AUFENTHALT_HOCH_MIN: Final = "aufenthalt_hoch_min"
CONF_AUFENTHALT_RUECK_MIN: Final = "aufenthalt_rueck_min"

# ---------------------------------------------------------------------------
# Domains (controller catalog)
# ---------------------------------------------------------------------------
DOMAIN_LICHT: Final = "licht"
DOMAIN_BESCHATTUNG: Final = "beschattung"
DOMAIN_HEIZUNG: Final = "heizung"
DOMAIN_AUFGABEN: Final = "aufgaben"
DOMAIN_BENACHRICHTIGUNG: Final = "benachrichtigung"

#: Enabled in v1 (order used by UI lists).
V1_DOMAINS: Final[tuple[str, ...]] = (
    DOMAIN_LICHT,
    DOMAIN_BESCHATTUNG,
    DOMAIN_HEIZUNG,
    DOMAIN_AUFGABEN,
    DOMAIN_BENACHRICHTIGUNG,
)

#: Planned for v2 — accepted by the config model but without controllers.
V2_DOMAINS: Final[tuple[str, ...]] = ("lueftung", "media", "energie")

ALL_DOMAINS: Final[tuple[str, ...]] = V1_DOMAINS + V2_DOMAINS

# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------
ROLE_HAUPTLICHT: Final = "hauptlicht"
ROLE_AMBIENTLICHT: Final = "ambientlicht"
ROLE_TASKLICHT: Final = "tasklicht"
ROLE_NACHTLICHT: Final = "nachtlicht"
ROLE_PRAEZENZ: Final = "praesenz"
ROLE_HELLIGKEIT: Final = "helligkeit"
ROLE_ROLLADEN: Final = "rolladen"
ROLE_FENSTERKONTAKT: Final = "fensterkontakt"
ROLE_THERMOSTATE: Final = "thermostate"
ROLE_CLEANER: Final = "cleaner"
ROLE_POWER_SENSOR: Final = "power_sensor"
ROLE_KONTAKT: Final = "kontakt"
ROLE_SPEAKER: Final = "speaker"
ROLE_PUSH_ZIEL: Final = "push_ziel"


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


ROLE_REGISTRY: Final[dict[str, RoleSpec]] = {
    spec.name: spec
    for spec in (
        RoleSpec(ROLE_HAUPTLICHT, (DOMAIN_LICHT,), ("light",)),
        RoleSpec(ROLE_AMBIENTLICHT, (DOMAIN_LICHT,), ("light",)),
        RoleSpec(ROLE_TASKLICHT, (DOMAIN_LICHT,), ("light",)),
        RoleSpec(ROLE_NACHTLICHT, (DOMAIN_LICHT,), ("light",)),
        RoleSpec(
            ROLE_PRAEZENZ,
            (DOMAIN_LICHT, DOMAIN_HEIZUNG, DOMAIN_AUFGABEN, DOMAIN_BENACHRICHTIGUNG),
            ("binary_sensor", "sensor"),
            ("motion", "occupancy", "presence"),
        ),
        RoleSpec(
            ROLE_HELLIGKEIT,
            (DOMAIN_LICHT, DOMAIN_BESCHATTUNG),
            ("sensor",),
            ("illuminance",),
        ),
        RoleSpec(ROLE_ROLLADEN, (DOMAIN_BESCHATTUNG,), ("cover",)),
        RoleSpec(
            ROLE_FENSTERKONTAKT,
            (DOMAIN_BESCHATTUNG, DOMAIN_HEIZUNG),
            ("binary_sensor",),
            ("window", "door"),
        ),
        RoleSpec(ROLE_THERMOSTATE, (DOMAIN_HEIZUNG,), ("climate",)),
        RoleSpec(ROLE_CLEANER, (DOMAIN_AUFGABEN,), ("vacuum",)),
        RoleSpec(
            ROLE_POWER_SENSOR,
            (DOMAIN_AUFGABEN,),
            ("sensor",),
            ("power", "energy"),
        ),
        RoleSpec(
            ROLE_KONTAKT, (DOMAIN_AUFGABEN,), ("switch", "binary_sensor", "sensor")
        ),
        RoleSpec(ROLE_SPEAKER, (DOMAIN_BENACHRICHTIGUNG,), ("media_player",)),
        RoleSpec(ROLE_PUSH_ZIEL, (DOMAIN_BENACHRICHTIGUNG,), ("notify",)),
    )
}


def roles_for_domain(domain: str) -> tuple[str, ...]:
    """All role names consumed by *domain*, in registry order."""
    return tuple(name for name, spec in ROLE_REGISTRY.items() if domain in spec.domains)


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


BOUNDS: Final[dict[str, BoundSpec]] = {
    spec.name: spec
    for spec in (
        # -- licht ---------------------------------------------------------
        BoundSpec("lux_min", DOMAIN_LICHT, 45, 0, 100000),
        BoundSpec("lux_max", DOMAIN_LICHT, 100, 0, 100000),
        BoundSpec("dimm_deckel_nacht", DOMAIN_LICHT, 20, 0, 100, unit="%"),
        BoundSpec("override_dauer", DOMAIN_LICHT, 90, 0, 720, unit="min"),
        BoundSpec("rücksicht_dimm_pct", DOMAIN_LICHT, 12, 0, 100, unit="%"),
        # -- beschattung ----------------------------------------------------
        BoundSpec("blend_lux_min", DOMAIN_BESCHATTUNG, 2000, 0, 100000, unit="lx"),
        BoundSpec("blend_lux_max", DOMAIN_BESCHATTUNG, 20000, 0, 200000, unit="lx"),
        BoundSpec("sonnenwinkel_min", DOMAIN_BESCHATTUNG, 10, -90, 90, unit="°"),
        BoundSpec("sonnenwinkel_max", DOMAIN_BESCHATTUNG, 45, -90, 90, unit="°"),
        # -- heizung ---------------------------------------------------------
        BoundSpec("eco_delta", DOMAIN_HEIZUNG, 2.0, 0, 10, step=0.5, unit="K"),
        BoundSpec("eco_tief_delta", DOMAIN_HEIZUNG, 5.0, 0, 10, step=0.5, unit="K"),
        BoundSpec("schlaf_delta", DOMAIN_HEIZUNG, 2.5, 0, 10, step=0.5, unit="K"),
        BoundSpec("eco_tief_min", DOMAIN_HEIZUNG, 60, 0, 1440, unit="min"),
        BoundSpec("kurz_weg_min", DOMAIN_HEIZUNG, 30, 0, 240, unit="min"),
        BoundSpec("rueckhol_puffer_min", DOMAIN_HEIZUNG, 20, 0, 240, unit="min"),
        BoundSpec("preset_halt_min", DOMAIN_HEIZUNG, 30, 0, 240, unit="min"),
        BoundSpec("absenk_hysterese_k", DOMAIN_HEIZUNG, 0.5, 0, 5, step=0.1, unit="K"),
        BoundSpec("aenderungen_max_tag", DOMAIN_HEIZUNG, 12, 0, 96),
        BoundSpec("frostschutz_min", DOMAIN_HEIZUNG, 5.0, 0, 15, step=0.5, unit="°C"),
        BoundSpec("rücksicht_delta", DOMAIN_HEIZUNG, 1.0, 0, 5, step=0.5, unit="K"),
        BoundSpec("eco_verzug_min", DOMAIN_HEIZUNG, 30, 0, 240, unit="min"),
        # -- aufgaben ----------------------------------------------------------
        BoundSpec("max_laufzeit", DOMAIN_AUFGABEN, 120, 5, 480, unit="min"),
        BoundSpec("zeit_start_stunde", DOMAIN_AUFGABEN, 10, 0, 23, unit="h"),
        BoundSpec("zeit_ende_stunde", DOMAIN_AUFGABEN, 20, 1, 24, unit="h"),
        BoundSpec("intervall_stunden", DOMAIN_AUFGABEN, 24, 1, 168, unit="h"),
        # -- benachrichtigung --------------------------------------------------
        BoundSpec("ducking_level", DOMAIN_BENACHRICHTIGUNG, 25, 0, 100, unit="%"),
    )
}

BOUNDS_BY_DOMAIN: Final[dict[str, tuple[str, ...]]] = {
    domain: tuple(b.name for b in BOUNDS.values() if b.domain == domain)
    for domain in ALL_DOMAINS
}

#: Global (not per-area) bounds/defaults
DEFAULT_RÜCKSICHT_MAX_MIN: Final = 120
CONF_RÜCKSICHT_MAX_MIN: Final = "rücksicht_max_min"

#: Notification channel grants per mode (plan §7): minimum urgency per channel,
#: ``nie`` blocks the channel entirely. Missing modes fall back to _FALLBACK.
#: Urgency ladder. ``nie`` sits above every urgency so a closed channel can
#: never be reached; an unknown grant value falls back to the same (closed).
KANAL_STUFEN: Final = {"info": 0, "wichtig": 1, "kritisch": 2, "nie": 99}
KANAL_FREIGABE_DEFAULT: Final = {
    MODE_AUTO: {"push": "info", "speaker": "info"},
    MODE_ENERGIESPAR: {"push": "info", "speaker": "nie"},
    MODE_KONZENTRIERT: {"push": "wichtig", "speaker": "nie"},
    MODE_AMBIENTE: {"push": "info", "speaker": "info"},
    MODE_PARTY: {"push": "info", "speaker": "info"},
    MODE_SCHLAFEN: {"push": "kritisch", "speaker": "nie"},
    MODE_ABWESENHEIT: {"push": "info", "speaker": "nie"},
    MODE_MANUELL: {"push": "wichtig", "speaker": "nie"},
}
KANAL_FREIGABE_FALLBACK: Final = {"push": "info", "speaker": "nie"}
CONF_KANAL_FREIGABE: Final = "kanal_freigabe"
#: Service used to deliver speaker announcements (default: Alexa announce).
CONF_SPEAKER_SERVICE: Final = "speaker_service"
DEFAULT_SPEAKER_SERVICE: Final = "notify.alexa_media"
CONF_SPEAKER_DATA: Final = "speaker_data"
DEFAULT_SPEAKER_DATA: Final = {"type": "announce"}

#: Night window used by aufgaben nachtruhe and notification stillzeit.
DEFAULT_NACTRUHE: Final = ("22:30", "06:30")
CONF_NACTRUHE: Final = "nachtruhe"

# ---------------------------------------------------------------------------
# Persons
# ---------------------------------------------------------------------------
#: Keys of one entry in ``global.persons``
PERSON_CONF_PERSON: Final = "person"
PERSON_CONF_WECKZEIT: Final = "weckzeit"  # HH:MM default; entity override optional
PERSON_CONF_WECKZEIT_WOCHE: Final = "weckzeit_wochenende"
PERSON_CONF_BETT_SEITEN: Final = "betten"  # [{name, seite, entity}]

# ---------------------------------------------------------------------------
# Entity naming scheme (docs/PLAN.md §11)
# ---------------------------------------------------------------------------
#: Every entity is named ``Dynamic Environment <flaeche> <merkmal>``; the
#: entity_id therefore becomes ``<platform>.dynamic_environment_<flaeche>_<merkmal>``.
ENTITY_NAME_PREFIX: Final = "dynamic_environment"


def entity_name(*parts: str) -> str:
    """Build the canonical entity name from lowercase parts."""
    return " ".join((ENTITY_NAME_PREFIX, *parts))


# Unique ids (stable across renames) --------------------------------------
UID_HAUS_MODUS: Final = "haus_modus"


def uid_area_mode(area_id: str) -> str:
    return f"{area_id}:modus"


def uid_area_bound(area_id: str, bound: str) -> str:
    return f"{area_id}:schranke:{bound}"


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
SERVICE_BENACHRICHTIGE: Final = "benachrichtige"
SERVICE_SETZE_OVERRIDE: Final = "setze_override"

# ---------------------------------------------------------------------------
# House facts (global fact keys used by the rule engine)
# ---------------------------------------------------------------------------
FACT_HAUS_MODUS: Final = "haus.modus"
FACT_AT_HOME: Final = "haus.anwesend"
FACT_SECURITY: Final = "haus.sicherheit"
FACT_ENERGIEPREIS: Final = "energiepreis"

# Area fact keys (suffix; access via ``area.<key>`` in rules)
FACT_AREA_MODE: Final = "modus"
FACT_AREA_ABGELEITET: Final = "abgeleiteter_modus"
FACT_AREA_CLASS: Final = "klasse"
FACT_AREA_BELEGT: Final = "belegt"
FACT_AREA_BELEGT_SEIT: Final = "belegt_seit_min"
FACT_AREA_LUX: Final = "lux"
FACT_AREA_TEMP: Final = "temp_ist"
FACT_AREA_PRESET: Final = "preset"
FACT_AREA_PERSONEN: Final = "personen_im_raum"
FACT_AREA_RÜCKSICHT: Final = "rücksicht"
FACT_AREA_OVERRIDE: Final = "override"
FACT_AREA_ERWARTET_AB: Final = "erwartet_ab_min"

# ---------------------------------------------------------------------------
# Misc runtime constants
# ---------------------------------------------------------------------------
#: Batch window for state-change driven recomputation (seconds).
TICK_DEBOUNCE_S: Final = 1.0
#: Periodic tick for time-driven logic (minutes).
PERIODIC_TICK_MIN: Final = 1

#: Storage folder below the HA config dir for user rulesets and exports.
DATA_DIR: Final = "dynamic_environment"
RULESETS_USER_DIR: Final = "rulesets-nutzer"

#: Signal names on the HA dispatcher
SIGNAL_CONFIG_CHANGED: Final = f"{DOMAIN}_config_changed"
SIGNAL_AREAS_UPDATED: Final = f"{DOMAIN}_areas_updated"
