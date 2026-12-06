"""P5: Orca dispatch, coordinator restart, and reconciliation against a fake Orca CLI."""

import json
import stat
import sys
from pathlib import Path
from typing import Any

import pytest
from test_workflow import Workflow, finish

FAKE_ORCA = """\
import json, os, sys
from pathlib import Path

state_path = Path(os.environ["FAKE_ORCA_STATE"])
state = json.loads(state_path.read_text()) if state_path.exists() else {"workers": [], "specs": []}
args = sys.argv[2:]
verb = args[0]
opts = dict(zip(args[1::1], args[2::1]))


def reply(result):
    print(json.dumps({"ok": True, "result": result}))


if verb == "worker-start":
    spec = sys.stdin.read()
    n = len(state["workers"]) + 1
    worker = {
        "taskId": f"task_{n}",
        "dispatchId": f"ctx_{n}",
        "workspace": f"repo::/worktrees/{opts['--name']}",
        "title": opts["--task-title"],
        "run": opts["--run"],
        "agent": opts["--agent"],
        "base": opts.get("--base-branch"),
    }
    state["workers"].append(worker)
    state["specs"].append(spec)
    state_path.write_text(json.dumps(state))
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
    w.call("plan", "create", "csv", w.file("request", "Add CSV import"), "--yes")
    w.call("plan", "specify", "csv", w.file("spec", "Parse records"), "--yes")
    w.seal()
    return w


def dispatch(flow: Workflow, task: str, assignment: str, *extra: str, code: int = 0) -> Any:
    return flow.call(
        "orca", "dispatch", "csv", task, assignment,
        "--run", "run_1", "--repo", "path:/repo", "--agent", "codex", *extra, "--yes",
        code=code,
    )  # fmt: skip


def attempt(flow: Workflow, task: str) -> dict[str, Any]:
    attempts: list[dict[str, Any]] = flow.call("plan", "show", "csv")["tasks"][task]["attempts"]
    return attempts[-1]


def test_dispatch_roots_survive_restart_without_duplicate_workers(
    flow: Workflow, orca: Orca
) -> None:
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
    orca.lose_receipts()
    dispatch(flow, "parser", "p-1", code=1)
    orca.lose_receipts(False)
    assert dispatch(flow, "parser", "p-1")["outcome"] == "saved"
    assert len(orca.workers) == 1
    assert attempt(flow, "parser")["dispatch"]["dispatch_id"] == "ctx_1"


def test_launch_that_never_reached_orca_cannot_be_reconciled(
    flow: Workflow, orca: Orca, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ORCA_CLI_COMMAND", str(flow.path / "missing-orca"))
    assert dispatch(flow, "parser", "p-1", code=1)["code"] == "orca_unavailable"
    monkeypatch.setenv("ORCA_CLI_COMMAND", str(flow.path / "fake-orca"))
    error = flow.call("orca", "reconcile", "csv", "parser", "p-1", "--yes", code=1)
    assert error["code"] == "orca_unavailable"
    assert orca.workers == []


def test_conflicting_placement_for_one_assignment_is_refused(flow: Workflow, orca: Orca) -> None:
    dispatch(flow, "parser", "p-1")
    error = flow.call(
        "orca", "dispatch", "csv", "parser", "p-1",
        "--run", "run_1", "--repo", "path:/repo", "--agent", "claude", "--yes",
        code=1,
    )  # fmt: skip
    assert error["code"] == "workflow_gate"
    assert len(orca.workers) == 1


def test_failed_worker_is_retried_under_a_new_assignment(flow: Workflow, orca: Orca) -> None:
    dispatch(flow, "parser", "p-1")
    flow.call("task", "fail", "csv", "parser", "p-1", "worker crashed", "--yes")
    flow.call("task", "retry", "csv", "parser", "p-1", "--yes")
    assert dispatch(flow, "parser", "p-2")["outcome"] == "saved"
    assert len(orca.workers) == 2
    assert orca.workers[0]["title"] != orca.workers[1]["title"]


def test_join_dispatches_only_after_both_results_are_recorded(flow: Workflow, orca: Orca) -> None:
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
