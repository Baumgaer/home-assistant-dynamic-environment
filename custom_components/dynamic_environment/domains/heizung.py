"""Heating controller — setback ladder, learned reheat, anti-thrash (plan §6).

Presets: ``comfort`` / ``eco`` / ``eco_tief`` / ``schlaf`` / ``frost``.
The controller computes the target temperature per preset from the configured
deltas and drives ``climate.set_temperature`` (works across devices, unlike
device-specific preset names). ``aufheizrate`` (K/h) is learned per area from
genuine warm-up ramps and persisted through the coordinator.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..const import (
    CLASS_TRANSIT,
    DOMAIN_HEIZUNG,
    MODE_ABWESENHEIT,
    MODE_ENERGIESPAR,
    MODE_SCHLAFEN,
    ROLE_FENSTERKONTAKT,
    ROLE_THERMOSTATE,
)
from .base import AreaView, DomainController

if TYPE_CHECKING:
    from ..rules_runtime import Intent

PRESET_FROST = "frost"
PRESET_ECO_TIEF = "eco_tief"
PRESET_ECO = "eco"
PRESET_SCHLAF = "schlaf"
PRESET_COMFORT = "comfort"
REIHENFOLGIE = (
    PRESET_FROST,
    PRESET_ECO_TIEF,
    PRESET_ECO,
    PRESET_SCHLAF,
    PRESET_COMFORT,
)

COMFORT_TEMP = 21.0  # fallback when no comfort reference is known
DEFAULT_AUFHEIZRATE = 3.0  # K/h until the room has taught us better


@dataclass(slots=True)
class _Rampe:
    """Tracks one warm-up ramp to learn ``aufheizrate``."""

    start_temp: float
    start_min: float
    ziel: float


class HeizungController(DomainController):
    """Setback ladder + reheat scheduling with anti-thrash guards."""

    domain = DOMAIN_HEIZUNG

    def __init__(self, coordinator) -> None:  # type: ignore[no-untyped-def]
        super().__init__(coordinator)
        self._raeume: dict[str, _Rampe] = {}
        self._aenderungen: dict[str, list[float]] = {}  # area → minutes of changes
        self._zuletzt: dict[str, tuple[str, float]] = {}  # area → (preset, target)
        self._zuletzt_gesetzt: dict[str, float] = {}  # area → minutes of last write
        self._regel: dict[str, tuple] = {}  # area → current intent signature

    # ------------------------------------------------------------------ tick
    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        thermostate = self.role(view.area_id, ROLE_THERMOSTATE)
        if not thermostate or view.temp_ist is None:
            return
        self._lerne(view)
        if intent and "preset" in intent.action:
            # intents are imperative (D-2026-16): hold on the identical
            # intent, but a changed intent must punch through anti-thrash
            sig = (intent.action["preset"], tuple(thermostate))
            if self._regel.get(view.area_id) == sig:
                return
            self._regel[view.area_id] = sig
            self._entsperren(view.area_id, thermostate)
            if view.override:
                return
            preset = intent.action["preset"]
            target = self._target(view, preset)
            await self._set_preset(view.area_id, thermostate, preset, target, view)
            return
        if self._regel.pop(view.area_id, None) is not None:
            # a rule intent just lapsed: the anti-thrash memory may describe
            # a state the real world left behind → re-assert (D-2026-13)
            self._entsperren(view.area_id, thermostate)
        preset = self._stufenleiter(view)
        target = self._target(view, preset)
        if self._blockiert(view, preset, target):
            return
        if view.override:
            return  # manual operation wins during the override window
        await self._set_preset(view.area_id, thermostate, preset, target, view)

    def _entsperren(self, area_id: str, thermostate: list[str]) -> None:
        """Forget anti-thrash + dedup so the next write always goes out."""
        self._zuletzt.pop(area_id, None)
        self._zuletzt_gesetzt.pop(area_id, None)
        self.purge_entity_cache(thermostate)

    # ----------------------------------------------------------- stufenleiter
    def _stufenleiter(self, view: AreaView) -> str:
        """The plan §6 ladder, gate chain house → class → presence."""
        if view.klasse == CLASS_TRANSIT:
            return PRESET_FROST  # non-configurable floor
        if view.haus_modus == MODE_ABWESENHEIT:
            if view.belegt:
                return PRESET_COMFORT  # someone is there despite the flag
            # deep setback, but rücksicht keeps the sleeping side at eco
            return PRESET_ECO if view.rücksicht else PRESET_ECO_TIEF
        if view.haus_modus == MODE_SCHLAFEN:
            return PRESET_SCHLAF if not view.belegt else PRESET_ECO
        if view.haus_modus == MODE_ENERGIESPAR:
            return PRESET_ECO if not view.belegt else PRESET_COMFORT
        # Auto: presence refinement
        if view.belegt:
            return PRESET_COMFORT
        # Reheat against the *latest* person still asleep (rücksicht bridges)
        vorlauf = self._vorlauf(view, PRESET_ECO)
        if view.erwartet_ab_min is not None and view.erwartet_ab_min <= vorlauf:
            return PRESET_COMFORT
        # empty longer than eco_verzug → eco
        empty_min = self.coord.empty_minutes(view.area_id)
        if empty_min is not None and empty_min >= view.bound("eco_verzug_min"):
            return PRESET_ECO
        if self._zuletzt.get(view.area_id, (None,))[0] in (
            PRESET_ECO,
            PRESET_ECO_TIEF,
            PRESET_SCHLAF,
        ):
            return self._zuletzt[view.area_id][0]  # hold during kurz_weg
        return PRESET_COMFORT

    def _delta(self, view: AreaView, preset: str) -> float:
        return {
            PRESET_COMFORT: 0.0,
            PRESET_ECO: view.bound("eco_delta"),
            PRESET_SCHLAF: view.bound("schlaf_delta"),
            PRESET_ECO_TIEF: view.bound("eco_tief_delta"),
            PRESET_FROST: 0.0,  # absolute floor instead of a delta
        }[preset]

    def _target(self, view: AreaView, preset: str) -> float:
        if preset == PRESET_FROST:
            return view.bound("frostschutz_min")
        comfort = self.coord.comfort_temp(view.area_id) or COMFORT_TEMP
        delta = self._delta(view, preset)
        if preset == PRESET_ECO and view.rücksicht:
            delta -= view.bound("rücksicht_delta")  # eco + rücksicht_delta
        return round(comfort - delta, 1)

    def _vorlauf(self, view: AreaView, preset: str) -> float:
        """Reheat lead time in minutes (plan §6 formula)."""
        comfort = self.coord.comfort_temp(view.area_id) or COMFORT_TEMP
        ist = view.temp_ist if view.temp_ist is not None else comfort
        rate = view.aufheizrate or DEFAULT_AUFHEIZRATE
        delta_k = max(comfort - ist - self._delta(view, PRESET_COMFORT), 0.0)
        return delta_k / max(rate, 0.1) * 60 + view.bound("rueckhol_puffer_min")

    # ------------------------------------------------------------ anti-thrash
    def _blockiert(self, view: AreaView, preset: str, target: float) -> bool:
        now_min = _minutes(view)
        previous = self._zuletzt.get(view.area_id)
        if previous and previous[0] == preset:
            return True
        if previous:
            # hysterese: refuse shallow flaps across the same boundary
            if abs(previous[1] - target) < view.bound("absenk_hysterese_k") * 0.5:
                return True
            last_write = self._zuletzt_gesetzt.get(view.area_id)
            if last_write is not None and now_min - last_write < view.bound(
                "preset_halt_min"
            ):
                return True
            changes = self._aenderungen.setdefault(view.area_id, [])
            changes[:] = [m for m in changes if now_min - m < 24 * 60]
            if len(changes) >= int(view.bound("aenderungen_max_tag")):
                return True
        return False

    # --------------------------------------------------------------- actuate
    async def _set_preset(
        self,
        area_id: str,
        thermostate: list[str],
        preset: str,
        target: float,
        view: AreaView,
    ) -> None:
        now_min = _minutes(view)
        sent = await self.issue(
            "climate",
            "set_temperature",
            entity_id=thermostate,
            temperature=target,
        )
        if not sent:
            return  # thermostat gone — nothing was applied, retry next tick
        self._zuletzt[area_id] = (preset, target)
        self._zuletzt_gesetzt[area_id] = now_min
        self._aenderungen.setdefault(area_id, []).append(now_min)

    # ---------------------------------------------------------------- lernen
    def _lerne(self, view: AreaView) -> None:
        """Learn aufheizrate from genuine eco→comfort ramps.

        Ramps are discarded when the sample is tainted — an open window
        contact or a human override during the warm-up (plan §13 point 3).
        """
        area_id = view.area_id
        if view.temp_ist is None:
            return
        preset, target = self._zuletzt.get(area_id, (None, None))
        ramp = self._raeume.get(area_id)
        if ramp is not None and self._verunreinigt(view):
            self._raeume.pop(area_id, None)  # not a usable sample
            return
        if preset == PRESET_COMFORT and target:
            if ramp is None and view.temp_ist < target - 1.0:
                if self._verunreinigt(view):
                    return
                self._raeume[area_id] = _Rampe(
                    start_temp=view.temp_ist, start_min=_minutes(view), ziel=target
                )
            elif ramp is not None and view.temp_ist >= ramp.ziel - 0.3:
                dauer_h = (_minutes(view) - ramp.start_min) / 60
                delta = view.temp_ist - ramp.start_temp
                if dauer_h > 0.05 and delta >= 1.0:
                    rate = round(delta / dauer_h, 2)
                    if 0.2 <= rate <= 20:  # plausibility gate (plan open point 3)
                        self.coord.note_learned(area_id, "aufheizrate", rate)
                self._raeume.pop(area_id, None)
        elif ramp is not None and view.temp_ist < ramp.start_temp:
            self._raeume.pop(area_id, None)  # ramp abandoned

    def _verunreinigt(self, view: AreaView) -> bool:
        """True while a window is vented or a human holds the room."""
        if view.override:
            return True
        states = self.coord.hass.states
        for entity_id in self.role(view.area_id, ROLE_FENSTERKONTAKT):
            state = states.get(entity_id)
            if state is not None and state.state == "on":
                return True
        return False


def _minutes(view: AreaView) -> float:
    now = view.now
    return now.hour * 60 + now.minute if now else 0.0
