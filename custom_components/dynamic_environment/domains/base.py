"""Domain controller interface: facts in, intent out (plan §1).

A controller knows only its own domain, the typed roles of an area and the
winning rule intent — never HA plumbing beyond ``coordinator.async_issue``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, ClassVar

if TYPE_CHECKING:
    from ..coordinator import DynamicEnvironmentCoordinator
    from ..rules_runtime import Intent


@dataclass(frozen=True, slots=True)
class HouseView:
    """Read-only snapshot of house-level facts for one tick."""

    mode: str
    quelle: str
    at_home: bool
    security_mode: str | None
    elevation: float | None
    azimuth: float | None
    wetter_zustand: str | None
    aussen_lux: float | None
    temp_aussen: float | None
    energiepreis: float | None
    personen_zuhause: int
    nachtruhe: bool
    now: datetime


@dataclass(frozen=True, slots=True)
class AreaView:
    """Read-only snapshot of one area for one tick."""

    area_id: str
    klasse: str
    modus: str
    haus_modus: str
    belegt: bool
    belegt_seit_min: float | None
    lux: float | None
    temp_ist: float | None
    preset_ist: str | None
    personen_im_raum: int
    rücksicht: bool
    override: bool
    erwartet_ab_min: float | None
    aufheizrate: float | None
    zone_belegt: Mapping[str, bool] = field(default_factory=dict)
    bounds: Mapping[str, float] = field(default_factory=dict)
    now: datetime | None = None

    def bound(self, name: str) -> float:
        return self.bounds[name]


class DomainController(ABC):
    """One controller per domain, instantiated once per config entry."""

    domain: ClassVar[str]

    def __init__(self, coordinator: DynamicEnvironmentCoordinator) -> None:
        self.coord = coordinator
        #: last issued command per (area, kind) for cheap dedup
        self._letzte_befehle: dict[tuple[str, str], Any] = {}

    # -- helpers ------------------------------------------------------------
    def role(self, area_id: str, role: str) -> list[str]:
        area = self.coord.config.areas[area_id]
        return area.role(role)

    async def issue(self, domain: str, service: str, **payload: Any) -> None:
        """Send a service call unless the identical one was just sent."""
        key = (domain, service)
        signature = repr(sorted(payload.items(), key=lambda kv: kv[0]))
        if self._letzte_befehle.get(key) == signature:
            return
        self._letzte_befehle[key] = signature
        await self.coord.async_issue(domain, service, payload)

    def remember(self, area_id: str, kind: str) -> Any:
        return self._letzte_befehle.get((area_id, kind))

    def forget(self, area_id: str, kind: str) -> None:
        self._letzte_befehle.pop((area_id, kind), None)

    def mark(self, area_id: str, kind: str, value: Any) -> None:
        self._letzte_befehle[(area_id, kind)] = value

    # -- lifecycle ------------------------------------------------------------
    @abstractmethod
    async def tick(self, view: AreaView, intent: Intent | None) -> None:
        """Per enabled area each tick."""

    async def house_tick(  # noqa: B027  (intentional default no-op)
        self, view: HouseView, intent: Intent | None
    ) -> None:
        """House scope once per tick (default: nothing)."""

    async def release(  # noqa: B027  (intentional default no-op)
        self, view: AreaView, token: str
    ) -> None:
        """An ``aufhebung`` fired for a rule intent of this domain."""

    async def house_release(  # noqa: B027  (intentional default no-op)
        self, view: HouseView, token: str
    ) -> None:
        """House-scope release."""
