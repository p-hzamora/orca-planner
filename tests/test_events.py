"""The append-only transition log (`events.jsonl` or the events table)."""

import json
from pathlib import Path
from typing import Any

import pytest
from conftest import install_feature_tdd

from orca_planner.interfaces.cli.app import run


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    install_feature_tdd()
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    Path("request.md").write_text("Add CSV import.")


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def log(capsys: pytest.CaptureFixture[str]) -> list[tuple[str, str | None, dict[str, str]]]:
    events = call(capsys, "plan", "events", "csv")["events"]
    return [(e["kind"], e["node"], e["detail"]) for e in events]


def finish(capsys: pytest.CaptureFixture[str], key: str, attempt: str) -> Any:
    task = call(capsys, "plan", "show", "csv")["tasks"][key]["definition"]
    call(capsys, "task", "claim", "csv", key, attempt, "--worker", "w", "--yes")
    evidence = {
        "outputs": dict.fromkeys(task["outputs"], "artifacts/x"),
        "criteria": dict.fromkeys(task["criteria"], "logs/x"),
    }
    Path("evidence.json").write_text(json.dumps(evidence))
    return call(capsys, "task", "complete", "csv", key, attempt, "evidence.json", "--yes")


def test_every_transition_is_logged_once(capsys: pytest.CaptureFixture[str]) -> None:
    call(capsys, "plan", "create", "csv", "request.md", "--workflow", "feature-tdd",
         "--no-hitl", "--param", "merge_request=false", "--yes")  # fmt: skip
    created = log(capsys)
    assert created[0] == (
        "created",
        None,
        {"hitl": "false", "workflow": "feature-tdd@1", "param.merge_request": "false"},
    )
    assert created[-3:] == [
        ("sealed", None, {"tasks": "13"}),
        ("skipped", "mr", {}),
        ("decided", "deliver", {"resolution": "direct", "by": "rule"}),
    ]
    call(capsys, "task", "claim", "csv", "intake", "a1", "--worker", "w", "--yes")
    call(capsys, "task", "claim", "csv", "intake", "a1", "--worker", "w", "--yes")
    call(capsys, "task", "fail", "csv", "intake", "a1", "boom", "--yes")
    call(capsys, "task", "retry", "csv", "intake", "a1", "--yes")
    finish(capsys, "intake", "a2")
    assert log(capsys)[len(created) :] == [
        ("claimed", "intake", {"assignment": "a1", "worker": "w"}),
        ("failed", "intake", {"assignment": "a1", "reason": "boom"}),
        ("retried", "intake", {"generation": "2"}),
        ("claimed", "intake", {"assignment": "a2", "worker": "w"}),
        ("completed", "intake", {"assignment": "a2"}),
    ]
    for key in ("specify", "design", "plan", "contract", "tests", "impl", "integrate"):
        finish(capsys, key, f"{key}-1")
    before = len(log(capsys))
    finish(capsys, "verify", "v1")
    assert log(capsys)[before:] == [
        ("claimed", "verify", {"assignment": "v1", "worker": "w"}),
        ("completed", "verify", {"assignment": "v1"}),
        ("approved", "approve", {"resolution": "approved", "by": "evidence"}),
    ]


def test_splits_and_human_decisions_are_logged(capsys: pytest.CaptureFixture[str]) -> None:
    call(capsys, "plan", "create", "csv", "request.md", "--hitl", "--yes")
    harness = (
        "version: 1\ndiagram: |\n  flowchart TD\n    a[A] --> ok((Approve))\ntasks:\n"
        '  a: {"objective": "Do a", "instructions": "i", "inputs": [], "constraints": [], '
        '"outputs": ["x", "y"], "criteria": ["c"]}\n'
    )
    Path("h.yaml").write_text(harness)
    call(capsys, "diagram", "compile", "csv", "h.yaml", "--yes")
    children = [
        {"id": f"a{n}", "objective": "o", "instructions": "i", "inputs": [], "constraints": [],
         "outputs": [out], "criteria": ["c"]}
        for n, out in ((1, "x"), (2, "y"))
    ]  # fmt: skip
    Path("split.json").write_text(json.dumps(children))
    call(capsys, "task", "split", "csv", "a", "split.json", "--reason", "two parts", "--yes")
    finish(capsys, "a1", "t1")
    finish(capsys, "a2", "t2")
    call(capsys, "decision", "resolve", "csv", "ok", "approved", "--yes")
    entries = log(capsys)
    assert ("split", "a", {"children": "a1, a2", "reason": "two parts"}) in entries
    assert entries[-1] == ("approved", "ok", {"resolution": "approved", "by": "person"})
    assert not [e for e in entries if e[0] == "task_added" and e[1] in {"a1", "a2"}]


def test_memory_warnings_are_logged(capsys: pytest.CaptureFixture[str]) -> None:
    Path(".orca-planner").mkdir()
    Path(".orca-planner/config.toml").write_text(
        '[memory]\nadapter = "command"\nremember = "false"\n'
    )
    call(capsys, "plan", "create", "csv", "request.md", "--workflow", "feature-tdd",
         "--no-hitl", "--yes")  # fmt: skip
    for key in ("intake", "specify", "design", "plan", "contract", "tests", "impl",
                "integrate", "verify", "docs"):  # fmt: skip
        finish(capsys, key, f"{key}-1")
    Path("conclusion.md").write_text(
        "## Decisions\n- a\n## Gotchas\n- b\n## Do differently\n- c\n## Evidence\n- d\n"
    )
    task = call(capsys, "plan", "show", "csv")["tasks"]["conclude"]["definition"]
    call(capsys, "task", "claim", "csv", "conclude", "c1", "--worker", "w", "--yes")
    evidence = {
        "outputs": {"conclusion": "conclusion.md"},
        "criteria": dict.fromkeys(task["criteria"], "logs/x"),
    }
    Path("evidence.json").write_text(json.dumps(evidence))
    call(capsys, "task", "complete", "csv", "conclude", "c1", "evidence.json", "--yes")
    kind, _, detail = log(capsys)[-1]
    assert kind == "warning" and detail["message"].startswith("The conclusion was not remembered")


def test_unknown_plan_has_no_log(capsys: pytest.CaptureFixture[str]) -> None:
    call(capsys, "plan", "create", "csv", "request.md", "--hitl", "--yes")
    assert call(capsys, "plan", "events", "nope", code=1)["code"] == "unknown_plan"
    assert run(["plan", "events", "csv"]) == 0
    assert capsys.readouterr().out.startswith("Events of plan csv\n")
