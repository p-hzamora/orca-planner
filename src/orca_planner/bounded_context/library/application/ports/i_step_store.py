from typing import Protocol

from orca_planner.bounded_context.library.domain.entities.step import Step


class IStepStore(Protocol):
    """Steps in layered libraries, searched in `layers()` order (highest precedence first)."""

    def layers(self) -> tuple[str, ...]: ...

    def writable(self, layer: str) -> bool: ...

    def ids(self) -> set[str]: ...

    def versions(self, step_id: str) -> list[tuple[str, int]]:
        """Every (layer, version) holding this step, in layer order."""
        ...

    def load(self, step_id: str, version: int, layer: str) -> Step: ...

    def save(self, step: Step, layer: str) -> None: ...


class IStepCodec(Protocol):
    def decode(self, text: str) -> Step:
        """Parse a step document; raises InvalidStep listing every problem."""
        ...

    def encode(self, step: Step) -> str: ...


class IStepUsage(Protocol):
    def pinned_by(self, step_id: str, version: int) -> tuple[str, ...]:
        """Who pins this exact version (workflows, plans); empty when it is free to edit."""
        ...


class ICapabilityProbe(Protocol):
    def installed(self) -> tuple[frozenset[str], frozenset[str]] | str:
        """(skills, agents) that are installed, or the reason they could not be listed."""
        ...
