"""Build and check one task of a plan: the rules `compile` and `create` share."""

from collections.abc import Mapping

from orca_planner.bounded_context.planning.application.ports.i_workflows import IWorkflowCatalog
from orca_planner.bounded_context.planning.domain.entities.plan import PlanIssue
from orca_planner.bounded_context.planning.domain.entities.task import Task, WorkflowPin
from orca_planner.exceptions.base import PlannerError
from orca_planner.exceptions.planning_errors import WorkflowGate


def task_inputs(task: Task) -> tuple[str, bool, object, tuple[str, ...]]:
    """What decides whether a stored task is the one a command would create."""
    return task.request, task.hitl, task.workflow, task.imports


class MemberResult:
    """The task built for a plan member, or the issues that stopped it."""

    def __init__(
        self, task: Task | None, issues: list[PlanIssue], unsupplied: list[PlanIssue]
    ) -> None:
        self.task = task
        self.issues = issues
        # Inputs a task lacks are often the symptom of a link that names the wrong output, so
        # callers report them only when no link problem explains them.
        self.unsupplied = unsupplied


def build_member(
    catalog: IWorkflowCatalog,
    task_id: str,
    request: str,
    workflow: str | None,
    params: Mapping[str, str],
    *,
    hitl: bool,
    imports: tuple[str, ...],
) -> MemberResult:
    """Create the task, compiled from `workflow` with the plan's imports.

    Without a workflow the task is left for manual decomposition and must import nothing.
    """
    issues: list[PlanIssue] = []
    unsupplied: list[PlanIssue] = []
    try:
        if workflow is None:
            if imports:
                return MemberResult(
                    None,
                    [
                        PlanIssue(
                            message="a task without a workflow has no steps to take outputs "
                            f"{list(imports)}; give a workflow or drop the links",
                            task=task_id,
                        )
                    ],
                    [],
                )
            return MemberResult(Task.create(task_id, request, hitl=hitl), [], [])
        compiled = catalog.compile(workflow, dict(params))
        task = Task.create(
            task_id,
            request,
            hitl=hitl,
            workflow=WorkflowPin(
                ref=compiled.ref,
                params=dict(compiled.params),
                instances=dict(compiled.instances),
            ),
        )
        task.compile(
            [d.to_spec() for d in compiled.steps],
            {k: g.to_gate() for k, g in compiled.gates.items()},
            imports=imports,
            exports=compiled.to_exports(),
        )
    except WorkflowGate as error:
        if decisions := error.metadata.get("decisions"):
            issues.extend(
                PlanIssue(
                    message=f"decision {d!r} is open and the plan has no human in the loop",
                    task=task_id,
                    node=d,
                )
                for d in decisions
            )
        elif error.metadata.get("missing_inputs"):
            unsupplied.append(PlanIssue(message=error.message, task=task_id))
        else:
            issues.append(PlanIssue(message=error.message, task=task_id))
        return MemberResult(None, issues, unsupplied)
    except PlannerError as error:
        return MemberResult(None, [PlanIssue(message=error.message, task=task_id)], [])
    return MemberResult(task, [], [])
