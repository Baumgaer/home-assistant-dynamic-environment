"""Environment editor backend (panel + REST API + machine schema).

Serves a build-step-free vanilla-JS panel (``editor_panel/``) registered
through ``panel_custom`` and an authenticated REST API for the whole
house: the full configuration (``config`` GET/POST, D-2026-23), per-area
windows (D-2026-20) and user rulesets in
``<config>/dynamic_environment/rulesets-user/``.

The schema exposed at ``GET .../schema`` is the single machine-readable
description of the DSL for the UI: facts, operators, per-domain actions.
``tests/test_rules.py`` pins it against the real interpreter and the DSL
docs, so the editor cannot silently drift away from the engine.

YAML round trip: the editor reads files with a SafeLoader that keeps the
``!not`` tag as a plain ``{"!not": …}`` dict (JSON-safe) and writes them
back with a matching dumper representer — the builder UI therefore never
sees YAML syntax at all; the server emits it.
"""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any

import yaml
from aiohttp import web
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import (
    ALL_DOMAINS,
    AREA_CLASSES,
    BOUNDS,
    COVER_PERCENT_BOUNDS,
    DATA_DIR,
    DOMAIN,
    DOMAIN_SHADING,
    LIGHT_TYPES,
    MODE_REGISTRY,
    ROLE_BLINDS,
    ROLE_REGISTRY,
    RULESETS_USER_DIR,
)
from .engine.rules import RuleError, load_rules
from .models import ConfigError, WindowConfig
from .models import dump as dump_config
from .models import parse as parse_config
from .units import to_display

_LOGGER = logging.getLogger(__name__)

PANEL_PATH = "dynamic-environment-editor"
STATIC_URL = "/dynamic_environment_editor_static"
API_BASE = "/api/dynamic_environment_editor"

#: entry ids whose save is waiting to be applied (D-2026-99). The editor
#: save reloads the entry; module state survives that reload, so the new
#: coordinator can pick the flag up during its setup and re-assert what
#: the saved configuration asks for instead of waiting for an event.
_PENDING_APPLY: set[str] = set()

#: beats between the reloaded setup and the re-assert — the setup itself
#: already awaited its first tick and the platform forwarding, and the
#: tick's own debounce is the settling beat, so the re-assert goes out
#: with the loop turn right after setup completes
APPLY_AFTER_SAVE_S = 0


def consume_editor_save(entry_id: str) -> bool:
    """True once per editor save — the fresh setup applies it and forgets."""
    if entry_id in _PENDING_APPLY:
        _PENDING_APPLY.discard(entry_id)
        return True
    return False


# filenames may legitimately contain umlauts
_FILE_RE = re.compile(
    r"^[A-Za-z0-9ÄÖÜäöüß][A-Za-z0-9ÄÖÜäöüß._-]*\.ya?ml$"  # english-ok
)

_PANEL_FLAG = "editor_registered"
_STATIC_FLAG = "editor_static_registered"
#: changes on every HA start — see module_url (cache-busting for panel.js)
_MODULE_TOKEN = int(time.time())


# ---------------------------------------------------------------------------
# !not round trip (JSON-safe dict <-> YAML tag)
# ---------------------------------------------------------------------------
class NotTag(dict):
    """Marker subclass rendered as the ``!not`` YAML tag."""

    def __init__(self, inner: Any) -> None:
        super().__init__()
        self.inner = inner


class _EditorLoader(yaml.SafeLoader):
    """SafeLoader that keeps ``!not`` as a JSON-safe ``NotTag``."""


def _not_constructor(loader: yaml.SafeLoader, node: yaml.Node) -> NotTag:
    if isinstance(node, yaml.SequenceNode):
        return NotTag(loader.construct_sequence(node, deep=True))
    if isinstance(node, yaml.MappingNode):
        return NotTag(loader.construct_mapping(node, deep=True))
    return NotTag(loader.construct_scalar(node))


_EditorLoader.add_constructor("!not", _not_constructor)


class _EditorDumper(yaml.SafeDumper):
    """SafeDumper that renders :class:`NotTag` as ``!not <payload>``."""


def _not_representer(dumper: yaml.Dumper, data: NotTag) -> yaml.Node:
    inner = data.inner
    if isinstance(inner, dict):
        return dumper.represent_mapping("!not", inner)
    if isinstance(inner, list):
        return dumper.represent_sequence("!not", inner)
    return dumper.represent_scalar("!not", str(inner))


_EditorDumper.add_representer(NotTag, _not_representer)


def _jsonable(value: Any) -> Any:
    """Convert NotTags (deep) into ``{"!not": …}`` dicts for the API."""
    if isinstance(value, NotTag):
        return {"!not": _jsonable(value.inner)}
    if isinstance(value, dict):
        # YAML 1.1 turns bare ``on:``/``off:`` keys into booleans — the UI
        # contract is the plain spelling again (D-2026-20 follow-up).
        return {
            ("on" if k is True else "off" if k is False else str(k)): _jsonable(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, tuple):
        return [_jsonable(v) for v in value]
    return value


def _from_json(value: Any) -> Any:
    """Convert ``{"!not": …}`` dicts (deep) back into NotTags for dumping."""
    if isinstance(value, dict):
        if set(value) == {"!not"}:
            return NotTag(_from_json(value["!not"]))
        return {k: _from_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_json(v) for v in value]
    return value


def dump_rules_yaml(rules: list[dict[str, Any]]) -> str:
    """Serialize builder-model rules (plain JSON dicts) back to DSL YAML."""
    return yaml.dump(
        _from_json(rules),
        Dumper=_EditorDumper,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=100,
    )


def parse_rules_yaml(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse DSL text for the UI. Returns (JSON-safe rules, error list)."""
    try:
        raw = yaml.load(text, Loader=_EditorLoader)
    except yaml.YAMLError as err:
        return [], [f"YAML-error: {err}"]
    if raw is None:
        return [], []
    if not isinstance(raw, list):
        return [], ["The top level must be a list of rules."]
    try:
        load_rules(text, source="editor")
    except RuleError as err:
        return _jsonable(raw), [str(err)]
    return _jsonable(raw), []


# ---------------------------------------------------------------------------
# Machine schema (UI single source; pinned against engine + docs by tests)
# ---------------------------------------------------------------------------
OPERATORS = [
    {"id": "equals", "label": "is"},
    {"id": "not_equals", "label": "is not"},
    {"id": "above", "label": "greater than"},
    {"id": "at_least", "label": "greater or equal"},
    {"id": "below", "label": "less than"},
    {"id": "at_most", "label": "less or equal"},
    {"id": "between", "label": "between (incl.)"},
]

WEATHER_STATES = [
    "clear-night",
    "cloudy",
    "exceptional",
    "fog",
    "foggy-rainy",
    "hail",
    "lightning",
    "lightning-rainy",
    "partlycloudy",
    "pouring",
    "rainy",
    "snowy",
    "snowy-rainy",
    "sunny",
    "windy",
    "windy-variant",
]

HEATING_PRESETS = ["comfort", "eco", "eco_deep", "sleep", "frost"]

Facts = tuple[dict[str, Any], ...]

EDITOR_FACTS: Facts = (
    # -- house scope ---------------------------------------------------------
    {
        "key": "house.mode",
        "scope": "house",
        "type": "mode",
        "label": "House mode",
    },
    {
        "key": "house.at_home",
        "scope": "house",
        "type": "bool",
        "label": "Anyone at home",
    },
    {
        "key": "house.security",
        "scope": "house",
        "type": "text",
        "label": "Security mode (alarm)",
    },
    {
        "key": "sun.elevation",
        "scope": "house",
        "type": "degrees",
        "label": "Sun · elevation above horizon (°)",
        "helper": "sun_elevation",
        "min": -20,
        "max": 90,
    },
    {
        "key": "sun.azimuth",
        "scope": "house",
        "type": "degrees",
        "label": "Sun · azimuth (°, 0 = north)",
        "helper": "azimuth",
        "min": 0,
        "max": 360,
    },
    {
        "key": "weather.state",
        "scope": "house",
        "type": "select",
        "label": "Weather state",
        "options": WEATHER_STATES,
    },
    {
        "key": "outdoor.lux",
        "scope": "house",
        "type": "number",
        "label": "Outdoor brightness (lx)",
        "min": 0,
        "max": 120000,
    },
    {
        "key": "outdoor.uv_index",
        "scope": "house",
        "type": "number",
        "label": "Sun strength (UV index)",
        "min": 0,
        "max": 12,
    },
    {
        "key": "outdoor.temperature",
        "scope": "house",
        "type": "number",
        "label": "Outdoor temperature (°C)",
        "min": -30,
        "max": 50,
    },
    {
        "key": "energy_price",
        "scope": "house",
        "type": "number",
        "label": "Energy price (ct/kWh)",
        "min": -50,
        "max": 100,
    },
    # -- area scope ----------------------------------------------------------
    {"key": "area.mode", "scope": "area", "type": "mode", "label": "Room mode"},
    {
        "key": "area.derived_mode",
        "scope": "area",
        "type": "text",
        "label": "Derived mode (transit rooms only)",
    },
    {
        "key": "area.class",
        "scope": "area",
        "type": "class",
        "label": "Room class",
        "options": list(AREA_CLASSES),
    },
    {
        "key": "area.occupied",
        "scope": "area",
        "type": "bool",
        "label": "Room occupied",
    },
    {
        "key": "area.occupied_for_min",
        "scope": "area",
        "type": "number",
        "label": "Occupied for (minutes)",
        "min": 0,
        "max": 1440,
    },
    {
        "key": "area.away_in_min",
        "scope": "area",
        "type": "number",
        "label": "Expected away in (minutes)",
        "min": 0,
        "max": 1440,
    },
    {
        "key": "area.lux",
        "scope": "area",
        "type": "number",
        "label": "Room brightness (lx)",
        "min": 0,
        "max": 120000,
    },
    {
        "key": "area.temperature",
        "scope": "area",
        "type": "number",
        "label": "Room temperature (°C)",
        "min": 5,
        "max": 35,
    },
    {
        "key": "area.preset",
        "scope": "area",
        "type": "select",
        "label": "Current heating preset",
        "options": HEATING_PRESETS,
    },
    {
        "key": "area.people_in_room",
        "scope": "area",
        "type": "number",
        "label": "People in room",
        "min": 0,
        "max": 20,
    },
    {
        "key": "area.consideration",
        "scope": "area",
        "type": "bool",
        "label": "Consideration active",
    },
    {
        "key": "area.sleeping",
        "scope": "area",
        "type": "bool",
        "label": "Someone sleeps here (asleep bed or sleep zone)",
    },
    {
        "key": "area.override",
        "scope": "area",
        "type": "bool",
        "label": "Manual override window active",
    },
)

ACTIONS: dict[str, tuple[dict[str, Any], ...]] = {
    "lighting": (
        {"key": "on", "type": "bool", "label": "Light on/off"},
        {
            "key": "brightness_pct",
            "type": "number",
            "label": "Brightness (%)",
            "min": 0,
            "max": 100,
        },
        {
            "key": "dimm_frac",
            "type": "number",
            "label": "Dim factor (share of upper cap)",
            "min": 0,
            "max": 1,
            "step": 0.05,
        },
        {
            "key": "color_hue",
            "type": "degrees",
            "label": "Color hue (°)",
            "min": 0,
            "max": 360,
        },
        {"key": "nightlight_only", "type": "bool", "label": "Night light only"},
        {"key": "zone_only", "type": "bool", "label": "This light zone only"},
    ),
    "shading": (
        {
            "key": "position",
            "type": "number",
            "label": "Position (0 = open, 100 = closed)",
            "min": 0,
            "max": 100,
        },
    ),
    "heating": (
        {
            "key": "preset",
            "type": "select",
            "label": "Heating preset",
            "options": HEATING_PRESETS,
        },
    ),
    "notifications": (
        {"key": "message", "type": "text", "label": "Message (required)"},
        {
            "key": "urgency",
            "type": "select",
            "label": "Urgency",
            "options": ["info", "warning", "critical"],
        },
    ),
    "tasks": ({"key": "on", "type": "bool", "label": "Start (on) / stop run (off)"},),
}

RELEASE_TOKENS: dict[str, list[str]] = {"shading": ["open", "closed"]}

DOMAIN_LABELS = {
    "lighting": "Lighting",
    "shading": "Shading",
    "heating": "Heating",
    "notifications": "Notifications",
    "tasks": "Tasks",
}


def build_schema() -> dict[str, Any]:
    """The machine-readable DSL description the panel UI renders from."""
    return {
        "domains": [
            {"id": d, "label": DOMAIN_LABELS.get(d, d), "actions": list(ACTIONS[d])}
            for d in ALL_DOMAINS
            if d in ACTIONS  # v2 domains without a controller stay unwritable
        ],
        "facts": list(EDITOR_FACTS),
        "operators": list(OPERATORS),
        "modes": list(MODE_REGISTRY),
        "classes": list(AREA_CLASSES),
        "release": RELEASE_TOKENS,
        "hint": (
            "File order is priority: the last matching rule wins. "
            "Unknown facts or values never satisfy a rule."
        ),
    }


# ---------------------------------------------------------------------------
# File helpers
# ---------------------------------------------------------------------------
def _user_dir(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(DATA_DIR, RULESETS_USER_DIR))


def _safe_name(name: str) -> str:
    if not _FILE_RE.fullmatch(name) or ".." in name:
        raise ValueError(f"invalid file name: {name!r}")
    return name


def _list_dir(directory: Path) -> list[dict[str, Any]]:
    out = []
    if not directory.is_dir():
        return out
    for path in sorted(directory.glob("*.yaml")) + sorted(directory.glob("*.yml")):
        try:
            text = path.read_text("utf-8")
        except OSError as err:
            out.append({"file": path.name, "errors": [f"unreadable: {err}"]})
            continue
        _rules_parsed, errors = parse_rules_yaml(text)
        out.append(
            {
                "file": path.name,
                "count": len(_rules_parsed),
                "errors": errors,
                "bytes": path.stat().st_size,
            }
        )
    return out


def _coordinator_or_none(hass: HomeAssistant):
    for coord in (hass.data.get(DOMAIN, {})).get("entries", {}).values():
        return coord
    return None


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------
class _EditorView(HomeAssistantView):
    """Base: auth required, admins only, coordinator access."""

    requires_auth = True

    def _guard(self, request) -> None:
        # HA's auth middleware already answers 401 for anonymous or
        # expired-token requests before any view runs — so a request
        # that reaches here is signed in. A non-admin must not be
        # reported as "not signed in": that is a 403 (field report
        # conflated the two symptoms).
        user = request.get("hass_user")
        if user is None:
            raise self.unauthorized()
        if not user.is_admin:
            raise web.HTTPForbidden(text="Admin rights required.")

    def _fail(self, message: str, status: int = 400) -> Any:
        return self.json_message(message, status_code=status)


class SchemaView(_EditorView):
    url = f"{API_BASE}/schema"
    name = "dynamic_environment:editor:schema"

    async def get(self, request):
        self._guard(request)
        return self.json(build_schema())


class StringsView(_EditorView):
    """Editor UI strings for the requester's language.

    ``strings.json`` (English master) deep-merged with the language file
    when one exists, so the panel always gets a complete catalogue.
    """

    url = f"{API_BASE}/strings"
    name = "dynamic_environment:editor:strings"

    async def get(self, request):
        self._guard(request)
        lang = (request.query.get("lang") or "en").split("-", 1)[0]
        if not re.fullmatch(r"[a-z]{2}", lang):
            lang = "en"
        base_dir = Path(__file__).parent

        def read(path: Path) -> dict:
            try:
                return json.loads(path.read_text("utf-8"))
            except (OSError, ValueError):
                return {}

        def load() -> tuple[dict, dict]:
            master = read(base_dir / "strings.json")
            overlay = (
                master
                if lang == "en"
                else read(base_dir / "translations" / f"{lang}.json")
            )
            return master, overlay

        master, overlay = await request.app["hass"].async_add_executor_job(load)

        def merge(a: dict, b: dict) -> dict:
            out = {**a, **b}
            for key in a.keys() & b.keys():
                if isinstance(a[key], dict) and isinstance(b[key], dict):
                    out[key] = merge(a[key], b[key])
            return out

        return self.json(merge(master, overlay))


class RulesetsView(_EditorView):
    url = f"{API_BASE}/rulesets"
    name = "dynamic_environment:editor:rulesets"

    async def get(self, request):
        self._guard(request)
        hass = request.app["hass"]
        user_dir = _user_dir(hass)
        (user,) = await hass.async_add_executor_job(lambda: (_list_dir(user_dir),))
        return self.json({"user": user})


class RulesetView(_EditorView):
    url = f"{API_BASE}/ruleset/{{file}}"
    name = "dynamic_environment:editor:ruleset"

    async def get(self, request, file: str):
        self._guard(request)
        hass = request.app["hass"]
        try:
            name = _safe_name(file)
        except ValueError as err:
            return self._fail(str(err))
        path = _user_dir(hass) / name

        def read() -> str | None:
            if path.is_file():
                return path.read_text("utf-8")
            return None

        text = await hass.async_add_executor_job(read)
        if text is None:
            return self._fail("File not found", 404)
        rules, errors = parse_rules_yaml(text)
        return self.json(
            {
                "file": name,
                "text": text,
                "rules": rules,
                "errors": errors,
            }
        )

    async def post(self, request, file: str):
        self._guard(request)
        hass = request.app["hass"]
        try:
            name = _safe_name(file)
            body = await request.json()
        except ValueError as err:  # bad filename or bad JSON body
            return self._fail(f"Invalid request: {err}")

        if "rules" in body:
            try:
                text = dump_rules_yaml(body["rules"])
            except Exception as err:
                return self._fail(f"Serialization failed: {err}")
        elif "text" in body:
            text = str(body["text"])
        else:
            return self._fail("Body needs 'rules' or 'text'")

        _rules_parsed, errors = parse_rules_yaml(text)
        if errors:
            return self.json({"ok": False, "errors": errors}, status_code=400)

        path = _user_dir(hass) / name

        def write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, "utf-8")

        await hass.async_add_executor_job(write)
        coord = _coordinator_or_none(hass)
        reload_errors = await coord.async_reload_rules() if coord else []
        _LOGGER.info("editor saved ruleset %s", name)
        return self.json({"ok": True, "text": text, "errors": reload_errors})

    async def delete(self, request, file: str):
        self._guard(request)
        hass = request.app["hass"]
        try:
            name = _safe_name(file)
        except ValueError as err:
            return self._fail(str(err))
        path = _user_dir(hass) / name

        def remove() -> bool:
            if path.is_file():
                path.unlink()
                return True
            return False

        if not await hass.async_add_executor_job(remove):
            return self._fail("File not found", 404)
        coord = _coordinator_or_none(hass)
        reload_errors = await coord.async_reload_rules() if coord else []
        return self.json({"ok": True, "errors": reload_errors})


def _window_dict(w: WindowConfig) -> dict:
    return {
        "id": w.id,
        "cover": w.cover,
        "kind": w.kind,
        "shading": w.shading,
        "night": w.night,
        "down_at": w.down_at,
        "down_time": w.down_time,
        "up_at": w.up_at,
        "up_time": w.up_time,
        "cover_position_mode": w.cover_position_mode,
        "contact": w.contact,
        "azimuth": w.azimuth,
        "sector": w.sector,
        "position": w.position,
        "pos_min": w.pos_min,
        "pos_max": w.pos_max,
    }


def _prune_removed_areas(
    hass: HomeAssistant, entry: ConfigEntry, current, candidate
) -> None:
    """Remove entity-registry entries of areas the candidate dropped.

    Without this, entities of a removed area would linger as orphan
    ``unavailable`` entities after the reload (HA keeps registry entries
    whose integration stopped providing them).
    """
    gone = set(current.areas) - set(candidate.areas)
    if not gone:
        return
    from homeassistant.helpers import entity_registry as entity_registry

    registry = entity_registry.async_get(hass)
    needle = f"{DOMAIN}:{entry.entry_id}:"
    for _entity_id, reg_entry in list(registry.entities.items()):
        if reg_entry.config_entry_id != entry.entry_id:
            continue
        uid = reg_entry.unique_id or ""
        if not uid.startswith(needle):
            continue
        if uid[len(needle) :].split(":", 1)[0] in gone:
            registry.async_remove(reg_entry.entity_id)


class ConfigView(_EditorView):
    """Full house configuration for the Environment editor (D-2026-23).

    GET returns the raw entry data plus the HA area registry (so the panel
    can offer unconfigured areas); POST validates the complete candidate
    through :func:`models.parse` — the very gate the config flow and the
    import service use — persists it and reloads the entry, which re-
    creates entities for added areas and drops the removed ones' on reload.
    Unknown/untouched keys survive round trips because the panel mutates
    the GET payload in place instead of rebuilding it.
    """

    url = f"{API_BASE}/config"
    name = "dynamic_environment:editor:config"

    async def get(self, request):
        self._guard(request)
        hass = request.app["hass"]
        coord = _coordinator_or_none(hass)
        if coord is None:
            return self._fail("No configured Dynamic Environment entry", 409)
        from homeassistant.helpers import area_registry as area_registry
        from homeassistant.helpers import floor_registry as floor_registry

        from .config_flow import _discovery
        from .const import (
            DEFAULT_DEMOTE_AFTER_MIN,
            DEFAULT_PROMOTE_AFTER_MIN,
            V1_DOMAINS,
        )

        configured = set(coord.config.areas)
        excluded = frozenset(coord.config.global_.excluded_entities)
        registry = area_registry.async_get(hass)
        ha_areas = [
            {
                "id": area.id,
                "name": area.name,
                "floor_id": getattr(area, "floor_id", None),
                "icon": getattr(area, "icon", None),
                "configured": area.id in configured,
            }
            for area in sorted(
                registry.async_list_areas(), key=lambda a: a.name.lower()
            )
        ]
        # configured ids that no longer exist in the area registry
        # (deleted areas) stay visible so the editor can drop them
        known = {a["id"] for a in ha_areas}
        ha_areas.extend(
            {
                "id": area_id,
                "name": area_id,
                "floor_id": None,
                "configured": True,
                "ghost": True,
            }
            for area_id in sorted(configured - known)
        )
        # the floor registry: rooms group under their floor, a room with no
        # floor id lands in the editor's "unassigned" shelf (D-2026-76)
        ha_floors = [
            {
                "id": floor.floor_id,
                "name": floor.name,
                "level": getattr(floor, "level", None),
                "icon": getattr(floor, "icon", None),
            }
            for floor in sorted(
                floor_registry.async_get(hass).async_list_floors(),
                key=lambda f: (
                    f.level if f.level is not None else 0,
                    f.name.lower(),
                ),
            )
        ]
        proposals = {a["id"]: _discovery(hass, a["id"], excluded) for a in ha_areas}
        # what lives in each configured room (D-2026-75): the editor's
        # entity list is the auto-discovery view — every entity here takes
        # part unless the room opted it out, so the panel lists exactly
        # what the coordinator would pick up
        from homeassistant.helpers import device_registry as dev_reg_mod
        from homeassistant.helpers import entity_registry as ent_reg_mod

        from .auto_discovery import AUTO_DOMAINS

        ent_reg = ent_reg_mod.async_get(hass)
        dev_reg = dev_reg_mod.async_get(hass)
        # the helper groups this house created (D-2026-125) mirror its
        # own decisions - outputs, and an output is never a device to
        # wire (D-2026-133 doctrine): the editor lists no helper it owns,
        # nowhere (D-2026-135). The panel cannot read unique ids, so the
        # ids ride along for its own live pickers.
        owned_helpers = {
            helper.entry_id
            for helper in hass.config_entries.async_entries("group")
            if (helper.unique_id or "").startswith(f"{DOMAIN}:")
        }
        owned_entities = sorted(
            entry.entity_id
            for entry in ent_reg.entities.values()
            if entry.config_entry_id in owned_helpers
        )
        owned = set(owned_entities)
        # every registry area counts (D-2026-77) — a room the user never
        # opened still lists what auto-discovery would pick up
        all_area_ids = {a["id"] for a in ha_areas}
        area_entities: dict[str, list[dict]] = {}
        for entry in ent_reg.entities.values():
            if entry.disabled_by or entry.hidden_by:
                continue
            entity_id = entry.entity_id
            if entity_id in owned:
                continue  # a group this house made is no device to wire
            domain = entity_id.split(".", 1)[0]
            if domain not in AUTO_DOMAINS or ".dynamic_environment_" in entity_id:
                continue
            area_id = entry.area_id
            if area_id is None and entry.device_id:
                dev = dev_reg.async_get(entry.device_id)
                area_id = dev.area_id if dev else None
            if area_id not in all_area_ids:
                continue
            state = hass.states.get(entity_id)
            devclass = (
                (state.attributes.get("device_class") if state else None)
                or entry.device_class
                or entry.original_device_class
            )
            area_entities.setdefault(area_id, []).append(
                {
                    "id": entity_id,
                    "domain": domain,
                    "name": (state.attributes.get("friendly_name") if state else None)
                    or entity_id,
                    "device_class": devclass,
                }
            )
        for rows in area_entities.values():
            rows.sort(key=lambda r: (r["domain"], r["name"].lower()))
        # the unit temperatures speak on this instance (D-2026-101) —
        # the same unit system the dashboard thermostats use
        unit_of = hass.config.units.temperature_unit
        meta = {
            "classes": sorted(AREA_CLASSES),
            "domains": list(V1_DOMAINS),
            "modes": list(MODE_REGISTRY),
            "light_types": list(LIGHT_TYPES),
            "promote_after_min": DEFAULT_PROMOTE_AFTER_MIN,
            "demote_after_min": DEFAULT_DEMOTE_AFTER_MIN,
            "roles": {
                name: {
                    "prefixes": list(spec.entity_prefixes),
                    "device_classes": list(spec.device_classes),
                    "domains": list(spec.domains),
                    "ui": spec.ui,
                }
                for name, spec in ROLE_REGISTRY.items()
            },
            # shading percents the household compares with cover cards:
            # the panel mirrors these to the room's counting direction
            # (D-2026-100), whose verdict travels right here
            "cover_from_open": {
                cover: coord.cover_from_open(cover)
                for cover in sorted(
                    {
                        w.cover
                        for area in coord.config.areas.values()
                        for w in area.all_windows()
                        if w.cover
                    }
                    | {
                        cover
                        for area in coord.config.areas.values()
                        for cover in area.role(ROLE_BLINDS)
                    }
                )
            },
            "bounds": {
                name: {
                    "domain": spec.domain,
                    # temperature bounds arrive in the instance's unit
                    # system (D-2026-101) — the panel only converts the
                    # typed and stored figures, the frame around them
                    # (default, range, step, unit) is already converted;
                    # fraction bounds arrive as percent the same way
                    # (D-2026-168)
                    "default": (
                        to_display(spec.default, unit_of, spec.temp == "delta")
                        if spec.temp
                        else (
                            round(spec.default * 100, 4) if spec.pct else spec.default
                        )
                    ),
                    "min": (
                        to_display(spec.min, unit_of, spec.temp == "delta")
                        if spec.temp
                        else (round(spec.min * 100, 4) if spec.pct else spec.min)
                    ),
                    "max": (
                        to_display(spec.max, unit_of, spec.temp == "delta")
                        if spec.temp
                        else (round(spec.max * 100, 4) if spec.pct else spec.max)
                    ),
                    # a step is always a difference
                    "step": (
                        to_display(spec.step, unit_of, True)
                        if spec.temp
                        else (round(spec.step * 100, 4) if spec.pct else spec.step)
                    ),
                    "unit": unit_of if spec.temp else spec.unit,
                    "temp": spec.temp,
                    "pct": spec.pct,
                    "dash": name in COVER_PERCENT_BOUNDS,
                    "ui": spec.ui,
                    "group": spec.group,
                }
                for name, spec in BOUNDS.items()
            },
        }
        return self.json(
            {
                # the normalised tree, not the raw entry data: the panel
                # then never sees a retired layout (D-2026-74 lifts stored
                # area zones into the global library right here) and always
                # edits one shape — the in-place-mutate-then-POST contract
                # holds, parse() is still the only gate on the way back in
                "config": dump_config(coord.config),
                "ha_areas": ha_areas,
                "ha_floors": ha_floors,
                "area_entities": area_entities,
                "proposals": proposals,
                # the panel's own live pickers cannot read unique ids, so
                # they hide these by id (D-2026-135)
                "owned_entities": owned_entities,
                "meta": meta,
            }
        )

    async def post(self, request):
        self._guard(request)
        hass = request.app["hass"]
        coord = _coordinator_or_none(hass)
        if coord is None:
            return self._fail("No configured Dynamic Environment entry", 409)
        try:
            body = await request.json()
        except ValueError as err:
            return self._fail(f"Invalid request: {err}")
        if not isinstance(body, dict):
            return self._fail("Body must be the configuration object")
        try:
            candidate = parse_config(dict(body))  # the one validation gate
        except ConfigError as err:
            return self._fail(f"Configuration rejected: {err}", 422)
        _prune_removed_areas(hass, coord.entry, coord.config, candidate)
        _PENDING_APPLY.add(coord.entry.entry_id)  # D-2026-99 see below
        hass.config_entries.async_update_entry(coord.entry, data=dict(body))
        hass.async_create_task(hass.config_entries.async_reload(coord.entry.entry_id))
        _LOGGER.info("editor wrote the house configuration (entry reloading)")
        return self.json({"ok": True})


class WindowsView(_EditorView):
    """Per-area window configuration (D-2026-20) for the compass dialog."""

    url = f"{API_BASE}/windows"
    name = "dynamic_environment:editor:windows"

    async def get(self, request):
        self._guard(request)
        hass = request.app["hass"]
        coord = _coordinator_or_none(hass)
        if coord is None:
            return self._fail("No configured Dynamic Environment entry", 409)
        from homeassistant.helpers import area_registry as area_registry

        registry = area_registry.async_get(hass)
        areas = []
        for area_id, area in coord.config.areas.items():
            ha_area = registry.async_get_area(area_id)
            areas.append(
                {
                    "area_id": area_id,
                    "name": ha_area.name if ha_area else area_id,
                    "shading": area.domain_enabled(DOMAIN_SHADING),
                    "windows": [_window_dict(w) for w in area.windows],
                }
            )
        return self.json({"areas": areas})


class WindowsAreaView(_EditorView):
    """Replace one area's windows — saved only if the model accepts them."""

    url = f"{API_BASE}/windows/{{area_id}}"
    name = "dynamic_environment:editor:windows_area"

    async def post(self, request, area_id: str):
        self._guard(request)
        hass = request.app["hass"]
        coord = _coordinator_or_none(hass)
        if coord is None:
            return self._fail("No configured Dynamic Environment entry", 409)
        if area_id not in coord.config.areas:
            return self._fail(f"Unknown area '{area_id}'", 404)
        try:
            body = await request.json()
        except ValueError as err:
            return self._fail(f"Invalid request: {err}")
        raw_windows = body.get("windows")
        if not isinstance(raw_windows, list):
            return self._fail("Body needs 'windows' (list)")
        try:
            windows = [
                WindowConfig(
                    id=str(w["id"]),
                    cover=(None if w.get("cover") in (None, "") else str(w["cover"])),
                    kind="door" if w.get("kind") == "door" else "window",
                    shading=bool(w.get("shading", True)),
                    night=bool(w.get("night", True)),
                    down_at=str(w.get("down_at", "dusk")),
                    down_time=str(w.get("down_time", "22:00")),
                    up_at=str(w.get("up_at", "dawn")),
                    up_time=str(w.get("up_time", "07:00")),
                    cover_position_mode=str(w.get("cover_position_mode", "auto")),
                    contact=(
                        None if w.get("contact") in (None, "") else str(w["contact"])
                    ),
                    azimuth=float(
                        180 if w.get("azimuth") in (None, "") else w["azimuth"]
                    ),
                    sector=float(w.get("sector", 90)),
                    position=(
                        None
                        if w.get("position") in (None, "")
                        else float(w["position"])
                    ),
                    pos_min=float(w.get("pos_min", 0)),
                    pos_max=float(w.get("pos_max", 100)),
                )
                for w in raw_windows
            ]
        except (ConfigError, KeyError, TypeError, ValueError) as err:
            return self._fail(f"Invalid window: {err}")

        def apply(cfg) -> None:  # cfg: HouseConfig
            cfg.areas[area_id].windows = windows

        try:
            coord.store.mutate(apply)  # full parse gate — duplicates, role clashes
        except ConfigError as err:
            return self._fail(str(err))
        await coord.force_recompute()
        _LOGGER.info("editor updated windows for area %s", area_id)
        return self.json({"ok": True, "windows": [_window_dict(w) for w in windows]})


# ---------------------------------------------------------------------------
# Panel + view registration
# ---------------------------------------------------------------------------
def _sidebar_title(hass: HomeAssistant) -> str:
    """Sidebar label in the instance language (D-2026-57).

    ``panel_custom`` can hold only one static string, but the editor itself is
    translated per user — so the sidebar entry uses the ``panel.title`` string
    from the translation file matching the instance language (German shows
    "Umgebungs-Editor"), falling back to English when missing. Reads through
    this synchronous helper; callers run it off the event loop.
    """
    lang = (hass.config.language or "en").split("-")[0]
    for path in (
        Path(__file__).parent / "translations" / f"{lang}.json",
        Path(__file__).parent / "strings.json",
    ):
        try:
            title = json.loads(path.read_text("utf-8"))["panel"]["title"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if isinstance(title, str) and title:
            return title
    return "Environment editor"


async def async_setup_editor(hass: HomeAssistant) -> None:
    """Register the editor panel, its static assets and API views (once).

    Static paths and views are registered exactly once per HA run; the panel
    itself is (re-)registered on every setup so an upgrade can refresh the
    localized sidebar title. Registration deliberately survives entry reloads
    — saving a configuration reloads the entry while the user stays on the
    panel (without a configured entry it shows a "no entry" status instead).
    If ``http`` has not been set up yet, registration is retried once when
    the component loads.
    """
    data = hass.data.setdefault(DOMAIN, {})
    if data.get(_PANEL_FLAG):
        return

    if hass.http is None:
        from homeassistant.const import EVENT_COMPONENT_LOADED

        async def _retry(event) -> None:
            if event.data.get("component") == "http":
                await async_setup_editor(hass)

        hass.bus.async_listen(EVENT_COMPONENT_LOADED, _retry)
        _LOGGER.debug("http not ready yet — deferring rule editor setup")
        return

    if not data.get(_STATIC_FLAG):
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    STATIC_URL, str(Path(__file__).parent / "editor_panel"), False
                )
            ]
        )
        for view in (
            SchemaView(),
            StringsView(),
            RulesetsView(),
            RulesetView(),
            ConfigView(),
            WindowsView(),
            WindowsAreaView(),
        ):
            hass.http.register_view(view)
        data[_STATIC_FLAG] = True

    title = await hass.async_add_executor_job(_sidebar_title, hass)
    await async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name=PANEL_PATH,
        sidebar_title=title,
        sidebar_icon="mdi:axis-arrow",
        # browsers cache ES modules per URL — the startup token makes every
        # HA start a fresh module graph, so an updated panel.js is picked up
        # without a hard reload (its own imports revalidate via ETag)
        module_url=f"{STATIC_URL}/panel.js?v={_MODULE_TOKEN}",
        require_admin=True,
        trust_external=False,
        embed_iframe=False,
    )
    data[_PANEL_FLAG] = True
