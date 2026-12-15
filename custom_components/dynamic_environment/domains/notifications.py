"""Notification controller — urgency x mode channel grants (plan §7).

Every message carries a ``urgency`` (info < warning < critical). The
resolved house mode grants each channel a minimum urgency; during the
night window (``night_rest``) speakers are additionally silent unless the
message is ``critical``. Callers never query the mode themselves.

Delivery targets (reference house style): speakers of *occupied* areas via
the configured ``speaker_service`` (default ``notify.alexa_media`` with
``type: announce``), pushes to the ``push_target`` role entities.

Speaker comfort (D-2026-34): before an announcement the speaker volume is
ducked to ``ducking_level`` — never above ``notify_volume_max_pct`` — and
the previous level is restored once the announcement window passed
(``ANNOUNCE_HOLD``). ``max_announce_per_hour`` rate-limits non-critical
announcements so a chatty rule cannot spam the house.
"""

from __future__ import annotations

import logging
from collections import deque
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from ..const import (
    CHANNEL_GRANTS_FALLBACK,
    DOMAIN_NOTIFICATIONS,
    MODE_FILM,
    ROLE_PUSH_TARGET,
    ROLE_SPEAKER,
    URGENCY_LEVELS,
)
from .base import AreaView, DomainController, HouseView

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from ..rules_runtime import Intent

_LOGGER = logging.getLogger(__name__)

#: how long a speaker stays ducked before its old volume comes back
ANNOUNCE_HOLD = timedelta(minutes=2)
#: volume counts as "still ducked" (and may be restored) within this band
RESTORE_EPS = 0.02


class NotificationsController(DomainController):
    """Routes ``notify`` calls through the mode-based grants."""

    domain = DOMAIN_NOTIFICATIONS

    def __init__(self, coordinator) -> None:  # type: ignore[no-untyped-def]
        super().__init__(coordinator)
        self._last_message: str | None = None
        self._announce_times: deque[datetime] = deque()
        #: speaker → (original volume, cancel handle from async_call_later)
        self._ducked: dict[str, tuple[float, object]] = {}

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
            targets = self._push_targets()
            for target in targets:
                data = {"message": message}
                if title:
                    data["title"] = title
                await self.coord.async_issue(
                    "notify",
                    target,
                    data,
                    reason=f"announce {urgency} (mode {house.mode})",
                )
            used["push"] = targets

        speaker_min = URGENCY_LEVELS.get(grant.get("speaker", "off"), 99)
        if speaker_min <= level and not (self._night_rest_active() and level < 2):
            if level < 2 and self._rate_limited():
                _LOGGER.info("announce rate limit hit — dropping %r", message)
            else:
                speakers = self._active_speakers()
                if speakers:
                    self._announce_times.append(dt_util.now())
                    await self._duck(speakers)
                    service = cfg.speaker_service
                    domain, _, name = service.partition(".")
                    payload = dict(cfg.speaker_data)
                    payload["target"] = speakers
                    payload["message"] = message
                    await self.coord.async_issue(
                        domain or "notify",
                        name or "alexa_media",
                        payload,
                        reason=f"announce {urgency} (mode {house.mode})",
                    )
                    used["speaker"] = speakers
        _LOGGER.debug("notify → %s (mode %s): %s", used, house.mode, message)
        return used

    # ---------------------------------------------------------------- volume
    def _bound_for(self, area_id: str, name: str) -> float:
        return self.coord.bound(area_id, name)

    def _rate_limited(self) -> bool:
        cutoff = dt_util.now() - timedelta(hours=1)
        times = self._announce_times
        while times and times[0] < cutoff:
            times.popleft()
        limit = min(
            (
                self.coord.bound(area_id, "max_announce_per_hour")
                for area_id, area in self.coord.config.areas.items()
                if area.domain_enabled(self.domain)
            ),
            default=6.0,
        )
        return len(times) >= int(limit)

    async def _duck(self, speakers: dict[str, str]) -> None:
        """Duck each speaker to its area's level, capped, and schedule restore."""
        hass = self.coord.hass
        for speaker, area_id in speakers.items():
            state = hass.states.get(speaker)
            if state is None or not state.entity_id.startswith("media_player."):
                continue
            volume = state.attributes.get("volume_level")
            target = min(
                self._bound_for(area_id, "ducking_level") / 100.0,
                self._bound_for(area_id, "notify_volume_max_pct") / 100.0,
            )
            if volume is None or abs(volume - target) <= RESTORE_EPS:
                continue  # no handle, or already there
            if await self.issue(
                "media_player",
                "set_volume_level",
                entity_id=[speaker],
                volume_level=round(target, 2),
            ):
                self._schedule_restore(hass, speaker, float(volume))

    def _schedule_restore(self, hass: HomeAssistant, speaker: str, was: float) -> None:
        old = self._ducked.pop(speaker, None)
        if old is not None:
            old[1]()  # the handle itself is the cancel callable

        def restore(_now: datetime) -> None:
            self._ducked.pop(speaker, None)
            state = hass.states.get(speaker)
            volume = state.attributes.get("volume_level") if state else None
            ducked = self._duck_level(speaker)
            if volume is None or ducked is None or abs(volume - ducked) > RESTORE_EPS:
                return  # someone else owns the volume now — hands off
            hass.async_create_task(
                self.coord.async_issue(
                    "media_player",
                    "set_volume_level",
                    {"entity_id": speaker, "volume_level": round(was, 2)},
                    reason="announce settled — restore volume",
                )
            )

        handle = async_call_later(hass, ANNOUNCE_HOLD.total_seconds(), restore)
        self._ducked[speaker] = (was, handle)

    def _speakers(self, area_id: str) -> list[str]:
        """The room's speakers — configured role, else its media players.

        Legacy ducked *any* media player in the room; an explicit
        ``speaker`` role narrows that, but an empty role must not make
        ducking silently disappear (D-2026-39).
        """
        area = self.coord.config.areas[area_id]
        found = area.role(ROLE_SPEAKER)
        if found:
            return found
        return [
            ent
            for ent in area.membership
            if ent.startswith("media_player.") and area.participates(ent)
        ]

    def _duck_level(self, speaker: str) -> float | None:
        for area_id in self.coord.config.areas:
            if speaker in self._speakers(area_id):
                return (
                    min(
                        self._bound_for(area_id, "ducking_level"),
                        self._bound_for(area_id, "notify_volume_max_pct"),
                    )
                    / 100.0
                )
        return None

    def shutdown(self) -> None:
        """Cancel pending volume restores — no timers past entry unload."""
        for _target, cancel in self._ducked.values():
            cancel()
        self._ducked.clear()

    # --------------------------------------------------------------- helpers
    def _night_rest_active(self) -> bool:
        from ..engine.timeutil import in_window, minutes_of

        start, end = self.coord.config.global_.night_rest
        return in_window(minutes_of(dt_util.now()), start, end)

    def _push_targets(self) -> list[str]:
        goals: list[str] = []
        for area in self.coord.config.areas.values():
            for ent in area.role(ROLE_PUSH_TARGET):
                name = ent.split(".", 1)[-1] if ent.startswith("notify.") else ent
                if name not in goals:
                    goals.append(name)
        return goals

    def _active_speakers(self) -> dict[str, str]:
        """Speakers of occupied areas mapped back to their owning area."""
        speakers: dict[str, str] = {}
        for area_id, rt in self.coord.areas.items():
            if not rt.occupied:
                continue
            if rt.mode == MODE_FILM:
                # Kino is considerate (D-2026-123): whoever picked the
                # film asked for quiet — this room's speaker is out,
                # the rest of the house still hears the announcement
                continue
            for ent in self._speakers(area_id):
                speakers.setdefault(ent, area_id)
        return speakers
