"""Checks shared by the file and SQLite adapter tests (I1, I2): one body, two backends.

Each check receives the backend name; the calling test module pins `ORCA_PLANNER_BACKEND` to
the same value so the CLI seeds the store the adapter then reads.
"""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from plan_cli_support import (
    compile_plan,
    finish_task,
    make_orphan,
    make_plan,
    populated,
    store_path,
)

from orca_planner.interfaces.cli.bootstrap import make_storage


def storage(backend: str) -> Any:
    return make_storage(backend, store_path(backend))


def plan_summaries_of_a_store_that_does_not_exist(backend: str, tmp_path: Path) -> None:
    """No store: `()`, and reading does not create one."""
    store = tmp_path / ("plans.sqlite3" if backend == "sqlite" else "store")
    assert asyncio.run(make_storage(backend, store).plan_summaries()) == ()
    assert not store.exists()


def plan_summaries_are_ordered_by_plan_id(capsys: pytest.CaptureFixture[str], backend: str) -> None:
    """Open, hitl, task and finished counts per plan, ordered by plan id."""
    make_plan(capsys, "zeta", {"z1": "one", "z2": "one"})
    finish_task(capsys, "z1")
    compile_plan(capsys, "alpha", {"a1": "one"})
    make_plan(capsys, "mid", {"m1": "one"}, hitl=True)
    summaries = asyncio.run(storage(backend).plan_summaries())
    assert isinstance(summaries, tuple)
    assert [(s.plan_id, s.open, s.hitl, s.task_count, s.finished_count) for s in summaries] == [
        ("alpha", False, False, 1, 0),
        ("mid", True, True, 1, 0),
        ("zeta", True, False, 2, 1),
    ]


def show_and_summaries_fill_the_plan_id(capsys: pytest.CaptureFixture[str], backend: str) -> None:
    """`show` and `summaries` name the owning plan; an orphan task has `None`."""
    make_plan(capsys, "p1", {"t1": "one", "t2": "one"})
    make_plan(capsys, "p2", {"t3": "one"})
    make_orphan(capsys, "lost")
    reader = storage(backend)
    assert [asyncio.run(reader.show(t)).plan_id for t in ("t1", "t2", "t3", "lost")] == [
        "p1", "p1", "p2", None,
    ]  # fmt: skip
    listed = {s.id: s.plan_id for s in asyncio.run(reader.summaries())}
    assert listed == {"t1": "p1", "t2": "p1", "t3": "p2", "lost": None}


async def delete_members_and_plan(backend: str, plan_id: str, tasks: tuple[str, ...]) -> None:
    async with storage(backend).write() as repository:
        for task in tasks:
            await repository.delete_task(task)
        await repository.delete_plan(plan_id)


def delete_plan_removes_only_that_plan(capsys: pytest.CaptureFixture[str], backend: str) -> None:
    """After the commit the plan, its member tasks and its place in the summaries are gone;
    the other plan is untouched."""
    populated(capsys, "p")
    populated(capsys, "q")
    asyncio.run(delete_members_and_plan(backend, "p", ("pa", "pb")))

    async def read() -> tuple[Any, Any, Any, Any]:
        async with storage(backend).write() as repository:
            return (
                await repository.find_plan("p"),
                await repository.plan_of("pa"),
                await repository.find_plan("q"),
                await repository.plan_of("qa"),
            )

    gone, owner_of_member, kept, owner_of_kept = asyncio.run(read())
    assert gone is None and owner_of_member is None
    assert kept is not None and owner_of_kept == "q"
    assert [s.plan_id for s in asyncio.run(storage(backend).plan_summaries())] == ["q"]


def delete_plan_is_seen_at_once_and_kept_back_until_commit(
    capsys: pytest.CaptureFixture[str], backend: str
) -> None:
    """Inside the unit of work the plan reads as deleted; if the unit fails nothing is removed."""
    populated(capsys, "p")

    async def delete_then_fail() -> None:
        async with storage(backend).write() as repository:
            await repository.delete_plan("p")
            assert await repository.find_plan("p") is None
            assert await repository.plan_of("pa") is None
            raise RuntimeError("interrupted")

    with pytest.raises(RuntimeError):
        asyncio.run(delete_then_fail())

    async def read() -> Any:
        async with storage(backend).write() as repository:
            return await repository.find_plan("p"), await repository.plan_of("pa")

    plan, owner = asyncio.run(read())
    assert plan is not None and owner == "p"
    assert [s.plan_id for s in asyncio.run(storage(backend).plan_summaries())] == ["p"]
