"""Shared entity base for Dynamic Environment entities.

Naming scheme (decisions D-2026-06): every entity is named
``dynamic_environment <flaeche> <Merkmal>`` so its entity_id is
``<platform>.dynamic_environment_<flaeche>_<merkmal>`` — greppable and
collision-safe against the legacy helpers. Unique ids are namespaced by
entry id so they survive entity renames.
"""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.entity import Entity

from ..const import DOMAIN, entity_name
from ..coordinator import DynamicEnvironmentCoordinator


class DEEntityBase(Entity):
    """Subscribes to coordinator ticks and rewrites state on each one."""

    _attr_should_poll = False
    _attr_has_entity_name = False

    def __init__(
        self, coord: DynamicEnvironmentCoordinator, suffix: str, *name_parts: str
    ) -> None:
        self.coord = coord
        self._suffix = suffix
        self._attr_name = entity_name(*name_parts)
        self._attr_unique_id = f"{DOMAIN}:{coord.entry.entry_id}:{suffix}"
        # no device_info on purpose: a device name equal to the name prefix
        # would strip it from generated entity ids and break D-2026-06

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.coord.async_subscribe(self._on_tick))

    @callback
    def _on_tick(self) -> None:
        self.async_write_ha_state()
