"""`orca-planner orca start`: one Orca workspace per plan, coordinator launched inside it.

Black-box through the CLI with a fake Orca (see `test_orca.FAKE_ORCA`). Every test states its
kind and design id in the docstring. A happy start makes two Orca calls: a read-only
`worktree show`, then one `worktree create`; "launches once" means one `worktree create`.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from test_orca import Orca, config
from test_orca import flow as flow  # noqa: F401  (fixture)
from test_orca import orca as orca  # noqa: F401  (fixture)
from test_workflow import Workflow

from orca_planner.bounded_context.planning.domain.services.coordinator_prompt import (
    render_coordinator_prompt,
)
from orca_planner.interfaces.cli.app import run

RECEIPT_FIELDS = [
    "plan_id", "name", "worktree", "terminal", "store", "project", "backend",
    "agent", "effort", "model", "repo", "launched", "template", "created_at",
]  # fmt: skip
BASE = '[orca]\nrepo = "id:r1"\nbase = "main"\nmodel = "claude-sonnet-5-5"\n'


@dataclass
class Started:
    flow: Workflow
    orca: Orca
    workspaces: Path
    backend: str
    project: Path


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    monkeypatch.delenv("ORCA_PLANNER_PROJECT", raising=False)


def make_started(flow: Workflow, orca: Orca, backend: str, project: Path) -> Started:
    store = Path(flow.db).resolve()
    root = store if backend == "file" else store.parent
    return Started(flow, orca, root / "workspaces", backend, project.resolve())


@pytest.fixture
def started(flow: Workflow, orca: Orca, backend: str, tmp_path: Path) -> Started:  # noqa: F811
    config(BASE)
    return make_started(flow, orca, backend, tmp_path)


def start(flow: Workflow, *args: str, code: int = 0) -> Any:
    return flow.call("orca", "start", *args, "--yes", code=code)


def no_receipt(s: Started) -> bool:
    return not s.workspaces.exists() or list(s.workspaces.iterdir()) == []


def test_start_launches_once_and_saves_receipt(started: Started) -> None:
    """Kind: new. TC3, AC3, AC-07. One create, one coordinator worktree, one receipt on disk;
    the coordinator runs `--agent claude --model claude-sonnet-5-5` from `[orca] model`."""
    receipt = start(started.flow, "csv")
    assert started.orca.calls == ["worktree show", "worktree create"]
    (w,) = started.orca.worktrees
    assert (w["name"], w["repo"], w["base"], w["agent"], w["model"], w["effort"]) == (
        "plan-csv", "id:r1", "main", "claude", "claude-sonnet-5-5", None,
    )  # fmt: skip
    assert w["no_parent"] is True
    assert list(receipt) == RECEIPT_FIELDS
    assert receipt | {"created_at": None} == {
        "plan_id": "csv",
        "name": "plan-csv",
        "worktree": "wt_1",
        "terminal": "term_1",
        "store": str(Path(started.flow.db).resolve()),
        "project": str(started.project),
        "backend": started.backend,
        "agent": "claude",
        "effort": None,
        "model": "claude-sonnet-5-5",
        "repo": "id:r1",
        "launched": True,
        "template": "coordinator_prompt@2",
        "created_at": None,
    }
    stamp = datetime.fromisoformat(receipt["created_at"])
    assert stamp.microsecond == 0 and stamp.utcoffset() == UTC.utcoffset(None)
    document = started.workspaces / "plan-csv.json"
    assert json.loads(document.read_text()) == receipt
    assert document.read_text().endswith("\n")
    assert [p.name for p in started.workspaces.iterdir()] == ["plan-csv.json"]


def test_second_start_returns_same_receipt(started: Started) -> None:
    """Kind: new. TC4, AC4. Same receipt, no further Orca call, no second coordinator."""
    first = start(started.flow, "csv")
    calls = started.orca.calls
    assert start(started.flow, "csv") == first
    assert started.orca.calls == calls
    assert len(started.orca.worktrees) == 1


def test_second_start_ignores_a_changed_config(started: Started) -> None:
    """Kind: new. AC4, D-ORDER. A repeated start does not resolve model or repo again."""
    first = start(started.flow, "csv")
    config("")
    assert start(started.flow, "csv") == first
    assert len(started.orca.creates) == 1


def test_start_prints_a_text_receipt(started: Started, capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. Contract 5.3. The text output names the workspace, worktree and agent."""
    assert run(["--store", started.flow.db, "orca", "start", "csv", "--yes"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Coordinator workspace plan-csv (plan csv)"
    assert "  worktree: wt_1" in lines
    assert "  terminal: term_1" in lines
    assert "  agent: claude model claude-sonnet-5-5" in lines
    assert "  launched: yes" in lines
    assert not any("no agent was launched" in line for line in lines)
    assert f"  store: {Path(started.flow.db).resolve()}" in lines
    assert "  template: coordinator_prompt@2" in lines


def test_prompt_sent_to_orca_is_the_rendered_template(started: Started) -> None:
    """Kind: new. TC5b, AC6. Orca receives exactly the rendered prompt with absolute paths."""
    receipt = start(started.flow, "csv")
    expected = render_coordinator_prompt(
        "csv", receipt["store"], str(started.project), started.backend
    )
    assert started.orca.worktrees[0]["prompt"] == expected
    assert Path(receipt["store"]).is_absolute() and Path(receipt["project"]).is_absolute()
    assert receipt["store"] in expected and "csv" in expected


def test_coordinator_elsewhere_sees_same_plan(
    started: Started, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """Kind: new. TC6, AC8. From another folder, the receipt's store and project find the plan."""
    before = started.flow.call("task", "show", "csv")
    receipt = start(started.flow, "csv")
    elsewhere = tmp_path / "coordinator-wt"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setenv("ORCA_PLANNER_PROJECT", receipt["project"])
    globals_ = ["--store", receipt["store"], "--project", receipt["project"]]
    if receipt["backend"] == "sqlite":
        globals_ = ["--backend", "sqlite", *globals_]
    capsys.readouterr()

    assert run([*globals_, "--json", "task", "show", "csv"]) == 0
    assert json.loads(capsys.readouterr().out)["result"] == before

    dispatch = ["orca", "dispatch", "csv", "parser", "p-1", "--run", "run_1", "--yes"]
    assert run([*globals_, "--json", *dispatch]) == 0, capsys.readouterr()
    capsys.readouterr()
    (worker,) = started.orca.workers
    assert (worker["agent"], worker["model"]) == ("claude", "claude-sonnet-5-5")  # `[orca]` default
    assert worker["worktree"] == "new-child"
    assert not (elsewhere / ".orca-planner").exists()


@pytest.mark.parametrize("failure", ["down", "missing-binary", "show-error"])
def test_orca_unavailable_saves_nothing_and_reconciles(
    started: Started, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    """Kind: new. TC7, AC9. `orca_unavailable`, no receipt, plan untouched; a retry then works."""
    plan_before = started.flow.call("task", "show", "csv")
    if failure == "down":
        started.orca.fail()
    elif failure == "show-error":
        started.orca.show_error()
    else:
        monkeypatch.setenv("ORCA_CLI_COMMAND", str(tmp_path / "missing-orca"))

    error = start(started.flow, "csv", code=1)
    assert error["code"] == "orca_unavailable"
    assert no_receipt(started)
    assert started.orca.worktrees == []
    assert started.flow.call("task", "show", "csv") == plan_before

    if failure == "down":
        started.orca.fail(False)
    elif failure == "show-error":
        started.orca.show_error(False)
    else:
        monkeypatch.setenv("ORCA_CLI_COMMAND", str(tmp_path / "fake-orca"))
    receipt = start(started.flow, "csv")
    assert len(started.orca.worktrees) == 1
    assert (receipt["worktree"], receipt["name"]) == ("wt_1", "plan-csv")
    assert receipt["launched"] is True
    assert json.loads((started.workspaces / "plan-csv.json").read_text()) == receipt


def test_lost_create_reply_is_adopted_without_a_second_coordinator(started: Started) -> None:
    """Kind: new. AC9, D-A5. The create landed but its reply was lost: adopt it, launch nothing."""
    started.orca.lose_receipts()
    receipt = start(started.flow, "csv")
    assert len(started.orca.worktrees) == 1
    assert started.orca.calls == ["worktree show", "worktree create", "worktree show"]
    assert (receipt["name"], receipt["worktree"]) == ("plan-csv", "wt_1")
    assert receipt["launched"] is False
    assert json.loads((started.workspaces / "plan-csv.json").read_text()) == receipt


def test_existing_worktree_without_receipt_is_adopted_not_launched(
    started: Started, capsys: pytest.CaptureFixture[str]
) -> None:
    """Kind: new. AC9, D-LAUNCHED. A worktree named plan-csv exists but no receipt: no create."""
    started.orca.seed_worktree("plan-csv", "wt_seed")
    receipt = start(started.flow, "csv")
    assert started.orca.creates == []
    assert (receipt["worktree"], receipt["launched"]) == ("wt_seed", False)
    assert start(started.flow, "csv") == receipt

    assert run(["--store", started.flow.db, "orca", "start", "csv", "--yes"]) == 0
    text = capsys.readouterr().out
    assert "  launched: no" in text.splitlines()
    assert "no agent was launched by orca-planner; inspect the workspace" in text


def test_start_requires_confirmation(started: Started) -> None:
    """Kind: new. Contract 3.3. Without --yes nothing is called."""
    error = started.flow.call("orca", "start", "csv", code=2)
    assert error["code"] == "confirmation_required"
    assert started.orca.calls == []


def test_start_needs_a_plan_id(started: Started) -> None:
    """Kind: new. TC10, contract 3. `orca start` takes one PLAN_ID: none is `invalid_usage` (exit 2)."""
    error = start(started.flow, code=2)
    assert error["code"] == "invalid_usage"
    assert "plan_id" in error["message"].lower()
    assert started.orca.calls == []


def test_start_refuses_the_dropped_program_option_naming_the_replacement(
    started: Started,
) -> None:
    """Kind: new. Contract 2.7. `--program` is gone: the error names `orca start PLAN_ID`."""
    error = start(started.flow, "csv", "--program", "svc", code=2)
    assert error["code"] == "renamed_name"
    assert "orca start PLAN_ID" in error["message"]
    assert started.orca.calls == []


def test_start_of_an_unknown_task_calls_nothing(started: Started) -> None:
    """Kind: new. Contract 3.3 step 1. The plan is looked up before any Orca call."""
    error = start(started.flow, "nope", code=1)
    assert error["code"] == "unknown_plan"
    assert started.orca.calls == []
    assert no_receipt(started)


@pytest.mark.parametrize(
    ("orca_config", "expected"),
    [
        pytest.param('model = "claude-sonnet-5-5"\n', ("claude", None, "claude-sonnet-5-5"),
                     id="fallback"),
        pytest.param(
            'model = "claude-sonnet-5-5"\neffort = "low"\n',
            ("claude", "low", "claude-sonnet-5-5"),
            id="inherited-effort",
        ),
        pytest.param(
            'model = "claude-sonnet-5-5"\ncoordinator_model = "claude-opus-5-5"\n',
            ("claude", None, "claude-opus-5-5"),
            id="coordinator-model",
        ),
        pytest.param(
            'model = "claude-sonnet-5-5"\neffort = "low"\n'
            'coordinator_model = "claude-opus-5-5"\ncoordinator_effort = "high"\n',
            ("claude", "high", "claude-opus-5-5"),
            id="override",
        ),
        pytest.param(
            'model = "claude-sonnet-5-5"\ncoordinator_model = "gpt-6-luna"\n',
            ("codex", None, "gpt-6-luna"),
            id="coordinator-model-of-another-agent",
        ),
    ],
)  # fmt: skip
def test_coordinator_model_overrides_for_start_only(
    flow: Workflow, orca: Orca, orca_config: str,  # noqa: F811
    expected: tuple[str, str | None, str],
) -> None:  # fmt: skip
    """Kind: new. TC11, AC-08, R-05. `coordinator_model` and `coordinator_effort` win for start;
    the worker keeps `model`. The expected tuple is (agent, effort, model)."""
    config('[orca]\nrepo = "id:r1"\n' + orca_config)
    receipt = start(flow, "csv")
    (w,) = orca.worktrees
    assert (w["agent"], w["effort"], w["model"]) == expected
    assert (receipt["agent"], receipt["effort"], receipt["model"]) == expected
    flow.call("orca", "dispatch", "csv", "parser", "p-1", "--run", "run_1", "--yes")
    assert (orca.workers[0]["agent"], orca.workers[0]["model"]) == ("claude", "claude-sonnet-5-5")


def test_coordinator_effort_alone_is_accepted(started: Started) -> None:
    """Kind: new. AC-17, D-05. `coordinator_effort` without `coordinator_model` is no error: the
    coordinator takes `model` and the explicit effort."""
    config('[orca]\nrepo = "id:r1"\nmodel = "claude-sonnet-5-5"\ncoordinator_effort = "high"\n')
    receipt = start(started.flow, "csv")
    (w,) = started.orca.worktrees
    assert (w["agent"], w["model"], w["effort"]) == ("claude", "claude-sonnet-5-5", "high")
    assert receipt["effort"] == "high"


@pytest.mark.parametrize("command", ["dispatch", "start"])
def test_no_model_anywhere_is_missing_worker_model(started: Started, command: str) -> None:
    """Kind: new. AC-16, rows 9. No model anywhere: `missing_worker_model` (exit 2) for the
    dispatch and for the coordinator; nothing is launched or reserved."""
    config('[orca]\nrepo = "id:r1"\n')
    if command == "dispatch":
        error = started.flow.call(
            "orca", "dispatch", "csv", "parser", "p-1", "--run", "run_1", "--yes", code=2
        )
    else:
        error = start(started.flow, "csv", code=2)
    assert error["code"] == "invalid_usage"
    assert error["metadata"]["domain_code"] == "missing_worker_model"
    if command == "dispatch":
        assert error["message"] == (
            "Step 'parser' has no model: pass --model, or declare worker.model on its step "
            "definition or workflow node."
        )
        assert error["metadata"]["step_id"] == "parser"
        assert error["next_steps"] == [
            "Pass --model MODEL (such as claude-sonnet-5-5), declare worker.model on the step "
            "or the workflow node, or set model under [orca] in .orca-planner/config.toml."
        ]
    else:
        assert error["message"] == (
            "No coordinator model for plan 'csv': set coordinator_model or model under [orca] "
            "in .orca-planner/config.toml."
        )
        assert error["next_steps"] == [
            "Set coordinator_model or model under [orca] in .orca-planner/config.toml."
        ]
    assert started.orca.calls == [] and no_receipt(started)
    assert started.flow.call("task", "show", "csv")["steps"]["parser"]["attempts"] == []


def test_orca_start_does_not_take_agent_or_model(started: Started) -> None:
    """Kind: guard. Contract 7.1. `orca start` options are unchanged: `--agent` stays a generic
    usage error, not the dispatch `--model` message."""
    error = started.flow.call("orca", "start", "csv", "--agent", "claude", "--yes", code=2)
    assert error["code"] == "invalid_usage"
    assert "--agent" in error["message"]
    assert "replaced by --model" not in error["message"]
    assert started.orca.calls == []


def test_start_without_a_repo_is_missing_orca_repo(started: Started) -> None:
    """Kind: new. Contract 3.3 step 5. A coordinator workspace is top-level and needs a repo."""
    config('[orca]\nmodel = "claude-sonnet-5-5"\n')
    error = start(started.flow, "csv", code=2)
    assert error["code"] == "invalid_usage"
    assert error["metadata"]["domain_code"] == "missing_orca_repo"
    assert started.orca.calls == [] and no_receipt(started)


def test_old_receipt_loads_and_new_receipt_has_agent_and_model(
    started: Started, capsys: pytest.CaptureFixture[str]
) -> None:
    """Kind: new. AC-18, FR-11. A receipt written before `model` loads unchanged, with no Orca
    call; a new receipt carries the derived agent and the model. (The legacy-load half is guard
    behaviour; the new-receipt half fails today.)"""
    legacy = {
        "plan_id": "csv",
        "name": "plan-csv",
        "worktree": "wt_old",
        "terminal": "term_old",
        "store": str(Path(started.flow.db).resolve()),
        "project": str(started.project),
        "backend": started.backend,
        "agent": "claude",
        "effort": None,
        "model": None,
        "repo": "id:r1",
        "launched": True,
        "template": "coordinator_prompt@2",
        "created_at": "2026-12-01T00:00:00+00:00",
    }
    assert list(legacy) == RECEIPT_FIELDS
    started.workspaces.mkdir(parents=True, exist_ok=True)
    document = started.workspaces / "plan-csv.json"
    document.write_text(json.dumps(legacy, indent=2) + "\n")

    assert start(started.flow, "csv") == legacy
    assert started.orca.calls == []
    capsys.readouterr()
    assert run(["--store", started.flow.db, "orca", "start", "csv", "--yes"]) == 0
    assert "  agent: claude" in capsys.readouterr().out.splitlines()

    document.unlink()
    new = start(started.flow, "csv")
    assert list(new) == RECEIPT_FIELDS
    assert (new["agent"], new["model"]) == ("claude", "claude-sonnet-5-5")
    assert json.loads(document.read_text()) == new
