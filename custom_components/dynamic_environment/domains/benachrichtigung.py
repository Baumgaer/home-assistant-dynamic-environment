"""Notification controller — urgency x mode channel grants (plan §7).

Every message carries a ``dringlichkeit`` (info < wichtig < kritisch). The
resolved house mode grants each channel a minimum urgency; during the
night window (``nachtruhe``) speakers are additionally silent unless the
message is ``kritisch``. Callers never query the mode themselves.

Delivery targets (reference house style): speakers of *occupied* areas via
the configured ``speaker_service`` (default ``notify.alexa_media`` with
``type: announce``), pushes to the ``push_ziel`` role entities. Ducking is
planned for v1.x (the ``ducking_level`` bound is reserved).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ..const import (
    DOMAIN_BENACHRICHTIGUNG,
    KANAL_FREIGABE_FALLBACK,
    KANAL_STUFEN,
    ROLE_PUSH_ZIEL,
    ROLE_SPEAKER,
)
from .base import AreaView, DomainController, HouseView

if TYPE_CHECKING:
    from ..rules_runtime import Intent

_LOGGER = logging.getLogger(__name__)


class BenachrichtigungController(DomainController):
    """Routes ``benachrichtige`` calls through the mode-based grants."""

    domain = DOMAIN_BENACHRICHTIGUNG

    def __init__(self, coordinator) -> None:  # type: ignore[no-untyped-def]
        super().__init__(coordinator)
        self._last_meldung: str | None = None

    # ------------------------------------------------------------- rule path
    async def house_tick(self, view: HouseView, intent: Intent | None) -> None:
        if intent is None or "meldung" not in intent.action:
            self._last_meldung = None
            return
        message = str(intent.action["meldung"])
        if self._last_meldung == message:
            return  # hold: announce each activation once
        self._last_meldung = message
        await self.async_notify(
            message,
            dringlichkeit=str(intent.action.get("dringlichkeit", "wichtig")),
        )

    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        return None

    # ------------------------------------------------------------ entrypoint
    async def async_notify(
        self, message: str, *, dringlichkeit: str = "wichtig", titel: str | None = None
    ) -> dict[str, list[str]]:
        """Deliver *message*; returns the channels/targets actually used."""
        cfg = self.coord.config.global_
        house = self.coord.house
        grant = cfg.kanal_freigabe.get(house.mode, KANAL_FREIGABE_FALLBACK)
        stufe = KANAL_STUFEN.get(dringlichkeit, 0)
        used: dict[str, list[str]] = {"push": [], "speaker": []}

        if KANAL_STUFEN.get(grant.get("push", "nie"), 99) <= stufe:
            targets = self._push_ziele()
            for target in targets:
                data = {"message": message}
                if titel:
                    data["title"] = titel
                await self.coord.async_issue("notify", target, data)
            used["push"] = targets

        speaker_min = KANAL_STUFEN.get(grant.get("speaker", "nie"), 99)
        if speaker_min <= stufe and not (self._nachtruhe() and stufe < 2):
            speakers = self._aktive_speaker()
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
        _LOGGER.info("benachrichtige → %s (modus %s): %s", used, house.mode, message)
        return used

    # --------------------------------------------------------------- helpers
    def _nachtruhe(self) -> bool:
        from datetime import datetime

        from ..engine.timeutil import in_window, minutes_of

        von, bis = self.coord.config.global_.nachtruhe
        return in_window(minutes_of(datetime.now()), von, bis)

    def _push_ziele(self) -> list[str]:
        goals: list[str] = []
        for area in self.coord.config.areas.values():
            for ent in area.role(ROLE_PUSH_ZIEL):
                name = ent.split(".", 1)[-1] if ent.startswith("notify.") else ent
                if name not in goals:
                    goals.append(name)
        return goals

    def _aktive_speaker(self) -> list[str]:
        speakers: list[str] = []
        for area_id, rt in self.coord.areas.items():
            if not rt.belegt:
                continue
            speakers.extend(self.role(area_id, ROLE_SPEAKER))
        return sorted(set(speakers))
