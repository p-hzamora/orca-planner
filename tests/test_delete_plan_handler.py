"""`DeletePlanHandler` (B2): refusals first, a dry run that touches nothing, effects in order.

The handler is the one `CliState.build` wires (real adapters on the active backend); spies
wrap the effect methods and call through, so the order of effects is observed, not assumed.
"""

import asyncio
import importlib
from pathlib import Path
from typing import Any

import pytest
from plan_cli_support import (
    STORE,
    bind_receipt,
    call,
    captured_handlers,
    claim_step,
    expected_counts,
    make_plan,
    populated,
    receipt_files,
    repository_type,
    snapshot,
    spy,
)
from plan_cli_support import project as project  # noqa: F401  (fixture)

COMMAND = "orca_planner.bounded_context.planning.application.handlers.commands.delete_plan_handler"
TASKS = ("pa", "pb")


def errors() -> Any:
    return importlib.import_module("orca_planner.exceptions.planning_errors")


def delete(handlers: list[Any], plan_id: str, *, force: bool = False, apply: bool = False) -> Any:
    """Run `DeletePlanHandler.handle` of the last composition root built."""
    module = importlib.import_module(COMMAND)
    command = module.DeletePlan(id=plan_id, force=force, apply=apply)
    return asyncio.run(handlers[-1].delete_plan.handle(command))


def wired(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
    tmp_path: Path,
    trace: list[str],
) -> list[Any]:
    """Build the handlers (one harmless CLI call) and spy on every effect of a deletion."""
    built = captured_handlers(monkeypatch)
    call(capsys, "task", "list")
    handlers = built[-1]
    handler = handlers.delete_plan
    spy(monkeypatch, type(handler.catalog), "release", trace, "release")
    spy(monkeypatch, type(handler.archive), "discard", trace, "discard")
    spy(monkeypatch, type(handler.receipts), "remove", trace, "remove")
    repository = repository_type(backend, tmp_path)
    spy(monkeypatch, repository, "delete_task", trace, "delete_task")
    spy(monkeypatch, repository, "delete_plan", trace, "delete_plan")
    return built


def test_dry_run_counts_what_would_go_and_touches_nothing(
    capsys: pytest.CaptureFixture[str],
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
    tmp_path: Path,
) -> None:
    """Kind: new. B2. `apply=False`: outcome `planned`, the counts, no effect, same store."""
    populated(capsys, "p")
    bind_receipt(capsys, "p")
    counts = expected_counts(capsys, "p", TASKS)
    trace: list[str] = []
    handlers = wired(capsys, monkeypatch, backend, tmp_path, trace)
    before = snapshot()

    planned = delete(handlers, "p", force=True)

    assert planned.outcome == "planned"
    assert {k: getattr(planned, k) for k in counts} == counts
    assert counts["receipt"] is True
    assert trace == []
    assert snapshot() == before


def test_apply_removes_effects_first_and_the_plan_record_last(
    capsys: pytest.CaptureFixture[str],
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
    tmp_path: Path,
) -> None:
    """Kind: new. B2. Pins released, evidence discarded, receipt removed, then each member
    task deleted, and the plan record last (so an interrupted run is finished by a repeat)."""
    populated(capsys, "p")
    bind_receipt(capsys, "p")
    counts = expected_counts(capsys, "p", TASKS)
    trace: list[str] = []
    handlers = wired(capsys, monkeypatch, backend, tmp_path, trace)

    deleted = delete(handlers, "p", force=True, apply=True)

    assert deleted.outcome == "deleted"
    assert {k: getattr(deleted, k) for k in counts} == counts
    assert trace[-1] == "delete_plan"
    assert trace.count("delete_task") == 2 and trace.count("delete_plan") == 1
    first_record = trace.index("delete_task")
    effects = trace[:first_record]
    assert {"release", "discard", "remove"} <= set(effects)
    assert set(trace[first_record:-1]) == {"delete_task"}
    assert receipt_files("p") == []
    assert not (STORE / "tasks" / "pa").exists()


@pytest.mark.parametrize(
    ("setup", "force", "error"),
    [
        pytest.param("claimed", True, "PlanStepActive", id="step-active"),
        pytest.param("unfinished", False, "PlanUnfinished", id="unfinished"),
        pytest.param("finished", False, "PlanFinished", id="finished"),
        pytest.param("bound", False, "PlanBoundToWorkspace", id="bound"),
    ],
)
def test_a_refusal_comes_before_any_effect(
    capsys: pytest.CaptureFixture[str],
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
    tmp_path: Path,
    setup: str,
    force: bool,
    error: str,
) -> None:
    """Kind: new. B2. With `apply=True` every refusal still raises before one effect runs."""
    if setup == "claimed":
        make_plan(capsys, "p", {"a": "one"})
        claim_step(capsys, "a", "one")
    elif setup == "bound":
        make_plan(capsys, "p")
        bind_receipt(capsys, "p")
    else:
        populated(capsys, "p", finished=setup == "finished")
    trace: list[str] = []
    handlers = wired(capsys, monkeypatch, backend, tmp_path, trace)
    before = snapshot()

    with pytest.raises(getattr(errors(), error)):
        delete(handlers, "p", force=force, apply=True)

    assert trace == []
    assert snapshot() == before


@pytest.mark.parametrize("seed", [True, False])
def test_an_unknown_plan_is_unknown_plan(
    capsys: pytest.CaptureFixture[str],
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
    tmp_path: Path,
    seed: bool,
) -> None:
    """Kind: new. B2. In a store with plans and with no store at all: `UnknownPlan`."""
    if seed:
        populated(capsys, "p")
    handlers = wired(capsys, monkeypatch, backend, tmp_path, [])
    with pytest.raises(errors().UnknownPlan):
        delete(handlers, "nope", force=True, apply=True)
