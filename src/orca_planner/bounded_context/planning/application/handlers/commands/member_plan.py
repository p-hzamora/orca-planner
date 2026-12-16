"""Build and check one plan of a program: the rules `compile` and `add` share."""

from collections.abc import Mapping

from orca_planner.bounded_context.planning.application.ports.i_workflows import IWorkflowCatalog
from orca_planner.bounded_context.planning.domain.entities.plan import Plan, WorkflowPin
from orca_planner.bounded_context.planning.domain.entities.program import ProgramIssue
from orca_planner.exceptions.base import PlannerError
from orca_planner.exceptions.planning_errors import WorkflowGate


def plan_inputs(plan: Plan) -> tuple[str, bool, object, tuple[str, ...]]:
    """What decides whether a stored plan is the one a command would create."""
    return plan.request, plan.hitl, plan.workflow, plan.imports


class MemberResult:
    """The plan built for a program member, or the issues that stopped it."""

    def __init__(
        self, plan: Plan | None, issues: list[ProgramIssue], unsupplied: list[ProgramIssue]
    ) -> None:
        self.plan = plan
        self.issues = issues
        # Inputs a plan lacks are often the symptom of a link that names the wrong output, so
        # callers report them only when no link problem explains them.
        self.unsupplied = unsupplied


def build_member(
    catalog: IWorkflowCatalog,
    plan_id: str,
    request: str,
    workflow: str | None,
    params: Mapping[str, str],
    *,
    hitl: bool,
    imports: tuple[str, ...],
) -> MemberResult:
    """Create the plan, compiled from `workflow` with the program's imports.

    Without a workflow the plan is left for manual decomposition and must import nothing.
    """
    issues: list[ProgramIssue] = []
    unsupplied: list[ProgramIssue] = []
    try:
        if workflow is None:
            if imports:
                return MemberResult(
                    None,
                    [
                        ProgramIssue(
                            message="a plan without a workflow has no tasks to take outputs "
                            f"{list(imports)}; give a workflow or drop the links",
                            plan=plan_id,
                        )
                    ],
                    [],
                )
            return MemberResult(Plan.create(plan_id, request, hitl=hitl), [], [])
        compiled = catalog.compile(workflow, dict(params))
        plan = Plan.create(
            plan_id,
            request,
            hitl=hitl,
            workflow=WorkflowPin(
                ref=compiled.ref,
                params=dict(compiled.params),
                instances=dict(compiled.instances),
            ),
        )
        plan.compile(
            [d.definition() for d in compiled.tasks],
            {k: g.to_gate() for k, g in compiled.gates.items()},
            imports=imports,
            exports=compiled.to_exports(),
        )
    except WorkflowGate as error:
        if decisions := error.metadata.get("decisions"):
            issues.extend(
                ProgramIssue(
                    message=f"decision {d!r} is open and the program has no human in the loop",
                    plan=plan_id,
                    node=d,
                )
                for d in decisions
            )
        elif error.metadata.get("missing_inputs"):
            unsupplied.append(ProgramIssue(message=error.message, plan=plan_id))
        else:
            issues.append(ProgramIssue(message=error.message, plan=plan_id))
        return MemberResult(None, issues, unsupplied)
    except PlannerError as error:
        return MemberResult(None, [ProgramIssue(message=error.message, plan=plan_id)], [])
    return MemberResult(plan, [], [])
