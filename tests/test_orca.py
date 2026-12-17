"""P5: Orca dispatch, coordinator restart, and reconciliation against a fake Orca CLI."""

import json
import sqlite3
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_workflow import Workflow, finish

FAKE_ORCA = """\
import json, os, sys
from pathlib import Path

state_path = Path(os.environ["FAKE_ORCA_STATE"])
state = json.loads(state_path.read_text()) if state_path.exists() else {}
for key in ("workers", "specs", "worktrees", "calls"):
    state.setdefault(key, [])
args = sys.argv[2:]
area = sys.argv[1]
verb = args[0]
opts = dict(zip(args[1::1], args[2::1]))


def reply(result):
    print(json.dumps({"ok": True, "result": result}))


def save():
    state_path.write_text(json.dumps(state))


if os.environ.get("FAKE_ORCA_FAIL"):
    sys.exit(1)
state["calls"].append(f"{area} {verb}")
save()

if area == "worktree" and verb == "show":
    name = opts["--worktree"].removeprefix("name:")
    row = next((w for w in state["worktrees"] if w["name"] == name), None)
    if os.environ.get("FAKE_ORCA_SHOW_ERROR"):
        print(json.dumps({"ok": False, "error": {"code": "internal_error"}}))
        sys.exit(1)
    if row is None:
        print(json.dumps({"ok": False, "error": {"code": "worktree_not_found"}}))
        sys.exit(1)
    reply({"worktree": {k: row[k] for k in ("id", "name", "path")}})
elif area == "worktree" and verb == "create":
    name = opts["--name"]
    if any(w["name"] == name for w in state["worktrees"]):
        print(json.dumps({"ok": False, "error": {"code": "already_exists"}}))
        sys.exit(1)
    n = len(state["worktrees"]) + 1
    row = {
        "id": f"wt_{n}",
        "name": name,
        "path": f"/worktrees/{name}",
        "repo": opts.get("--repo"),
        "base": opts.get("--base-branch"),
        "agent": opts.get("--agent"),
        "effort": opts.get("--effort"),
        "model": opts.get("--model"),
        "prompt": opts.get("--prompt"),
        "no_parent": "--no-parent" in args,
    }
    state["worktrees"].append(row)
    save()
    if os.environ.get("FAKE_ORCA_LOSE_RECEIPT"):
        sys.exit(1)
    reply({
        "worktree": {k: row[k] for k in ("id", "name", "path")},
        "terminal": {"handle": f"term_{n}"},
    })
elif verb == "worker-start":
    spec = sys.stdin.read()
    n = len(state["workers"]) + 1
    worker = {
        "taskId": f"task_{n}",
        "dispatchId": f"ctx_{n}",
        "workspace": f"repo::/worktrees/{opts.get('--name', 'current')}",
        "title": opts["--task-title"],
        "run": opts["--run"],
        "agent": opts["--agent"],
        "base": opts.get("--base-branch"),
        "worktree": opts.get("--worktree"),
        "repo": opts.get("--repo"),
        "name": opts.get("--name"),
        "effort": opts.get("--effort"),
        "model": opts.get("--model"),
    }
    state["workers"].append(worker)
    state["specs"].append(spec)
    save()
    if os.environ.get("FAKE_ORCA_LOSE_RECEIPT"):
        sys.exit(1)
    reply({k: worker[k] for k in ("taskId", "dispatchId", "workspace")})
elif verb == "task-list":
    run = opts["--run"]
    reply({"tasks": [
        {"id": w["taskId"], "task_title": w["title"]} for w in state["workers"] if w["run"] == run
    ]})
elif verb == "worker-list":
    run = opts["--run"]
    rows = [w for w in state["workers"] if w["run"] == run]
    start = int(opts.get("--cursor", 0))
    page = rows[start:start + 1]
    more = start + 1 < len(rows)
    reply({"workers": page, **({"nextCursor": str(start + 1)} if more else {})})
else:
    sys.exit(2)
"""


class Orca:
    def __init__(self, path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.state = path / "orca.json"
        self.monkeypatch = monkeypatch
        script = path / "fake-orca"
        script.write_text(f"#!{sys.executable}\n{FAKE_ORCA}")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        monkeypatch.setenv("ORCA_CLI_COMMAND", str(script))
        monkeypatch.setenv("FAKE_ORCA_STATE", str(self.state))
        monkeypatch.delenv("FAKE_ORCA_LOSE_RECEIPT", raising=False)
        monkeypatch.delenv("FAKE_ORCA_FAIL", raising=False)
        monkeypatch.delenv("FAKE_ORCA_SHOW_ERROR", raising=False)

    def fail(self, on: bool = True) -> None:
        """Orca is down: the fake exits 1 before it records anything."""
        self._switch("FAKE_ORCA_FAIL", on)

    def show_error(self, on: bool = True) -> None:
        """`worktree show` fails with an error that is not "not found"."""
        self._switch("FAKE_ORCA_SHOW_ERROR", on)

    def _switch(self, name: str, on: bool) -> None:
        if on:
            self.monkeypatch.setenv(name, "1")
        else:
            self.monkeypatch.delenv(name)

    def seed_worktree(self, name: str, worktree_id: str = "wt_seed") -> None:
        """A worktree that already exists in Orca, as after a start that died before saving."""
        state = self._read()
        state["worktrees"].append(
            {"id": worktree_id, "name": name, "path": f"/worktrees/{name}", "repo": None,
             "base": None, "agent": None, "effort": None, "model": None, "prompt": None,
             "no_parent": True}
        )  # fmt: skip
        self.state.write_text(json.dumps(state))

    def _read(self) -> dict[str, Any]:
        empty: dict[str, Any] = {"workers": [], "specs": [], "worktrees": [], "calls": []}
        return json.loads(self.state.read_text()) if self.state.exists() else empty

    @property
    def calls(self) -> list[str]:
        """Every Orca invocation as `<area> <verb>`, in order."""
        return list(self._read()["calls"])

    @property
    def creates(self) -> list[str]:
        return [c for c in self.calls if c == "worktree create"]

    @property
    def worktrees(self) -> list[dict[str, Any]]:
        return list(self._read()["worktrees"])

    def lose_receipts(self, lose: bool = True) -> None:
        if lose:
            self.monkeypatch.setenv("FAKE_ORCA_LOSE_RECEIPT", "1")
        else:
            self.monkeypatch.delenv("FAKE_ORCA_LOSE_RECEIPT")

    @property
    def workers(self) -> list[dict[str, Any]]:
        return json.loads(self.state.read_text())["workers"] if self.state.exists() else []

    @property
    def specs(self) -> list[str]:
        return json.loads(self.state.read_text())["specs"] if self.state.exists() else []


@pytest.fixture
def orca(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Orca:
    return Orca(tmp_path, monkeypatch)


@pytest.fixture
def flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Workflow:
    w = Workflow(tmp_path, capsys)
    w.call("plan", "create", "csv", w.file("request", "Add CSV import"), "--hitl", "--yes")
    w.seal()
    return w


def config(text: str) -> None:
    """Write the project config in the current directory."""
    path = Path(".orca-planner/config.toml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Run in an empty project folder: no `.orca-planner/config.toml` until a test writes one."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("ORCA_PLANNER_PROJECT", raising=False)
    return tmp_path


def dispatch_bare(flow: Workflow, *extra: str, code: int = 0, task: str = "parser") -> Any:
    """Dispatch without `--repo`: the placement comes from the flag or the config."""
    return flow.call(
        "orca", "dispatch", "csv", task, "p-1", "--run", "run_1", "--model", "gpt-6-luna", *extra,
        "--yes", code=code,
    )  # fmt: skip


def dispatch(flow: Workflow, task: str, assignment: str, *extra: str, code: int = 0) -> Any:
    return flow.call(
        "orca", "dispatch", "csv", task, assignment,
        "--run", "run_1", "--repo", "path:/repo", "--model", "gpt-6-luna", *extra, "--yes",
        code=code,
    )  # fmt: skip


def dispatch_model(
    flow: Workflow, model: str, *extra: str, assignment: str = "p-1", code: int = 0
) -> Any:
    """Dispatch `parser` with an explicit `--model`."""
    return flow.call(
        "orca", "dispatch", "csv", "parser", assignment,
        "--run", "run_1", "--repo", "path:/repo", "--model", model, *extra, "--yes",
        code=code,
    )  # fmt: skip


def edit_plan(flow: Workflow, backend: str, mutate: Callable[[dict[str, Any]], None]) -> None:
    """Rewrite task `csv` on disk through its JSON document, on either backend (test side only)."""
    if backend == "file":
        path = Path(flow.db) / "tasks" / "csv" / "task.json"
        document = json.loads(path.read_text())
        mutate(document)
        path.write_text(json.dumps(document, indent=2) + "\n")
        return
    with sqlite3.connect(flow.db) as conn:
        (text,) = conn.execute("SELECT document FROM tasks WHERE id = 'csv'").fetchone()
        document = json.loads(text)
        mutate(document)
        conn.execute("UPDATE tasks SET document = ? WHERE id = 'csv'", (json.dumps(document),))


def forget_dispatch_models(flow: Workflow, backend: str) -> None:
    """Make every saved dispatch look like one written before `model` existed."""
    seen: list[dict[str, Any]] = []

    def strip(document: dict[str, Any]) -> None:
        for task in document["steps"].values():
            for saved in task.get("attempts", []):
                if saved.get("dispatch"):
                    saved["dispatch"].pop("model", None)
                    seen.append(saved["dispatch"])

    edit_plan(flow, backend, strip)
    assert seen, "no dispatch record to strip"


def attempt(flow: Workflow, task: str) -> dict[str, Any]:
    attempts: list[dict[str, Any]] = flow.call("task", "show", "csv")["steps"][task]["attempts"]
    return attempts[-1]


def test_dispatch_roots_survive_restart_without_duplicate_workers(
    flow: Workflow, orca: Orca
) -> None:
    """Kind: new (was guard). Dispatching through `--model` survives a restart without a repeat."""
    for task in ("parser", "fixtures"):
        assert dispatch(flow, task, task + "-1", "--base", "main")["outcome"] == "saved"
    assert [w["title"] for w in orca.workers] == [
        attempt(flow, t)["dispatch"]["marker"] for t in ("parser", "fixtures")
    ]
    assert {w["base"] for w in orca.workers} == {"main"}
    placement = attempt(flow, "parser")["dispatch"]
    assert (placement["dispatch_id"], placement["remote_task"]) == ("ctx_1", "task_1")
    assert '"id": "parser"' in orca.specs[0]

    # Each CLI call is a fresh coordinator: repeating the dispatch recovers, not relaunches.
    for task in ("parser", "fixtures"):
        assert dispatch(flow, task, task + "-1", "--base", "main")["outcome"] == "unchanged"
    assert len(orca.workers) == 2
    assert dispatch(flow, "import", "import-1", code=1)["code"] == "workflow_gate"
    assert len(orca.workers) == 2


def test_lost_receipt_is_reconciled_without_a_second_worker(flow: Workflow, orca: Orca) -> None:
    """Kind: new (was guard). A lost receipt is reconciled; the dispatch is made through `--model`."""
    orca.lose_receipts()
    error = dispatch(flow, "parser", "p-1", code=1)
    assert error["code"] == "orca_unavailable"
    assert len(orca.workers) == 1
    saved = attempt(flow, "parser")["dispatch"]
    assert saved["marker"] == orca.workers[0]["title"]
    assert saved["dispatch_id"] is None

    orca.lose_receipts(False)
    assert flow.call("orca", "reconcile", "csv", "parser", "p-1", "--yes")["outcome"] == "saved"
    assert attempt(flow, "parser")["dispatch"]["dispatch_id"] == "ctx_1"
    assert dispatch(flow, "parser", "p-1")["outcome"] == "unchanged"
    assert len(orca.workers) == 1


def test_retried_dispatch_after_lost_receipt_locates_existing_worker(
    flow: Workflow, orca: Orca
) -> None:
    """Kind: new (was guard). A retry after a lost receipt finds the worker; flag is `--model`."""
    orca.lose_receipts()
    dispatch(flow, "parser", "p-1", code=1)
    orca.lose_receipts(False)
    assert dispatch(flow, "parser", "p-1")["outcome"] == "saved"
    assert len(orca.workers) == 1
    assert attempt(flow, "parser")["dispatch"]["dispatch_id"] == "ctx_1"


def test_launch_that_never_reached_orca_cannot_be_reconciled(
    flow: Workflow, orca: Orca, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new (was guard). A launch that never reached Orca stays unreconcilable."""
    monkeypatch.setenv("ORCA_CLI_COMMAND", str(flow.path / "missing-orca"))
    assert dispatch(flow, "parser", "p-1", code=1)["code"] == "orca_unavailable"
    monkeypatch.setenv("ORCA_CLI_COMMAND", str(flow.path / "fake-orca"))
    error = flow.call("orca", "reconcile", "csv", "parser", "p-1", "--yes", code=1)
    assert error["code"] == "orca_unavailable"
    assert orca.workers == []


def test_conflicting_placement_for_one_assignment_is_refused(flow: Workflow, orca: Orca) -> None:
    """Kind: new (was guard). Another agent family for one assignment (codex then claude) is refused."""
    dispatch(flow, "parser", "p-1")
    error = dispatch_model(flow, "claude-sonnet-5-5", code=1)
    assert error["code"] == "workflow_gate"
    assert len(orca.workers) == 1


def test_failed_worker_is_retried_under_a_new_assignment(flow: Workflow, orca: Orca) -> None:
    """Kind: new (was guard). A failed worker is retried under a new assignment."""
    dispatch(flow, "parser", "p-1")
    flow.call("step", "fail", "csv", "parser", "p-1", "worker crashed", "--yes")
    flow.call("step", "retry", "csv", "parser", "p-1", "--yes")
    assert dispatch(flow, "parser", "p-2")["outcome"] == "saved"
    assert len(orca.workers) == 2
    assert orca.workers[0]["title"] != orca.workers[1]["title"]


def test_join_dispatches_only_after_both_results_are_recorded(flow: Workflow, orca: Orca) -> None:
    """Kind: new (was guard). A join dispatches only after both upstream results are recorded."""
    dispatch(flow, "parser", "p-1")
    dispatch(flow, "fixtures", "f-1")
    finish(flow, "parser", "p-1")
    assert dispatch(flow, "import", "i-1", code=1)["code"] == "workflow_gate"
    finish(flow, "fixtures", "f-1")
    dispatch(flow, "import", "i-1")
    assert len(orca.workers) == 3
    brief = json.loads(orca.specs[-1].split("\n", 1)[1])
    assert brief["upstream_outputs"] == {
        key: {key + ".py": f"artifact/{key}.py"} for key in ("fixtures", "parser")
    }


# ----------------------------------------------------------------- plan-workspace: placement


def test_default_placement_starts_worker_as_child(
    flow: Workflow, orca: Orca, project: Path
) -> None:
    """Kind: new. TC1, AC1. No config, no flag, no repo: the worker opens as a child."""
    result = dispatch_bare(flow)
    assert result["outcome"] == "saved"
    (worker,) = orca.workers
    assert worker["worktree"] == "new-child"
    assert worker["repo"] is None
    assert attempt(flow, "parser")["dispatch"]["placement"] == "child"


@pytest.mark.parametrize(
    ("config_placement", "flag", "extra", "placement", "expected"),
    [
        pytest.param(
            "current", None, (), "current",
            {"worktree": "current", "repo": None, "name": None, "base": None},
            id="config-current",
        ),
        pytest.param(
            "child", "current", (), "current",
            {"worktree": "current", "repo": None, "name": None, "base": None},
            id="flag-beats-config",
        ),
        pytest.param(
            "child", "top-level", ("--repo", "path:/repo"), "top-level",
            {"worktree": "new-top-level", "repo": "path:/repo", "base": None},
            id="flag-top-level",
        ),
        pytest.param(
            None, None, ("--repo", "path:/repo"), "child",
            {"worktree": "new-child", "repo": "path:/repo", "base": None},
            id="child-passes-repo",
        ),
        pytest.param(
            "child", None, (), "child",
            {"worktree": "new-child", "repo": None, "base": None},
            id="child-without-repo-stays-in-coordinator-repo",
        ),
        pytest.param(
            None, None, ("--base", "main"), "child",
            {"worktree": "new-child", "repo": None, "base": "main"},
            id="child-passes-base",
        ),
        pytest.param(
            "current", None, ("--base", "main"), "current",
            {"worktree": "current", "repo": None, "name": None, "base": None},
            id="current-ignores-base",
        ),
    ],
)  # fmt: skip
def test_placement_maps_to_worktree_selector(
    flow: Workflow,
    orca: Orca,
    project: Path,
    config_placement: str | None,
    flag: str | None,
    extra: tuple[str, ...],
    placement: str,
    expected: dict[str, str | None],
) -> None:
    """Kind: new. TC9, AC1b. Each placement maps to one Orca selector; the flag beats the config."""
    if config_placement:
        config(f'[orca]\nplacement = "{config_placement}"\n')
    flags = ("--placement", flag) if flag else ()
    dispatch_bare(flow, *flags, *extra)
    (worker,) = orca.workers
    for key, value in expected.items():
        assert worker[key] == value, key
    dispatch = attempt(flow, "parser")["dispatch"]
    if "name" not in expected:  # a created worktree is named after the task, not the marker
        assert dispatch["name"] == worker["name"]
        assert dispatch["name"].startswith("parser-")
        assert not dispatch["name"].startswith("orca-planner-")
    assert attempt(flow, "parser")["dispatch"]["placement"] == placement


def test_top_level_without_repo_is_missing_orca_repo(
    flow: Workflow, orca: Orca, project: Path
) -> None:
    """Kind: new. TC9, AC1b. Only `top-level` needs a repo; without one nothing is claimed."""
    error = dispatch_bare(flow, "--placement", "top-level", code=2)
    assert error["code"] == "invalid_usage"
    assert error.get("metadata", {}).get("domain_code") == "missing_orca_repo"
    assert orca.calls == []
    assert flow.call("task", "show", "csv")["steps"]["parser"]["attempts"] == []


@pytest.mark.parametrize("source", ["config", "flag"])
def test_invalid_placement_is_invalid_settings(
    flow: Workflow, orca: Orca, project: Path, source: str
) -> None:
    """Kind: new. TC2, AC2. A bad placement is `invalid_settings` (exit 2); nothing is claimed."""
    extra: tuple[str, ...] = ()
    if source == "config":
        config('[orca]\nplacement = "sibling"\n')
    else:
        extra = ("--placement", "sibling")
    error = dispatch_bare(flow, *extra, code=2)
    assert error["code"] == "invalid_settings"
    assert "sibling" in error["message"]
    assert orca.workers == []
    assert orca.calls == []
    Path(".orca-planner/config.toml").unlink(missing_ok=True)
    assert flow.call("task", "show", "csv")["steps"]["parser"]["attempts"] == []


def test_bad_config_placement_names_the_allowed_values_on_any_command(
    flow: Workflow, project: Path
) -> None:
    """Kind: new. Contract 5.2. A bad `[orca] placement` is `invalid_settings`, never CMN-500."""
    config('[orca]\nplacement = "sibling"\n')
    error = flow.call("task", "list", code=2)
    assert error["code"] == "invalid_settings"
    assert "child, current, top-level" in error["message"]
    assert "got 'sibling'" in error["message"]


def test_redispatch_with_the_default_placement_is_unchanged(
    flow: Workflow, orca: Orca, project: Path
) -> None:
    """Kind: new. AC1. Repeating a child dispatch recovers the worker; it does not start another."""
    assert dispatch_bare(flow)["outcome"] == "saved"
    assert dispatch_bare(flow)["outcome"] == "unchanged"
    assert len(orca.workers) == 1


def test_a_different_placement_for_one_assignment_is_refused_with_a_retry_hint(
    flow: Workflow, orca: Orca, project: Path
) -> None:
    """Kind: new. Contract 2 and 6. Placement is part of the assignment's identity."""
    dispatch_bare(flow)
    error = dispatch_bare(flow, "--placement", "current", code=1)
    assert error["code"] == "workflow_gate"
    assert "different placement" in error["message"]
    assert any("--placement top-level" in step for step in error["next_steps"])
    assert len(orca.workers) == 1


# ------------------------------------------------------------------- dispatch-model-flag


def test_dispatch_passes_agent_and_model_to_worker_start(flow: Workflow, orca: Orca) -> None:
    """Kind: new. AC-01. The fake records the parsed `--agent` and `--model` of the worker-start."""
    dispatch_model(flow, "claude-sonnet-5-5", "--effort", "medium")
    (worker,) = orca.workers
    assert (worker["agent"], worker["model"], worker["effort"]) == (
        "claude",
        "claude-sonnet-5-5",
        "medium",
    )
    saved = attempt(flow, "parser")["dispatch"]
    assert (saved["agent"], saved["model"]) == ("claude", "claude-sonnet-5-5")


@pytest.mark.parametrize(
    "form",
    [
        pytest.param(["--agent", "claude"], id="separate"),
        pytest.param(["--agent=claude"], id="joined"),
    ],
)
def test_agent_flag_is_replaced_by_model(
    flow: Workflow, orca: Orca, project: Path, form: list[str]
) -> None:
    """Kind: new. AC-02, D-11. `--agent` is a usage error that names `--model`; nothing runs."""
    error = flow.call(
        "orca", "dispatch", "csv", "parser", "p-1", "--run", "run_1", *form, "--yes", code=2
    )
    assert error["code"] == "invalid_usage"
    assert error["message"] == (
        "--agent was replaced by --model: pass --model MODEL (such as claude-sonnet-5-5); "
        "orca-planner derives the agent."
    )
    assert any("--model" in step for step in error["next_steps"])
    assert orca.calls == []
    assert flow.call("task", "show", "csv")["steps"]["parser"]["attempts"] == []


@pytest.mark.parametrize(
    ("model", "message"),
    [
        pytest.param(
            "foo-1",
            "Unknown worker model 'foo-1': orca-planner derives the Orca agent from the model "
            "id prefix.",
            id="unknown",
        ),
        pytest.param(
            "opus",
            "Unknown worker model 'opus': orca-planner derives the Orca agent from the model "
            "id prefix.",
            id="bare-alias",
        ),
        pytest.param(
            "",
            "Unknown worker model '': orca-planner derives the Orca agent from the model id "
            "prefix.",
            id="blank",
        ),
        pytest.param("   ", None, id="whitespace"),
    ],
)
def test_unknown_model_is_refused_before_anything_is_reserved(
    flow: Workflow, orca: Orca, project: Path, model: str, message: str | None
) -> None:
    """Kind: new. AC-13, rows 12 and 13. A bad `--model` is `unknown_worker_model`, never Missing."""
    error = flow.call(
        "orca", "dispatch", "csv", "parser", "p-1", "--run", "run_1", "--model", model, "--yes",
        code=2,
    )  # fmt: skip
    assert error["code"] == "invalid_usage"
    metadata = error.get("metadata", {})
    assert metadata.get("domain_code") == "unknown_worker_model"
    assert metadata.get("prefixes") == ["claude-", "gpt-", "codex-"]
    if message is None:
        assert error["message"].startswith("Unknown worker model")
    else:
        assert error["message"] == message
    assert error["next_steps"] == [
        "Use a model id starting with claude- (Claude) or gpt- / codex- (Codex), "
        "such as claude-sonnet-5-5."
    ]
    assert orca.calls == []
    assert flow.call("task", "show", "csv")["steps"]["parser"]["attempts"] == []


def test_a_model_flag_is_matched_case_sensitively(flow: Workflow, orca: Orca) -> None:
    """Kind: new. A-01. `Claude-Sonnet-5-5` has no known prefix."""
    error = dispatch_model(flow, "Claude-Sonnet-5-5", code=2)
    assert error.get("metadata", {}).get("domain_code") == "unknown_worker_model"
    assert orca.calls == []


@pytest.mark.parametrize(
    ("model", "agent"),
    [
        pytest.param("claude-opus-5-5", "claude", id="claude"),
        pytest.param("gpt-6-luna", "codex", id="gpt"),
        pytest.param("codex-mini", "codex", id="codex"),
    ],
)
def test_the_agent_is_derived_from_the_model_prefix(
    flow: Workflow, orca: Orca, model: str, agent: str
) -> None:
    """Kind: new. AC-14 end to end. The agent given to Orca follows the model id prefix."""
    dispatch_model(flow, model)
    (worker,) = orca.workers
    assert (worker["agent"], worker["model"]) == (agent, model)
    assert attempt(flow, "parser")["dispatch"]["agent"] == agent


def test_replay_with_another_model_of_the_same_agent_is_refused(flow: Workflow, orca: Orca) -> None:
    """Kind: new. T-3, contract 3.4. opus then sonnet is a `workflow_gate` and starts no worker."""
    assert dispatch_model(flow, "claude-opus-5-5")["outcome"] == "saved"
    error = dispatch_model(flow, "claude-sonnet-5-5", code=1)
    assert error["code"] == "workflow_gate"
    assert error["message"] == (
        "Assignment already exists with model 'claude-opus-5-5', not 'claude-sonnet-5-5'."
    )
    assert len(orca.workers) == 1
    assert attempt(flow, "parser")["dispatch"]["model"] == "claude-opus-5-5"


def test_replay_with_the_same_model_is_unchanged(flow: Workflow, orca: Orca) -> None:
    """Kind: new. Contract 3.4. The same model repeats as `unchanged` and starts no second worker."""
    assert dispatch_model(flow, "claude-opus-5-5")["outcome"] == "saved"
    assert dispatch_model(flow, "claude-opus-5-5")["outcome"] == "unchanged"
    assert len(orca.workers) == 1


def test_replay_of_a_record_without_a_model_is_unchanged(
    flow: Workflow, orca: Orca, backend: str
) -> None:
    """Kind: new. T-3, contract 3.4. A dispatch saved before `model` existed matches any model
    of its agent and is not rewritten."""
    dispatch_model(flow, "claude-opus-5-5")
    forget_dispatch_models(flow, backend)
    assert attempt(flow, "parser")["dispatch"]["model"] is None
    assert dispatch_model(flow, "claude-sonnet-5-5")["outcome"] == "unchanged"
    assert len(orca.workers) == 1
    assert attempt(flow, "parser")["dispatch"]["model"] is None


def test_replay_of_a_record_without_a_model_still_refuses_another_agent_family(
    flow: Workflow, orca: Orca, backend: str
) -> None:
    """Kind: new. Contract 3.4. Saved agent `claude` without a model; asking for `gpt-*` is a
    `workflow_gate` from the claim."""
    dispatch_model(flow, "claude-opus-5-5")
    forget_dispatch_models(flow, backend)
    error = dispatch_model(flow, "gpt-6-luna", code=1)
    assert error["code"] == "workflow_gate"
    assert len(orca.workers) == 1


def test_a_different_agent_family_for_one_assignment_is_refused(flow: Workflow, orca: Orca) -> None:
    """Kind: new. Contract 3.4. claude then gpt is `workflow_gate`; the model message is for
    one agent family only."""
    dispatch_model(flow, "claude-opus-5-5")
    error = dispatch_model(flow, "gpt-6-luna", code=1)
    assert error["code"] == "workflow_gate"
    assert "with model" not in error["message"]
    assert len(orca.workers) == 1
