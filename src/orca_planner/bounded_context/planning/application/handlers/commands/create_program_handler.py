from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.program_dto import ProgramDto
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.bounded_context.planning.domain.entities.program import Program
from orca_planner.exceptions.planning_errors import ProgramExists


@dataclass(frozen=True)
class CreateProgram:
    id: str
    hitl: bool


@dataclass
class CreateProgramHandler:
    uow: IPlanningUnitOfWork

    async def handle(self, command: CreateProgram) -> ProgramDto:
        """Create an open program with no plans.

        Raises:
            InvalidIdentifier: If the ID is not a valid identifier.
            ProgramExists: If the program exists as a compiled one or with another hitl value.
        """
        program = Program.empty(command.id, hitl=command.hitl)
        async with self.uow.write(create=True) as repository:
            existing = await repository.find_program(program.id)
            if existing is None:
                await repository.save_program(program)
                return ProgramDto.from_program(program, {}, "saved")
            if not (existing.open and existing.hitl == program.hitl):
                raise ProgramExists(f"Program {program.id!r} already exists with different inputs.")
            # Same settings: plans added since do not make a repeated create a conflict.
            plans = {}
            for plan_id in existing.plans:
                found = await repository.find(plan_id)
                if found is not None:
                    plans[plan_id] = found
            return ProgramDto.from_program(existing, plans, "unchanged")
