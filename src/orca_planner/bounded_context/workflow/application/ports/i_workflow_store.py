from typing import Protocol

from orca_planner.bounded_context.workflow.application.ports.i_step_store import IVersionedStore
from orca_planner.bounded_context.workflow.domain.entities.run import RunRecord
from orca_planner.bounded_context.workflow.domain.entities.workflow import Workflow


class IWorkflowStore(IVersionedStore[Workflow], Protocol): ...


class IWorkflowCodec(Protocol):
    def decode(self, text: str) -> Workflow:
        """Parse a workflow; raises InvalidWorkflow listing every structural problem."""
        ...

    def encode(self, workflow: Workflow) -> str: ...


class IWorkflowUsage(Protocol):
    def pinned_by(self, workflow_id: str, version: int) -> tuple[str, ...]:
        """Tasks that pin this exact workflow version."""
        ...

    def pin(self, workflow_id: str, version: int, task_id: str) -> None: ...

    def forget(self, workflow_id: str, version: int) -> None:
        """Drop every pin of a deleted version."""
        ...

    def holds(self, workflow_id: str, version: int, task_id: str) -> int:
        """How many pin files of this task and version exist. Changes nothing."""
        ...

    def release(self, workflow_id: str, version: int, task_id: str) -> int:
        """Remove this task's pin files of the version, in every writable root.

        Returns how many existed at that moment.
        """
        ...


class IRunLog(Protocol):
    def record(self, workflow_id: str, version: int, run: RunRecord) -> None: ...

    def runs(self, workflow_id: str, version: int) -> tuple[RunRecord, ...]: ...

    def forget(self, workflow_id: str, version: int) -> None:
        """Drop every run record of a deleted version."""
        ...

    def holds(self, workflow_id: str, version: int, task_id: str) -> int:
        """How many run records of this task and version exist. Changes nothing."""
        ...

    def release(self, workflow_id: str, version: int, task_id: str) -> int:
        """Remove this task's run records of the version, in every writable root.

        Returns how many existed at that moment.
        """
        ...


class IBundleCodec(Protocol):
    """A portable file holding workflow and step documents."""

    def encode(self, steps: list[str], workflows: list[str]) -> str: ...

    def decode(self, text: str) -> tuple[list[str], list[str]]:
        """(step documents, workflow documents); raises InvalidBundle."""
        ...
