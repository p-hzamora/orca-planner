"""The refusals of `plan delete`: when a plan may be removed together with its tasks."""

from collections.abc import Mapping

from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.exceptions.planning_errors import (
    PlanBoundToWorkspace,
    PlanFinished,
    PlanStepActive,
    PlanUnfinished,
)


class PlanDeletion:
    """Stateless guard over a plan and its member tasks; it changes nothing."""

    @staticmethod
    def check(plan: Plan, tasks: Mapping[str, Task], *, workspace: str | None, force: bool) -> None:
        """Raise the first refusal that applies; every refusal comes before any effect.

        Order: a claimed step (never forced), then, unless forced and only for a plan with
        tasks, finished or unfinished work, then, unless forced, a coordinator workspace.

        Args:
            plan: The plan to delete.
            tasks: Its member tasks by ID; a member missing after an interrupted delete is
                absent.
            workspace: The coordinator workspace bound to the plan, if any.
            force: Whether the caller passed `--force`.

        Raises:
            PlanStepActive: If a step is claimed and not yet completed or failed.
            PlanFinished: If every task is finished and `force` is false.
            PlanUnfinished: If some task is unfinished and `force` is false.
            PlanBoundToWorkspace: If the plan has a workspace and `force` is false.
        """
        for task_id in plan.tasks:
            task = tasks.get(task_id)
            if task is None:
                continue
            for step_id, step in task.steps.items():
                if step.status == "claimed":
                    raise PlanStepActive(plan.id, task_id, step_id)
        if not force and tasks:
            unfinished = [t for t in plan.tasks if t in tasks and not tasks[t].finished]
            if unfinished:
                raise PlanUnfinished(plan.id, unfinished)
            raise PlanFinished(plan.id)
        if not force and workspace is not None:
            raise PlanBoundToWorkspace(plan.id, workspace)
