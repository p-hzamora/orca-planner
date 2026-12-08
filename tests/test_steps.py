"""Steps (O3): versioned reusable steps, a layered workflow store and fixed-layout briefs."""

import json
import sys
from pathlib import Path
from typing import Any

import click
import pytest
from conftest import install_feature_tdd

from orca_planner.interfaces.cli.app import run

STEP = """id: lint
kind: task
description: Lint the code.
inputs: [implementation]
outputs: [lint_report]
writes: ["src/**"]
requires:
  skills: [ruff]
params:
  strict: {default: "yes", description: Fail on warnings.}
prompt: |
  Run ruff check and fix what it reports.
done_when:
  - ruff reports no violations
"""


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    install_feature_tdd()
    # Any accidental editor launch fails at once instead of waiting for a person.
    monkeypatch.setenv("EDITOR", "false")
    monkeypatch.setenv("VISUAL", "false")


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def write(name: str, text: str) -> str:
    Path(name).write_text(text)
    return name


def test_example_steps_are_listed_from_the_user_store(
    capsys: pytest.CaptureFixture[str],
) -> None:
    steps = {e["step"]["id"]: e for e in call(capsys, "step", "list")["steps"]}
    assert {"intake", "contract", "write-tests", "implement", "verify", "conclude"} <= set(steps)
    assert {e["layer"] for e in steps.values()} == {"user"}


def test_create_is_idempotent_and_refuses_existing_ids(
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = write("lint.yaml", STEP)
    assert run(["step", "create", "lint", "--from", path, "--json"]) == 2  # needs --yes
    capsys.readouterr()
    created = call(capsys, "step", "create", "lint", "--from", path, "--yes")
    assert (created["outcome"], created["layer"], created["step"]["version"]) == (
        "created",
        "project",
        1,
    )
    assert Path(".orca-planner/steps/lint/1.yaml").is_file()
    assert call(capsys, "step", "create", "lint", "--from", path, "--yes")["outcome"] == "unchanged"
    changed = write("lint2.yaml", STEP.replace("Lint the code.", "Lint everything."))
    error = call(capsys, "step", "create", "lint", "--from", changed, "--yes", code=1)
    assert error["code"] == "step_exists"
    builtin = write("verify.yaml", STEP.replace("id: lint", "id: verify"))
    assert call(capsys, "step", "create", "verify", "--from", builtin, "--yes", code=1)[
        "metadata"
    ] == {"layer": "user", "version": 1}


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (("Run ruff check", "Run {{ tool }} check"), "prompt must be fixed text"),
        (("done_when:\n  - ruff reports no violations\n", ""), "needs at least one done_when"),
        (("kind: task", "kind: task\nowner: me"), "unknown fields"),
        (("outputs: [lint_report]", "outputs: [implementation]"), "both inputs and outputs"),
    ],
)
def test_invalid_steps_list_every_problem(
    change: tuple[str, str], problem: str, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write("bad.yaml", STEP.replace(*change))
    error = call(capsys, "step", "validate", path, code=1)
    assert error["code"] == "invalid_step"
    assert any(problem in p for p in error["metadata"]["problems"])


def test_editing_keeps_pinned_versions_immutable(capsys: pytest.CaptureFixture[str]) -> None:
    call(capsys, "step", "create", "lint", "--from", write("a.yaml", STEP), "--yes")
    first = Path(".orca-planner/steps/lint/1.yaml").read_text()
    edited = write("b.yaml", STEP.replace("Lint the code.", "Lint the code base."))
    assert call(capsys, "step", "edit", "lint", "--from", edited, "--yes")["outcome"] == "saved"
    assert not Path(".orca-planner/steps/lint/2.yaml").exists()
    assert call(capsys, "step", "edit", "lint", "--from", edited, "--yes")["outcome"] == "unchanged"
    Path(".orca-planner/workflows/review").mkdir(parents=True)
    Path(".orca-planner/workflows/review/1.yaml").write_text("nodes:\n  l: {uses: lint@1}\n")
    pinned = call(capsys, "step", "show", "lint@1")
    assert pinned["pinned_by"] == ["workflow:review@1"]
    pinned_text = Path(".orca-planner/steps/lint/1.yaml").read_text()
    assert pinned_text != first
    again = write("c.yaml", STEP.replace("Lint the code.", "Lint and format."))
    versioned = call(capsys, "step", "edit", "lint", "--from", again, "--yes")
    assert (versioned["outcome"], versioned["step"]["version"]) == ("versioned", 2)
    assert versioned["versions"] == [1, 2]
    assert Path(".orca-planner/steps/lint/1.yaml").read_text() == pinned_text
    assert call(capsys, "step", "show", "lint")["step"]["version"] == 2
    assert call(capsys, "step", "show", "lint@1")["step"]["description"] == "Lint the code base."


def test_editing_a_user_step_from_the_project_overrides_it_there(
    capsys: pytest.CaptureFixture[str],
) -> None:
    text = call(capsys, "step", "show", "verify")["step"]
    source = write("verify.yaml", STEP.replace("id: lint", "id: verify"))
    edited = call(capsys, "step", "edit", "verify", "--from", source, "--yes")
    assert (edited["outcome"], edited["layer"], edited["step"]["version"]) == (
        "versioned",
        "project",
        2,
    )
    assert call(capsys, "step", "show", "verify@1")["layer"] == "user"
    assert call(capsys, "step", "show", "verify@1")["step"] == text


def test_editor_round_trip(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    call(capsys, "step", "create", "lint", "--from", write("a.yaml", STEP), "--yes")
    seen: list[str] = []

    def fake_edit(text: str, **_: object) -> str:
        seen.append(text)
        return text.replace("Lint the code.", "Lint via editor.")

    monkeypatch.setattr(click, "edit", fake_edit)
    edited = call(capsys, "step", "edit", "lint", "--yes")
    assert "id: lint" in seen[0]
    assert edited["step"]["description"] == "Lint via editor."


def test_failed_or_unsaved_editor_changes_nothing(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert call(capsys, "step", "edit", "verify", "--yes", code=2)["code"] == "invalid_usage"
    monkeypatch.setattr(click, "edit", lambda *a, **k: None)
    assert call(capsys, "step", "create", "lint", "--yes", code=2)["code"] == "invalid_usage"
    assert not Path(".orca-planner/steps").exists()


def test_user_store(capsys: pytest.CaptureFixture[str]) -> None:
    entry = call(
        capsys, "step", "create", "lint", "--from", write("a.yaml", STEP), "--user", "--yes"
    )
    assert entry["layer"] == "user"
    assert Path("home/steps/lint/1.yaml").is_file()


def test_brief_uses_the_fixed_layout(capsys: pytest.CaptureFixture[str]) -> None:
    call(capsys, "step", "create", "lint", "--from", write("a.yaml", STEP), "--yes")
    write("request.md", "Keep the code clean.")
    content = call(
        capsys, "step", "brief", "lint", "--request", "request.md", "--param", "strict=no"
    )["content"]
    headings = [line for line in content.splitlines() if line.startswith("## ")]
    assert headings == [
        "## Instructions",
        "## Request",
        "## Inputs",
        "## Parameters",
        "## Constraints",
        "## Required skills and agents",
        "## Done when",
    ]
    assert "Run ruff check and fix what it reports." in content
    assert "### implementation\n\n(not provided)" in content
    assert "- strict: no" in content
    assert "- Change only: src/**" in content
    assert "- Hand back these outputs by name: lint_report" in content
    error = call(capsys, "step", "brief", "lint", "--param", "speed=fast", code=1)
    assert error["code"] == "invalid_parameter"


def test_capabilities_are_checked_by_the_configured_probe(
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = write("a.yaml", STEP.replace("skills: [ruff]", "skills: [ruff, pytest]\n  agents: [x]"))
    unchecked = call(capsys, "step", "validate", path)["capabilities"]
    assert unchecked["checked"] is False and "no [capabilities] probe" in unchecked["note"]
    probe = write("probe.py", 'print(\'{"skills": ["python-suite:pytest"], "agents": []}\')')
    Path(".orca-planner").mkdir()
    Path(".orca-planner/config.toml").write_text(
        f"[capabilities]\nprobe = '{sys.executable} {Path(probe).resolve()}'\n"
    )
    report = call(capsys, "step", "validate", path)["capabilities"]
    assert report == {
        "checked": True,
        "missing_skills": ["ruff"],
        "missing_agents": ["x"],
        "note": "",
    }
    Path(".orca-planner/config.toml").write_text(
        f"[capabilities]\nprobe = '{sys.executable} -c \"import sys; sys.exit(3)\"'\n"
    )
    failed = call(capsys, "step", "validate", path)["capabilities"]
    assert failed["checked"] is False and "exited with 3" in failed["note"]


def test_unknown_step(capsys: pytest.CaptureFixture[str]) -> None:
    assert call(capsys, "step", "show", "nothing", code=1)["code"] == "unknown_step"
    assert call(capsys, "step", "show", "Bad Ref", code=1)["code"] == "invalid_step"


def test_a_profile_opens_the_brief_with_its_role(capsys: pytest.CaptureFixture[str]) -> None:
    review = STEP.replace("id: lint", "id: audit").replace('writes: ["src/**"]\n', "")
    review = review.replace("kind: task", "kind: task\nprofile: review")
    created = call(capsys, "step", "create", "audit", "--from", write("a.yaml", review), "--yes")
    assert created["step"]["profile"] == "review"
    content = call(capsys, "step", "brief", "audit")["content"]
    headings = [line for line in content.splitlines() if line.startswith("## ")]
    assert headings[:2] == ["## Role", "## Instructions"]
    assert "You are reviewing work that someone else did." in content
    assert "- Change no files: this step reads and reports only" in content


def test_profiles_are_checked(capsys: pytest.CaptureFixture[str]) -> None:
    unknown = STEP.replace("kind: task", "kind: task\nprofile: poet")
    error = call(capsys, "step", "validate", write("a.yaml", unknown), code=1)
    assert "profile must be one of ['research', 'review', 'verify']" in error["message"]
    writes = STEP.replace("kind: task", "kind: task\nprofile: research")
    error = call(capsys, "step", "validate", write("b.yaml", writes), code=1)
    assert "a research step changes no files: remove writes" in error["message"]
