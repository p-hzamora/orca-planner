# ruff: noqa: F811, E501
"""Worker model (replaces the worker agent): mapping table, dispatch argv, precedence, legacy keys."""

from __future__ import annotations

import importlib
import json
from typing import Any

import pytest
from test_brief_definition import surface
from test_worker import (  # noqa: F401, F811  (fixtures)
    call,
    dispatch,
    isolate,
    make_plan,
    orca,  # noqa: F811
    single,
    step_text,
    store_step,
    validate_text,
)

MODULE = "orca_planner.bounded_context.planning.domain.entities.worker_model"


def worker_model() -> Any:
    """Imported lazily so a missing module fails the test (missing behaviour), not collection."""
    return importlib.import_module(MODULE)


@pytest.mark.parametrize(
    ("model", "agent"),
    [
        ("claude-sonnet-5-5", "claude"),
        ("claude-opus-5-5", "claude"),
        ("gpt-6-luna", "codex"),
        ("gpt-5.6-luna", "codex"),
        ("codex-mini", "codex"),
        (" claude-sonnet-5-5 ", "claude"),
    ],
)
def test_model_maps_to_agent(model: str, agent: str) -> None:
    """Kind: new. I-1."""
    parsed = worker_model().WorkerModel.parse(model)
    assert (parsed.id, parsed.agent) == (model.strip(), agent)


@pytest.mark.parametrize("text", ["opus", "foo-1", "", "   "])
def test_model_without_a_known_prefix_is_refused(text: str) -> None:
    """Kind: new. I-1."""
    module = worker_model()
    errors = importlib.import_module("orca_planner.exceptions.planning_errors")
    with pytest.raises(errors.UnknownWorkerModel) as raised:
        module.WorkerModel.parse(text)
    assert raised.value.error_code == "unknown_worker_model"
    assert "claude-" in " ".join(raised.value.next_steps)


def test_table_is_the_documented_one() -> None:
    """Kind: new. I-1."""
    assert worker_model().MODEL_AGENTS == (
        ("claude-", "claude"),
        ("gpt-", "codex"),
        ("codex-", "codex"),
    )


def test_ac1_dispatch_passes_agent_model_and_effort(
    capsys: pytest.CaptureFixture[str], orca: Any
) -> None:
    """Kind: new. Case 1 / AC-1."""
    single()
    make_plan(capsys)
    call(
        capsys, "orca", "dispatch", "p", "t", "t-1", "--run", "r", "--repo", "path:/repo",
        "--model", "claude-sonnet-5-5", "--effort", "medium", "--yes",
    )  # fmt: skip
    (argv,) = orca.starts
    i = argv.index("--agent")
    assert argv[i : i + 6] == [
        "--agent", "claude", "--model", "claude-sonnet-5-5", "--effort", "medium",
    ]  # fmt: skip
    assert argv.count("--agent") == 1 and argv.count("--model") == 1
    record = call(capsys, "task", "show", "p")["steps"]["t"]["attempts"][-1]["dispatch"]
    assert (record["agent"], record["model"]) == ("claude", "claude-sonnet-5-5")


@pytest.mark.parametrize(
    "form", [["--agent", "claude"], ["--agent=claude"]], ids=["separate", "joined"]
)
def test_agent_flag_is_a_usage_error_naming_model(
    capsys: pytest.CaptureFixture[str], orca: Any, form: list[str]
) -> None:
    """Kind: new. Case 2 / AC-2 (recording fake)."""
    single()
    make_plan(capsys)
    error = dispatch(capsys, *form, code=2)
    assert error["code"] == "invalid_usage"
    assert "--agent was replaced by --model" in error["message"]
    assert orca.calls == []


@pytest.mark.parametrize("kind", ["step", "node"])
def test_legacy_worker_agent_is_rejected_with_the_rename(
    capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    """Kind: new. Case 5 / AC-6."""
    error = validate_text(capsys, kind, "{agent: claude, effort: high}", 1)
    text = json.dumps(error)
    assert error["code"] == ("invalid_step" if kind == "step" else "invalid_workflow")
    assert (
        "worker.agent was replaced by worker.model: set worker.model to a model id "
        "such as claude-sonnet-5-5"
    ) in text
    assert "unknown key" not in text.lower()
    if kind == "step":
        store_step("s", step_text("s", worker="{agent: claude}"))
        shown = call(capsys, "step-definition", "show", "s", code=1)
        assert shown["code"] == "invalid_step" and "worker.agent was replaced" in json.dumps(shown)


# (step worker, node worker, flags, expected agent, expected model, expected effort)
PRECEDENCE = [
    pytest.param("{model: gpt-6-luna, effort: high}", "{model: claude-opus-5-5}",
                 ["--model", "claude-sonnet-5-5", "--effort", "low"],
                 "claude", "claude-sonnet-5-5", "low", id="flag-wins"),
    pytest.param("{model: gpt-6-luna, effort: high}", "{model: claude-opus-5-5, effort: high}",
                 [], "claude", "claude-opus-5-5", "high", id="node-wins"),
    pytest.param("{model: gpt-6-luna, effort: high}", "", [],
                 "codex", "gpt-6-luna", "high", id="step-wins"),
    pytest.param("", "{model: claude-opus-5-5, effort: high}", ["--model", "claude-opus-5-5"],
                 "claude", "claude-opus-5-5", "high", id="same-flag-inherits-effort"),
    pytest.param("", "{model: claude-opus-5-5, effort: high}", ["--model", "claude-haiku-5-5"],
                 "claude", "claude-haiku-5-5", None, id="other-flag-drops-effort"),
    pytest.param("{model: gpt-6-luna, effort: high}", "{model: claude-opus-5-5}", [],
                 "claude", "claude-opus-5-5", None, id="node-replaces-step-wholesale"),
]  # fmt: skip


@pytest.mark.parametrize(
    ("step_worker", "node_worker", "flags", "agent", "model", "effort"), PRECEDENCE
)
def test_dispatch_worker_precedence_with_model(
    capsys: pytest.CaptureFixture[str],
    orca: Any,
    step_worker: str,
    node_worker: str,
    flags: list[str],
    agent: str,
    model: str,
    effort: str | None,
) -> None:
    """Kind: new. I-2."""
    single(step_worker=step_worker, node_worker=node_worker)
    make_plan(capsys)
    dispatch(capsys, *flags)
    (start,) = orca.starts
    assert (orca.option(start, "--agent"), orca.option(start, "--model"),
            orca.option(start, "--effort")) == (agent, model, effort)  # fmt: skip


def test_orca_dispatch_surface_names_model_not_agent() -> None:
    """Kind: new. Case 14 / AC-22."""
    options = surface()["orca dispatch"]
    assert "--model" in options and "--agent" not in options
    assert "--effort" in options and "--placement" in options
