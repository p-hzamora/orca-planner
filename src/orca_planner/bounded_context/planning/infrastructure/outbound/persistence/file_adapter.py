"""Planning storage as plain files: one JSON document per task under ``<root>/tasks/<id>/``
and one per plan under ``<root>/plans/<id>/``."""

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
from orca_planner.bounded_context.planning.domain.entities.plan import PLAN_ID, Plan
from orca_planner.bounded_context.planning.domain.entities.task import TASK_ID, Task
from orca_planner.bounded_context.planning.domain.services.plan_readiness import (
    imported_inputs,
)
from orca_planner.exceptions.planning_errors import (
    InvalidIdentifier,
    InvalidRecord,
    StoreError,
    UnknownPlan,
    UnknownTask,
)

_TASK = TypeAdapter(Task)
_PLAN = TypeAdapter(Plan)


class FilePlanningRepositoryAdapter:
    """Reads tasks and plans from disk and buffers saves until the unit of work commits.

    Implements `IPlanningRepository`. Commit writes the task documents first and the plan
    documents last, so a crash leaves tasks without a plan entry, which a repeated create
    adopts. A deleted plan goes after its tasks, so a crash leaves a plan whose members are
    gone, and repeating the delete finishes it.
    """

    def __init__(self, tasks: Path, plans: Path) -> None:
        self.tasks = tasks
        self.plans = plans
        self.pending_tasks: dict[str, Task] = {}
        self.pending_plans: dict[str, Plan] = {}
        self.events: dict[str, list[TaskEvent]] = {}
        self.deleted: set[str] = set()
        self.deleted_plans: set[str] = set()

    def task_document(self, task_id: str) -> Path | None:
        # IDs that could not have been saved cannot be found, and never escape the root.
        return self.tasks / task_id / "task.json" if TASK_ID.fullmatch(task_id) else None

    def plan_document(self, plan_id: str) -> Path | None:
        return self.plans / plan_id / "plan.json" if PLAN_ID.fullmatch(plan_id) else None

    async def find_task(self, task_id: str) -> Task | None:
        if task_id in self.deleted:
            return None
        if task_id in self.pending_tasks:
            return self.pending_tasks[task_id]
        path = self.task_document(task_id)
        if path is None or not path.exists():
            return None
        try:
            return _TASK.validate_json(path.read_bytes())
        except ValidationError as error:
            raise InvalidRecord(f"Cannot read the saved task {task_id!r}.") from error

    async def save_task(self, task: Task) -> None:
        self.pending_tasks[task.id] = task

    async def delete_task(self, task_id: str) -> None:
        # Nothing touches the disk until commit, so a raise before it changes nothing.
        self.pending_tasks.pop(task_id, None)
        self.events.pop(task_id, None)
        self.deleted.add(task_id)

    async def find_plan(self, plan_id: str) -> Plan | None:
        if plan_id in self.deleted_plans:
            return None
        if plan_id in self.pending_plans:
            return self.pending_plans[plan_id]
        path = self.plan_document(plan_id)
        if path is None or not path.exists():
            return None
        try:
            return _PLAN.validate_json(path.read_bytes())
        except ValidationError as error:
            raise InvalidRecord(f"Cannot read the saved plan {plan_id!r}.") from error

    async def save_plan(self, plan: Plan) -> None:
        self.pending_plans[plan.id] = plan

    async def delete_plan(self, plan_id: str) -> None:
        # Nothing touches the disk until commit, so a raise before it changes nothing.
        self.pending_plans.pop(plan_id, None)
        self.deleted_plans.add(plan_id)

    async def plan_of(self, task_id: str) -> str | None:
        for pending in self.pending_plans.values():
            if task_id in pending.tasks:
                return pending.id
        if not self.plans.is_dir():
            return None
        for path in sorted(self.plans.glob("*/plan.json")):
            plan = await self.find_plan(path.parent.name)
            if plan is not None and task_id in plan.tasks:
                return plan.id
        return None

    async def log(self, task_id: str, events: list[TaskEvent]) -> None:
        self.events.setdefault(task_id, []).extend(events)

    def commit(self) -> None:
        self._commit_tasks()
        # After the tasks are in place: a crash in between loses log lines, never state.
        stamp = now()
        for task_id, events in self.events.items():
            path = self.task_document(task_id)
            if path is None or not events or not path.exists():
                continue
            lines = "".join(json.dumps(entry(stamp, e)) + "\n" for e in events)
            with (path.parent / "events.jsonl").open("a", encoding="utf-8") as file:
                file.write(lines)
                file.flush()
                os.fsync(file.fileno())
        self._remove_deleted()
        self._remove_deleted_plans()

    def _remove_deleted_plans(self) -> None:
        # After the tasks: a crash in between leaves a plan, and a repeat finishes the job.
        for plan_id in sorted(self.deleted_plans):
            document = self.plan_document(plan_id)
            if document is None:
                continue
            document.unlink(missing_ok=True)
            try:
                document.parent.rmdir()
            except OSError:
                pass

    def _remove_deleted(self) -> None:
        # task.json goes last: a crash in between leaves a task, and a repeat finishes the job.
        for task_id in sorted(self.deleted):
            document = self.task_document(task_id)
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

    def _commit_tasks(self) -> None:
        task_targets = {task_id: self.task_document(task_id) for task_id in self.pending_tasks}
        if None in task_targets.values():
            bad = sorted(k for k, v in task_targets.items() if v is None)
            raise InvalidIdentifier("Task ID", bad[0])
        plan_targets = {plan_id: self.plan_document(plan_id) for plan_id in self.pending_plans}
        if None in plan_targets.values():
            bad = sorted(k for k, v in plan_targets.items() if v is None)
            raise InvalidIdentifier("Plan ID", bad[0])
        # A compact file means "same as the default at write time": changing a
        # model default is therefore a migration of existing task.json files.
        documents: list[tuple[Path, bytes]] = [
            (path, _TASK.dump_json(self.pending_tasks[task_id], indent=2, exclude_defaults=True))
            for task_id, path in task_targets.items()
            if path is not None
        ]
        documents += [
            (path, _PLAN.dump_json(self.pending_plans[plan_id], indent=2))
            for plan_id, path in plan_targets.items()
            if path is not None
        ]
        # Stage every document first, then rename them into place: a failure while staging
        # leaves every saved document untouched. Readers see the old or new one, never a
        # partial. Tasks go first and plans last, so a crash leaves tasks without a plan
        # entry, which a repeated create adopts.
        staged: list[tuple[str, Path]] = []
        try:
            for path, content in documents:
                path.parent.mkdir(parents=True, exist_ok=True)
                fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".doc-", suffix=".json")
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


def entry(at: str, event: TaskEvent) -> dict[str, object]:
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
        self.tasks = root / "tasks"
        self.plans = root / "plans"

    def _check_root(self) -> None:
        if self.root.exists() and not self.root.is_dir():
            raise StoreError(f"The plan store {self.root} is not a directory.")

    def _reader(self) -> FilePlanningRepositoryAdapter:
        return FilePlanningRepositoryAdapter(self.tasks, self.plans)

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
    async def write(self, *, create: bool = False) -> AsyncIterator[FilePlanningRepositoryAdapter]:
        self._check_root()
        if not create and not (self.tasks.is_dir() or self.plans.is_dir()):
            raise UnknownTask(f"No tasks at {self.root}.")
        try:
            self.tasks.mkdir(parents=True, exist_ok=True)
            self.plans.mkdir(parents=True, exist_ok=True)
            lock = await self._acquire()
        except OSError as error:
            raise StoreError(f"Cannot use the plan store at {self.root}.") from error
        try:
            repository = self._reader()
            yield repository
            # Reached only when the use case finished without raising: commit its saves.
            try:
                repository.commit()
            except OSError as error:
                raise StoreError(f"Cannot write the plan store at {self.root}.") from error
        finally:
            lock.close()  # closing the descriptor releases the lock

    async def _read(self, task_id: str) -> Task:
        self._check_root()
        if not self.tasks.is_dir():
            raise UnknownTask(f"No tasks at {self.root}.")
        try:
            task = await self._reader().find_task(task_id)
        except OSError as error:
            raise StoreError(f"Cannot read the plan store at {self.root}.") from error
        if task is None:
            raise UnknownTask(f"Task {task_id!r} does not exist.")
        return task

    async def show(self, task_id: str) -> TaskDto:
        task = await self._read(task_id)
        try:
            plan_id = await self._reader().plan_of(task_id)
        except OSError as error:
            raise StoreError(f"Cannot read the plan store at {self.root}.") from error
        return TaskDto.from_task(task, "current", plan_id=plan_id)

    async def summaries(self) -> tuple[TaskSummaryDto, ...]:
        self._check_root()
        if not self.tasks.is_dir():
            return ()
        reader = self._reader()
        try:
            ids = sorted(p.parent.name for p in self.tasks.glob("*/task.json"))
            tasks = [await reader.find_task(task_id) for task_id in ids]
            owners = await self._owners(reader)
        except OSError as error:
            raise StoreError(f"Cannot read the plan store at {self.root}.") from error
        return tuple(
            TaskSummaryDto.from_task(task, plan_id=owners.get(task.id))
            for task in tasks
            if task is not None
        )

    async def _owners(self, reader: FilePlanningRepositoryAdapter) -> dict[str, str]:
        """Task ID -> plan ID from one scan of the plans; an orphan task has no entry."""
        owners: dict[str, str] = {}
        if not self.plans.is_dir():
            return owners
        for path in sorted(self.plans.glob("*/plan.json")):
            plan = await reader.find_plan(path.parent.name)
            if plan is not None:
                for task_id in plan.tasks:
                    owners.setdefault(task_id, plan.id)
        return owners

    async def plan_summaries(self) -> tuple[PlanSummaryDto, ...]:
        self._check_root()
        if not self.plans.is_dir():
            return ()
        reader = self._reader()
        summaries: list[PlanSummaryDto] = []
        try:
            for path in sorted(self.plans.glob("*/plan.json")):
                plan = await reader.find_plan(path.parent.name)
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
        except OSError as error:
            raise StoreError(f"Cannot read the plan store at {self.root}.") from error
        return tuple(summaries)

    async def brief(self, task_id: str, step_id: str) -> BriefDto:
        return BriefDto.from_task(await self._read(task_id), step_id)

    async def decision_brief(self, task_id: str, node: str) -> DecisionBriefDto:
        return DecisionBriefDto.from_task(await self._read(task_id), node)

    async def events(self, task_id: str) -> tuple[EventDto, ...]:
        await self._read(task_id)
        path = self.tasks / task_id / "events.jsonl"
        if not path.exists():
            return ()
        try:
            return tuple(
                EventDto.model_validate_json(line)
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            )
        except (OSError, ValidationError) as error:
            raise InvalidRecord(f"Cannot read the event log of {task_id!r}.") from error

    async def _plan(self, plan_id: str) -> Plan:
        self._check_root()
        if not self.plans.is_dir():
            raise UnknownPlan(f"No plans at {self.root}.")
        try:
            plan = await self._reader().find_plan(plan_id)
        except OSError as error:
            raise StoreError(f"Cannot read the plan store at {self.root}.") from error
        if plan is None:
            raise UnknownPlan(f"Plan {plan_id!r} does not exist.")
        return plan

    async def _plan_tasks(self, plan: Plan) -> dict[str, Task]:
        reader = self._reader()
        tasks: dict[str, Task] = {}
        try:
            for task_id in plan.tasks:
                task = await reader.find_task(task_id)
                if task is None:
                    raise InvalidRecord.missing_member(plan.id, task_id)
                tasks[task_id] = task
        except OSError as error:
            raise StoreError(f"Cannot read the plan store at {self.root}.") from error
        return tasks

    async def plan(self, plan_id: str) -> PlanDto:
        plan = await self._plan(plan_id)
        return PlanDto.from_plan(plan, await self._plan_tasks(plan), "current")

    async def imports(self, task_id: str, step_id: str) -> ImportedInputsDto:
        await self._read(task_id)
        try:
            plan_id = await self._reader().plan_of(task_id)
        except OSError as error:
            raise StoreError(f"Cannot read the plan store at {self.root}.") from error
        if plan_id is None:
            return ImportedInputsDto(inputs={}, sources={})
        plan = await self._plan(plan_id)
        tasks = await self._plan_tasks(plan)
        return ImportedInputsDto.of(imported_inputs(plan, tasks, task_id, step_id))
