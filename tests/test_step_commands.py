"""Worker verbs live under `step`; template authoring moves to `step-definition` (D-005, AC3).

Hand-authored steps use `step put` and `task seal`; briefs use `task_id` and `step` keys.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from rename_support import call, compile_service
from rename_support import isolated as isolated  # noqa: F401  (fixture)


def _put(capsys: pytest.CaptureFixture[str], step: str, *requires: str) -> Any:
    spec = {
        "id": step,
        "objective": f"Implement {step}",
        "instructions": "Follow the spec",
        "inputs": ["request"],
        "constraints": ["Python"],
        "outputs": [f"{step}.py"],
        "criteria": ["passes smoke test"],
        "requires": list(requires),
    }
    Path(f"{step}.json").write_text(json.dumps(spec))
    return call(capsys, "step", "put", "csv", f"{step}.json", "--yes")


def test_hand_authored_task_runs_through_put_seal_claim_complete(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. AC3, contract 3. `step put`, `task seal`, `step claim`, `step complete` on a task."""
    Path("request.md").write_text("Add CSV import")
    call(capsys, "plan", "create", "csv", "request.md", "--hitl", "--yes")
    _put(capsys, "parser")
    _put(capsys, "import", "parser")
    sealed = call(capsys, "task", "seal", "csv", "--yes")
    assert sealed["ready"] == ["parser"]
    call(capsys, "step", "claim", "csv", "parser", "one", "--worker", "w", "--yes")
    Path("evidence.json").write_text(
        json.dumps(
            {"outputs": {"parser.py": "a/parser.py"}, "criteria": {"passes smoke test": "ok"}}
        )
    )
    done = call(capsys, "step", "complete", "csv", "parser", "one", "evidence.json", "--yes")
    assert done["ready"] == ["import"]
    shown = call(capsys, "task", "show", "csv")
    assert set(shown["steps"]) == {"parser", "import"}
    assert "tasks" not in shown


def test_step_brief_uses_task_id_step_and_spec_keys(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. Contract 1.G. Brief keys: `plan_id` -> `task_id`, `task` -> `step`."""
    compile_service(capsys)
    brief = call(capsys, "step", "brief", "api", "contract")
    assert brief["task_id"] == "api"
    assert brief["step"]["id"] == "contract"
    assert "plan_id" not in brief and "task" not in brief


def test_task_show_uses_spec_and_step_definition_keys(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. Contract 1.G. `definition` -> `spec`, workflow ref `step` -> `step_definition`."""
    compile_service(capsys)
    entry = call(capsys, "task", "show", "api")["steps"]["contract"]
    assert "definition" not in entry
    assert entry["spec"]["step_definition"] == "pcontract@1"
    assert "step" not in entry["spec"]


def test_task_events_are_listed_by_task_id(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. Contract 1.G. `task events TASK_ID` lists `step_added` and no `task_added`."""
    compile_service(capsys)
    events = call(capsys, "task", "events", "api")
    assert "step_added" in json.dumps(events)
    assert "task_added" not in json.dumps(events)


def test_step_definition_group_lists_authored_definitions(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D-005. The old `step` authoring group is now `step-definition`."""
    listed = call(capsys, "step-definition", "list")
    assert "pcontract" in json.dumps(listed)
    assert call(capsys, "step-definition", "show", "pcontract@1")["step"]["id"] == "pcontract"


def test_decision_and_diagram_commands_take_a_task_id(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. Contract 3. `decision resolve`/`brief` and `diagram compile` name TASK_ID."""
    from orca_planner.interfaces.cli.app import run

    for argv in (["decision", "resolve"], ["decision", "brief"], ["diagram", "compile"]):
        assert run([*argv, "--help"]) == 0
        assert "task_id" in capsys.readouterr().out.lower(), argv
