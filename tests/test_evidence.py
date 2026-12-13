"""Outputs are archived with the plan, and workflow commands accept saved workflows."""

import json
import shutil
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


def test_outputs_outlive_the_worktree(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """kind: new (single-file outputs are archived flat; directory outputs keep their folder)."""
    call(capsys, "plan", "create", "csv", "request.md", "--workflow", "feature-tdd",
         "--no-hitl", "--yes")  # fmt: skip
    worktree = tmp_path / "worktree"
    (worktree / "notes").mkdir(parents=True)
    (worktree / "request.md").write_text("Add CSV import, verbatim.")
    (worktree / "notes" / "criteria.md").write_text("Empty files import 0 rows.")
    evidence = {
        "outputs": {
            "request": str(worktree / "request.md"),
            "acceptance_criteria": str(worktree / "notes"),
            "requested_cases": "none requested",
        },
        "criteria": {
            "every acceptance criterion is observable": "review",
            "every requested test case is listed": "review",
            "the paths in scope are named": "review",
        },
    }
    Path("evidence.json").write_text(json.dumps(evidence))
    call(capsys, "task", "claim", "csv", "intake", "a1", "--worker", "w", "--yes")
    args = ("task", "complete", "csv", "intake", "a1", "evidence.json", "--yes")
    done = call(capsys, *args)
    outputs = done["tasks"]["intake"]["attempts"][-1]["evidence"]["outputs"]
    # Both backends keep the archive under .orca-planner/plans/<id>/evidence/.
    archive = tmp_path / ".orca-planner/plans/csv/evidence/intake/a1"
    assert outputs["request"] == str(archive / "request.md")
    assert outputs["acceptance_criteria"] == str(archive / "acceptance_criteria/notes")
    assert outputs["requested_cases"] == "none requested"
    shutil.rmtree(worktree)
    assert call(capsys, *args)["outcome"] == "unchanged"
    brief = call(capsys, "task", "brief", "csv", "specify")
    assert brief["inputs"]["request"] == str(archive / "request.md")
    assert Path(brief["inputs"]["request"]).read_text() == "Add CSV import, verbatim."


def test_an_output_holding_the_store_is_refused(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """kind: guard. A directory that contains the store would be copied into itself without end."""
    call(capsys, "plan", "create", "csv", "request.md", "--workflow", "feature-tdd",
         "--no-hitl", "--yes")  # fmt: skip
    call(capsys, "task", "claim", "csv", "intake", "a1", "--worker", "w", "--yes")
    args = ["task", "complete", "csv", "intake", "a1", "--output", f"request={tmp_path}"]
    args += ["--output", "acceptance_criteria=none", "--output", "requested_cases=none"]
    args += ["--check", "1=review", "--check", "2=review", "--check", "3=review", "--yes"]
    error = call(capsys, *args, code=1)
    assert error["code"] == "store_error"
    assert "contains the plan store" in error["message"]
    assert not (tmp_path / ".orca-planner/plans/csv/evidence/intake").exists()


def test_saved_workflows_validate_and_filter_by_status(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert call(capsys, "workflow", "validate", "feature-tdd@1")["workflow"]["id"] == "feature-tdd"
    assert call(capsys, "workflow", "validate", "nope", code=1)["code"] == "unknown_workflow"
    assert call(capsys, "workflow", "list", "--status", "tested")["workflows"] == []
    drafts = call(capsys, "workflow", "list", "--status", "draft")["workflows"]
    assert [w["workflow"]["id"] for w in drafts] == ["feature-tdd"]
    assert call(capsys, "workflow", "list", "--status", "odd", code=2)["code"] == "invalid_usage"


def test_e_old_layout_paths_still_resolve(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """kind: guard. Outputs already archived with the old layout are read as they are."""
    call(capsys, "plan", "create", "csv", "request.md", "--workflow", "feature-tdd",
         "--no-hitl", "--yes")  # fmt: skip
    old = tmp_path / ".orca-planner/plans/csv/evidence/intake/a1/request"
    old.mkdir(parents=True)
    (old / "request.md").write_text("Old layout request.")
    call(capsys, "task", "claim", "csv", "intake", "a1", "--worker", "w", "--yes")
    args = ["task", "complete", "csv", "intake", "a1", "--output", f"request={old / 'request.md'}"]
    args += ["--output", "acceptance_criteria=none", "--output", "requested_cases=none"]
    args += ["--check", "1=review", "--check", "2=review", "--check", "3=review", "--yes"]
    done = call(capsys, *args)
    outputs = done["tasks"]["intake"]["attempts"][-1]["evidence"]["outputs"]
    assert outputs["request"] == str(old / "request.md")
    brief = call(capsys, "task", "brief", "csv", "specify")
    assert brief["inputs"]["request"] == str(old / "request.md")
    assert Path(brief["inputs"]["request"]).read_text() == "Old layout request."
