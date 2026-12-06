from typing import Protocol

from orca_planner.bounded_context.library.application.ports.i_step_store import IVersionedStore
from orca_planner.bounded_context.library.domain.entities.workflow import Workflow


class IWorkflowStore(IVersionedStore[Workflow], Protocol): ...


class IWorkflowCodec(Protocol):
    def decode(self, text: str) -> Workflow:
        """Parse a workflow; raises InvalidWorkflow listing every structural problem."""
        ...

    def encode(self, workflow: Workflow) -> str: ...


class IWorkflowUsage(Protocol):
    def pinned_by(self, workflow_id: str, version: int) -> tuple[str, ...]:
        """Plans that pin this exact workflow version."""
        ...

    def pin(self, workflow_id: str, version: int, plan_id: str) -> None: ...
