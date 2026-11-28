"""Shared entity base for Dynamic Environment entities.

Naming scheme (D-2026-06, display side updated by D-2026-22):

* **entity_id** stays ``<platform>.dynamic_environment_<area>_<trait>`` —
  greppable, collision-safe against the legacy helpers and identical in
  every language. It is anchored by pre-creating the entity-registry
  entries with an explicit ``suggested_object_id`` (see
  :func:`async_precreate`); without that, a fresh install in e.g. German
  would slug the entity_id from the *translated* name.
* **Display name** is fully translated per trait via ``translation_key``
  (``entity.<platform>.<key>.name`` in ``strings.json``) with the area's
  human name as an ``{area}`` placeholder — "Living Room Max Brightness"
  / "Wohnzimmer Max. Helligkeit". The integration name never appears in
  user-facing names.

Unique ids are namespaced by entry id, so renames and area re-creations
never collide.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import Entity
from homeassistant.util import slugify

from ..const import DOMAIN, technical_name
from ..coordinator import DynamicEnvironmentCoordinator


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
        technical entity_id (D-2026-06) and *area_id* supplies the
        ``{area}`` display-name placeholder.
        """
        self.coord = coord
        self._suffix = suffix
        self._attr_translation_key = key
        placeholders: dict[str, str] = {}
        if area_id is not None:
            # human area name from the HA area registry (AreaConfig itself
            # only carries the id); falls back to the id when deleted
            entry = ar.async_get(coord.hass).async_get_area(area_id)
            placeholders["area"] = entry.name if entry is not None else area_id
        self._attr_translation_placeholders = placeholders
        self._attr_unique_id = f"{DOMAIN}:{coord.entry.entry_id}:{suffix}"
        #: entity_id anchor for :func:`async_precreate`
        self._de_object_id = slugify(technical_name(*object_parts))
        # no device_info on purpose: a device would absorb the area into a
        # device name and change generated entity ids (D-2026-06)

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
    untouched either way.
    """
    registry = er.async_get(hass)
    for ent in entities:
        registry.async_get_or_create(
            platform_domain,
            DOMAIN,
            ent.unique_id,
            suggested_object_id=ent._de_object_id,
            config_entry=entry,
            has_entity_name=True,
            translation_key=ent.translation_key,
        )
