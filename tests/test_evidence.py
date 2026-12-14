"""Outputs are archived with the plan, and workflow commands accept saved workflows."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from conftest import install_feature_tdd

from orca_planner.bounded_context.workflow.domain.services.brief import SECTIONS
from orca_planner.interfaces.cli.app import run

WHERE = (
    "- Write each output inside your own worktree or a temporary folder. Inputs are read-only: "
    "do not change them or write next to them. Write nothing under the plan store (the "
    "`.orca-planner/` folder that holds your inputs, or any other)."
)
REPORT = (
    "- Report each output by its name: a file or directory as its absolute path, code as "
    "`branch@sha` (the branch name, `@`, and the full sha of the commit that holds it), with "
    "nothing else in the value."
)
SHA = "0123456789abcdef0123456789abcdef01234567"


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
    """kind: guard. Outputs already archived with the old layout are read as they are.

    The worker's live file sits outside the store and holds the same bytes as the old copy.
    """
    call(capsys, "plan", "create", "csv", "request.md", "--workflow", "feature-tdd",
         "--no-hitl", "--yes")  # fmt: skip
    old = tmp_path / ".orca-planner/plans/csv/evidence/intake/a1/request"
    old.mkdir(parents=True)
    (old / "request.md").write_text("Old layout request.")
    live = tmp_path / "worktree" / "request.md"
    live.parent.mkdir()
    live.write_text("Old layout request.")
    call(capsys, "task", "claim", "csv", "intake", "a1", "--worker", "w", "--yes")
    args = ["task", "complete", "csv", "intake", "a1", "--output", f"request={live}"]
    args += ["--output", "acceptance_criteria=none", "--output", "requested_cases=none"]
    args += ["--check", "1=review", "--check", "2=review", "--check", "3=review", "--yes"]
    done = call(capsys, *args)
    outputs = done["tasks"]["intake"]["attempts"][-1]["evidence"]["outputs"]
    assert outputs["request"] == str(old / "request.md")
    brief = call(capsys, "task", "brief", "csv", "specify")
    assert brief["inputs"]["request"] == str(old / "request.md")
    assert Path(brief["inputs"]["request"]).read_text() == "Old layout request."


def test_a_brief_with_outputs_says_where_to_write_and_how_to_report(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """kind: new. Task and step briefs with outputs carry the where/report bullets, nothing else."""
    call(capsys, "plan", "create", "csv", "request.md", "--workflow", "feature-tdd",
         "--no-hitl", "--yes")  # fmt: skip
    first = call(capsys, "task", "brief", "csv", "intake")
    second = call(capsys, "task", "brief", "csv", "intake")
    assert run(["task", "brief", "csv", "intake"]) == 0
    text = capsys.readouterr().out
    lines = first["content"].splitlines()
    hand_back = "- Hand back these outputs by name: request, acceptance_criteria, requested_cases"
    index = lines.index(hand_back)
    assert lines[index + 1 : index + 3] == [WHERE, REPORT]
    assert first["content"] == second["content"]
    assert WHERE in text and REPORT in text
    assert "## Outputs" not in first["content"]
    assert {line for line in lines if line.startswith("## ")} <= {f"## {s}" for s in SECTIONS}


def _complete_args(*outputs: str) -> list[str]:
    args = ["task", "complete", "csv", "intake", "a1"]
    for output in outputs:
        args += ["--output", output]
    return [*args, "--check", "1=review", "--check", "2=review", "--check", "3=review", "--yes"]


def _tree(root: Path) -> list[Path]:
    return sorted(
        p.relative_to(root) for p in (root / ".orca-planner/plans/csv/evidence").rglob("*")
    )


def test_c_an_output_inside_the_plan_store_is_refused(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """kind: new. An in-store output is refused before anything is archived or recorded."""
    call(capsys, "plan", "create", "csv", "request.md", "--workflow", "feature-tdd",
         "--no-hitl", "--yes")  # fmt: skip
    call(capsys, "task", "claim", "csv", "intake", "a1", "--worker", "w", "--yes")
    inside = tmp_path / ".orca-planner/plans/csv/evidence/intake/a1/request.md"
    inside.parent.mkdir(parents=True, exist_ok=True)
    inside.write_text("Written into the store.")
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    (worktree / "criteria.md").write_text("Empty files import 0 rows.")
    before = _tree(tmp_path)
    args = _complete_args(
        f"request={inside}",
        f"acceptance_criteria={worktree / 'criteria.md'}",
        "requested_cases=none",
    )
    error = call(capsys, *args, code=1)
    assert error["code"] == "output_in_plan_store"
    plans = (tmp_path / ".orca-planner/plans").resolve()
    assert error["message"] == (
        f"Output 'request' is {inside.resolve()}, inside the plan store {plans}. "
        "Move it out of the plan store (into your worktree or a temporary folder) "
        "and run task complete again."
    )
    assert error["metadata"] == {
        "output": "request",
        "path": str(inside.resolve()),
        "store": str(plans),
    }
    assert error["next_steps"] == [
        "Move the output outside the plan store, then run task complete again."
    ]
    assert _tree(tmp_path) == before
    assert not (inside.parent / "criteria.md").exists()
    task = call(capsys, "plan", "show", "csv")["tasks"]["intake"]
    assert task["status"] == "claimed"
    assert task["attempts"][-1].get("evidence") is None


def test_d_an_output_outside_the_store_is_still_archived(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """kind: guard. Outputs outside the store are archived and a retry after cleanup is unchanged."""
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
    archive = tmp_path / ".orca-planner/plans/csv/evidence/intake/a1"
    outputs = done["tasks"]["intake"]["attempts"][-1]["evidence"]["outputs"]
    assert outputs == {
        "request": str(archive / "request.md"),
        "acceptance_criteria": str(archive / "acceptance_criteria/notes"),
        "requested_cases": "none requested",
    }
    assert (archive / "request.md").read_text() == "Add CSV import, verbatim."
    shutil.rmtree(worktree)
    assert call(capsys, *args)["outcome"] == "unchanged"
    brief = call(capsys, "task", "brief", "csv", "specify")
    assert brief["inputs"]["request"] == str(archive / "request.md")


def test_e_a_commit_output_is_shown_as_a_commit_in_the_dependent_brief(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """kind: new. A branch@sha output is shown as a commit; free text and stored values stay."""
    call(capsys, "plan", "create", "csv", "request.md", "--workflow", "feature-tdd",
         "--no-hitl", "--yes")  # fmt: skip
    call(capsys, "task", "claim", "csv", "intake", "a1", "--worker", "w", "--yes")
    args = _complete_args(
        f"request=feat/x@{SHA}",
        "acceptance_criteria=feat/x@abc1234 (files)",
        "requested_cases=none",
    )
    call(capsys, *args)
    brief = call(capsys, "task", "brief", "csv", "specify")
    content = brief["content"]
    note = f"feat/x@{SHA} (commit {SHA} on branch feat/x)"
    assert brief.get("upstream_commits") == {
        "intake": {"request": {"branch": "feat/x", "commit": SHA}}
    }
    assert f"### request\n\n{note}" in content
    assert f"- Upstream intake produced request: {note}" in content
    assert "- Upstream intake produced acceptance_criteria: feat/x@abc1234 (files)\n" in (
        content + "\n"
    )
    assert "(commit abc1234" not in content
    assert brief["inputs"]["request"] == f"feat/x@{SHA}"
