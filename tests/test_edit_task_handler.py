"""`EditTaskHandler` (B3): guards in order, then pin, save, log and release in that order.

The handler is the one `CliState.build` wires (real adapters on the active backend); spies
wrap the effect methods and call through, so the order of effects is observed, not assumed.
"""

import asyncio
import importlib
from pathlib import Path
from typing import Any

import pytest
from plan_cli_support import (
    call,
    captured_handlers,
    claim_step,
    compile_plan,
    make_orphan,
    make_plan,
    repository_type,
    snapshot,
    spy,
)
from plan_cli_support import project as project  # noqa: F401  (fixture)

COMMAND = "orca_planner.bounded_context.planning.application.handlers.commands.edit_task_handler"


def errors() -> Any:
    return importlib.import_module("orca_planner.exceptions.planning_errors")


def edit(handlers: list[Any], task_id: str, **inputs: Any) -> Any:
    """Run `EditTaskHandler.handle` of the last composition root built."""
    module = importlib.import_module(COMMAND)
    return asyncio.run(handlers[-1].edit_task.handle(module.EditTask(id=task_id, **inputs)))


def wired(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
    tmp_path: Path,
    trace: list[str],
) -> list[Any]:
    """Build the handlers (one harmless CLI call) and spy on every effect of an edit."""
    built = captured_handlers(monkeypatch)
    call(capsys, "task", "list")
    handler = built[-1].edit_task
    spy(monkeypatch, type(handler.catalog), "pin", trace, "pin")
    spy(monkeypatch, type(handler.catalog), "release", trace, "release")
    repository = repository_type(backend, tmp_path)
    spy(monkeypatch, repository, "save_task", trace, "save_task")
    spy(monkeypatch, repository, "log", trace, "log")
    return built


def test_a_request_edit_saves_and_logs_without_touching_pins(
    capsys: pytest.CaptureFixture[str],
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
    tmp_path: Path,
) -> None:
    """Kind: new. B3. Same workflow, new request: `edited`, saved once, logged once, and no pin
    is added or released."""
    make_plan(capsys, "p", {"a": "one"})
    trace: list[str] = []
    handlers = wired(capsys, monkeypatch, backend, tmp_path, trace)

    edited = edit(handlers, "a", request="Build it again.")

    assert (edited.id, edited.plan_id, edited.outcome, edited.workflow) == (
        "a", "p", "edited", "one@1",
    )  # fmt: skip
    assert trace == ["save_task", "log"]
    assert call(capsys, "task", "show", "a")["request"] == "Build it again."


def test_the_same_inputs_are_unchanged_and_the_store_is_untouched(
    capsys: pytest.CaptureFixture[str],
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
    tmp_path: Path,
) -> None:
    """Kind: new. B3. Equal request and workflow: `unchanged`, no save, no event, no pin."""
    make_plan(capsys, "p", {"a": "one"})
    trace: list[str] = []
    handlers = wired(capsys, monkeypatch, backend, tmp_path, trace)
    before = snapshot()

    result = edit(handlers, "a", request="Build a.", workflow="one@1")

    assert result.outcome == "unchanged"
    assert trace == []
    assert snapshot() == before


def test_a_new_workflow_is_pinned_then_saved_then_logged_then_released(
    capsys: pytest.CaptureFixture[str],
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
    tmp_path: Path,
) -> None:
    """Kind: new. B3, D-007. The old pin goes last, so a failure before it loses nothing."""
    make_plan(capsys, "p", {"a": "one"})
    trace: list[str] = []
    handlers = wired(capsys, monkeypatch, backend, tmp_path, trace)

    edit(handlers, "a", workflow="two-out@1")

    assert trace == ["pin", "save_task", "log", "release"]


def test_a_parameter_only_edit_never_releases_its_own_workflow(
    capsys: pytest.CaptureFixture[str],
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
    tmp_path: Path,
) -> None:
    """Kind: new. B3. Same workflow ref before and after: nothing to pin, nothing to release."""
    make_plan(capsys, "q", {"f": "flagged"})
    trace: list[str] = []
    handlers = wired(capsys, monkeypatch, backend, tmp_path, trace)

    edited = edit(handlers, "f", params={"deep": "true"})

    assert edited.outcome == "edited"
    assert "release" not in trace
    assert call(capsys, "task", "show", "f")["params"]["deep"] == "true"


@pytest.mark.parametrize(
    ("setup", "inputs", "error"),
    [
        pytest.param("none", {"request": "x"}, "UnknownTask", id="unknown-task"),
        pytest.param("orphan", {"request": "x"}, "UnknownPlan", id="no-plan"),
        pytest.param("sealed", {"request": "x"}, "PlanSealed", id="sealed-plan"),
        pytest.param("claimed", {"request": "x"}, "TaskStarted", id="started"),
        pytest.param("manual", {"params": {"deep": "true"}}, "InvalidPlan", id="param-no-workflow"),
        pytest.param("linked", {"workflow": "one@1"}, "InvalidPlan", id="breaks-a-link"),
    ],
)
def test_a_refusal_raises_before_any_effect(
    capsys: pytest.CaptureFixture[str],
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
    tmp_path: Path,
    setup: str,
    inputs: dict[str, Any],
    error: str,
) -> None:
    """Kind: new. B3. Guard order: unknown task, no plan, sealed plan, started, invalid; none
    of them pins, saves, logs or releases."""
    if setup == "orphan":
        make_orphan(capsys, "a")
    elif setup == "sealed":
        compile_plan(capsys, "p", {"a": "one"})
    elif setup == "claimed":
        make_plan(capsys, "p", {"a": "one"})
        claim_step(capsys, "a", "one")
    elif setup == "manual":
        make_plan(capsys, "p", {"a": None})
    elif setup == "linked":
        make_plan(capsys, "p", {"a": "two-out", "b": "takes-extra"}, takes={"b": "a:extra_out"})
    else:
        make_plan(capsys, "p", {"x": "one"})
    trace: list[str] = []
    handlers = wired(capsys, monkeypatch, backend, tmp_path, trace)
    before = snapshot()

    with pytest.raises(getattr(errors(), error)):
        edit(handlers, "a", **inputs)

    assert trace == []
    assert snapshot() == before
