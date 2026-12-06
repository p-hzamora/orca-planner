import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from orca_planner.interfaces.cli.app import run

DETAILS = {
    "objective": "Do it",
    "instructions": "Follow spec",
    "inputs": ["request"],
    "constraints": ["Python"],
    "outputs": ["out"],
    "criteria": ["smoke"],
}


def harness(diagram: str, tasks: list[str], extra: dict[str, Any] | None = None) -> str:
    body = "\n".join("  " + line for line in diagram.strip().splitlines())
    details = "".join(f"  {t}: {json.dumps(DETAILS)}\n" for t in tasks)
    for key, value in (extra or {}).items():
        details += f"  {key}: {json.dumps(value)}\n"
    return f"version: 1\ndiagram: |\n{body}\ntasks:\n{details}"


class Flow:
    def __init__(self, path: Path, capture: pytest.CaptureFixture[str]) -> None:
        self.db = str(path / "plans.db")
        self.path = path
        self.capture = capture

    def call(self, *args: str, code: int = 0) -> dict[str, Any]:
        status = run(["--store", self.db, "--json", *args])
        output = self.capture.readouterr()
        assert status == code, (args, output)
        return json.loads(output.out)["result" if code == 0 else "error"]

    def file(self, name: str, content: str) -> str:
        (self.path / name).write_text(content)
        return str(self.path / name)

    def validate(self, text: str, code: int = 0) -> dict[str, Any]:
        return self.call("diagram", "validate", self.file("h.yaml", text), code=code)

    def compile(self, text: str, code: int = 0) -> dict[str, Any]:
        return self.call("diagram", "compile", "csv", self.file("h.yaml", text), "--yes", code=code)

    def finish(self, task: str) -> None:
        self.call("task", "claim", "csv", task, "a-" + task, "--worker", "w", "--yes")
        evidence = {"outputs": {"out": "x"}, "criteria": {"smoke": "ok"}}
        self.call(
            "task", "complete", "csv", task, "a-" + task, self.file("e.json", json.dumps(evidence)),
            "--yes",
        )  # fmt: skip


@pytest.fixture
def flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Flow:
    f = Flow(tmp_path, capsys)
    f.call("plan", "create", "csv", f.file("request", "Add CSV import"), "--yes")
    f.call("plan", "specify", "csv", f.file("spec", "Parse records"), "--yes")
    return f


def messages(error: dict[str, Any]) -> str:
    return json.dumps(error["metadata"]["errors"])


def test_ac001_compile_csv_harness(flow: Flow) -> None:
    text = harness(
        "flowchart TD\n parser[P] --> import[I]\n fixtures[F] --> import",
        ["parser", "fixtures", "import"],
    )
    assert flow.validate(text)["valid"] is True
    result = flow.compile(text)
    assert result["outcome"] == "saved" and result["sealed"] is True
    assert result["ready"] == ["parser", "fixtures"]
    shown = flow.call("plan", "show", "csv")
    assert shown["tasks"]["import"]["blockers"] == ["parser", "fixtures"]
    assert shown["tasks"]["import"]["definition"]["requires"] == ["parser", "fixtures"]


def test_ac002_cycle_names_every_node(flow: Flow) -> None:
    text = harness("flowchart TD\n a[A] --> b[B]\n b --> c[C]\n c --> a\n d[D] --> a", list("abcd"))
    error = flow.validate(text, code=1)
    assert error["code"] == "invalid_diagram"
    nodes = {e["node"] for e in error["metadata"]["errors"]}
    assert nodes == {"a", "b", "c"}


def test_ac003_task_details_pairing(flow: Flow) -> None:
    text = harness("flowchart TD\n a[A] --> b[B]", ["a"], {"ghost": DETAILS})
    error = flow.validate(text, code=1)
    errors = error["metadata"]["errors"]
    assert {"b", "ghost"} <= {e["node"] for e in errors}
    assert flow.compile(text, code=1)["code"] == "invalid_diagram"
    given = harness("flowchart TD\n a[A]", [], {"a": {**DETAILS, "requires": ["x"]}})
    assert "a" in messages(flow.validate(given, code=1))


def test_ac004_branch_labels(flow: Flow) -> None:
    text = harness(
        "flowchart TD\n d{Q} -->|x| a[A]\n d -->|x| b[B]\n d --> c[C]\n e{R} -->|only| a",
        ["a", "b", "c"],
    )
    errors = flow.validate(text, code=1)["metadata"]["errors"]
    d_messages = " | ".join(e["message"] for e in errors if e["node"] == "d")
    assert "duplicate branch label 'x'" in d_messages
    assert "missing branch label" in d_messages
    assert [e for e in errors if e["node"] == "e" and "two branches" in e["message"]]


def test_ac005_decision_skips_other_branch_and_join_waits(flow: Flow) -> None:
    text = harness(
        "flowchart TD\n build[B] --> size{Large?}\n size -->|small| quick[Q] --> done[D]\n"
        " size -->|large| stream[S] --> done",
        ["build", "quick", "stream", "done"],
    )
    flow.compile(text)
    flow.finish("build")
    assert flow.call("plan", "show", "csv")["ready"] == []
    assert flow.call("decision", "resolve", "csv", "size", "bogus", "--yes", code=1)["code"] == (
        "workflow_gate"
    )
    flow.call("decision", "resolve", "csv", "size", "small", "--yes")
    shown = flow.call("plan", "show", "csv")
    assert shown["tasks"]["stream"]["status"] == "skipped"
    assert shown["ready"] == ["quick"]
    assert shown["tasks"]["done"]["blockers"] == ["quick"]
    assert flow.call("decision", "resolve", "csv", "size", "small", "--yes")["outcome"] == (
        "unchanged"
    )
    assert flow.call("decision", "resolve", "csv", "size", "large", "--yes", code=1)["code"] == (
        "workflow_gate"
    )
    flow.finish("quick")
    assert flow.call("plan", "show", "csv")["ready"] == ["done"]
    flow.finish("done")
    assert flow.call("plan", "show", "csv")["next_step"] == "review"


def test_ac006_approval_blocks_successor(flow: Flow) -> None:
    text = harness("flowchart TD\n a[A] --> ok((Approve)) --> b[B]", ["a", "b"])
    flow.compile(text)
    flow.finish("a")
    shown = flow.call("plan", "show", "csv")
    assert shown["ready"] == [] and shown["tasks"]["b"]["blockers"] == ["ok"]
    assert flow.call("decision", "resolve", "csv", "ok", "nope", "--yes", code=1)
    assert flow.call("decision", "resolve", "csv", "a", "approved", "--yes", code=1)
    flow.call("decision", "resolve", "csv", "ok", "approved", "--yes")
    assert flow.call("plan", "show", "csv")["ready"] == ["b"]


def test_ac008_resolve_waits_for_predecessors(flow: Flow) -> None:
    text = harness("flowchart TD\n a[A] --> ok((Approve)) --> b[B]", ["a", "b"])
    flow.compile(text)
    error = flow.call("decision", "resolve", "csv", "ok", "approved", "--yes", code=1)
    assert error["code"] == "workflow_gate" and "a" in error["message"]
    assert flow.call("plan", "show", "csv")["gates"]["ok"]["resolution"] is None
    flow.finish("a")
    assert flow.call("decision", "resolve", "csv", "ok", "approved", "--yes")["ready"] == ["b"]


def test_ac007_recompile(flow: Flow) -> None:
    text = harness("flowchart TD\n a[A] --> b[B]", ["a", "b"])
    assert flow.compile(text)["outcome"] == "saved"
    assert flow.compile(text)["outcome"] == "unchanged"
    changed = harness("flowchart TD\n a[A]\n b[B]", ["a", "b"])
    assert flow.compile(changed, code=1)["code"] == "workflow_gate"


@pytest.mark.parametrize(
    ("diagram", "line"),
    [("flowchart TD\n a[A] --> b[B]\n subgraph x", 5), ("graph TD\n a[A]", 3), ("", None)],
)
def test_unsupported_and_empty(flow: Flow, diagram: str, line: int | None) -> None:
    text = harness(diagram, ["a", "b"])
    error = flow.validate(text, code=1)
    assert error["code"] == "invalid_diagram"
    if line:
        assert line in [e.get("line") for e in error["metadata"]["errors"]]


def test_validate_does_not_touch_store(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    f = Flow(tmp_path, capsys)
    assert f.validate(harness("flowchart LR\n a[A] --> b[B]", ["a", "b"]))["valid"] is True
    assert not Path(f.db).exists()


def test_compile_needs_confirmation_and_plan(flow: Flow) -> None:
    path = flow.file("h.yaml", harness("flowchart TD\n a[A]", ["a"]))
    assert run(["--store", flow.db, "--json", "diagram", "compile", "csv", path]) == 2
    flow.capture.readouterr()
    assert flow.call("diagram", "compile", "nope", path, "--yes", code=1)["code"] == "unknown_plan"


def test_plan_saved_before_decisions_loads(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "old.db"
    task = {
        "id": "a", "objective": "o", "instructions": "i", "inputs": [], "constraints": [],
        "outputs": ["x"], "criteria": ["c"], "requires": [], "gui_checks": [],
    }  # fmt: skip
    document = {
        "id": "csv", "request": "r", "specification": "s", "cases": [], "sealed": True,
        "tasks": {"a": {"definition": task, "generation": 1, "attempts": []}},
    }  # fmt: skip
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE plans (id TEXT PRIMARY KEY, document TEXT)")
        conn.execute("INSERT INTO plans VALUES (?,?)", ("csv", json.dumps(document)))
    assert run(["--store", str(db), "--json", "plan", "show", "csv"]) == 0
    shown = json.loads(capsys.readouterr().out)["result"]
    assert shown["ready"] == ["a"] and shown["gates"] == {}
