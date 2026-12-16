from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.ports.i_memory import (
    ConclusionDto,
    IArtifactReader,
    IMemoryStore,
)
from orca_planner.bounded_context.planning.domain.entities.conclusion import Conclusion
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.exceptions.base import PlannerError

RECALL_LIMIT = 5


@dataclass
class MemoryKeeper:
    """Recall for the plan step and remember after the conclude step.

    Memory never blocks a task: every failure becomes a warning for the caller to show.
    """

    memory: IMemoryStore
    artifacts: IArtifactReader

    def recall(self, request: str) -> tuple[list[str], list[str]]:
        try:
            return self.memory.recall(request, RECALL_LIMIT), []
        except PlannerError as error:
            return [], [f"Prior conclusions are unavailable: {error.message}"]

    def keep(self, task: Task, key: str) -> list[str]:
        outputs = task.steps[key].delivered or {}
        reference = outputs.get("conclusion") or next(iter(outputs.values()), None)
        if reference is None:
            return []
        try:
            conclusion = Conclusion.parse(
                self.artifacts.read(reference),
                task_id=task.id,
                workflow=task.workflow.ref if task.workflow else None,
            )
            self.memory.remember(
                ConclusionDto(
                    task_id=task.id,
                    workflow=conclusion.workflow,
                    outcome=conclusion.outcome,
                    text=conclusion.render(),
                )
            )
        except PlannerError as error:
            return [f"The conclusion was not remembered: {error.message}"]
        return []
