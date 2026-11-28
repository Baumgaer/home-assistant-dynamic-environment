"""Notification controller — urgency x mode channel grants (plan §7).

Every message carries a ``urgency`` (info < warning < critical). The
resolved house mode grants each channel a minimum urgency; during the
night window (``night_rest``) speakers are additionally silent unless the
message is ``critical``. Callers never query the mode themselves.

Delivery targets (reference house style): speakers of *occupied* areas via
the configured ``speaker_service`` (default ``notify.alexa_media`` with
``type: announce``), pushes to the ``push_target`` role entities. Ducking is
planned for v1.x (the ``ducking_level`` bound is reserved).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ..const import (
    CHANNEL_GRANTS_FALLBACK,
    DOMAIN_NOTIFICATIONS,
    ROLE_PUSH_TARGET,
    ROLE_SPEAKER,
    URGENCY_LEVELS,
)
from .base import AreaView, DomainController, HouseView

if TYPE_CHECKING:
    from ..rules_runtime import Intent

_LOGGER = logging.getLogger(__name__)


class NotificationsController(DomainController):
    """Routes ``notify`` calls through the mode-based grants."""

    domain = DOMAIN_NOTIFICATIONS

    def __init__(self, coordinator) -> None:  # type: ignore[no-untyped-def]
        super().__init__(coordinator)
        self._last_message: str | None = None

    # ------------------------------------------------------------- rule path
    async def house_tick(self, view: HouseView, intent: Intent | None) -> None:
        if intent is None or "message" not in intent.action:
            self._last_message = None
            return
        message = str(intent.action["message"])
        if self._last_message == message:
            return  # hold: announce each activation once
        self._last_message = message
        await self.async_notify(
            message,
            urgency=str(intent.action.get("urgency", "warning")),
        )

    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        return None

    # ------------------------------------------------------------ entrypoint
    async def async_notify(
        self, message: str, *, urgency: str = "warning", title: str | None = None
    ) -> dict[str, list[str]]:
        """Deliver *message*; returns the channels/targets actually used."""
        cfg = self.coord.config.global_
        house = self.coord.house
        grant = cfg.channel_grants.get(house.mode, CHANNEL_GRANTS_FALLBACK)
        level = URGENCY_LEVELS.get(urgency, 0)
        used: dict[str, list[str]] = {"push": [], "speaker": []}

        if URGENCY_LEVELS.get(grant.get("push", "off"), 99) <= level:
            targets = self._push_ziele()
            for target in targets:
                data = {"message": message}
                if title:
                    data["title"] = title
                await self.coord.async_issue("notify", target, data)
            used["push"] = targets

        speaker_min = URGENCY_LEVELS.get(grant.get("speaker", "off"), 99)
        if speaker_min <= level and not (self._night_rest_active() and level < 2):
            speakers = self._active_speakers()
            if speakers:
                service = cfg.speaker_service
                domain, _, name = service.partition(".")
                payload = dict(cfg.speaker_data)
                payload["target"] = speakers
                payload["message"] = message
                await self.coord.async_issue(
                    domain or "notify", name or "alexa_media", payload
                )
                used["speaker"] = speakers
        _LOGGER.info("notify → %s (mode %s): %s", used, house.mode, message)
        return used

    # --------------------------------------------------------------- helpers
    def _night_rest_active(self) -> bool:
        from datetime import datetime

        from ..engine.timeutil import in_window, minutes_of

        start, end = self.coord.config.global_.night_rest
        return in_window(minutes_of(datetime.now()), start, end)

    def _push_ziele(self) -> list[str]:
        goals: list[str] = []
        for area in self.coord.config.areas.values():
            for ent in area.role(ROLE_PUSH_TARGET):
                name = ent.split(".", 1)[-1] if ent.startswith("notify.") else ent
                if name not in goals:
                    goals.append(name)
        return goals

    def _active_speakers(self) -> list[str]:
        speakers: list[str] = []
        for area_id, rt in self.coord.areas.items():
            if not rt.occupied:
                continue
            speakers.extend(self.role(area_id, ROLE_SPEAKER))
        return sorted(set(speakers))
