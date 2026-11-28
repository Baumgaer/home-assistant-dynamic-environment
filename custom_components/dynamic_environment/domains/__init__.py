"""Domain controller registry."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .base import AreaView, DomainController, HouseView
from .heating import HeatingController
from .lighting import LightingController
from .notifications import NotificationsController
from .shading import ShadingController
from .tasks import TasksController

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
    LightingController,
    ShadingController,
    HeatingController,
    TasksController,
    NotificationsController,
)


def build_controllers(
    coordinator: DynamicEnvironmentCoordinator,
) -> list[DomainController]:
    return [cls(coordinator) for cls in CONTROLLER_CLASSES]
