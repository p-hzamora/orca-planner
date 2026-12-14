from dataclasses import dataclass, field

from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.application.ports.i_workflows import IWorkflowCatalog
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.bounded_context.planning.domain.entities.plan import Plan, WorkflowPin
from orca_planner.bounded_context.planning.domain.services.transitions import transitions
from orca_planner.exceptions.planning_errors import IncompleteStep, PlanExists


@dataclass(frozen=True)
class CreatePlan:
    id: str
    request: str
    hitl: bool
    workflow: str | None = None
    params: dict[str, str] = field(default_factory=dict)


@dataclass
class CreatePlanHandler:
    uow: IPlanningUnitOfWork
    catalog: IWorkflowCatalog

    async def handle(self, command: CreatePlan) -> PlanDto:
        compiled = None
        pin = None
        if command.workflow is not None:
            compiled = self.catalog.compile(command.workflow, command.params)
            if compiled.incomplete_steps:
                raise IncompleteStep(
                    compiled.ref.split("@")[0],
                    [(item.node, item.step) for item in compiled.incomplete_steps],
                )
            pin = WorkflowPin(
                ref=compiled.ref,
                params=dict(compiled.params),
                instances=dict(compiled.instances),
            )
        plan = Plan.create(command.id, command.request, hitl=command.hitl, workflow=pin)
        if compiled is not None:
            plan.compile(
                [d.definition() for d in compiled.tasks],
                {k: g.to_gate() for k, g in compiled.gates.items()},
                exports=compiled.to_exports(),
            )
        async with self.uow.write(create=True) as repository:
            existing = await repository.find(plan.id)
            if existing is not None:
                if (existing.request, existing.hitl, existing.workflow) == (
                    plan.request,
                    plan.hitl,
                    plan.workflow,
                ):
                    return PlanDto.from_plan(existing, "unchanged")
                raise PlanExists(f"Plan {plan.id!r} already exists with different inputs.")
            if pin is not None:
                # Pin before saving: a stale pin only freezes a version, a missing one would
                # let the workflow change under a running plan.
                for ref in pin.refs():
                    self.catalog.pin(ref, plan.id)
            await repository.save(plan)
            await repository.log(plan.id, transitions(None, plan))
            return PlanDto.from_plan(plan, "saved")
