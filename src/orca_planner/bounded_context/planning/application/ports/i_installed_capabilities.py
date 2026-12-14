"""What planning needs to know about the machine that will run its tasks."""

from typing import Protocol

from orca_planner.utils import FrozenObject


class MissingDto(FrozenObject):
    """Required skills and agents that are not installed."""

    skills: tuple[str, ...] = ()
    agents: tuple[str, ...] = ()


class IInstalledCapabilities(Protocol):
    def missing(self, skills: tuple[str, ...], agents: tuple[str, ...]) -> MissingDto:
        """What is not installed; empty when that cannot be told."""
        ...
