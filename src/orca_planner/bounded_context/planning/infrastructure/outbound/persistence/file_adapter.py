"""Plan storage as plain files: one JSON document per plan under ``<root>/plans/<id>/``."""

import asyncio
import fcntl
import json
import os
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import IO

from pydantic import TypeAdapter, ValidationError

from orca_planner.bounded_context.planning.application.dtos.brief_dto import BriefDto
from orca_planner.bounded_context.planning.application.dtos.event_dto import EventDto
from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.domain.entities.event import PlanEvent
from orca_planner.bounded_context.planning.domain.entities.plan import PLAN_ID, Plan
from orca_planner.exceptions.planning_errors import InvalidPlan, StoreError, UnknownPlan

_DOCUMENT = TypeAdapter(Plan)


class FilePlanRepository:
    """Reads plans from disk and buffers saves until the unit of work commits."""

    def __init__(self, plans: Path) -> None:
        self.plans = plans
        self.pending: dict[str, Plan] = {}
        self.events: dict[str, list[PlanEvent]] = {}

    def document(self, plan_id: str) -> Path | None:
        # IDs that could not have been saved cannot be found, and never escape the root.
        return self.plans / plan_id / "plan.json" if PLAN_ID.fullmatch(plan_id) else None

    async def find(self, plan_id: str) -> Plan | None:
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

    def _commit_plans(self) -> None:
        targets = {plan_id: self.document(plan_id) for plan_id in self.pending}
        if None in targets.values():
            bad = sorted(k for k, v in targets.items() if v is None)
            raise InvalidPlan(f"Plan IDs {bad} cannot be stored.")
        # Stage every document first, then rename them into place: a failure while staging
        # leaves every saved plan untouched. Readers see the old or new plan, never a partial.
        staged: list[tuple[str, Path]] = []
        try:
            for plan_id, path in targets.items():
                assert path is not None
                path.parent.mkdir(parents=True, exist_ok=True)
                fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".plan-", suffix=".json")
                staged.append((temp, path))
                with os.fdopen(fd, "wb") as file:
                    file.write(_DOCUMENT.dump_json(self.pending[plan_id], indent=2))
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
            repository = FilePlanRepository(self.plans)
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
            plan = await FilePlanRepository(self.plans).find(plan_id)
        except OSError as error:
            raise StoreError(f"Cannot read the plan store at {self.root}.") from error
        if plan is None:
            raise UnknownPlan(f"Plan {plan_id!r} does not exist.")
        return plan

    async def show(self, plan_id: str) -> PlanDto:
        return PlanDto.from_plan(await self._read(plan_id), "current")

    async def brief(self, plan_id: str, task_id: str) -> BriefDto:
        return BriefDto.from_plan(await self._read(plan_id), task_id)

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
