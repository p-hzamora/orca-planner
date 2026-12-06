import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite
from pydantic import TypeAdapter, ValidationError

from orca_planner.bounded_context.planning.application.dtos.brief_dto import BriefDto
from orca_planner.bounded_context.planning.application.dtos.event_dto import EventDto
from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.domain.entities.event import PlanEvent
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.exceptions.planning_errors import InvalidPlan, StoreError, UnknownPlan

_DOCUMENT = TypeAdapter(Plan)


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
