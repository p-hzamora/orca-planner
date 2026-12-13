"""Plan storage as plain files: one JSON document per plan under ``<root>/plans/<id>/``."""

import asyncio
import fcntl
import json
import os
import shutil
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import IO

from pydantic import TypeAdapter, ValidationError

from orca_planner.bounded_context.planning.application.dtos.brief_dto import (
    BriefDto,
    DecisionBriefDto,
)
from orca_planner.bounded_context.planning.application.dtos.event_dto import EventDto
from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto, PlanSummaryDto
from orca_planner.bounded_context.planning.application.dtos.program_dto import (
    ImportedInputsDto,
    ProgramDto,
)
from orca_planner.bounded_context.planning.domain.entities.event import PlanEvent
from orca_planner.bounded_context.planning.domain.entities.plan import PLAN_ID, Plan
from orca_planner.bounded_context.planning.domain.entities.program import PROGRAM_ID, Program
from orca_planner.bounded_context.planning.domain.services.program_readiness import (
    imported_inputs,
)
from orca_planner.exceptions.planning_errors import (
    InvalidPlan,
    StoreError,
    UnknownPlan,
    UnknownProgram,
)

_DOCUMENT = TypeAdapter(Plan)
_PROGRAM = TypeAdapter(Program)


class FilePlanRepository:
    """Reads plans from disk and buffers saves until the unit of work commits."""

    def __init__(self, plans: Path, programs: Path) -> None:
        self.plans = plans
        self.programs = programs
        self.pending: dict[str, Plan] = {}
        self.pending_programs: dict[str, Program] = {}
        self.events: dict[str, list[PlanEvent]] = {}
        self.deleted: set[str] = set()

    def document(self, plan_id: str) -> Path | None:
        # IDs that could not have been saved cannot be found, and never escape the root.
        return self.plans / plan_id / "plan.json" if PLAN_ID.fullmatch(plan_id) else None

    async def find(self, plan_id: str) -> Plan | None:
        if plan_id in self.deleted:
            return None
        if plan_id in self.pending:
            return self.pending[plan_id]
        path = self.document(plan_id)
        if path is None or not path.exists():
            return None
        try:
            return _DOCUMENT.validate_json(path.read_bytes())
        except ValidationError as error:
            raise InvalidPlan(f"Cannot read the saved plan {plan_id!r}.") from error

    async def save(self, plan: Plan) -> None:
        self.pending[plan.id] = plan

    async def delete(self, plan_id: str) -> None:
        # Nothing touches the disk until commit, so a raise before it changes nothing.
        self.pending.pop(plan_id, None)
        self.events.pop(plan_id, None)
        self.deleted.add(plan_id)

    def program_document(self, program_id: str) -> Path | None:
        return (
            self.programs / program_id / "program.json"
            if PROGRAM_ID.fullmatch(program_id)
            else None
        )

    async def find_program(self, program_id: str) -> Program | None:
        if program_id in self.pending_programs:
            return self.pending_programs[program_id]
        path = self.program_document(program_id)
        if path is None or not path.exists():
            return None
        try:
            return _PROGRAM.validate_json(path.read_bytes())
        except ValidationError as error:
            raise InvalidPlan(f"Cannot read the saved program {program_id!r}.") from error

    async def save_program(self, program: Program) -> None:
        self.pending_programs[program.id] = program

    async def program_of(self, plan_id: str) -> Program | None:
        for pending in self.pending_programs.values():
            if plan_id in pending.plans:
                return pending
        if not self.programs.is_dir():
            return None
        for path in sorted(self.programs.glob("*/program.json")):
            program = await self.find_program(path.parent.name)
            if program is not None and plan_id in program.plans:
                return program
        return None

    async def log(self, plan_id: str, events: list[PlanEvent]) -> None:
        self.events.setdefault(plan_id, []).extend(events)

    def commit(self) -> None:
        self._commit_plans()
        # After the plans are in place: a crash in between loses log lines, never state.
        stamp = now()
        for plan_id, events in self.events.items():
            path = self.document(plan_id)
            if path is None or not events or not path.exists():
                continue
            lines = "".join(json.dumps(entry(stamp, e)) + "\n" for e in events)
            with (path.parent / "events.jsonl").open("a", encoding="utf-8") as file:
                file.write(lines)
                file.flush()
                os.fsync(file.fileno())
        self._remove_deleted()

    def _remove_deleted(self) -> None:
        # plan.json goes last: a crash in between leaves a plan, and a repeat finishes the job.
        for plan_id in sorted(self.deleted):
            document = self.document(plan_id)
            if document is None:
                continue
            folder = document.parent
            (folder / "events.jsonl").unlink(missing_ok=True)
            evidence = folder / "evidence"
            if evidence.is_symlink():
                evidence.unlink()
            elif evidence.exists():
                shutil.rmtree(evidence)
            document.unlink(missing_ok=True)
            try:
                folder.rmdir()
            except OSError:
                pass

    def _commit_plans(self) -> None:
        targets = {plan_id: self.document(plan_id) for plan_id in self.pending}
        if None in targets.values():
            bad = sorted(k for k, v in targets.items() if v is None)
            raise InvalidPlan(f"Plan IDs {bad} cannot be stored.")
        program_targets = {pid: self.program_document(pid) for pid in self.pending_programs}
        if None in program_targets.values():
            bad = sorted(k for k, v in program_targets.items() if v is None)
            raise InvalidPlan(f"Program IDs {bad} cannot be stored.")
        # A compact file means "same as the default at write time": changing a
        # model default is therefore a migration of existing plan.json files.
        documents: list[tuple[Path, bytes]] = [
            (path, _DOCUMENT.dump_json(self.pending[plan_id], indent=2, exclude_defaults=True))
            for plan_id, path in targets.items()
            if path is not None
        ]
        documents += [
            (path, _PROGRAM.dump_json(self.pending_programs[program_id], indent=2))
            for program_id, path in program_targets.items()
            if path is not None
        ]
        # Stage every document first, then rename them into place: a failure while staging
        # leaves every saved plan untouched. Readers see the old or new plan, never a partial.
        # Plans go first and programs last, so a crash leaves plans without a program, which
        # a repeated compile adopts.
        staged: list[tuple[str, Path]] = []
        try:
            for path, content in documents:
                path.parent.mkdir(parents=True, exist_ok=True)
                fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".plan-", suffix=".json")
                staged.append((temp, path))
                with os.fdopen(fd, "wb") as file:
                    file.write(content)
                    file.flush()
                    os.fsync(file.fileno())
            for temp, path in staged:
                os.replace(temp, path)
        finally:
            for temp, _ in staged:
                Path(temp).unlink(missing_ok=True)


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def entry(at: str, event: PlanEvent) -> dict[str, object]:
    return {"at": at, "kind": event.kind, "node": event.node, "detail": event.detail}


def _lock(path: Path) -> IO[str]:
    file = path.open("a")
    try:
        fcntl.flock(file.fileno(), fcntl.LOCK_EX)
    except BaseException:
        file.close()
        raise
    return file


class FilePlanningAdapter:
    """Serializes writers with an exclusive lock on the store; readers never block."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.plans = root / "plans"
        self.programs = root / "programs"

    def _check_root(self) -> None:
        if self.root.exists() and not self.root.is_dir():
            raise StoreError(f"The plan store {self.root} is not a directory.")

    async def _acquire(self) -> IO[str]:
        # flock blocks, so wait for it off the event loop. If the wait is cancelled, the thread
        # still takes the lock later: close that handle as soon as it arrives.
        pending = asyncio.ensure_future(asyncio.to_thread(_lock, self.root / ".lock"))
        try:
            return await asyncio.shield(pending)
        except asyncio.CancelledError:
            pending.add_done_callback(
                lambda done: done.result().close() if not done.exception() else None
            )
            raise

    @asynccontextmanager
    async def write(self, *, create: bool = False) -> AsyncIterator[FilePlanRepository]:
        self._check_root()
        if not create and not self.plans.is_dir():
            raise UnknownPlan(f"No plans at {self.root}.")
        try:
            self.plans.mkdir(parents=True, exist_ok=True)
            lock = await self._acquire()
        except OSError as error:
            raise StoreError(f"Cannot use the plan store at {self.root}.") from error
        try:
            repository = FilePlanRepository(self.plans, self.programs)
            yield repository
            # Reached only when the use case finished without raising: commit its saves.
            try:
                repository.commit()
            except OSError as error:
                raise StoreError(f"Cannot write the plan store at {self.root}.") from error
        finally:
            lock.close()  # closing the descriptor releases the lock

    async def _read(self, plan_id: str) -> Plan:
        self._check_root()
        if not self.plans.is_dir():
            raise UnknownPlan(f"No plans at {self.root}.")
        try:
            plan = await FilePlanRepository(self.plans, self.programs).find(plan_id)
        except OSError as error:
            raise StoreError(f"Cannot read the plan store at {self.root}.") from error
        if plan is None:
            raise UnknownPlan(f"Plan {plan_id!r} does not exist.")
        return plan

    async def show(self, plan_id: str) -> PlanDto:
        return PlanDto.from_plan(await self._read(plan_id), "current")

    async def summaries(self) -> tuple[PlanSummaryDto, ...]:
        self._check_root()
        if not self.plans.is_dir():
            return ()
        reader = FilePlanRepository(self.plans, self.programs)
        try:
            ids = sorted(p.parent.name for p in self.plans.glob("*/plan.json"))
            plans = [await reader.find(plan_id) for plan_id in ids]
        except OSError as error:
            raise StoreError(f"Cannot read the plan store at {self.root}.") from error
        return tuple(PlanSummaryDto.from_plan(plan) for plan in plans if plan is not None)

    async def brief(self, plan_id: str, task_id: str) -> BriefDto:
        return BriefDto.from_plan(await self._read(plan_id), task_id)

    async def decision_brief(self, plan_id: str, node: str) -> DecisionBriefDto:
        return DecisionBriefDto.from_plan(await self._read(plan_id), node)

    async def events(self, plan_id: str) -> tuple[EventDto, ...]:
        await self._read(plan_id)
        path = self.plans / plan_id / "events.jsonl"
        if not path.exists():
            return ()
        try:
            return tuple(
                EventDto.model_validate_json(line)
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            )
        except (OSError, ValidationError) as error:
            raise InvalidPlan(f"Cannot read the event log of {plan_id!r}.") from error

    async def _program(self, program_id: str) -> Program:
        self._check_root()
        if not self.programs.is_dir():
            raise UnknownProgram(f"No programs at {self.root}.")
        try:
            program = await FilePlanRepository(self.plans, self.programs).find_program(program_id)
        except OSError as error:
            raise StoreError(f"Cannot read the plan store at {self.root}.") from error
        if program is None:
            raise UnknownProgram(f"Program {program_id!r} does not exist.")
        return program

    async def _program_plans(self, program: Program) -> dict[str, Plan]:
        repository = FilePlanRepository(self.plans, self.programs)
        plans: dict[str, Plan] = {}
        try:
            for plan_id in program.plans:
                plan = await repository.find(plan_id)
                if plan is None:
                    raise InvalidPlan(f"Program {program.id!r} lists the missing plan {plan_id!r}.")
                plans[plan_id] = plan
        except OSError as error:
            raise StoreError(f"Cannot read the plan store at {self.root}.") from error
        return plans

    async def program(self, program_id: str) -> ProgramDto:
        program = await self._program(program_id)
        return ProgramDto.from_program(program, await self._program_plans(program), "current")

    async def imports(self, plan_id: str, task_id: str) -> ImportedInputsDto:
        await self._read(plan_id)
        try:
            program = await FilePlanRepository(self.plans, self.programs).program_of(plan_id)
        except OSError as error:
            raise StoreError(f"Cannot read the plan store at {self.root}.") from error
        if program is None:
            return ImportedInputsDto(inputs={}, sources={})
        plans = await self._program_plans(program)
        return ImportedInputsDto.of(imported_inputs(program, plans, plan_id, task_id))
