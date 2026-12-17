"""Planning storage in one SQLite database: tasks, plans, plan membership and the event log."""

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
from orca_planner.bounded_context.planning.application.dtos.plan_dto import (
    ImportedInputsDto,
    PlanDto,
    PlanSummaryDto,
)
from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    TaskDto,
    TaskSummaryDto,
)
from orca_planner.bounded_context.planning.domain.entities.event import TaskEvent
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.bounded_context.planning.domain.services.plan_readiness import (
    imported_inputs,
)
from orca_planner.exceptions.planning_errors import (
    InvalidRecord,
    StoreError,
    UnknownPlan,
    UnknownTask,
)

_TASK = TypeAdapter(Task)
_PLAN = TypeAdapter(Plan)


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class SqlitePlanningRepositoryAdapter:
    """Implements `IPlanningRepository` inside the open transaction of `write`.

    A plan record holds the plan with its links; `plan_tasks` maps each task to its plan, and
    its UNIQUE `task_id` keeps a task in at most one plan.
    """

    def __init__(self, db: aiosqlite.Connection) -> None:
        self.db = db

    async def find_task(self, task_id: str) -> Task | None:
        try:
            async with self.db.execute(
                "SELECT document FROM tasks WHERE id = ?", (task_id,)
            ) as cursor:
                row = await cursor.fetchone()
        except sqlite3.OperationalError:
            return None  # no task was ever saved
        if row is None:
            return None
        try:
            return _TASK.validate_json(row[0])
        except ValidationError as error:
            raise InvalidRecord(f"Cannot read the saved task {task_id!r}.") from error

    async def save_task(self, task: Task) -> None:
        await self.db.execute(
            "INSERT INTO tasks (id, document) VALUES (?, ?) "
            "ON CONFLICT(id) DO UPDATE SET document = excluded.document",
            (task.id, _TASK.dump_json(task).decode()),
        )

    async def log(self, task_id: str, events: list[TaskEvent]) -> None:
        stamp = now()
        await self.db.executemany(
            "INSERT INTO events (task_id, at, kind, node, detail) VALUES (?, ?, ?, ?, ?)",
            [(task_id, stamp, e.kind, e.node, json.dumps(e.detail)) for e in events],
        )

    async def delete_task(self, task_id: str) -> None:
        # Inside the open transaction of `write`; an exception rolls it back. The task's
        # plan_tasks row is not touched: a task in a plan is refused before this.
        await self.db.execute("DELETE FROM events WHERE task_id = ?", (task_id,))
        await self.db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))

    async def find_plan(self, plan_id: str) -> Plan | None:
        try:
            async with self.db.execute(
                "SELECT document FROM plans WHERE id = ?", (plan_id,)
            ) as cursor:
                row = await cursor.fetchone()
        except sqlite3.OperationalError:
            return None  # no plan was ever saved
        if row is None:
            return None
        try:
            return _PLAN.validate_json(row[0])
        except ValidationError as error:
            raise InvalidRecord(f"Cannot read the saved plan {plan_id!r}.") from error

    async def save_plan(self, plan: Plan) -> None:
        for task_id in plan.tasks:
            owner = await self._owner(task_id)
            if owner is not None and owner != plan.id:
                raise StoreError(f"Task {task_id!r} already belongs to plan {owner!r}.")
        await self.db.execute(
            "INSERT INTO plans (id, document) VALUES (?, ?) "
            "ON CONFLICT(id) DO UPDATE SET document = excluded.document",
            (plan.id, _PLAN.dump_json(plan).decode()),
        )
        await self.db.executemany(
            "INSERT OR IGNORE INTO plan_tasks (task_id, plan_id) VALUES (?, ?)",
            [(task_id, plan.id) for task_id in plan.tasks],
        )

    async def delete_plan(self, plan_id: str) -> None:
        # Inside the open transaction of `write`. `delete_task` leaves plan_tasks rows, so
        # the membership of this plan goes here.
        await self.db.execute("DELETE FROM plan_tasks WHERE plan_id = ?", (plan_id,))
        await self.db.execute("DELETE FROM plans WHERE id = ?", (plan_id,))

    async def _owner(self, task_id: str) -> str | None:
        try:
            async with self.db.execute(
                "SELECT plan_id FROM plan_tasks WHERE task_id = ?", (task_id,)
            ) as cursor:
                row = await cursor.fetchone()
        except sqlite3.OperationalError:
            return None
        return None if row is None else str(row[0])

    async def plan_of(self, task_id: str) -> str | None:
        return await self._owner(task_id)

    async def plan_tasks(self, plan: Plan) -> dict[str, Task]:
        tasks: dict[str, Task] = {}
        for task_id in plan.tasks:
            task = await self.find_task(task_id)
            if task is None:
                raise InvalidRecord.missing_member(plan.id, task_id)
            tasks[task_id] = task
        return tasks


class SQLitePlanningAdapter:
    """A transaction per write and an independent read connection per query."""

    def __init__(self, path: Path) -> None:
        self.path = path

    @asynccontextmanager
    async def _connect(
        self, mode: str, *, plans: bool = False
    ) -> AsyncIterator[aiosqlite.Connection]:
        try:
            if mode != "rwc" and not self.path.exists():
                if plans:
                    raise UnknownPlan(f"No plans at {self.path}.")
                raise UnknownTask(f"No tasks at {self.path}.")
            if mode == "rwc":
                self.path.parent.mkdir(parents=True, exist_ok=True)
            uri = f"{self.path.resolve().as_uri()}?mode={mode}"
            async with aiosqlite.connect(uri, uri=True) as db:
                yield db
        except (sqlite3.Error, OSError) as error:
            raise StoreError(f"Cannot use the plan database at {self.path}.") from error

    @asynccontextmanager
    async def write(
        self, *, create: bool = False
    ) -> AsyncIterator[SqlitePlanningRepositoryAdapter]:
        async with self._connect("rwc" if create else "rw") as db:
            await db.execute("BEGIN IMMEDIATE")
            if create:
                await db.execute(
                    "CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, document TEXT)"
                )
            await db.execute(
                "CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, "
                "task_id TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL, node TEXT, "
                "detail TEXT NOT NULL)"
            )
            await db.execute(
                "CREATE TABLE IF NOT EXISTS plans (id TEXT PRIMARY KEY, document TEXT NOT NULL)"
            )
            await db.execute(
                "CREATE TABLE IF NOT EXISTS plan_tasks "
                "(task_id TEXT NOT NULL UNIQUE, plan_id TEXT NOT NULL)"
            )
            yield SqlitePlanningRepositoryAdapter(db)
            await db.commit()
            # Closing the connection rolls back if the use case raises before commit.

    async def _read(self, task_id: str) -> Task:
        async with self._connect("ro") as db:
            task = await SqlitePlanningRepositoryAdapter(db).find_task(task_id)
            if task is None:
                raise UnknownTask(f"Task {task_id!r} does not exist.")
            return task

    async def show(self, task_id: str) -> TaskDto:
        async with self._connect("ro") as db:
            reader = SqlitePlanningRepositoryAdapter(db)
            task = await reader.find_task(task_id)
            if task is None:
                raise UnknownTask(f"Task {task_id!r} does not exist.")
            plan_id = await reader.plan_of(task_id)
        return TaskDto.from_task(task, "current", plan_id=plan_id)

    async def brief(self, task_id: str, step_id: str) -> BriefDto:
        return BriefDto.from_task(await self._read(task_id), step_id)

    async def decision_brief(self, task_id: str, node: str) -> DecisionBriefDto:
        return DecisionBriefDto.from_task(await self._read(task_id), node)

    async def summaries(self) -> tuple[TaskSummaryDto, ...]:
        if not self.path.exists():
            return ()
        async with self._connect("ro") as db:
            try:
                cursor = await db.execute("SELECT id FROM tasks ORDER BY id")
            except sqlite3.OperationalError:
                return ()  # no task was ever written
            ids = [row[0] for row in await cursor.fetchall()]
            reader = SqlitePlanningRepositoryAdapter(db)
            tasks = [await reader.find_task(task_id) for task_id in ids]
            try:
                cursor = await db.execute("SELECT task_id, plan_id FROM plan_tasks")
                owners = {
                    str(task_id): str(plan_id) for task_id, plan_id in await cursor.fetchall()
                }
            except sqlite3.OperationalError:
                owners = {}  # no plan was ever written
        return tuple(
            TaskSummaryDto.from_task(task, plan_id=owners.get(task.id))
            for task in tasks
            if task is not None
        )

    async def plan_summaries(self) -> tuple[PlanSummaryDto, ...]:
        if not self.path.exists():
            return ()
        summaries: list[PlanSummaryDto] = []
        async with self._connect("ro") as db:
            try:
                cursor = await db.execute("SELECT id FROM plans ORDER BY id")
            except sqlite3.OperationalError:
                return ()  # no plan was ever written
            ids = [row[0] for row in await cursor.fetchall()]
            reader = SqlitePlanningRepositoryAdapter(db)
            for plan_id in ids:
                plan = await reader.find_plan(plan_id)
                if plan is None:
                    continue
                members = [await reader.find_task(task_id) for task_id in plan.tasks]
                found = [task for task in members if task is not None]
                summaries.append(
                    PlanSummaryDto(
                        plan_id=plan.id,
                        open=plan.open,
                        hitl=plan.hitl,
                        task_count=len(found),
                        finished_count=sum(task.finished for task in found),
                    )
                )
        return tuple(summaries)

    async def events(self, task_id: str) -> tuple[EventDto, ...]:
        await self._read(task_id)
        async with self._connect("ro") as db:
            try:
                cursor = await db.execute(
                    "SELECT at, kind, node, detail FROM events WHERE task_id = ? ORDER BY seq",
                    (task_id,),
                )
            except sqlite3.OperationalError:
                return ()  # no event was ever written
            rows = await cursor.fetchall()
        return tuple(
            EventDto(at=at, kind=kind, node=node, detail=json.loads(detail))
            for at, kind, node, detail in rows
        )

    async def plan(self, plan_id: str) -> PlanDto:
        async with self._connect("ro", plans=True) as db:
            repository = SqlitePlanningRepositoryAdapter(db)
            plan = await repository.find_plan(plan_id)
            if plan is None:
                raise UnknownPlan(f"Plan {plan_id!r} does not exist.")
            tasks = await repository.plan_tasks(plan)
        return PlanDto.from_plan(plan, tasks, "current")

    async def imports(self, task_id: str, step_id: str) -> ImportedInputsDto:
        async with self._connect("ro") as db:
            repository = SqlitePlanningRepositoryAdapter(db)
            if await repository.find_task(task_id) is None:
                raise UnknownTask(f"Task {task_id!r} does not exist.")
            plan_id = await repository.plan_of(task_id)
            if plan_id is None:
                return ImportedInputsDto(inputs={}, sources={})
            plan = await repository.find_plan(plan_id)
            if plan is None:
                raise InvalidRecord(f"Task {task_id!r} belongs to the missing plan {plan_id!r}.")
            tasks = await repository.plan_tasks(plan)
        return ImportedInputsDto.of(imported_inputs(plan, tasks, task_id, step_id))
