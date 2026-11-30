import json
from pathlib import Path
from typing import Any

import pytest

from plot.interfaces.cli.app import run


class Workflow:
    def __init__(self, path: Path, capture: pytest.CaptureFixture[str]) -> None:
        self.db = str(path / "plans.db")
        self.path = path
        self.capture = capture

    def call(self, *args: str, code: int = 0) -> dict[str, Any]:
        status = run(["--store", self.db, "--json", *args])
        output = self.capture.readouterr()
        assert status == code, (args, output)
        return json.loads(output.out)["result" if code == 0 else "error"]

    def file(self, name: str, content: object) -> str:
        path = self.path / name
        path.write_text(content if isinstance(content, str) else json.dumps(content))
        return str(path)

    def put(self, task: str, *deps: str, code: int = 0) -> dict[str, Any]:
        content = {
            "id": task,
            "objective": f"Implement {task}",
            "instructions": "Follow spec",
            "inputs": ["request"],
            "constraints": ["Python"],
            "outputs": [task + ".py"],
            "criteria": ["passes smoke test"],
            "requires": deps,
        }
        return self.call(
            "task", "put", "csv", self.file(task + ".json", content), "--yes", code=code
        )

    def seal(self) -> dict[str, Any]:
        self.put("parser")
        self.put("fixtures")
        self.put("import", "parser", "fixtures")
        return self.call("plan", "seal", "csv", "--yes")


@pytest.fixture
def flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Workflow:
    w = Workflow(tmp_path, capsys)
    w.call("create", "csv", w.file("request", "Add CSV import"), "--yes")
    w.call("specify", "csv", w.file("spec", "Parse records"), "--yes")
    return w


def test_seal_validate_and_resume(flow: Workflow) -> None:
    flow.put("import", "missing")
    assert "missing" in flow.call("plan", "seal", "csv", "--yes", code=1)["message"]
    flow.put("import", "parser")
    flow.put("parser", "import")
    assert "parser" in flow.call("plan", "seal", "csv", "--yes", code=1)["message"]
    result = flow.seal()
    assert result["ready"] == ["parser", "fixtures"]
    result = flow.call("show", "csv")
    assert result["tasks"]["import"]["blockers"] == ["parser", "fixtures"]
    assert flow.put("other", code=1)["code"] == "workflow_gate"


def test_requested_tests_gate_tasks(flow: Workflow) -> None:
    flow.call("create", "new", flow.file("request", "Request"), "--request-test", "empty", "--yes")
    flow.call("specify", "new", flow.file("spec", "spec"), "--yes")
    flow.put("a")
    assert (
        "1"
        in flow.call("task", "put", "new", str(flow.path / "a.json"), "--yes", code=1)["message"]
    )


def test_executor_brief_contains_full_context(flow: Workflow) -> None:
    flow.put("parser")
    assert flow.call("task", "brief", "csv", "parser", code=1)["code"] == "workflow_gate"
    flow.seal()
    brief = flow.call("task", "brief", "csv", "parser")
    assert brief["request"] == "Add CSV import"
    assert brief["specification"] == "Parse records"
    assert brief["task"]["outputs"] == ["parser.py"]
    assert brief["upstream_outputs"] == {}
    assert flow.call("task", "brief", "csv", "import", code=1)["code"] == "workflow_gate"
