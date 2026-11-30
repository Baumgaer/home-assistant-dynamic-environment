"""Config flow: create the entry, pick areas, class, roles, domains, graph.

Flow (plan §10, condensed to the v1 steps — see decisions D-2026-12):
user → global → areas (which HA areas participate) → per area:
area_class → roles (discovery proposal, opt-out) → domains → graph → create.
Zones and per-bound tuning are edited afterwards (reconfigure flow /
number entities / YAML import-export).
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    NumberSelector,
    NumberSelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    AREA_CLASSES,
    BOUNDS_BY_DOMAIN,
    CLASS_INHABITED,
    CLASS_TRANSIT,
    CONF_CLASS,
    CONF_SECURITY_ENTITY,
    CONF_WEATHER_ENTITY,
    DOMAIN,
    DOMAIN_SHADING,
    ENTITY_NAME_PREFIX,  # noqa: F401  (documentation anchor)
    ROLE_BLINDS,
    V1_DOMAINS,
    active_roles,
)
from .models import (
    AreaConfig,
    ConfigError,
    Edge,
    HouseConfig,
    WindowConfig,
    dump,
    parse,
)

STEP_AREAS = "areas"
STEP_GLOBAL = "global"
STEP_GRAPH = "graph"


def _effective_area(entry, devices) -> str | None:
    """Entity area — its own, or the one inherited from its device."""
    if entry.area_id:
        return entry.area_id
    if entry.device_id and (dev := devices.async_get(entry.device_id)):
        return dev.area_id
    return None


def _discovery(
    hass, area_id: str, excluded: frozenset[str] = frozenset()
) -> dict[str, list[str]]:
    """Role → candidate entity ids for one HA area (device_class hints).

    Globally excluded entities are never proposed (D-2026-26).
    """
    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    area_ent = [
        e.entity_id
        for e in registry.entities.values()
        if not e.disabled_by
        and e.entity_id not in excluded
        # the integration's own fact entities (on the room devices since
        # D-2026-27) are outputs, never candidates for roles
        and ".dynamic_environment_" not in e.entity_id
        and _effective_area(e, devices) == area_id
    ]
    states = hass.states
    proposals: dict[str, list[str]] = {}
    for role, spec in active_roles().items():
        found: list[str] = []
        for entity_id in area_ent:
            state = states.get(entity_id)
            if state is None:
                continue
            domain = entity_id.split(".", 1)[0]
            if spec.entity_prefixes and domain not in spec.entity_prefixes:
                continue
            device_class = state.attributes.get("device_class")
            if spec.device_classes and device_class not in spec.device_classes:
                continue
            found.append(entity_id)
        proposals[role] = found
    return proposals


class DynamicEnvironmentConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create and configure the (single) Dynamic Environment entry."""

    VERSION = 1

    def __init__(self) -> None:
        self._config = HouseConfig()
        self._pending: list[str] = []
        self._current: str | None = None

    # ------------------------------------------------------------------ user
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_entry_allowed")
        if user_input is not None:
            return await self.async_step_global()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({}),
            description_placeholders={"name": "Dynamic Environment"},
        )

    async def async_step_global(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            self._config.global_.weather_entity = user_input.get(CONF_WEATHER_ENTITY)
            self._config.global_.security_entity = user_input.get(CONF_SECURITY_ENTITY)
            return await self.async_step_areas()
        return self.async_show_form(
            step_id=STEP_GLOBAL,
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_WEATHER_ENTITY): EntitySelector(
                        {"domain": "weather"}
                    ),
                    vol.Optional(CONF_SECURITY_ENTITY): EntitySelector(
                        {"domain": ["alarm_control_panel", "binary_sensor"]}
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_areas(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        registry = ar.async_get(self.hass)
        known = {a.id for a in registry.async_list_areas()}
        if user_input is not None:
            picked = user_input.get("areas", [])
            for area_id in picked:
                self._config.areas.setdefault(area_id, AreaConfig(area_id))
            self._pending = [a for a in picked if a not in self._setup_done()]
            if self._pending:
                self._current = self._pending.pop(0)
                return await self.async_step_area_class()
            return await self._async_step_graph_or_create()
        schema = vol.Schema(
            {
                vol.Required("areas"): SelectSelector(
                    SelectSelectorConfig(
                        options=sorted(known - set(self._config.areas)),
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                )
            }
        )
        return self.async_show_form(step_id=STEP_AREAS, data_schema=schema)

    def _setup_done(self) -> set[str]:
        return {a for a, cfg in self._config.areas.items() if cfg.domains}

    # ------------------------------------------------------------- per area
    async def async_step_area_class(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        area_id = self._current
        assert area_id is not None
        registry = ar.async_get(self.hass)
        area = registry.async_get_area(area_id)
        if user_input is not None:
            self._config.areas[area_id].area_class = user_input[CONF_CLASS]
            return await self.async_step_area_roles()
        schema = vol.Schema(
            {
                vol.Required(CONF_CLASS, default=CLASS_INHABITED): SelectSelector(
                    SelectSelectorConfig(options=list(AREA_CLASSES))
                )
            }
        )
        return self.async_show_form(
            step_id="area_class",
            data_schema=schema,
            description_placeholders={"area": area.name if area else area_id},
        )

    async def async_step_area_roles(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        area_id = self._current
        assert area_id is not None
        area_cfg = self._config.areas[area_id]
        proposals = _discovery(
            self.hass, area_id, frozenset(self._config.global_.excluded_entities)
        )
        if user_input is not None:
            roles = {}
            membership: list[str] = []
            for role, _spec in active_roles().items():
                chosen = user_input.get(f"role_{role}") or []
                if chosen:
                    roles[role] = list(chosen)
                    membership.extend(chosen)
            area_cfg.roles = roles
            area_cfg.membership = sorted(set(membership))
            return await self.async_step_area_domains()
        fields: dict = {}
        for role, _spec in active_roles().items():
            options = proposals.get(role, [])
            fields[vol.Optional(f"role_{role}", default=options)] = SelectSelector(
                SelectSelectorConfig(
                    options=options, multiple=True, mode=SelectSelectorMode.DROPDOWN
                )
            )
        registry = ar.async_get(self.hass)
        area = registry.async_get_area(area_id)
        return self.async_show_form(
            step_id="area_roles",
            data_schema=vol.Schema(fields),
            description_placeholders={"area": area.name if area else area_id},
        )

    async def async_step_area_domains(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        area_id = self._current
        assert area_id is not None
        area_cfg = self._config.areas[area_id]
        if user_input is not None:
            area_cfg.domains = {
                d: bool(user_input.get(f"dom_{d}", False)) for d in V1_DOMAINS
            }
            for domain in V1_DOMAINS:
                if area_cfg.domains[domain]:
                    # materialise the class defaults so bounds entities appear
                    for bound in BOUNDS_BY_DOMAIN[domain]:
                        area_cfg.bounds.setdefault(bound, _default(bound))
            if area_cfg.domain_enabled(DOMAIN_SHADING):
                return await self.async_step_area_windows()
            return await self._async_next_after_area()
        defaults = {f"dom_{d}": d in (DOMAIN_DEFAULTS_ON) for d in V1_DOMAINS}
        if area_cfg.area_class == CLASS_TRANSIT:
            defaults["dom_heating"] = True  # frost protection everywhere
        schema = vol.Schema(
            {
                vol.Optional(key, default=value): BooleanSelector()
                for key, value in defaults.items()
            }
        )
        registry = ar.async_get(self.hass)
        area = registry.async_get_area(area_id)
        return self.async_show_form(
            step_id="area_domains",
            data_schema=schema,
            description_placeholders={"area": area.name if area else area_id},
        )

    # ----------------------------------------------------------------- graph
    async def _async_next_after_area(self) -> ConfigFlowResult:
        if self._pending:
            self._current = self._pending.pop(0)
            return await self.async_step_area_class()
        return await self._async_step_graph_or_create()

    async def async_step_area_windows(
        self, user_input: dict[str, Any] | None = None, errors: dict | None = None
    ) -> ConfigFlowResult:
        """Add windows to a shading area (D-2026-20); empty submit finishes."""
        area_id = self._current
        assert area_id is not None
        area_cfg = self._config.areas[area_id]
        if user_input is not None:
            if not user_input.get("cover"):
                return await self._async_next_after_area()
            cover = user_input["cover"]
            # The window model supersedes the auto-suggested blinds role
            # (D-2026-20): drop a double assignment instead of failing later.
            blinds = [c for c in area_cfg.roles.get(ROLE_BLINDS, []) if c != cover]
            if blinds:
                area_cfg.roles[ROLE_BLINDS] = blinds
            else:
                area_cfg.roles.pop(ROLE_BLINDS, None)
            merged = sorted({*area_cfg.membership, *blinds})
            area_cfg.membership = sorted({*merged, cover})
            try:
                area_cfg.windows.append(
                    WindowConfig(
                        id=user_input.get("id")
                        or f"window_{len(area_cfg.windows) + 1}",
                        cover=cover,
                        azimuth=float(user_input["azimuth"]),
                        sector=float(user_input.get("sector") or 90),
                        position=user_input.get("position"),
                    )
                )
            except (ConfigError, KeyError, TypeError, ValueError):
                return await self.async_step_area_windows(
                    errors={"base": "invalid_window"}
                )
            return await self.async_step_area_windows()  # next window or finish
        registry = ar.async_get(self.hass)
        area = registry.async_get_area(area_id)
        schema = vol.Schema(
            {
                vol.Optional("cover"): EntitySelector({"domain": "cover"}),
                vol.Required("azimuth", default=180): NumberSelector(
                    NumberSelectorConfig(
                        min=0, max=359, step=5, unit_of_measurement="°"
                    )
                ),
                vol.Optional("sector", default="90"): SelectSelector(
                    SelectSelectorConfig(options=["45", "90", "135", "180"])
                ),
                vol.Optional("position"): NumberSelector(
                    NumberSelectorConfig(
                        min=0, max=100, step=5, unit_of_measurement="%"
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="area_windows",
            data_schema=schema,
            errors=errors or {},
            description_placeholders={
                "area": area.name if area else area_id,
                "count": str(len(area_cfg.windows)),
            },
        )

    async def _async_step_graph_or_create(self) -> ConfigFlowResult:
        return await self.async_step_graph()

    async def async_step_graph(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            sensor = user_input.get("sensor")
            between = user_input.get("between", [])
            if sensor and len(between) >= 2:
                try:
                    self._config.edges.append(Edge(sensor=sensor, between=between))
                except Exception:
                    errors["base"] = "invalid_edge"
                else:
                    return await self.async_step_graph()
            return await self._async_create_or_graph_menu()
        schema = vol.Schema(
            {
                vol.Optional("sensor"): EntitySelector(
                    {"domain": ["binary_sensor", "cover", "door"]}
                ),
                vol.Optional("between"): SelectSelector(
                    SelectSelectorConfig(
                        options=sorted(self._config.areas),
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id=STEP_GRAPH,
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "edges": str(len(self._config.edges)),
                "isolated": ", ".join(sorted(self._islands())) or "-",
            },
        )

    async def _async_create_or_graph_menu(self) -> ConfigFlowResult:
        # the menu reuses the ``graph`` step id (its handler method)
        return self.async_show_menu(
            step_id=STEP_GRAPH,
            menu_options=["graph", "create"],
            description_placeholders={
                "edges": str(len(self._config.edges)),
                "isolated": ", ".join(sorted(self._islands())) or "-",
            },
        )

    async def async_step_create(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        raw = dump(self._config)
        try:
            parse(raw)  # final semantic gate before persisting
        except Exception:
            return self.async_abort(reason="invalid_config")
        islands = self._islands()
        return self.async_create_entry(
            title="Dynamic Environment",
            data=raw,
            description=(
                f"Areas: {', '.join(sorted(self._config.areas))}; "
                f"Isolated: {', '.join(sorted(islands))}"
                if islands
                else f"Areas: {', '.join(sorted(self._config.areas))}"
            ),
        )

    def _islands(self) -> set[str]:
        from .engine.graph import Graph, GraphEdge

        g = Graph(
            areas=tuple(self._config.areas),
            edges=tuple(
                GraphEdge(sensor=e.sensor, between=tuple(e.between))
                for e in self._config.edges
            ),
        )
        return g.islands()


DOMAIN_DEFAULTS_ON = ("lighting", "notifications")


def _default(bound: str) -> float:
    from .const import BOUNDS

    return BOUNDS[bound].default
