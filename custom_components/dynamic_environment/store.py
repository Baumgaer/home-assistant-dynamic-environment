"""Persistence bridge for the configuration (decisions D-2026-05).

The config entry's ``data`` dict is the single truth; everything flows
through :class:`ConfigStore` so that mutation, persistence and listener
notification cannot drift apart. Writes do **not** reload the entry.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from . import models
from .models import HouseConfig

_LOGGER = logging.getLogger(__name__)

ChangeListener = Callable[[HouseConfig], None]


class ConfigStore:
    """Typed access to ``entry.data`` with change fan-out."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        self._config: HouseConfig = models.parse(dict(entry.data))
        self._listeners: list[ChangeListener] = []

    @property
    def config(self) -> HouseConfig:
        return self._config

    def replace(self, raw: dict[str, Any]) -> None:
        """Validate *raw* and make it the stored config wholesale (import)."""
        candidate = models.parse(dict(raw))
        self._hass.config_entries.async_update_entry(
            self._entry, data=models.dump(candidate)
        )
        self._config = candidate
        self._fan_out(candidate)

    def add_listener(self, listener: ChangeListener) -> Callable[[], None]:
        self._listeners.append(listener)

        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    # -- mutations -----------------------------------------------------------
    def mutate(
        self, callback: Callable[[HouseConfig], None], *, notify: bool = True
    ) -> None:
        """Apply *callback* to the config tree and persist atomically.

        The callback works on a deep copy: any schema/semantic error leaves
        both the stored and the in-memory config untouched. ``notify=False``
        persists silently — for bookkeeping writes (learned values) whose
        runtime effect the caller has already applied and whose listener
        fan-out could feed back into the caller's own update loop.
        """
        candidate = models.parse(models.dump(self._config))
        callback(candidate)
        raw: dict[str, Any] = models.dump(candidate)
        models.parse(raw)  # validate before touching entry.data
        self._hass.config_entries.async_update_entry(self._entry, data=raw)
        self._config = candidate
        if notify:
            self._fan_out(candidate)

    def _fan_out(self, config: HouseConfig) -> None:
        for listener in list(self._listeners):
            try:
                listener(config)
            except Exception:  # one bad listener must not stop fan-out
                _LOGGER.exception("config change listener failed")
