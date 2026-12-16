"""Reuse (O7): run statistics, promotion and portable bundles."""

import json
import os
from pathlib import Path
from typing import Any

import pytest
from conftest import install_feature_tdd

from orca_planner.interfaces.cli.app import run

PREPARE = """id: prepare
version: 1
kind: task
description: Gather what verify needs.
inputs: [request]
outputs: [integration_branch, acceptance_criteria]
prompt: Gather them.
done_when: [all gathered]
"""

CHECKED = """id: checked
description: Prepare, then verify.
diagram: |
  flowchart TD
    prep[Prepare] --> verify[Verify]
nodes:
  prep: {uses: prepare@1}
  verify: {uses: verify@1}
"""

UNCHECKED = """id: unchecked
description: Prepare only.
diagram: |
  flowchart TD
    prep[Prepare]
nodes:
  prep: {uses: prepare@1}
"""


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


def save(capsys: pytest.CaptureFixture[str], kind: str, name: str, text: str) -> Any:
    Path(f"{name}.yaml").write_text(text)
    return call(capsys, kind, "create", name, "--from", f"{name}.yaml", "--yes")


def stock(capsys: pytest.CaptureFixture[str]) -> None:
    save(capsys, "step-definition", "prepare", PREPARE)
    save(capsys, "workflow", "checked", CHECKED)
    save(capsys, "workflow", "unchecked", UNCHECKED)


def finish(capsys: pytest.CaptureFixture[str], plan: str, key: str, fail: bool = False) -> Any:
    task = call(capsys, "task", "show", plan)["steps"][key]["spec"]
    attempt = f"{key}-{os.urandom(3).hex()}"
    call(capsys, "step", "claim", plan, key, attempt, "--worker", "w", "--yes")
    if fail:
        call(capsys, "step", "fail", plan, key, attempt, "tests failed", "--yes")
        return call(capsys, "step", "retry", plan, key, attempt, "--yes")
    evidence = {
        "outputs": {name: f"artifacts/{key}/{name}" for name in task["outputs"]},
        "criteria": dict.fromkeys(task["criteria"], f"logs/{key}"),
    }
    Path("evidence.json").write_text(json.dumps(evidence))
    return call(capsys, "step", "complete", plan, key, attempt, "evidence.json", "--yes")


def create(capsys: pytest.CaptureFixture[str], plan: str, workflow: str) -> Any:
    return call(
        capsys, "plan", "create", plan, "request.md", "--workflow", workflow, "--no-hitl", "--yes"
    )


def test_promotion_needs_a_finished_run_that_passed_verify(
    capsys: pytest.CaptureFixture[str],
) -> None:
    stock(capsys)
    refused = call(capsys, "workflow", "promote", "checked@1", "--yes", code=1)
    assert refused["code"] == "promotion_refused"
    create(capsys, "a", "checked")
    finish(capsys, "a", "prep")
    assert call(capsys, "workflow", "promote", "checked@1", "--yes", code=1)["metadata"] == {
        "runs": [],
        "finished": [],
    }
    finish(capsys, "a", "verify", fail=True)
    finish(capsys, "a", "verify")
    stats = call(capsys, "workflow", "show", "checked@1")["stats"]
    assert stats == {"started": 1, "finished": 1, "passed": 1, "failed_attempts": 1}
    promoted = call(capsys, "workflow", "promote", "checked@1", "--yes")
    assert (promoted["outcome"], promoted["workflow"]["status"]) == ("promoted", "tested")
    assert call(capsys, "workflow", "promote", "checked@1", "--yes")["outcome"] == "unchanged"
    Path("checked.yaml").write_text(CHECKED.replace("Prepare, then", "Prepare and"))
    edited = call(capsys, "workflow", "edit", "checked", "--from", "checked.yaml", "--yes")
    assert (edited["workflow"]["version"], edited["workflow"]["status"]) == (2, "draft")


def test_a_run_without_verify_does_not_promote(capsys: pytest.CaptureFixture[str]) -> None:
    stock(capsys)
    create(capsys, "b", "unchecked")
    assert finish(capsys, "b", "prep")["next_step"] == "review"
    error = call(capsys, "workflow", "promote", "unchecked@1", "--yes", code=1)
    assert error["metadata"] == {"runs": ["b"], "finished": ["b"]}
    assert call(capsys, "workflow", "show", "unchecked")["stats"]["passed"] == 0


def test_a_user_workflow_is_promoted_in_the_user_store(
    capsys: pytest.CaptureFixture[str],
) -> None:
    create(capsys, "csv", "feature-tdd")
    for key in (
        "intake", "specify", "design", "plan", "contract", "tests", "impl", "integrate",
        "verify", "docs", "conclude", "mr",
    ):  # fmt: skip
        plan = finish(capsys, "csv", key)
    assert plan["next_step"] == "review"
    promoted = call(capsys, "workflow", "promote", "feature-tdd@1", "--yes")
    assert (promoted["layer"], promoted["workflow"]["status"]) == ("user", "tested")
    assert Path("home/workflows/feature-tdd@1.yaml").read_text().count("status: tested") == 1
    assert not Path(".orca-planner/workflows").exists()
    assert call(capsys, "workflow", "show", "feature-tdd")["workflow"]["status"] == "tested"


def test_bundles_move_workflows_between_projects(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stock(capsys)
    exported = call(capsys, "workflow", "export", "checked", "--output", "checked.bundle", "--yes")
    assert (exported["workflows"], exported["steps"]) == (["checked@1"], ["prepare@1", "verify@1"])
    bundle = (tmp_path / "checked.bundle").read_text()

    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.chdir(other)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(other / "home"))
    Path("in.bundle").write_text(bundle)
    imported = call(capsys, "workflow", "import", "in.bundle", "--yes")
    # The other machine's workflow store is empty, so the bundle brings every step the workflow pins.
    added = ["prepare@1", "verify@1", "checked@1"]
    assert (imported["outcome"], imported["added"]) == ("imported", added)
    assert call(capsys, "workflow", "show", "checked@1")["layer"] == "project"
    again = call(capsys, "workflow", "import", "in.bundle", "--yes")
    assert (again["outcome"], again["added"]) == ("unchanged", [])

    third = tmp_path / "third"
    third.mkdir()
    monkeypatch.chdir(third)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(third / "home"))
    save(
        capsys,
        "step-definition",
        "prepare",
        PREPARE.replace("Gather them.", "Gather them carefully."),
    )
    Path("in.bundle").write_text(bundle)
    error = call(capsys, "workflow", "import", "in.bundle", "--yes", code=1)
    assert (error["code"], error["metadata"]) == (
        "bundle_conflict",
        {"conflicts": ["prepare@1 (project)"]},
    )
    assert call(capsys, "workflow", "show", "checked", code=1)["code"] == "unknown_workflow"


def test_a_broken_bundle_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    Path("bad.bundle").write_text("steps: []\n")
    assert call(capsys, "workflow", "import", "bad.bundle", "--yes", code=1)["code"] == (
        "invalid_bundle"
    )
