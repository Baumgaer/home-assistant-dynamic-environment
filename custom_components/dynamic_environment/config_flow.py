"""Config flow: create the entry, pick areas, class, roles, domains, graph.

Flow (plan §10, condensed to the v1 steps — see decisions D-2026-12):
user → global → bereiche (which HA areas participate) → per area:
klasse → rollen (discovery proposal, opt-out) → domains → graph → create.
Zones and per-bound tuning are edited afterwards (reconfigure flow /
number entities / YAML import-export).
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    AREA_CLASSES,
    BOUNDS_BY_DOMAIN,
    CLASS_BEWOHNT,
    CLASS_TRANSIT,
    CONF_CLASS,
    CONF_SECURITY_ENTITY,
    CONF_WEATHER_ENTITY,
    DOMAIN,
    ENTITY_NAME_PREFIX,  # noqa: F401  (documentation anchor)
    ROLE_REGISTRY,
    V1_DOMAINS,
)
from .models import Edge, HouseConfig, dump, parse

STEP_AREAS = "bereiche"
STEP_GLOBAL = "global"
STEP_GRAPH = "graph"


def _discovery(hass, area_id: str) -> dict[str, list[str]]:
    """Role → candidate entity ids for one HA area (device_class hints)."""
    registry = er.async_get(hass)
    area_ent = [
        e.entity_id
        for e in registry.entities.async_list()
        if e.area_id == area_id and not e.disabled_by
    ]
    states = hass.states
    proposals: dict[str, list[str]] = {}
    for role, spec in ROLE_REGISTRY.items():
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
        known = {a.area_id for a in registry.async_list_areas()}
        if user_input is not None:
            picked = user_input.get("bereiche", [])
            for area_id in picked:
                self._config.areas.setdefault(area_id)
            self._pending = [a for a in picked if a not in self._setup_done()]
            if self._pending:
                self._current = self._pending.pop(0)
                return await self._async_step_area_class()
            return await self._async_step_graph_or_create()
        schema = vol.Schema(
            {
                vol.Required("bereiche"): SelectSelector(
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
    async def _async_step_area_class(self) -> ConfigFlowResult:
        return await self.async_step_area_klasse()

    async def async_step_area_klasse(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        area_id = self._current
        assert area_id is not None
        registry = ar.async_get(self.hass)
        area = registry.async_get_area(area_id)
        if user_input is not None:
            self._config.areas[area_id].klasse = user_input[CONF_CLASS]
            return await self._async_step_area_roles()
        schema = vol.Schema(
            {
                vol.Required(CONF_CLASS, default=CLASS_BEWOHNT): SelectSelector(
                    SelectSelectorConfig(options=list(AREA_CLASSES))
                )
            }
        )
        return self.async_show_form(
            step_id="area_klasse",
            data_schema=schema,
            description_placeholders={"area": area.name if area else area_id},
        )

    async def _async_step_area_roles(self) -> ConfigFlowResult:
        return await self.async_step_area_rollen()

    async def async_step_area_rollen(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        area_id = self._current
        assert area_id is not None
        area_cfg = self._config.areas[area_id]
        proposals = _discovery(self.hass, area_id)
        if user_input is not None:
            rollen = {}
            teilnahme: list[str] = []
            for role, _spec in ROLE_REGISTRY.items():
                chosen = user_input.get(f"rolle_{role}") or []
                if chosen:
                    rollen[role] = list(chosen)
                    teilnahme.extend(chosen)
            area_cfg.rollen = rollen
            area_cfg.teilnahme = sorted(set(teilnahme))
            return await self._async_step_area_domains()
        fields: dict = {}
        for role, _spec in ROLE_REGISTRY.items():
            options = proposals.get(role, [])
            fields[vol.Optional(f"rolle_{role}", default=options)] = SelectSelector(
                SelectSelectorConfig(
                    options=options, multiple=True, mode=SelectSelectorMode.DROPDOWN
                )
            )
        registry = ar.async_get(self.hass)
        area = registry.async_get_area(area_id)
        return self.async_show_form(
            step_id="area_rollen",
            data_schema=vol.Schema(fields),
            description_placeholders={"area": area.name if area else area_id},
        )

    async def _async_step_area_domains(self) -> ConfigFlowResult:
        return await self.async_step_area_domains_step()

    async def async_step_area_domains_step(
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
                        area_cfg.schranken.setdefault(bound, _default(bound))
            if self._pending:
                self._current = self._pending.pop(0)
                return await self._async_step_area_class()
            return await self._async_step_graph_or_create()
        defaults = {f"dom_{d}": d in (DOMAIN_DEFAULTS_ON) for d in V1_DOMAINS}
        if area_cfg.klasse == CLASS_TRANSIT:
            defaults["dom_heizung"] = True  # frost protection everywhere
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
    async def _async_step_graph_or_create(self) -> ConfigFlowResult:
        return await self.async_step_graph()

    async def async_step_graph(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            sensor = user_input.get("sensor")
            between = user_input.get("zwischen", [])
            if sensor and len(between) >= 2:
                try:
                    self._config.edges.append(Edge(sensor=sensor, zwischen=between))
                except Exception:
                    errors["base"] = "kante_ungueltig"
                else:
                    return await self.async_step_graph()
            return await self._async_create_or_graph_menu()
        schema = vol.Schema(
            {
                vol.Optional("sensor"): EntitySelector(
                    {"domain": ["binary_sensor", "cover", "door"]}
                ),
                vol.Optional("zwischen"): SelectSelector(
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
                "kanten": str(len(self._config.edges)),
                "inseln": ", ".join(sorted(self._islands())) or "-",
            },
        )

    async def _async_create_or_graph_menu(self) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="graph_fertig",
            menu_options=["graph", "anlegen"],
            description_placeholders={
                "kanten": str(len(self._config.edges)),
                "inseln": ", ".join(sorted(self._islands())) or "-",
            },
        )

    async def async_step_anlegen(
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
                f"Bereiche: {', '.join(sorted(self._config.areas))}; "
                f"Inseln: {', '.join(sorted(islands))}"
                if islands
                else f"Bereiche: {', '.join(sorted(self._config.areas))}"
            ),
        )

    def _islands(self) -> set[str]:
        from .engine.graph import Graph, GraphEdge

        g = Graph(
            areas=tuple(self._config.areas),
            edges=tuple(
                GraphEdge(sensor=e.sensor, between=tuple(e.zwischen))
                for e in self._config.edges
            ),
        )
        return g.islands()


DOMAIN_DEFAULTS_ON = ("licht", "benachrichtigung")


def _default(bound: str) -> float:
    from .const import BOUNDS

    return BOUNDS[bound].default
