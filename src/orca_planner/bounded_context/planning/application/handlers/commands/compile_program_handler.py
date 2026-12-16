from dataclasses import dataclass
from pathlib import Path

from orca_planner.bounded_context.planning.application.dtos.program_dto import (
    ProgramDto,
    ProgramSpecDto,
)
from orca_planner.bounded_context.planning.application.handlers.commands.member_plan import (
    build_member,
    plan_inputs,
)
from orca_planner.bounded_context.planning.application.ports.i_program_parser import (
    IProgramParser,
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
    ProgramExists,
)


@dataclass(frozen=True)
class CompileProgram:
    text: str  # the program file's contents
    base: Path  # the program file's directory; relative request paths resolve against it


@dataclass
class CompileProgramHandler:
    uow: IPlanningUnitOfWork
    catalog: IWorkflowCatalog
    parser: IProgramParser

    async def handle(self, command: CompileProgram) -> ProgramDto:
        spec = self.parser.parse(command.text, command.base)
        plan_ids = [p.id for p in spec.plans]
        links = [
            Link(producer=k.producer, consumer=k.consumer, output=k.output) for k in spec.links
        ]
        if structural := Program.check(plan_ids, links):
            raise self._invalid(spec, structural)
        program = Program.create(spec.id, hitl=spec.hitl, plans=plan_ids, links=links)

        issues: list[ProgramIssue] = []
        unsupplied: list[ProgramIssue] = []
        plans: dict[str, Plan] = {}
        for item in spec.plans:
            built = build_member(
                self.catalog,
                item.id,
                item.request,
                item.workflow,
                item.params,
                hitl=spec.hitl,
                imports=program.imports_of(item.id),
            )
            issues.extend(built.issues)
            unsupplied.extend(built.unsupplied)
            if built.plan is not None:
                plans[item.id] = built.plan
        linked = program.check_outputs(plans)
        issues.extend(linked or unsupplied)
        if issues:
            raise self._invalid(spec, issues)

        async with self.uow.write(create=True) as repository:
            existing = await repository.find_program(program.id)
            if existing is not None:
                stored = {pid: await repository.find(pid) for pid in program.plans}
                if existing.same_as(program) and all(
                    (found := stored[pid]) is not None and plan_inputs(found) == plan_inputs(plan)
                    for pid, plan in plans.items()
                ):
                    return ProgramDto.from_program(
                        existing,
                        {pid: found for pid, found in stored.items() if found is not None},
                        "unchanged",
                    )
                raise ProgramExists(f"Program {program.id!r} already exists with different inputs.")
            collisions: list[ProgramIssue] = []
            current: dict[str, Plan] = {}
            created: list[Plan] = []
            for pid, plan in plans.items():
                owner = await repository.program_of(pid)
                found = await repository.find(pid)
                if owner is not None:
                    collisions.append(
                        ProgramIssue(
                            message=f"plan {pid!r} already belongs to program {owner.id!r}",
                            plan=pid,
                        )
                    )
                elif found is None:
                    created.append(plan)
                    current[pid] = plan
                elif plan_inputs(found) != plan_inputs(plan):
                    collisions.append(
                        ProgramIssue(
                            message=f"plan {pid!r} already exists with different inputs", plan=pid
                        )
                    )
                else:
                    current[pid] = found  # adopted: written by an earlier, interrupted compile
            if collisions:
                raise self._invalid(spec, collisions)
            for plan in created:
                assert plan.workflow is not None
                # Pin before saving: a stale pin only freezes a version, a missing one would
                # let the workflow change under a running plan.
                for ref in plan.workflow.refs():
                    self.catalog.pin(ref, plan.id)
                await repository.save(plan)
                await repository.log(plan.id, transitions(None, plan))
            await repository.save_program(program)
            return ProgramDto.from_program(program, current, "saved")

    @staticmethod
    def _invalid(spec: ProgramSpecDto, issues: list[ProgramIssue]) -> InvalidProgram:
        lines = {p.id: p.line for p in spec.plans}
        errors = []
        for issue in issues:
            error = issue.as_error()
            if issue.output is not None:
                error["line"] = next(
                    (
                        k.line
                        for k in spec.links
                        if k.output == issue.output and issue.plan in (k.producer, k.consumer)
                    ),
                    None,
                )
            if error["line"] is None and issue.plan is not None:
                error["line"] = lines.get(issue.plan)
            errors.append(error)
        return InvalidProgram.of(errors)
