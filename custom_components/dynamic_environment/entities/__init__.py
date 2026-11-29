"""Shared entity base for Dynamic Environment entities.

Naming scheme (D-2026-06, display side updated by D-2026-22, devices by
D-2026-27):

* **entity_id** stays ``<platform>.dynamic_environment_<area>_<trait>`` —
  greppable, collision-safe against the legacy helpers and identical in
  every language. It is anchored by pre-creating the entity-registry
  entries with an explicit ``suggested_object_id`` (see
  :func:`async_precreate`); without that, a fresh install in e.g. German
  would slug the entity_id from the *translated* name.
* **Display name**: every configured area owns a small *device* named
  after the HA area (D-2026-27), so the standard ``has_entity_name``
  composition gives "Living Room Max Brightness" — the translated trait
  name needs no ``{area}`` placeholder anymore. House-level entities
  stay device-less (they show under the integration itself).

Unique ids are namespaced by entry id, so renames and area re-creations
never collide.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.util import slugify

from ..const import DOMAIN, technical_name
from ..coordinator import DynamicEnvironmentCoordinator


def area_device_info(hass: HomeAssistant, area_id: str) -> DeviceInfo:
    """The per-room controller device (D-2026-27).

    Named after the Home Assistant area and placed in it, so the room
    shows up as a device of the integration — and on the room's own
    dashboard. Survives area renames (name is re-applied on setup) and
    degraded HA areas (the id is the fallback name).
    """
    entry = ar.async_get(hass).async_get_area(area_id)
    return DeviceInfo(
        identifiers={(DOMAIN, f"area:{area_id}")},
        name=entry.name if entry is not None else area_id,
        manufacturer="Dynamic Environment",
        model="Room environment controller",
    )


class DEEntityBase(Entity):
    """Subscribes to coordinator ticks and rewrites state on each one."""

    _attr_should_poll = False
    #: The display name is resolved from the translated name below; an
    #: explicit ``_attr_name`` would shadow it (HA entity.name precedence).
    _attr_has_entity_name = True

    def __init__(
        self,
        coord: DynamicEnvironmentCoordinator,
        suffix: str,
        key: str,
        *object_parts: str,
        area_id: str | None = None,
    ) -> None:
        """Create an entity.

        *suffix* namespaces the unique id, *key* is the ``translation_key``
        (per trait, language independent), *object_parts* build the stable
        technical entity_id (D-2026-06) and *area_id* puts the entity on
        that room's controller device (D-2026-27), whose name supplies the
        area part of the display name.
        """
        self.coord = coord
        self._suffix = suffix
        self._attr_translation_key = key
        self._attr_unique_id = f"{DOMAIN}:{coord.entry.entry_id}:{suffix}"
        #: entity_id anchor for :func:`async_precreate`
        self._de_object_id = slugify(technical_name(*object_parts))
        # devices never move the anchored entity_id (the registry entry
        # exists before the platform adds the entity) — area entities live
        # on the room's controller device, house entities stay loose (D-26)
        if area_id is not None:
            self._attr_device_info = area_device_info(coord.hass, area_id)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.coord.async_subscribe(self._on_tick))

    @callback
    def _on_tick(self) -> None:
        self.async_write_ha_state()


@callback
def async_precreate(
    hass: HomeAssistant,
    entry: ConfigEntry,
    platform_domain: str,
    entities: list[DEEntityBase],
) -> None:
    """Pin entity_ids by pre-registering *entities* in the entity registry.

    Creates (or refreshes) the registry entries with our technical
    ``dynamic_environment_*`` object ids before the platform adds the
    entities, so fresh installs get language-independent ids while the
    display names stay translated. Existing installs keep their ids
    untouched either way. The unique ids are also booked on the
    coordinator so the setup can prune registry entries the platforms
    stopped providing — a disabled controller or removed area used to
    leave orphan ``unavailable`` entries behind (D-2026-27).
    """
    registry = er.async_get(hass)
    coord = hass.data[DOMAIN]["entries"][entry.entry_id]
    for ent in entities:
        coord.provided_unique_ids.add(ent.unique_id)
        registry.async_get_or_create(
            platform_domain,
            DOMAIN,
            ent.unique_id,
            suggested_object_id=ent._de_object_id,
            config_entry=entry,
            has_entity_name=True,
            translation_key=ent.translation_key,
        )
