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
- ``transit`` areas: presence light regardless of lux, at
  ``transit_dim_frac`` of the circadian profile (D-2026-21 baseline).
- While ``consideration`` is active: night lights only at
  ``consideration_dim_pct``; without night lights the main lights are
  forbidden and everything is capped to ``consideration_dim_pct``.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from ..const import (
    CLASS_TRANSIT,
    DOMAIN_LIGHTING,
    MODE_ACTIVE,
    MODE_AMBIENCE,
    MODE_AUTO,
    MODE_AWAY,
    MODE_ECO,
    MODE_EVENING,
    MODE_FILM,
    MODE_FOCUS,
    MODE_HOLIDAY,
    MODE_MORNING,
    MODE_PARTY,
    MODE_SLEEP,
    ROLE_AMBIENT_LIGHT,
    ROLE_MAIN_LIGHT,
    ROLE_NIGHT_LIGHT,
    ROLE_TASK_LIGHT,
)
from ..engine.circadian import circadian_for
from ..engine.timeutil import in_window, minutes_of
from .base import AreaView, DomainController, HouseView

if TYPE_CHECKING:
    from ..rules_runtime import Intent

AMBIENT_HUES = (0.0, 120.0, 240.0, 300.0)
TRANSITION = 2

#: Kino sits a step under Ambience's ambient level (D-2026-123) — the
#: room still glows, just darker.
FILM_DROP_PCT = 15.0
#: Holiday presence simulation (D-2026-123): configured rooms light
#: their evening from 18:00 until the night rest window begins.
HOLIDAY_SIM_FROM = 18 * 60

#: Modes that run the circadian programme (D-2026-121): Auto rides the
#: full curve, Aktiv leaves the ambient light out, Morning and Evening
#: ride the same curve under a warm lid — the caps below are their
#: ceilings on the curve's 0…1 day factor.
CURVE_MODES = (MODE_AUTO, MODE_ACTIVE, MODE_MORNING, MODE_EVENING)
MORNING_CAP = 0.5
EVENING_CAP = 0.4

_LOGGER = logging.getLogger(__name__)


class LightingController(DomainController):
    """Zone-aware dynamic lighting."""

    domain = DOMAIN_LIGHTING
    #: entities under manual hold for the current tick (D-2026-32)
    _held: frozenset[str] = frozenset()

    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        self._held = view.held
        _LOGGER.debug(
            "tick %s: mode=%s override=%s occupied=%s lux=%s intent=%s lights=%s",
            view.area_id,
            view.mode,
            view.override,
            view.occupied,
            view.lux,
            intent.action if intent else None,
            self._all_lights(view.area_id),
        )
        if view.manual:
            self.note(view.area_id, "Manual mode — lighting idle")
            return
        override_was = self.remember(view.area_id, "override")
        self.mark(view.area_id, "override", view.override)
        if view.override and view.occupied:
            self.note(view.area_id, "override window — lights held")
            return
        if override_was:
            # window just closed — the human may have changed anything;
            # re-assert the look instead of trusting the dedup cache
            self.purge_entity_cache(self._all_lights(view.area_id))
            self.forget(view.area_id, "on")
            self.forget(view.area_id, "nacht")
        lights = self._all_lights(view.area_id)
        if not lights:
            return
        if intent is not None:
            # intents are imperative: re-issue whenever the intent itself
            # changed (stale dedup entries must not swallow it), hold on
            # the identical intent
            sig = (dict(intent.action), tuple(lights))
            if self.remember(view.area_id, "rule") == sig:
                self.note(view.area_id, "rule held", rule=dict(intent.action))
                return
            self.mark(view.area_id, "rule", sig)
            self.purge_entity_cache(lights)
            self.note(view.area_id, "rule", rule=dict(intent.action))
            await self._lighting_intent(view, intent)
            return
        if self.remember(view.area_id, "rule"):
            # a rule intent just lapsed: the real world may differ from the
            # dedup cache (the rule held another state) → re-assert (D-2026-13)
            self.forget(view.area_id, "rule")
            self.purge_entity_cache(lights)
            self.forget(view.area_id, "on")
            self.forget(view.area_id, "nacht")

        if view.mode == MODE_HOLIDAY:
            # Ferien (D-2026-123): the house is gone for a while. The
            # configured rooms play their evening — ambient lamps from
            # six until the night rest begins, dark when an honest
            # evening goes quiet — everything else stays away scene.
            if self._presence_sim_active(view):
                await self._holiday_evening(view)
                return
            self.forget(view.area_id, "ferien")
            self.note(view.area_id, "Holiday — away scene")
            await self._lights_off(view)
            return

        if not view.occupied:
            # empty: off + fresh start for the next presence (D-2026-10)
            self.note(view.area_id, "empty — off")
            if self.remember(view.area_id, "on") is not False and await self.issue(
                "light", "turn_off", entity_id=lights
            ):
                self.mark(view.area_id, "on", False)
            self.coord.clear_mode_override(view.area_id)
            return

        if view.mode == MODE_AWAY:
            self.note(view.area_id, "Away — away scene")
            await self._lights_off(view)
            return
        if view.mode == MODE_SLEEP:
            self.note(view.area_id, "Sleep — night scene")
            await self._night(view)
            return

        if view.consideration:
            # Baseline that used to ship as the consideration_cap rule
            # (D-2026-21): someone sleeps nearby — night lights only.
            self.note(view.area_id, "consideration — night lights only")
            await self._consideration_look(view)
            return
        if view.area_class == CLASS_TRANSIT:
            # Presence light for transit rooms ignores lux (used to be the
            # transit_auto rule): passing through always lights the way,
            # slightly below the circadian cap.
            self.note(view.area_id, "transit — presence light")
            await self._auto_look(view, full=True, dim=view.bound("transit_dim_frac"))
            return

        if view.mode in CURVE_MODES and view.lux is not None:
            if view.lux >= view.bound("lux_max"):
                self.note(
                    view.area_id,
                    f"bright enough ({round(view.lux)} lx) — off",
                    lux=round(view.lux),
                )
                await self._lights_off(view)
                return
            below_min = view.lux < view.bound("lux_min")
        else:
            below_min = True

        self.note(
            view.area_id,
            f"occupied — {'full' if below_min else 'dimmed'} auto look",
            lux=round(view.lux) if view.lux is not None else None,
        )
        await self._auto_look(view, full=below_min)

    # ------------------------------------------------------------- lookups
    def _zone_lights(self, area_id: str):
        """All zone lights of the area, exceptions removed (D-2026-26)."""
        area = self.coord.config.areas[area_id]
        return [
            light
            for zone in area.zones.values()
            for light in zone.lights
            if area.participates(light.entity)
        ]

    def _zone_typed(self, area_id: str, light_type: str) -> set[str]:
        """Entities assigned to any zone with the given light type."""
        return {
            light.entity
            for light in self._zone_lights(area_id)
            if light.type == light_type
        }

    def _seen_lights(self, area_id: str) -> list[str]:
        """Every light this controller speaks for — holds included."""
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
        for light in self._zone_lights(area_id):
            if light.entity not in seen:
                seen.append(light.entity)
        return seen

    def _all_lights(self, area_id: str) -> list[str]:
        seen = self._seen_lights(area_id)
        # a lamp the human touched is theirs until released (D-2026-32)
        return [e for e in seen if e not in self._held]

    def _zones_lights(self, view: AreaView) -> tuple[list[str], list[str]]:
        """(lights of occupied zones, remaining room lights)."""
        active_lamps: list[str] = []
        for zone, occupied in view.zone_occupied.items():
            zone_cfg = self.coord.config.areas[view.area_id].zones.get(zone)
            if zone_cfg and occupied:
                for light in zone_cfg.lights:
                    ent = light.entity
                    if self.coord.config.is_excluded(ent) or ent in active_lamps:
                        continue
                    active_lamps.append(ent)
        all_lamps = self._all_lights(view.area_id)
        if active_lamps:
            inactive = [e for e in all_lamps if e not in active_lamps]
        else:
            # no zones configured (or none occupied): whole room is "active"
            active_lamps, inactive = all_lamps, []
        return active_lamps, inactive

    def _night_lamps(self, view: AreaView) -> list[str]:
        """Night-role lights plus zone lights typed ``night`` (D-2026-26)."""
        night_lights = self.role(view.area_id, ROLE_NIGHT_LIGHT)
        zone_night = sorted(self._zone_typed(view.area_id, "night"))
        return list(dict.fromkeys([*night_lights, *zone_night]))

    def _cap(self, view: AreaView, brightness: float) -> float:
        if view.consideration:
            return min(brightness, view.bound("consideration_dim_pct"))
        return brightness

    def _band(self, view: AreaView, brightness: float) -> float:
        """User's floor/cap band for the automatic look (D-2026-31)."""
        return min(
            view.bound("dim_max_pct"), max(view.bound("dim_min_pct"), brightness)
        )

    def _ambient_pct(self, view: AreaView, circ_level: float) -> float:
        """Ambient sits ``ambient_drop_pct`` points below the room's current
        circadian level — always at least faintly on, never over the cap."""
        level = min(circ_level, view.bound("dim_max_pct")) - view.bound(
            "ambient_drop_pct"
        )
        return max(5.0, level)

    # -------------------------------------------------------------- looks
    async def _lights_off(self, view: AreaView) -> None:
        if self.remember(view.area_id, "on") is not False and await self.issue(
            "light", "turn_off", entity_id=self._all_lights(view.area_id)
        ):
            self.mark(view.area_id, "on", False)

    async def _night(self, view: AreaView) -> None:
        """Sleep: night lights only, only while occupied and dark."""
        night_lights = self._night_lamps(view)
        if not night_lights:
            await self._lights_off(view)
            return
        dark = view.lux is None or view.lux < view.bound("lux_min")
        if not dark:
            await self._lights_off(view)
            return
        cap = view.bound("night_dim_cap")
        if self.remember(view.area_id, "nacht") != (tuple(night_lights), cap) and (
            await self.issue(
                "light",
                "turn_on",
                entity_id=night_lights,
                brightness_pct=cap,
                transition=TRANSITION,
            )
        ):
            self.mark(view.area_id, "nacht", (tuple(night_lights), cap))

    def _presence_sim_active(self, view: AreaView) -> bool:
        """Is the Holiday simulation playing in this room right now?
        (D-2026-123)

        The configured room plays its evening from six in the evening
        until the global night rest begins — after that an honest
        evening goes quiet too.
        """
        area = self.coord.config.areas[view.area_id]
        if not area.presence_sim or view.now is None:
            return False
        minutes = minutes_of(view.now)
        start, end = self.coord.config.global_.night_rest
        return minutes >= HOLIDAY_SIM_FROM and not in_window(minutes, start, end)

    async def _holiday_evening(self, view: AreaView) -> None:
        """The simulation's look: ambient lamps at the evening's level."""
        circ = circadian_for(view.now)
        ambient = sorted(
            set(self.role(view.area_id, ROLE_AMBIENT_LIGHT))
            | self._zone_typed(view.area_id, "ambient")
        ) or sorted(self._all_lights(view.area_id))
        pct = self._ambient_pct(view, circ.brightness_pct)
        self.note(view.area_id, f"Holiday — presence simulation ({pct:.0f} %)")
        if self.remember(view.area_id, "ferien") == (tuple(ambient), pct):
            return
        if await self.issue(
            "light",
            "turn_on",
            entity_id=ambient,
            brightness_pct=pct,
            transition=TRANSITION,
        ):
            self.mark(view.area_id, "ferien", (tuple(ambient), pct))
            self.mark(view.area_id, "on", True)

    async def _consideration_look(self, view: AreaView) -> None:
        """Consideration: night lights only at the dim bound, everything else off."""
        night_lights = self._night_lamps(view)
        if not night_lights:
            # nothing gentle to offer: fall back to the capped look,
            # which already forbids the main lights (§5)
            await self._auto_look(view, full=True)
            return
        pct = view.bound("consideration_dim_pct")
        others = [e for e in self._all_lights(view.area_id) if e not in night_lights]
        if others and await self.issue("light", "turn_off", entity_id=others):
            self.mark(view.area_id, "on", False)
        if await self.issue(
            "light",
            "turn_on",
            entity_id=night_lights,
            brightness_pct=pct,
            transition=TRANSITION,
        ):
            self.mark(view.area_id, "on", True)

    def _auto_plan(
        self, view: AreaView, *, full: bool, dim: float = 1.0
    ) -> dict[str, dict] | None:
        """What the automatic look wants each lamp to be — a pure plan.

        ``None`` means the look has no word this tick (the lux band
        between min and max, and the room has not been lit yet). The
        delivery half lives in :meth:`_auto_look`; the agreement probe
        (D-2026-115) asks this one directly.
        """
        mode = view.mode
        # Morning and Abend ride the same circadian curve under a lid
        # (D-2026-121): the ramp stays warm, the descent stays low
        cap = (
            MORNING_CAP
            if mode == MODE_MORNING
            else EVENING_CAP
            if mode == MODE_EVENING
            else None
        )
        circ = circadian_for(view.now, factor_cap=cap)  # type: ignore[arg-type]
        # light types: role assignment plus zone light types (D-2026-26)
        main_lights = set(self.role(view.area_id, ROLE_MAIN_LIGHT)) | self._zone_typed(
            view.area_id, "main"
        )
        task = set(self.role(view.area_id, ROLE_TASK_LIGHT)) | self._zone_typed(
            view.area_id, "task"
        )
        ambient = set(self.role(view.area_id, ROLE_AMBIENT_LIGHT)) | self._zone_typed(
            view.area_id, "ambient"
        )
        night_lights = set(
            self.role(view.area_id, ROLE_NIGHT_LIGHT)
        ) | self._zone_typed(view.area_id, "night")
        active_lamps, inactive = self._zones_lights(view)

        on_lights: dict[str, dict] = {}
        if mode in (MODE_AMBIENCE, MODE_PARTY, MODE_FILM):
            for i, lamp in enumerate(sorted(ambient) or sorted(inactive)):
                pct = (
                    75.0
                    if mode == MODE_PARTY
                    else self._ambient_pct(view, circ.brightness_pct)
                    - (FILM_DROP_PCT if mode == MODE_FILM else 0.0)
                )
                on_lights[lamp] = {
                    "brightness_pct": max(5.0, pct),
                    "hs_color": [
                        AMBIENT_HUES[i % len(AMBIENT_HUES)],
                        circ.ambient_saturation,
                    ],
                }
        elif mode == MODE_FOCUS:
            for lamp in sorted(
                (main_lights | task) & set(self._all_lights(view.area_id))
            ):
                on_lights[lamp] = {
                    "brightness_pct": self._cap(view, 100.0),
                    "color_temp_kelvin": 4000,
                }
        elif mode == MODE_ECO:
            for lamp in active_lamps:
                if lamp in ambient:
                    continue
                on_lights[lamp] = {
                    "brightness_pct": self._cap(
                        view, self._band(view, circ.brightness_pct)
                    ),
                    "color_temp_kelvin": round(circ.color_temp_k),
                }
            for lamp in night_lights:
                on_lights[lamp] = {"brightness_pct": view.bound("night_dim_cap")}
        else:  # Auto, Active, Morning, Evening — the curve programme
            if not full and self.remember(view.area_id, "on") is not True:
                # between lux_min and lux_max and not on yet: hold state
                return None
            for lamp in active_lamps:
                if (
                    mode == MODE_ACTIVE
                    and lamp in ambient
                    and lamp not in main_lights
                    and lamp not in task
                ):
                    continue  # Aktiv knows no ambient light (D-2026-121)
                entry = {
                    "brightness_pct": self._cap(
                        view, self._band(view, circ.brightness_pct * dim)
                    ),
                    "color_temp_kelvin": round(circ.color_temp_k),
                }
                if view.consideration and lamp in main_lights:
                    continue  # main lights forbidden during consideration
                on_lights[lamp] = entry
            for lamp in inactive:
                if lamp in night_lights:
                    on_lights[lamp] = {"brightness_pct": view.bound("night_dim_cap")}
                    continue
                if mode == MODE_ACTIVE:
                    continue  # Aktiv knows no ambient light (D-2026-121)
                if lamp in ambient or lamp not in main_lights:
                    i = sorted(inactive).index(lamp)
                    on_lights[lamp] = {
                        "brightness_pct": self._cap(
                            view, self._ambient_pct(view, circ.brightness_pct * dim)
                        ),
                        "hs_color": [
                            AMBIENT_HUES[i % len(AMBIENT_HUES)],
                            circ.ambient_saturation,
                        ],
                    }
        return on_lights

    async def _auto_look(self, view: AreaView, *, full: bool, dim: float = 1.0) -> None:
        on_lights = self._auto_plan(view, full=full, dim=dim)
        if on_lights is None:
            return
        delivered = True
        for lamp, data in sorted(on_lights.items()):
            if not await self.issue(
                "light", "turn_on", entity_id=[lamp], transition=TRANSITION, **data
            ):
                delivered = False  # lamp missing — retry once it pairs
        if on_lights and delivered:
            self.mark(view.area_id, "on", True)

    async def _lighting_intent(self, view: AreaView, intent: Intent) -> None:
        """Apply a rule intent: on/brightness_pct/color_hue/nightlight/zone."""
        action = intent.action
        zone_only = bool(action.get("zone_only"))
        nightlight_only = bool(action.get("nightlight_only"))
        if nightlight_only:
            target = self.role(view.area_id, ROLE_NIGHT_LIGHT)
        else:
            target = self._all_lights(view.area_id)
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

    # ------------------------------------------------------------ agreement
    def held_agreements(self, view: AreaView) -> list[str]:
        """Held lamps the lighting currently wants exactly as they stand
        go back to the house unseen (D-2026-115).

        The agreement is about what the household sees — on/off,
        brightness, and the warmth or colour the look asks for — not
        about the exact wire. While a rule intent owns the room the
        probe stays quiet: an imperative is not something to look
        through.
        """
        if view.manual or self.remember(view.area_id, "rule"):
            return []
        held = [e for e in self._seen_lights(view.area_id) if e in view.held]
        if not held:
            return []
        if view.override and view.occupied:
            return []  # the override window still speaks for the hand
        want = self._want_plan(view)
        out = []
        for lamp in held:
            if lamp not in want:
                continue
            state = self.coord.hass.states.get(lamp)
            if state is not None and self._lamp_agrees(state, want[lamp]):
                out.append(lamp)
        return out

    def _want_plan(self, view: AreaView) -> dict[str, dict | None]:
        """The lighting's current wish for every lamp — a ``None`` value
        means *off*, an absent lamp has no word (yet).

        The same decision chain :meth:`tick` walks, with the hands
        lifted (D-2026-115): it issues nothing and marks nothing.
        """
        seen = self._seen_lights(view.area_id)
        saved, self._held = self._held, frozenset()
        try:
            if view.mode == MODE_HOLIDAY and self._presence_sim_active(view):
                return {}  # the simulation is the wish's evening face (D-2026-123)
            if not seen or not view.occupied or view.mode in (MODE_AWAY, MODE_HOLIDAY):
                # empty room and Away both want everything off
                return dict.fromkeys(seen)
            if view.mode == MODE_SLEEP:
                if view.lux is not None and view.lux >= view.bound("lux_min"):
                    return dict.fromkeys(seen)  # not dark — the night off
                cap = view.bound("night_dim_cap")
                return {
                    e: {"brightness_pct": cap}
                    for e in self._night_lamps(view)
                    if e in seen
                }
            if view.consideration:
                night = set(self._night_lamps(view))
                if not night:
                    return self._auto_plan(view, full=True) or {}
                pct = view.bound("consideration_dim_pct")
                return {
                    e: {"brightness_pct": pct} if e in night else None for e in seen
                }
            if view.area_class == CLASS_TRANSIT:
                return (
                    self._auto_plan(view, full=True, dim=view.bound("transit_dim_frac"))
                    or {}
                )
            if view.mode in CURVE_MODES and view.lux is not None:
                if view.lux >= view.bound("lux_max"):
                    return dict.fromkeys(seen)  # bright enough — off
                below_min = view.lux < view.bound("lux_min")
            else:
                below_min = True
            return self._auto_plan(view, full=below_min) or {}
        finally:
            self._held = saved

    @staticmethod
    def _lamp_agrees(state: Any, want: dict | None) -> bool:
        """Does the lamp as it stands answer the wish (D-2026-115)?

        Tolerances are what a human would call the same light: three
        brightness points, a hundred kelvin, a few degrees of hue.
        """
        if want is None:
            return state.state == "off"
        if state.state != "on":
            return False
        attrs = state.attributes or {}
        if "brightness_pct" in want:
            raw = attrs.get("brightness")
            pct = 100.0 if raw is None else float(raw) * 100.0 / 255.0
            if abs(pct - float(want["brightness_pct"])) > 3.0:
                return False
        if "color_temp_kelvin" in want:
            cur = attrs.get("color_temp_kelvin")
            if (
                cur is None
                or abs(float(cur) - float(want["color_temp_kelvin"])) > 100.0
            ):
                return False
        if "hs_color" in want:
            cur = attrs.get("hs_color")
            target = want["hs_color"]
            if not cur:
                return False
            delta = abs(((float(cur[0]) - float(target[0]) + 540.0) % 360.0) - 180.0)
            if delta > 6.0 or abs(float(cur[1]) - float(target[1])) > 15.0:
                return False
        return True

    async def house_tick(self, view: HouseView, intent: Intent | None) -> None:
        return None
