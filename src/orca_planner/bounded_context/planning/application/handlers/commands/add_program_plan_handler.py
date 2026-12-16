from collections.abc import Mapping
from dataclasses import dataclass, field

from orca_planner.bounded_context.planning.application.dtos.program_dto import ProgramDto
from orca_planner.bounded_context.planning.application.handlers.commands.member_plan import (
    build_member,
    plan_inputs,
)
from orca_planner.bounded_context.planning.application.ports.i_workflows import IWorkflowCatalog
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.entities.program import (
    Link,
    Program,
    ProgramIssue,
)
from orca_planner.bounded_context.planning.domain.services.transitions import transitions
from orca_planner.exceptions.planning_errors import (
    InvalidProgram,
    PlanExists,
    ProgramSealed,
    UnknownPlan,
    UnknownProgram,
)


@dataclass(frozen=True)
class AddProgramPlan:
    program_id: str
    plan_id: str
    request: str  # the request text, already read from its file
    workflow: str | None = None  # NAME or NAME@VERSION; None leaves the plan to decompose by hand
    params: Mapping[str, str] = field(default_factory=dict)
    takes: tuple[tuple[str, str], ...] = ()  # (producer plan, output)


def _invalid(issues: list[ProgramIssue]) -> InvalidProgram:
    return InvalidProgram.of([issue.as_error() for issue in issues])


@dataclass
class AddProgramPlanHandler:
    uow: IPlanningUnitOfWork
    catalog: IWorkflowCatalog

    @staticmethod
    def _require_open(program: Program) -> None:
        if not program.open:
            raise ProgramSealed(
                f"Program {program.id!r} was compiled from a file; plans cannot be added to it."
            )

    async def handle(self, command: AddProgramPlan) -> ProgramDto:
        """Create a plan, add it to an open program and record the links into it.

        The checks are `compile`'s: links name plans of the program, producers declare the
        outputs, a consumer task takes each one, and without a human in the loop no decision
        may stay open. Nothing is saved when any check fails.

        Raises:
            UnknownProgram: If the program does not exist.
            ProgramSealed: If the program was compiled from a file.
            InvalidProgram: If any check fails; `metadata.errors` lists every issue.
            PlanExists: If the plan exists with other inputs or belongs to another program.
        """
        links = tuple(
            dict.fromkeys(
                Link(producer=producer, consumer=command.plan_id, output=output)
                for producer, output in command.takes
            )
        )
        try:
            async with self.uow.write() as repository:
                program = await repository.find_program(command.program_id)
        except UnknownPlan as error:  # no store yet: no program either
            raise UnknownProgram(f"Program {command.program_id!r} does not exist.") from error
        if program is None:
            raise UnknownProgram(f"Program {command.program_id!r} does not exist.")
        self._require_open(program)
        imports = tuple(sorted({link.output for link in links}))
        built = build_member(
            self.catalog,
            command.plan_id,
            command.request,
            command.workflow,
            command.params,
            hitl=program.hitl,
            imports=imports,
        )

        async with self.uow.write() as repository:
            # Read again inside the transaction that writes: another add may have landed.
            program = await repository.find_program(command.program_id)
            if program is None:
                raise UnknownProgram(f"Program {command.program_id!r} does not exist.")
            self._require_open(program)
            members: dict[str, Plan] = {}
            for member_id in program.plans:
                found = await repository.find(member_id)
                if found is not None:
                    members[member_id] = found
            existing = await repository.find(command.plan_id)
            if command.plan_id in program.plans:
                if (
                    built.plan is not None
                    and existing is not None
                    and plan_inputs(existing) == plan_inputs(built.plan)
                    and {k for k in program.links if k.consumer == command.plan_id} == set(links)
                ):
                    return ProgramDto.from_program(program, members, "unchanged")
                raise PlanExists(
                    f"Plan {command.plan_id!r} is already in program {program.id!r} "
                    "with different inputs."
                )
            updated: Program = program.with_plan(command.plan_id, links)
            built_plans = {**members, **({command.plan_id: built.plan} if built.plan else {})}
            linked = updated.check_outputs(built_plans)
            # Inputs the plan lacks are often the symptom of a link naming the wrong output.
            if issues := [*built.issues, *linked] or built.unsupplied:
                raise _invalid(issues)
            assert built.plan is not None  # no issue was raised, so the plan was built
            plan = built.plan
            owner = await repository.program_of(plan.id)
            if owner is not None:
                raise PlanExists(f"Plan {plan.id!r} already belongs to program {owner.id!r}.")
            if existing is not None:
                if plan_inputs(existing) != plan_inputs(plan):
                    raise PlanExists(f"Plan {plan.id!r} already exists with different inputs.")
                plan = existing  # written by an earlier, interrupted add
            else:
                if plan.workflow is not None:
                    # Pin before saving: a stale pin only freezes a version, a missing one
                    # would let the workflow change under a running plan.
                    for ref in plan.workflow.refs():
                        self.catalog.pin(ref, plan.id)
                await repository.save(plan)
                await repository.log(plan.id, transitions(None, plan))
            await repository.save_program(updated)
            return ProgramDto.from_program(updated, {**members, plan.id: plan}, "saved")
