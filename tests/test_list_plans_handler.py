"""`ListPlansHandler` (B1): one summary per plan, by plan id, from the read port; no writes.

The read port is the real storage adapter of the active backend, seeded through the CLI.
"""

import asyncio
import importlib
from pathlib import Path
from typing import Any

import pytest
from plan_cli_support import (
    compile_plan,
    finish_task,
    make_plan,
    snapshot,
    store_path,
)
from plan_cli_support import project as project  # noqa: F401  (fixture)

from orca_planner.interfaces.cli.bootstrap import make_storage

HANDLER = "orca_planner.bounded_context.planning.application.handlers.queries.list_plans_handler"


def handle(backend: str) -> Any:
    module = importlib.import_module(HANDLER)
    handler = module.ListPlansHandler(make_storage(backend, store_path(backend)))
    return asyncio.run(handler.handle(module.ListPlans()))


def test_handler_lists_every_plan_ordered_by_id(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. B1. Plans come back by plan id with open, hitl and both counts."""
    make_plan(capsys, "zeta", {"z1": "one", "z2": "one"})
    finish_task(capsys, "z1")
    compile_plan(capsys, "alpha", {"a1": "one"})
    make_plan(capsys, "mid", {"m1": "one"}, hitl=True)

    listed = handle(backend)

    assert [(p.plan_id, p.open, p.hitl, p.task_count, p.finished_count) for p in listed.plans] == [
        ("alpha", False, False, 1, 0),
        ("mid", True, True, 1, 0),
        ("zeta", True, False, 2, 1),
    ]


def test_handler_on_an_empty_store_lists_nothing_and_writes_nothing(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. B1. No store: an empty list, and the store is not created."""
    before = snapshot()
    assert handle(backend).plans == ()
    assert snapshot() == before


def test_handler_does_not_change_the_store(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. B1. Listing is a read: no record, event, pin or run changes."""
    make_plan(capsys, "p", {"a": "one"})
    finish_task(capsys, "a")
    before = snapshot()
    assert len(handle(backend).plans) == 1
    assert snapshot() == before
