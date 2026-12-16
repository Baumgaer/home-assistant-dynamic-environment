"""Config flow: one confirmation — the editor panel *is* the onboarding.

The old wizard (plan §10, D-2026-12) asked for global sources, areas,
classes, roles, domains, windows and the passage graph before it would
create the entry. Every one of those answers is editable — with live
discovery proposals, icons and plain-language help — in the editor panel,
and the field trial showed the wizard was simply clicked through without
being understood. Adding the integration therefore creates an empty house
and nothing else (D-2026-83); its one step only says where to go next.

``_discovery`` stays exactly where it is: the editor offers its proposals
the moment the first room is opened, which is where that knowledge helps.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, active_roles
from .models import HouseConfig, dump, parse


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
    # the helper groups this house created (D-2026-125) mirror its own
    # decisions - outputs are never candidates for roles (D-2026-133
    # doctrine, D-2026-135); the user's own groups stay selectable
    owned_helpers = {
        helper.entry_id
        for helper in hass.config_entries.async_entries("group")
        if (helper.unique_id or "").startswith(f"{DOMAIN}:")
    }
    area_ent = [
        e.entity_id
        for e in registry.entities.values()
        if not e.disabled_by
        and e.entity_id not in excluded
        # the integration's own fact entities (on the room devices since
        # D-2026-27) are outputs, never candidates for roles
        and ".dynamic_environment_" not in e.entity_id
        and e.config_entry_id not in owned_helpers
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
    """Create the single Dynamic Environment entry — nothing else.

    Rooms, roles, controllers, windows and passages are switched on in
    the editor panel afterwards; an empty house idles harmlessly until
    then (D-2026-83).
    """

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_entry_allowed")
        if user_input is not None:
            raw = dump(HouseConfig())
            parse(raw)  # the empty house must pass the very same gate
            return self.async_create_entry(title="Dynamic Environment", data=raw)
        return self.async_show_form(step_id="user", data_schema=vol.Schema({}))
