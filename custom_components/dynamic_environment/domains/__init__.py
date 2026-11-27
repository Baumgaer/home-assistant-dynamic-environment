"""Domain controller registry."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .aufgaben import AufgabenController
from .base import AreaView, DomainController, HouseView
from .benachrichtigung import BenachrichtigungController
from .beschattung import BeschattungController
from .heizung import HeizungController
from .licht import LichtController

if TYPE_CHECKING:
    from ..coordinator import DynamicEnvironmentCoordinator

__all__ = [
    "AreaView",
    "DomainController",
    "HouseView",
    "build_controllers",
]

#: Instantiation order matters only for dispatch order; independent domains.
CONTROLLER_CLASSES = (
    LichtController,
    BeschattungController,
    HeizungController,
    AufgabenController,
    BenachrichtigungController,
)


def build_controllers(
    coordinator: DynamicEnvironmentCoordinator,
) -> list[DomainController]:
    return [cls(coordinator) for cls in CONTROLLER_CLASSES]
