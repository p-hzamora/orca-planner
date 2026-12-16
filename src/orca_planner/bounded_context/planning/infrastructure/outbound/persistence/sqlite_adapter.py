import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite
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
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.entities.program import Program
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


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class PlanRepositoryAdapter:
    def __init__(self, db: aiosqlite.Connection) -> None:
        self.db = db

    async def find(self, plan_id: str) -> Plan | None:
        async with self.db.execute("SELECT document FROM plans WHERE id = ?", (plan_id,)) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return None
        try:
            return _DOCUMENT.validate_json(row[0])
        except ValidationError as error:
            raise InvalidPlan(f"Cannot read the saved plan {plan_id!r}.") from error

    async def save(self, plan: Plan) -> None:
        await self.db.execute(
            "INSERT INTO plans (id, document) VALUES (?, ?) "
            "ON CONFLICT(id) DO UPDATE SET document = excluded.document",
            (plan.id, _DOCUMENT.dump_json(plan).decode()),
        )

    async def log(self, plan_id: str, events: list[PlanEvent]) -> None:
        stamp = now()
        await self.db.executemany(
            "INSERT INTO events (plan_id, at, kind, node, detail) VALUES (?, ?, ?, ?, ?)",
            [(plan_id, stamp, e.kind, e.node, json.dumps(e.detail)) for e in events],
        )

    async def delete(self, plan_id: str) -> None:
        # Inside the open transaction of `write`; an exception rolls it back. The plan's
        # program_plans row is not touched: a plan in a program is refused before this.
        await self.db.execute("DELETE FROM events WHERE plan_id = ?", (plan_id,))
        await self.db.execute("DELETE FROM plans WHERE id = ?", (plan_id,))

    async def find_program(self, program_id: str) -> Program | None:
        try:
            async with self.db.execute(
                "SELECT document FROM programs WHERE id = ?", (program_id,)
            ) as cursor:
                row = await cursor.fetchone()
        except sqlite3.OperationalError:
            return None  # no program was ever saved
        if row is None:
            return None
        try:
            return _PROGRAM.validate_json(row[0])
        except ValidationError as error:
            raise InvalidPlan(f"Cannot read the saved program {program_id!r}.") from error

    async def save_program(self, program: Program) -> None:
        await self.db.execute(
            "INSERT INTO programs (id, document) VALUES (?, ?) "
            "ON CONFLICT(id) DO UPDATE SET document = excluded.document",
            (program.id, _PROGRAM.dump_json(program).decode()),
        )
        await self.db.executemany(
            "INSERT OR IGNORE INTO program_plans (plan_id, program_id) VALUES (?, ?)",
            [(plan_id, program.id) for plan_id in program.plans],
        )

    async def program_of(self, plan_id: str) -> Program | None:
        try:
            async with self.db.execute(
                "SELECT program_id FROM program_plans WHERE plan_id = ?", (plan_id,)
            ) as cursor:
                row = await cursor.fetchone()
        except sqlite3.OperationalError:
            return None
        return None if row is None else await self.find_program(row[0])

    async def program_plans(self, program: Program) -> dict[str, Plan]:
        plans: dict[str, Plan] = {}
        for plan_id in program.plans:
            plan = await self.find(plan_id)
            if plan is None:
                raise InvalidPlan(f"Program {program.id!r} lists the missing plan {plan_id!r}.")
            plans[plan_id] = plan
        return plans


class SQLitePlanningAdapter:
    """A transaction per write and an independent read connection per query."""

    def __init__(self, path: Path) -> None:
        self.path = path

    @asynccontextmanager
    async def _connect(self, mode: str) -> AsyncIterator[aiosqlite.Connection]:
        try:
            if mode != "rwc" and not self.path.exists():
                raise UnknownPlan(f"No plans at {self.path}.")
            if mode == "rwc":
                self.path.parent.mkdir(parents=True, exist_ok=True)
            uri = f"{self.path.resolve().as_uri()}?mode={mode}"
            async with aiosqlite.connect(uri, uri=True) as db:
                yield db
        except (sqlite3.Error, OSError) as error:
            raise StoreError(f"Cannot use the plan database at {self.path}.") from error

    @asynccontextmanager
    async def write(self, *, create: bool = False) -> AsyncIterator[PlanRepositoryAdapter]:
        async with self._connect("rwc" if create else "rw") as db:
            await db.execute("BEGIN IMMEDIATE")
            if create:
                await db.execute(
                    "CREATE TABLE IF NOT EXISTS plans (id TEXT PRIMARY KEY, document TEXT)"
                )
            await db.execute(
                "CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, "
                "plan_id TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL, node TEXT, "
                "detail TEXT NOT NULL)"
            )
            await db.execute(
                "CREATE TABLE IF NOT EXISTS programs (id TEXT PRIMARY KEY, document TEXT NOT NULL)"
            )
            await db.execute(
                "CREATE TABLE IF NOT EXISTS program_plans "
                "(plan_id TEXT PRIMARY KEY, program_id TEXT NOT NULL)"
            )
            yield PlanRepositoryAdapter(db)
            await db.commit()
            # Closing the connection rolls back if the use case raises before commit.

    async def _read(self, plan_id: str) -> Plan:
        async with self._connect("ro") as db:
            plan = await PlanRepositoryAdapter(db).find(plan_id)
            if plan is None:
                raise UnknownPlan(f"Plan {plan_id!r} does not exist.")
            return plan

    async def show(self, plan_id: str) -> PlanDto:
        return PlanDto.from_plan(await self._read(plan_id), "current")

    async def brief(self, plan_id: str, task_id: str) -> BriefDto:
        return BriefDto.from_plan(await self._read(plan_id), task_id)

    async def decision_brief(self, plan_id: str, node: str) -> DecisionBriefDto:
        return DecisionBriefDto.from_plan(await self._read(plan_id), node)

    async def summaries(self) -> tuple[PlanSummaryDto, ...]:
        if not self.path.exists():
            return ()
        async with self._connect("ro") as db:
            try:
                cursor = await db.execute("SELECT id FROM plans ORDER BY id")
            except sqlite3.OperationalError:
                return ()  # no plan was ever written
            ids = [row[0] for row in await cursor.fetchall()]
            reader = PlanRepositoryAdapter(db)
            plans = [await reader.find(plan_id) for plan_id in ids]
        return tuple(PlanSummaryDto.from_plan(plan) for plan in plans if plan is not None)

    async def events(self, plan_id: str) -> tuple[EventDto, ...]:
        await self._read(plan_id)
        async with self._connect("ro") as db:
            try:
                cursor = await db.execute(
                    "SELECT at, kind, node, detail FROM events WHERE plan_id = ? ORDER BY seq",
                    (plan_id,),
                )
            except sqlite3.OperationalError:
                return ()  # no event was ever written
            rows = await cursor.fetchall()
        return tuple(
            EventDto(at=at, kind=kind, node=node, detail=json.loads(detail))
            for at, kind, node, detail in rows
        )

    @asynccontextmanager
    async def _connect_programs(self) -> AsyncIterator[aiosqlite.Connection]:
        try:
            async with self._connect("ro") as db:
                yield db
        except UnknownPlan as error:  # no database file: no programs either
            raise UnknownProgram(f"No programs at {self.path}.") from error

    async def program(self, program_id: str) -> ProgramDto:
        async with self._connect_programs() as db:
            repository = PlanRepositoryAdapter(db)
            program = await repository.find_program(program_id)
            if program is None:
                raise UnknownProgram(f"Program {program_id!r} does not exist.")
            plans = await repository.program_plans(program)
        return ProgramDto.from_program(program, plans, "current")

    async def imports(self, plan_id: str, task_id: str) -> ImportedInputsDto:
        async with self._connect("ro") as db:
            repository = PlanRepositoryAdapter(db)
            if await repository.find(plan_id) is None:
                raise UnknownPlan(f"Plan {plan_id!r} does not exist.")
            program = await repository.program_of(plan_id)
            if program is None:
                return ImportedInputsDto(inputs={}, sources={})
            plans = await repository.program_plans(program)
        return ImportedInputsDto.of(imported_inputs(program, plans, plan_id, task_id))
