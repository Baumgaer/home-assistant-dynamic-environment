"""Graphical rule editor backend (panel + REST API + machine schema).

Serves a build-step-free vanilla-JS panel (``editor_panel/``) registered
through ``panel_custom`` and a small authenticated REST API for listing,
reading, validating and writing user rulesets in
``<config>/dynamic_environment/rulesets-nutzer/``.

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

import logging
import re
from pathlib import Path
from typing import Any

import yaml
from homeassistant.components.frontend import async_panel_exists, async_remove_panel
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.core import HomeAssistant

from .const import (
    ALL_DOMAINS,
    AREA_CLASSES,
    DATA_DIR,
    DOMAIN,
    MODE_REGISTRY,
    RULESETS_USER_DIR,
)
from .engine.rules import RuleError, load_rules

_LOGGER = logging.getLogger(__name__)

PANEL_PATH = "dynamic-environment-editor"
STATIC_URL = "/dynamic_environment_editor_static"
API_BASE = "/api/dynamic_environment_editor"

_FILE_RE = re.compile(r"^[A-Za-z0-9ÄÖÜäöüß][A-Za-z0-9ÄÖÜäöüß._-]*\.ya?ml$")

_PANEL_FLAG = "editor_registered"
_STATIC_FLAG = "editor_static_registered"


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
        return {str(k): _jsonable(v) for k, v in value.items()}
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
        return [], [f"YAML-Fehler: {err}"]
    if raw is None:
        return [], []
    if not isinstance(raw, list):
        return [], ["Die oberste Ebene muss eine Liste von Regeln sein."]
    try:
        load_rules(text, source="editor")
    except RuleError as err:
        return _jsonable(raw), [str(err)]
    return _jsonable(raw), []


# ---------------------------------------------------------------------------
# Machine schema (UI single source; pinned against engine + docs by tests)
# ---------------------------------------------------------------------------
OPERATORS = [
    {"id": "ist", "label": "ist gleich"},
    {"id": "ungleich", "label": "ist nicht"},
    {"id": "ueber", "label": "größer als"},
    {"id": "ueber_gleich", "label": "größer gleich"},
    {"id": "unter", "label": "kleiner als"},
    {"id": "unter_gleich", "label": "kleiner gleich"},
    {"id": "zwischen", "label": "zwischen (inkl.)"},
]

WETTER_ZUSTAENDE = [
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

HEIZ_PRESETS = ["comfort", "eco", "eco_tief", "schlaf", "frost"]

Fakten = tuple[dict[str, Any], ...]

EDITOR_FACTS: Fakten = (
    # -- house scope ---------------------------------------------------------
    {
        "key": "haus.modus",
        "scope": "haus",
        "typ": "modus",
        "label": "Hausmodus",
    },
    {
        "key": "haus.anwesend",
        "scope": "haus",
        "typ": "bool",
        "label": "Jemand anwesend",
    },
    {
        "key": "haus.sicherheit",
        "scope": "haus",
        "typ": "text",
        "label": "Sicherheitsmodus (Alarm)",
    },
    {
        "key": "sonne.elevation",
        "scope": "haus",
        "typ": "grad",
        "label": "Sonnenstand · Höhe über Horizont (°)",
        "helper": "sonnenhoehe",
        "min": -20,
        "max": 90,
    },
    {
        "key": "sonne.azimut",
        "scope": "haus",
        "typ": "grad",
        "label": "Sonnenstand · Azimut (°, 0 = Norden)",
        "helper": "azimut",
        "min": 0,
        "max": 360,
    },
    {
        "key": "wetter.zustand",
        "scope": "haus",
        "typ": "liste",
        "label": "Wetterzustand",
        "optionen": WETTER_ZUSTAENDE,
    },
    {
        "key": "aussen.lux",
        "scope": "haus",
        "typ": "zahl",
        "label": "Helligkeit draußen (lx)",
        "min": 0,
        "max": 120000,
    },
    {
        "key": "aussen.temperatur",
        "scope": "haus",
        "typ": "zahl",
        "label": "Temperatur draußen (°C)",
        "min": -30,
        "max": 50,
    },
    {
        "key": "energiepreis",
        "scope": "haus",
        "typ": "zahl",
        "label": "Energiepreis (ct/kWh)",
        "min": -50,
        "max": 100,
    },
    # -- area scope ----------------------------------------------------------
    {"key": "flaeche.modus", "scope": "flaeche", "typ": "modus", "label": "Raummodus"},
    {
        "key": "flaeche.abgeleiteter_modus",
        "scope": "flaeche",
        "typ": "text",
        "label": "Abgeleiteter Modus (nur Transit-Räume)",
    },
    {
        "key": "flaeche.klasse",
        "scope": "flaeche",
        "typ": "klasse",
        "label": "Raumklasse",
        "optionen": list(AREA_CLASSES),
    },
    {
        "key": "flaeche.belegt",
        "scope": "flaeche",
        "typ": "bool",
        "label": "Raum belegt",
    },
    {
        "key": "flaeche.belegt_seit_min",
        "scope": "flaeche",
        "typ": "zahl",
        "label": "Belegt seit (Minuten)",
        "min": 0,
        "max": 1440,
    },
    {
        "key": "flaeche.erwartet_ab_min",
        "scope": "flaeche",
        "typ": "zahl",
        "label": "Erwartet weg in (Minuten)",
        "min": 0,
        "max": 1440,
    },
    {
        "key": "flaeche.lux",
        "scope": "flaeche",
        "typ": "zahl",
        "label": "Helligkeit im Raum (lx)",
        "min": 0,
        "max": 120000,
    },
    {
        "key": "flaeche.temp_ist",
        "scope": "flaeche",
        "typ": "zahl",
        "label": "Temperatur im Raum (°C)",
        "min": 5,
        "max": 35,
    },
    {
        "key": "flaeche.preset",
        "scope": "flaeche",
        "typ": "liste",
        "label": "Aktuelle Heizvorgabe",
        "optionen": HEIZ_PRESETS,
    },
    {
        "key": "flaeche.personen_im_raum",
        "scope": "flaeche",
        "typ": "zahl",
        "label": "Personen im Raum",
        "min": 0,
        "max": 20,
    },
    {
        "key": "flaeche.rücksicht",
        "scope": "flaeche",
        "typ": "bool",
        "label": "Rücksicht aktiv",
    },
    {
        "key": "flaeche.override",
        "scope": "flaeche",
        "typ": "bool",
        "label": "Manuelles Fenster (Override) aktiv",
    },
)

AKTIONEN: dict[str, tuple[dict[str, Any], ...]] = {
    "licht": (
        {"key": "an", "typ": "bool", "label": "Licht an/aus"},
        {
            "key": "helligkeit_pct",
            "typ": "zahl",
            "label": "Helligkeit (%)",
            "min": 0,
            "max": 100,
        },
        {
            "key": "dimm_frac",
            "typ": "zahl",
            "label": "Dimm-Faktor (Anteil der Obergrenze)",
            "min": 0,
            "max": 1,
            "step": 0.05,
        },
        {
            "key": "farbe_hue",
            "typ": "grad",
            "label": "Farbton (°)",
            "min": 0,
            "max": 360,
        },
        {"key": "nachtlicht_nur", "typ": "bool", "label": "Nur als Nachtlicht"},
        {"key": "zone_nur", "typ": "bool", "label": "Nur in dieser Lichtzone"},
    ),
    "beschattung": (
        {
            "key": "position",
            "typ": "zahl",
            "label": "Position (0 = offen, 100 = zu)",
            "min": 0,
            "max": 100,
        },
    ),
    "heizung": (
        {
            "key": "preset",
            "typ": "liste",
            "label": "Heizvorgabe",
            "optionen": HEIZ_PRESETS,
        },
    ),
    "benachrichtigung": (
        {"key": "meldung", "typ": "text", "label": "Meldung (Pflicht)"},
        {
            "key": "dringlichkeit",
            "typ": "liste",
            "label": "Dringlichkeit",
            "optionen": ["info", "wichtig", "kritisch"],
        },
    ),
    "aufgaben": (
        {"key": "an", "typ": "bool", "label": "Anstehen (an) / Lauf stoppen (aus)"},
    ),
}

AUFHEBUNG_TOKENS: dict[str, list[str]] = {"beschattung": ["offen", "zu"]}

DOMAIN_LABELS = {
    "licht": "Beleuchtung",
    "beschattung": "Beschattung",
    "heizung": "Heizung",
    "benachrichtigung": "Benachrichtigung",
    "aufgaben": "Aufgaben",
}


def build_schema() -> dict[str, Any]:
    """The machine-readable DSL description the panel UI renders from."""
    return {
        "domaenen": [
            {"id": d, "label": DOMAIN_LABELS.get(d, d), "aktionen": list(AKTIONEN[d])}
            for d in ALL_DOMAINS
            if d in AKTIONEN  # v2 domains without a controller stay unwritable
        ],
        "fakten": list(EDITOR_FACTS),
        "operatoren": list(OPERATORS),
        "modi": list(MODE_REGISTRY),
        "klassen": list(AREA_CLASSES),
        "aufhebung": AUFHEBUNG_TOKENS,
        "hinweis": (
            "Datei-Reihenfolge ist Priorität: Die letzte passende Regel gewinnt. "
            "Unbekannte oder unbekannte Werte von Fakten erfüllen eine Regel nie."
        ),
    }


# ---------------------------------------------------------------------------
# File helpers
# ---------------------------------------------------------------------------
def _user_dir(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(DATA_DIR, RULESETS_USER_DIR))


def _builtin_dir() -> Path:
    return Path(__file__).parent / "rulesets_hausintern"


def _safe_name(name: str) -> str:
    if not _FILE_RE.fullmatch(name) or ".." in name:
        raise ValueError(f"unzulässiger Dateiname: {name!r}")
    return name


def _list_dir(directory: Path) -> list[dict[str, Any]]:
    out = []
    if not directory.is_dir():
        return out
    for path in sorted(directory.glob("*.yaml")) + sorted(directory.glob("*.yml")):
        try:
            text = path.read_text("utf-8")
        except OSError as err:
            out.append({"datei": path.name, "fehler": [f"nicht lesbar: {err}"]})
            continue
        _regeln, fehler = parse_rules_yaml(text)
        out.append(
            {
                "datei": path.name,
                "anzahl": len(_regeln),
                "fehler": fehler,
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
        user = request.get("hass_user")
        if user is None or not user.is_admin:
            raise self.unauthorized()

    def _fail(self, message: str, status: int = 400) -> Any:
        return self.json_message(message, status_code=status)


class SchemaView(_EditorView):
    url = f"{API_BASE}/schema"
    name = "dynamic_environment:editor:schema"

    async def get(self, request):
        self._guard(request)
        return self.json(build_schema())


class RulesetsView(_EditorView):
    url = f"{API_BASE}/rulesets"
    name = "dynamic_environment:editor:rulesets"

    async def get(self, request):
        self._guard(request)
        hass = request.app["hass"]
        user_dir = _user_dir(hass)
        nutzer, hausintern = await hass.async_add_executor_job(
            lambda: (_list_dir(user_dir), _list_dir(_builtin_dir()))
        )
        return self.json({"nutzer": nutzer, "hausintern": hausintern})


class RulesetView(_EditorView):
    url = f"{API_BASE}/ruleset/{{datei}}"
    name = "dynamic_environment:editor:ruleset"

    async def get(self, request, datei: str):
        self._guard(request)
        hass = request.app["hass"]
        try:
            name = _safe_name(datei)
        except ValueError as err:
            return self._fail(str(err))
        path = _user_dir(hass) / name
        builtin = _builtin_dir() / name

        def read() -> str | None:
            for candidate in (path, builtin):
                if candidate.is_file():
                    return candidate.read_text("utf-8")
            return None

        text = await hass.async_add_executor_job(read)
        if text is None:
            return self._fail("Datei nicht gefunden", 404)
        regeln, fehler = parse_rules_yaml(text)
        return self.json(
            {
                "datei": name,
                "text": text,
                "regeln": regeln,
                "fehler": fehler,
                "nur_lesen": not path.exists(),  # built-in file: read-only
            }
        )

    async def post(self, request, datei: str):
        self._guard(request)
        hass = request.app["hass"]
        try:
            name = _safe_name(datei)
            body = await request.json()
        except ValueError as err:  # bad filename or bad JSON body
            return self._fail(f"Ungültige Anfrage: {err}")

        if "regeln" in body:
            try:
                text = dump_rules_yaml(body["regeln"])
            except Exception as err:
                return self._fail(f"Serialisieren fehlgeschlagen: {err}")
        elif "text" in body:
            text = str(body["text"])
        else:
            return self._fail("Body braucht 'regeln' oder 'text'")

        _regeln, fehler = parse_rules_yaml(text)
        if fehler:
            return self.json({"ok": False, "fehler": fehler}, status_code=400)

        path = _user_dir(hass) / name

        def write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, "utf-8")

        await hass.async_add_executor_job(write)
        coord = _coordinator_or_none(hass)
        reload_errors = await coord.async_reload_rules() if coord else []
        _LOGGER.info("editor saved ruleset %s", name)
        return self.json({"ok": True, "text": text, "fehler": reload_errors})

    async def delete(self, request, datei: str):
        self._guard(request)
        hass = request.app["hass"]
        try:
            name = _safe_name(datei)
        except ValueError as err:
            return self._fail(str(err))
        path = _user_dir(hass) / name

        def remove() -> bool:
            if path.is_file():
                path.unlink()
                return True
            return False

        if not await hass.async_add_executor_job(remove):
            return self._fail("Datei nicht gefunden", 404)
        coord = _coordinator_or_none(hass)
        reload_errors = await coord.async_reload_rules() if coord else []
        return self.json({"ok": True, "fehler": reload_errors})


# ---------------------------------------------------------------------------
# Panel + view registration
# ---------------------------------------------------------------------------
async def async_setup_editor(hass: HomeAssistant) -> None:
    """Register the editor panel, its static assets and API views (once).

    Static paths and views are registered exactly once per HA run; the
    panel itself is dropped on entry unload and re-registered on setup,
    which keeps integration removal tidy without breaking reloads. If
    ``http`` has not been set up yet, registration is retried once when
    the component loads.
    """
    data = hass.data.setdefault(DOMAIN, {})
    if data.get(_PANEL_FLAG) or async_panel_exists(hass, PANEL_PATH):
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
        for view in (SchemaView(), RulesetsView(), RulesetView()):
            hass.http.register_view(view)
        data[_STATIC_FLAG] = True

    await async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name=PANEL_PATH,
        sidebar_title="Regel-Editor",
        sidebar_icon="mdi:axis-arrow",
        module_url=f"{STATIC_URL}/panel.js",
        require_admin=True,
        trust_external=False,
        embed_iframe=False,
    )
    data[_PANEL_FLAG] = True


def async_teardown_editor(hass: HomeAssistant) -> None:
    """Drop the panel (static paths and views stay; re-setup is idempotent)."""
    if hass.data.get(DOMAIN, {}).pop(_PANEL_FLAG, None):
        async_remove_panel(hass, PANEL_PATH, warn_if_unknown=False)
