"""Lighting controller — v1 with legacy parity for the Auto path (plan §5).

Behavior per area (unless a rule intent overrides):

- ``Manual`` or an open override window: do nothing.
- empty room: everything off, override window is cleared (next presence is
  a fresh start — legacy ``deaktivierte_lampe_aktivieren`` behavior).
- ``Auto``: at or above ``lux_max`` everything is off; below ``lux_min`` the
  lights of the active zones go to the circadian main profile, the rest of
  the room gets the circadian ambient look.
- ``Eco``: active-zone lights only; ``Focus``: main/task
  lights, no ambient; ``Ambience``/``Party``: ambient lights;
  ``Sleep``: night lights only while occupied and dark; ``Away``: off.
- While ``consideration`` is active: main lights are forbidden and everything is
  capped to ``consideration_dim_pct``.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ..const import (
    DOMAIN_LIGHTING,
    MODE_AMBIENCE,
    MODE_AUTO,
    MODE_AWAY,
    MODE_ECO,
    MODE_FOCUS,
    MODE_MANUAL,
    MODE_PARTY,
    MODE_SLEEP,
    ROLE_AMBIENT_LIGHT,
    ROLE_MAIN_LIGHT,
    ROLE_NIGHT_LIGHT,
    ROLE_TASK_LIGHT,
)
from ..engine.circadian import circadian_for
from .base import AreaView, DomainController, HouseView

if TYPE_CHECKING:
    from ..rules_runtime import Intent

AMBIENT_FARBEN = (0.0, 120.0, 240.0, 300.0)
TRANSITION = 2

_LOGGER = logging.getLogger(__name__)


class LightingController(DomainController):
    """Zone-aware dynamic lighting."""

    domain = DOMAIN_LIGHTING

    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        _LOGGER.debug(
            "tick %s: mode=%s override=%s occupied=%s lux=%s intent=%s lichter=%s",
            view.area_id,
            view.mode,
            view.override,
            view.occupied,
            view.lux,
            intent.action if intent else None,
            self._alle_lichter(view.area_id),
        )
        if view.mode == MODE_MANUAL:
            return
        override_was = self.remember(view.area_id, "override")
        self.mark(view.area_id, "override", view.override)
        if view.override and view.occupied:
            return
        if override_was:
            # window just closed — the human may have changed anything;
            # re-assert the look instead of trusting the dedup cache
            self.purge_entity_cache(self._alle_lichter(view.area_id))
            self.forget(view.area_id, "on")
            self.forget(view.area_id, "nacht")
        lights = self._alle_lichter(view.area_id)
        if not lights:
            return
        if intent is not None:
            # intents are imperative: re-issue whenever the intent itself
            # changed (stale dedup entries must not swallow it), hold on
            # the identical intent
            sig = (dict(intent.action), tuple(lights))
            if self.remember(view.area_id, "rule") == sig:
                return
            self.mark(view.area_id, "rule", sig)
            self.purge_entity_cache(lights)
            await self._lighting_intent(view, intent)
            return
        if self.remember(view.area_id, "rule"):
            # a rule intent just lapsed: the real world may differ from the
            # dedup cache (the rule held another state) → re-assert (D-2026-13)
            self.forget(view.area_id, "rule")
            self.purge_entity_cache(lights)
            self.forget(view.area_id, "on")
            self.forget(view.area_id, "nacht")

        if not view.occupied:
            # empty: off + fresh start for the next presence (D-2026-10)
            if self.remember(view.area_id, "on") is not False and await self.issue(
                "light", "turn_off", entity_id=lights
            ):
                self.mark(view.area_id, "on", False)
            self.coord.clear_override(view.area_id)
            return

        if view.mode == MODE_AWAY:
            await self._aus(view)
            return
        if view.mode == MODE_SLEEP:
            await self._nacht(view)
            return

        if view.mode == MODE_AUTO and view.lux is not None:
            if view.lux >= view.bound("lux_max"):
                await self._aus(view)
                return
            below_min = view.lux < view.bound("lux_min")
        else:
            below_min = True

        await self._auto_look(view, full=below_min)

    # ------------------------------------------------------------- lookups
    def _alle_lichter(self, area_id: str) -> list[str]:
        seen: list[str] = []
        for role in (
            ROLE_MAIN_LIGHT,
            ROLE_AMBIENT_LIGHT,
            ROLE_TASK_LIGHT,
            ROLE_NIGHT_LIGHT,
        ):
            for ent in self.role(area_id, role):
                if ent not in seen:
                    seen.append(ent)
        return seen

    def _zones_lights(self, view: AreaView) -> tuple[list[str], list[str]]:
        """(lights of occupied zones, remaining room lights)."""
        active_lamps: list[str] = []
        for zone, occupied in view.zone_occupied.items():
            zone_cfg = self.coord.config.areas[view.area_id].zones.get(zone)
            if zone_cfg and occupied:
                active_lamps.extend(e for e in zone_cfg.lights if e not in active_lamps)
        alle = self._alle_lichter(view.area_id)
        if active_lamps:
            inactive = [e for e in alle if e not in active_lamps]
        else:
            # no zones configured (or none occupied): whole room is "active"
            active_lamps, inactive = alle, []
        return active_lamps, inactive

    def _cap(self, view: AreaView, brightness: float) -> float:
        if view.consideration:
            return min(brightness, view.bound("consideration_dim_pct"))
        return brightness

    # -------------------------------------------------------------- looks
    async def _aus(self, view: AreaView) -> None:
        if self.remember(view.area_id, "on") is not False and await self.issue(
            "light", "turn_off", entity_id=self._alle_lichter(view.area_id)
        ):
            self.mark(view.area_id, "on", False)

    async def _nacht(self, view: AreaView) -> None:
        """Sleep: night lights only, only while occupied and dark."""
        nacht = self.role(view.area_id, ROLE_NIGHT_LIGHT)
        if not nacht:
            await self._aus(view)
            return
        dark = view.lux is None or view.lux < view.bound("lux_min")
        if not dark:
            await self._aus(view)
            return
        cap = view.bound("night_dim_cap")
        if self.remember(view.area_id, "nacht") != (tuple(nacht), cap) and (
            await self.issue(
                "light",
                "turn_on",
                entity_id=nacht,
                brightness_pct=cap,
                transition=TRANSITION,
            )
        ):
            self.mark(view.area_id, "nacht", (tuple(nacht), cap))

    async def _auto_look(self, view: AreaView, *, full: bool) -> None:
        circ = circadian_for(view.now)  # type: ignore[arg-type]
        haupt = set(self.role(view.area_id, ROLE_MAIN_LIGHT))
        task = set(self.role(view.area_id, ROLE_TASK_LIGHT))
        ambient = set(self.role(view.area_id, ROLE_AMBIENT_LIGHT))
        nacht = set(self.role(view.area_id, ROLE_NIGHT_LIGHT))
        active_lamps, inactive = self._zones_lights(view)

        mode = view.mode
        an: dict[str, dict] = {}
        if mode in (MODE_AMBIENCE, MODE_PARTY):
            for i, lamp in enumerate(sorted(ambient) or sorted(inactive)):
                an[lamp] = {
                    "brightness_pct": (
                        75.0 if mode == MODE_PARTY else circ.ambient_brightness_pct
                    ),
                    "hs_color": [
                        AMBIENT_FARBEN[i % len(AMBIENT_FARBEN)],
                        circ.ambient_saturation,
                    ],
                }
        elif mode == MODE_FOCUS:
            for lamp in sorted((haupt | task) & set(self._alle_lichter(view.area_id))):
                an[lamp] = {
                    "brightness_pct": self._cap(view, 100.0),
                    "color_temp_kelvin": 4000,
                }
        elif mode == MODE_ECO:
            for lamp in active_lamps:
                if lamp in ambient:
                    continue
                an[lamp] = {
                    "brightness_pct": self._cap(view, circ.brightness_pct),
                    "color_temp_kelvin": round(circ.color_temp_k),
                }
            for lamp in nacht:
                an[lamp] = {"brightness_pct": view.bound("night_dim_cap")}
        else:  # MODE_AUTO
            if not full and self.remember(view.area_id, "on") is not True:
                # between lux_min and lux_max and not on yet: hold state
                return
            for lamp in active_lamps:
                entry = {
                    "brightness_pct": self._cap(view, circ.brightness_pct),
                    "color_temp_kelvin": round(circ.color_temp_k),
                }
                if view.consideration and lamp in haupt:
                    continue  # main lights forbidden during consideration
                an[lamp] = entry
            for lamp in inactive:
                if lamp in nacht:
                    an[lamp] = {"brightness_pct": view.bound("night_dim_cap")}
                    continue
                if lamp in ambient or lamp not in haupt:
                    i = sorted(inactive).index(lamp)
                    an[lamp] = {
                        "brightness_pct": self._cap(view, circ.ambient_brightness_pct),
                        "hs_color": [
                            AMBIENT_FARBEN[i % len(AMBIENT_FARBEN)],
                            circ.ambient_saturation,
                        ],
                    }

        delivered = True
        for lamp, data in sorted(an.items()):
            if not await self.issue(
                "light", "turn_on", entity_id=[lamp], transition=TRANSITION, **data
            ):
                delivered = False  # lamp missing — retry once it pairs
        if an and delivered:
            self.mark(view.area_id, "on", True)

    async def _lighting_intent(self, view: AreaView, intent: Intent) -> None:
        """Apply a rule intent: on/brightness_pct/color_hue/nightlight/zone."""
        action = intent.action
        zone_only = bool(action.get("zone_only"))
        nacht_nur = bool(action.get("nightlight_only"))
        if nacht_nur:
            target = self.role(view.area_id, ROLE_NIGHT_LIGHT)
        else:
            target = self._alle_lichter(view.area_id)
        if zone_only:
            active_lamps, _ = self._zones_lights(view)
            target = [e for e in target if e in active_lamps]
        if not target:
            return
        if action.get("on") is False:
            if await self.issue("light", "turn_off", entity_id=target):
                self.mark(view.area_id, "on", False)
            return
        data: dict = {"transition": TRANSITION}
        if "brightness_pct" in action:
            data["brightness_pct"] = self._cap(view, float(action["brightness_pct"]))
        elif "dimm_frac" in action:
            circ = circadian_for(view.now)  # type: ignore[arg-type]
            data["brightness_pct"] = self._cap(
                view, circ.brightness_pct * float(action["dimm_frac"])
            )
        else:
            circ = circadian_for(view.now)  # type: ignore[arg-type]
            data["brightness_pct"] = self._cap(view, circ.brightness_pct)
            data["color_temp_kelvin"] = round(circ.color_temp_k)
        if "color_hue" in action:
            data["hs_color"] = [float(action["color_hue"]), 70.0]
        if await self.issue("light", "turn_on", entity_id=target, **data):
            self.mark(view.area_id, "on", True)

    async def house_tick(self, view: HouseView, intent: Intent | None) -> None:
        return None
