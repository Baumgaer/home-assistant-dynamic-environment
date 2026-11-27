"""Lighting controller — v1 with legacy parity for the Auto path (plan §5).

Behavior per area (unless a rule intent overrides):

- ``Manuell`` or an open override window: do nothing.
- empty room: everything off, override window is cleared (next presence is
  a fresh start — legacy ``deaktivierte_lampe_aktivieren`` behavior).
- ``Auto``: at or above ``lux_max`` everything is off; below ``lux_min`` the
  lights of the active zones go to the circadian main profile, the rest of
  the room gets the circadian ambient look.
- ``Energiespar``: active-zone lights only; ``Konzentriert``: main/task
  lights, no ambient; ``Ambiente``/``Party``: ambient lights;
  ``Schlafen``: night lights only while occupied and dark; ``Abwesenheit``: off.
- While ``rücksicht`` is active: main lights are forbidden and everything is
  capped to ``rücksicht_dimm_pct``.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ..const import (
    DOMAIN_LICHT,
    MODE_ABWESENHEIT,
    MODE_AMBIENTE,
    MODE_AUTO,
    MODE_ENERGIESPAR,
    MODE_KONZENTRIERT,
    MODE_MANUELL,
    MODE_PARTY,
    MODE_SCHLAFEN,
    ROLE_AMBIENTLICHT,
    ROLE_HAUPTLICHT,
    ROLE_NACHTLICHT,
    ROLE_TASKLICHT,
)
from ..engine.circadian import circadian_for
from .base import AreaView, DomainController, HouseView

if TYPE_CHECKING:
    from ..rules_runtime import Intent

AMBIENT_FARBEN = (0.0, 120.0, 240.0, 300.0)
TRANSITION = 2

_LOGGER = logging.getLogger(__name__)


class LichtController(DomainController):
    """Zone-aware dynamic lighting."""

    domain = DOMAIN_LICHT

    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        _LOGGER.debug(
            "tick %s: modus=%s override=%s belegt=%s lux=%s intent=%s lichter=%s",
            view.area_id,
            view.modus,
            view.override,
            view.belegt,
            view.lux,
            intent.action if intent else None,
            self._alle_lichter(view.area_id),
        )
        if view.modus == MODE_MANUELL:
            return
        override_was = self.remember(view.area_id, "override")
        self.mark(view.area_id, "override", view.override)
        if view.override and view.belegt:
            return
        if override_was:
            # window just closed — the human may have changed anything;
            # re-assert the look instead of trusting the dedup cache
            self.purge_entity_cache(self._alle_lichter(view.area_id))
            self.forget(view.area_id, "an")
            self.forget(view.area_id, "nacht")
        lights = self._alle_lichter(view.area_id)
        if not lights:
            return
        if intent is not None:
            # intents are imperative: re-issue whenever the intent itself
            # changed (stale dedup entries must not swallow it), hold on
            # the identical intent
            sig = (dict(intent.action), tuple(lights))
            if self.remember(view.area_id, "regel") == sig:
                return
            self.mark(view.area_id, "regel", sig)
            self.purge_entity_cache(lights)
            await self._an_intent(view, intent)
            return
        if self.remember(view.area_id, "regel"):
            # a rule intent just lapsed: the real world may differ from the
            # dedup cache (the rule held another state) → re-assert (D-2026-13)
            self.forget(view.area_id, "regel")
            self.purge_entity_cache(lights)
            self.forget(view.area_id, "an")
            self.forget(view.area_id, "nacht")

        if not view.belegt:
            # empty: off + fresh start for the next presence (D-2026-10)
            if self.remember(view.area_id, "an") is not False and await self.issue(
                "light", "turn_off", entity_id=lights
            ):
                self.mark(view.area_id, "an", False)
            self.coord.clear_override(view.area_id)
            return

        if view.modus == MODE_ABWESENHEIT:
            await self._aus(view)
            return
        if view.modus == MODE_SCHLAFEN:
            await self._nacht(view)
            return

        if view.modus == MODE_AUTO and view.lux is not None:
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
            ROLE_HAUPTLICHT,
            ROLE_AMBIENTLICHT,
            ROLE_TASKLICHT,
            ROLE_NACHTLICHT,
        ):
            for ent in self.role(area_id, role):
                if ent not in seen:
                    seen.append(ent)
        return seen

    def _zonen_lichter(self, view: AreaView) -> tuple[list[str], list[str]]:
        """(lights of occupied zones, remaining room lights)."""
        aktiv: list[str] = []
        for zone, belegt in view.zone_belegt.items():
            zone_cfg = self.coord.config.areas[view.area_id].zonen.get(zone)
            if zone_cfg and belegt:
                aktiv.extend(e for e in zone_cfg.lampen if e not in aktiv)
        alle = self._alle_lichter(view.area_id)
        if aktiv:
            inaktiv = [e for e in alle if e not in aktiv]
        else:
            # no zones configured (or none occupied): whole room is "active"
            aktiv, inaktiv = alle, []
        return aktiv, inaktiv

    def _cap(self, view: AreaView, brightness: float) -> float:
        if view.rücksicht:
            return min(brightness, view.bound("rücksicht_dimm_pct"))
        return brightness

    # -------------------------------------------------------------- looks
    async def _aus(self, view: AreaView) -> None:
        if self.remember(view.area_id, "an") is not False and await self.issue(
            "light", "turn_off", entity_id=self._alle_lichter(view.area_id)
        ):
            self.mark(view.area_id, "an", False)

    async def _nacht(self, view: AreaView) -> None:
        """Schlafen: night lights only, only while occupied and dark."""
        nacht = self.role(view.area_id, ROLE_NACHTLICHT)
        if not nacht:
            await self._aus(view)
            return
        dunkel = view.lux is None or view.lux < view.bound("lux_min")
        if not dunkel:
            await self._aus(view)
            return
        cap = view.bound("dimm_deckel_nacht")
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
        haupt = set(self.role(view.area_id, ROLE_HAUPTLICHT))
        task = set(self.role(view.area_id, ROLE_TASKLICHT))
        ambient = set(self.role(view.area_id, ROLE_AMBIENTLICHT))
        nacht = set(self.role(view.area_id, ROLE_NACHTLICHT))
        aktiv, inaktiv = self._zonen_lichter(view)

        modus = view.modus
        an: dict[str, dict] = {}
        if modus in (MODE_AMBIENTE, MODE_PARTY):
            for i, lamp in enumerate(sorted(ambient) or sorted(inaktiv)):
                an[lamp] = {
                    "brightness_pct": (
                        75.0 if modus == MODE_PARTY else circ.ambient_brightness_pct
                    ),
                    "hs_color": [
                        AMBIENT_FARBEN[i % len(AMBIENT_FARBEN)],
                        circ.ambient_saturation,
                    ],
                }
        elif modus == MODE_KONZENTRIERT:
            for lamp in sorted((haupt | task) & set(self._alle_lichter(view.area_id))):
                an[lamp] = {
                    "brightness_pct": self._cap(view, 100.0),
                    "color_temp_kelvin": 4000,
                }
        elif modus == MODE_ENERGIESPAR:
            for lamp in aktiv:
                if lamp in ambient:
                    continue
                an[lamp] = {
                    "brightness_pct": self._cap(view, circ.brightness_pct),
                    "color_temp_kelvin": round(circ.color_temp_k),
                }
            for lamp in nacht:
                an[lamp] = {"brightness_pct": view.bound("dimm_deckel_nacht")}
        else:  # MODE_AUTO
            if not full and self.remember(view.area_id, "an") is not True:
                # between lux_min and lux_max and not on yet: hold state
                return
            for lamp in aktiv:
                entry = {
                    "brightness_pct": self._cap(view, circ.brightness_pct),
                    "color_temp_kelvin": round(circ.color_temp_k),
                }
                if view.rücksicht and lamp in haupt:
                    continue  # main lights forbidden during rücksicht
                an[lamp] = entry
            for lamp in inaktiv:
                if lamp in nacht:
                    an[lamp] = {"brightness_pct": view.bound("dimm_deckel_nacht")}
                    continue
                if lamp in ambient or lamp not in haupt:
                    i = sorted(inaktiv).index(lamp)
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
            self.mark(view.area_id, "an", True)

    async def _an_intent(self, view: AreaView, intent: Intent) -> None:
        """Apply a rule intent: an/helligkeit_pct/farbe_hue/nachtlicht_nur/zone_nur."""
        action = intent.action
        zone_nur = bool(action.get("zone_nur"))
        nacht_nur = bool(action.get("nachtlicht_nur"))
        if nacht_nur:
            ziel = self.role(view.area_id, ROLE_NACHTLICHT)
        else:
            ziel = self._alle_lichter(view.area_id)
        if zone_nur:
            aktiv, _ = self._zonen_lichter(view)
            ziel = [e for e in ziel if e in aktiv]
        if not ziel:
            return
        if action.get("an") is False:
            if await self.issue("light", "turn_off", entity_id=ziel):
                self.mark(view.area_id, "an", False)
            return
        data: dict = {"transition": TRANSITION}
        if "helligkeit_pct" in action:
            data["brightness_pct"] = self._cap(view, float(action["helligkeit_pct"]))
        elif "dimm_frac" in action:
            circ = circadian_for(view.now)  # type: ignore[arg-type]
            data["brightness_pct"] = self._cap(
                view, circ.brightness_pct * float(action["dimm_frac"])
            )
        else:
            circ = circadian_for(view.now)  # type: ignore[arg-type]
            data["brightness_pct"] = self._cap(view, circ.brightness_pct)
            data["color_temp_kelvin"] = round(circ.color_temp_k)
        if "farbe_hue" in action:
            data["hs_color"] = [float(action["farbe_hue"]), 70.0]
        if await self.issue("light", "turn_on", entity_id=ziel, **data):
            self.mark(view.area_id, "an", True)

    async def house_tick(self, view: HouseView, intent: Intent | None) -> None:
        return None
