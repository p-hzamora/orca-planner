"""Memory is pluggable: plans recall earlier conclusions and leave their own."""

from typing import Protocol

from orca_planner.utils import FrozenObject


class ConclusionDto(FrozenObject):
    plan_id: str
    workflow: str | None
    outcome: str
    text: str


class IMemoryStore(Protocol):
    def recall(self, query: str, limit: int) -> list[str]:
        """Earlier conclusions relevant to the query, most relevant first.

        Raises MemoryUnavailable when the store cannot answer.
        """
        ...

    def remember(self, conclusion: ConclusionDto) -> str:
        """Store a conclusion and return a reference to it; raises MemoryUnavailable."""
        ...


class IArtifactReader(Protocol):
    def read(self, reference: str) -> str:
        """The text behind an output reference; raises MemoryUnavailable if unreadable."""
        ...
