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
STEP_NO_OUTPUTS = STEP.replace("outputs: [lint_report]\n", "")
GOLDEN = Path(__file__).parent / "snapshots" / "brief_no_outputs.txt"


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
    steps = {e["step"]["id"]: e for e in call(capsys, "step-definition", "list")["steps"]}
    assert {"intake", "contract", "write-tests", "implement", "verify", "conclude"} <= set(steps)
    assert {e["layer"] for e in steps.values()} == {"user"}


def test_create_is_idempotent_and_refuses_existing_ids(
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = write("lint.yaml", STEP)
    assert run(["step-definition", "create", "lint", "--from", path, "--json"]) == 2  # needs --yes
    capsys.readouterr()
    created = call(capsys, "step-definition", "create", "lint", "--from", path, "--yes")
    assert (created["outcome"], created["layer"], created["step"]["version"]) == (
        "created",
        "project",
        1,
    )
    assert Path(".orca-planner/steps/lint@1.yaml").is_file()
    assert (
        call(capsys, "step-definition", "create", "lint", "--from", path, "--yes")["outcome"]
        == "unchanged"
    )
    changed = write("lint2.yaml", STEP.replace("Lint the code.", "Lint everything."))
    error = call(capsys, "step-definition", "create", "lint", "--from", changed, "--yes", code=1)
    assert error["code"] == "step_exists"
    builtin = write("verify.yaml", STEP.replace("id: lint", "id: verify"))
    assert call(capsys, "step-definition", "create", "verify", "--from", builtin, "--yes", code=1)[
        "metadata"
    ] == {"layer": "user", "version": 1}


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (("Run ruff check", "Run {{ tool }} check"), "prompt must be fixed text"),
        (("kind: task", "kind: task\nowner: me"), "unknown fields"),
        (("outputs: [lint_report]", "outputs: [implementation]"), "both inputs and outputs"),
    ],
)
def test_invalid_steps_list_every_problem(
    change: tuple[str, str], problem: str, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write("bad.yaml", STEP.replace(*change))
    error = call(capsys, "step-definition", "validate", path, code=1)
    assert error["code"] == "invalid_step"
    assert any(problem in p for p in error["metadata"]["problems"])


def test_step_without_done_when_validates_with_a_gap(capsys: pytest.CaptureFixture[str]) -> None:
    """D-004 (DEC-2): a missing done_when is a gap reported as a warning, not a validation error."""
    path = write("bad.yaml", STEP.replace("done_when:\n  - ruff reports no violations\n", ""))
    result = call(capsys, "step-definition", "validate", path)
    assert result["gaps"] == ["done_when"]


def test_editing_keeps_pinned_versions_immutable(capsys: pytest.CaptureFixture[str]) -> None:
    call(capsys, "step-definition", "create", "lint", "--from", write("a.yaml", STEP), "--yes")
    first = Path(".orca-planner/steps/lint@1.yaml").read_text()
    edited = write("b.yaml", STEP.replace("Lint the code.", "Lint the code base."))
    assert (
        call(capsys, "step-definition", "edit", "lint", "--from", edited, "--yes")["outcome"]
        == "saved"
    )
    assert not Path(".orca-planner/steps/lint@2.yaml").exists()
    assert (
        call(capsys, "step-definition", "edit", "lint", "--from", edited, "--yes")["outcome"]
        == "unchanged"
    )
    Path(".orca-planner/workflows").mkdir(parents=True)
    Path(".orca-planner/workflows/review@1.yaml").write_text("nodes:\n  l: {uses: lint@1}\n")
    pinned = call(capsys, "step-definition", "show", "lint@1")
    assert pinned["pinned_by"] == ["workflow:review@1"]
    pinned_text = Path(".orca-planner/steps/lint@1.yaml").read_text()
    assert pinned_text != first
    again = write("c.yaml", STEP.replace("Lint the code.", "Lint and format."))
    versioned = call(capsys, "step-definition", "edit", "lint", "--from", again, "--yes")
    assert (versioned["outcome"], versioned["step"]["version"]) == ("versioned", 2)
    assert versioned["versions"] == [1, 2]
    assert Path(".orca-planner/steps/lint@1.yaml").read_text() == pinned_text
    assert call(capsys, "step-definition", "show", "lint")["step"]["version"] == 2
    assert (
        call(capsys, "step-definition", "show", "lint@1")["step"]["description"]
        == "Lint the code base."
    )


def test_editing_a_user_step_from_the_project_overrides_it_there(
    capsys: pytest.CaptureFixture[str],
) -> None:
    text = call(capsys, "step-definition", "show", "verify")["step"]
    source = write("verify.yaml", STEP.replace("id: lint", "id: verify"))
    edited = call(capsys, "step-definition", "edit", "verify", "--from", source, "--yes")
    assert (edited["outcome"], edited["layer"], edited["step"]["version"]) == (
        "versioned",
        "project",
        2,
    )
    assert call(capsys, "step-definition", "show", "verify@1")["layer"] == "user"
    assert call(capsys, "step-definition", "show", "verify@1")["step"] == text


def test_editor_round_trip(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    call(capsys, "step-definition", "create", "lint", "--from", write("a.yaml", STEP), "--yes")
    seen: list[str] = []

    def fake_edit(text: str, **_: object) -> str:
        seen.append(text)
        return text.replace("Lint the code.", "Lint via editor.")

    monkeypatch.setattr(click, "edit", fake_edit)
    edited = call(capsys, "step-definition", "edit", "lint", "--yes")
    assert "id: lint" in seen[0]
    assert edited["step"]["description"] == "Lint via editor."


def test_failed_or_unsaved_editor_changes_nothing(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (
        call(capsys, "step-definition", "edit", "verify", "--yes", code=2)["code"]
        == "invalid_usage"
    )
    monkeypatch.setattr(click, "edit", lambda *a, **k: None)
    assert (
        call(capsys, "step-definition", "create", "lint", "--yes", code=2)["code"]
        == "invalid_usage"
    )
    assert not Path(".orca-planner/steps").exists()


def test_user_store(capsys: pytest.CaptureFixture[str]) -> None:
    entry = call(
        capsys,
        "step-definition",
        "create",
        "lint",
        "--from",
        write("a.yaml", STEP),
        "--user",
        "--yes",
    )
    assert entry["layer"] == "user"
    assert Path("home/steps/lint@1.yaml").is_file()


def test_brief_uses_the_fixed_layout(capsys: pytest.CaptureFixture[str]) -> None:
    call(capsys, "step-definition", "create", "lint", "--from", write("a.yaml", STEP), "--yes")
    write("request.md", "Keep the code clean.")
    content = call(
        capsys,
        "step-definition",
        "brief",
        "lint",
        "--request",
        "request.md",
        "--param",
        "strict=no",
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
    error = call(capsys, "step-definition", "brief", "lint", "--param", "speed=fast", code=1)
    assert error["code"] == "invalid_parameter"


def test_a_step_brief_with_outputs_says_where_to_write_and_how_to_report(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """kind: new. The step brief carries the same two bullets right after "Hand back"."""
    call(capsys, "step-definition", "create", "lint", "--from", write("a.yaml", STEP), "--yes")
    write("request.md", "Keep the code clean.")
    content = call(capsys, "step-definition", "brief", "lint", "--request", "request.md")["content"]
    lines = content.splitlines()
    index = lines.index("- Hand back these outputs by name: lint_report")
    assert lines[index + 1 : index + 3] == [WHERE, REPORT]


def test_b_brief_without_outputs_is_unchanged(capsys: pytest.CaptureFixture[str]) -> None:
    """kind: guard. A step with no outputs renders byte-identical to the brief captured on main."""
    assert STEP_NO_OUTPUTS != STEP
    call(
        capsys,
        "step-definition",
        "create",
        "lint",
        "--from",
        write("a.yaml", STEP_NO_OUTPUTS),
        "--yes",
    )
    write("request.md", "Keep the code clean.")
    content = call(
        capsys,
        "step-definition",
        "brief",
        "lint",
        "--request",
        "request.md",
        "--param",
        "strict=no",
    )["content"]
    assert content == GOLDEN.read_text()
    assert "Hand back these outputs" not in content
    assert WHERE.removeprefix("- ") not in content
    assert REPORT.removeprefix("- ") not in content


def test_capabilities_are_checked_by_the_configured_probe(
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = write("a.yaml", STEP.replace("skills: [ruff]", "skills: [ruff, pytest]\n  agents: [x]"))
    unchecked = call(capsys, "step-definition", "validate", path)["capabilities"]
    assert unchecked["checked"] is False and "no [capabilities] probe" in unchecked["note"]
    probe = write("probe.py", 'print(\'{"skills": ["python-suite:pytest"], "agents": []}\')')
    Path(".orca-planner").mkdir()
    Path(".orca-planner/config.toml").write_text(
        f"[capabilities]\nprobe = '{sys.executable} {Path(probe).resolve()}'\n"
    )
    report = call(capsys, "step-definition", "validate", path)["capabilities"]
    assert report == {
        "checked": True,
        "missing_skills": ["ruff"],
        "missing_agents": ["x"],
        "note": "",
    }
    Path(".orca-planner/config.toml").write_text(
        f"[capabilities]\nprobe = '{sys.executable} -c \"import sys; sys.exit(3)\"'\n"
    )
    failed = call(capsys, "step-definition", "validate", path)["capabilities"]
    assert failed["checked"] is False and "exited with 3" in failed["note"]


def test_unknown_step(capsys: pytest.CaptureFixture[str]) -> None:
    assert call(capsys, "step-definition", "show", "nothing", code=1)["code"] == "unknown_step"
    assert call(capsys, "step-definition", "show", "Bad Ref", code=1)["code"] == "invalid_step"


def test_a_profile_opens_the_brief_with_its_role(capsys: pytest.CaptureFixture[str]) -> None:
    review = STEP.replace("id: lint", "id: audit").replace('writes: ["src/**"]\n', "")
    review = review.replace("kind: task", "kind: task\nprofile: review")
    created = call(
        capsys, "step-definition", "create", "audit", "--from", write("a.yaml", review), "--yes"
    )
    assert created["step"]["profile"] == "review"
    content = call(capsys, "step-definition", "brief", "audit")["content"]
    headings = [line for line in content.splitlines() if line.startswith("## ")]
    assert headings[:2] == ["## Role", "## Instructions"]
    assert "You are reviewing work that someone else did." in content
    assert "- Change no files: this step reads and reports only" in content


def test_profiles_are_checked(capsys: pytest.CaptureFixture[str]) -> None:
    unknown = STEP.replace("kind: task", "kind: task\nprofile: poet")
    error = call(capsys, "step-definition", "validate", write("a.yaml", unknown), code=1)
    assert "profile must be one of ['research', 'review', 'verify']" in error["message"]
    writes = STEP.replace("kind: task", "kind: task\nprofile: research")
    error = call(capsys, "step-definition", "validate", write("b.yaml", writes), code=1)
    assert "a research step changes no files: remove writes" in error["message"]


TOOLS = STEP.replace(
    "requires:\n  skills: [ruff]\n",
    """requires:
  skills: [ruff]
  tools: [uv]
optional:
  - skill: noesis
    use: Run `noesis search` on the request's topic and read the prior decisions it returns.
    otherwise: Search the repository and its docs for the context you need.
  - agent: python-suite:ruff-linter
    use: Delegate the lint run to it.
""",
)


def test_optional_tools_say_what_to_do_with_and_without_them(
    capsys: pytest.CaptureFixture[str],
) -> None:
    step = call(
        capsys, "step-definition", "create", "lint", "--from", write("a.yaml", TOOLS), "--yes"
    )
    assert step["step"]["requires"]["tools"] == ["uv"]
    assert step["step"]["optional"][0] == {
        "kind": "skill",
        "name": "noesis",
        "use": "Run `noesis search` on the request's topic and read the prior decisions it returns.",
        "otherwise": "Search the repository and its docs for the context you need.",
    }
    content = call(capsys, "step-definition", "brief", "lint")["content"]
    headings = [line for line in content.splitlines() if line.startswith("## ")]
    assert headings[-3:] == [
        "## Required skills and agents",
        "## Optional skills and tools",
        "## Done when",
    ]
    assert "- tool: uv" in content
    assert (
        "- If the skill `noesis` is available: Run `noesis search` on the request's topic and "
        "read the prior decisions it returns. Otherwise: Search the repository and its docs "
        "for the context you need." in content
    )
    assert (
        "- If the agent `python-suite:ruff-linter` is available: Delegate the lint run to it.\n"
        in content
    )
    # The YAML round-trips: saving the same file again changes nothing.
    again = call(capsys, "step-definition", "edit", "lint", "--from", "a.yaml", "--yes")
    assert again["outcome"] == "unchanged"


def test_optional_tools_are_checked(capsys: pytest.CaptureFixture[str]) -> None:
    twice = TOOLS.replace("agent: python-suite:ruff-linter", "skill: ruff")
    error = call(capsys, "step-definition", "validate", write("a.yaml", twice), code=1)
    assert "optional skill 'ruff' is also required: list it in one place" in error["message"]
    shapeless = TOOLS.replace("  - skill: noesis\n", "  - skill: noesis\n    tool: gh\n")
    error = call(capsys, "step-definition", "validate", write("b.yaml", shapeless), code=1)
    assert "optional must be a list of maps with one of skill, agent or tool" in error["message"]
    unused = TOOLS.replace("    use: Delegate the lint run to it.\n", "")
    error = call(capsys, "step-definition", "validate", write("c.yaml", unused), code=1)
    assert "optional agent 'python-suite:ruff-linter' needs a name and a use" in error["message"]


def test_plan_tasks_keep_the_optional_tools_of_their_step(
    capsys: pytest.CaptureFixture[str],
) -> None:
    lint = TOOLS.replace("inputs: [implementation]\n", "")
    call(capsys, "step-definition", "create", "lint", "--from", write("a.yaml", lint), "--yes")
    workflow = (
        "id: tidy\ndescription: Lint the code.\n"
        "diagram: |\n  flowchart TD\n    lint[Lint]\nnodes:\n  lint: {uses: lint@1}\n"
    )
    call(capsys, "workflow", "create", "tidy", "--from", write("w.yaml", workflow), "--yes")
    write("request.md", "Keep the code clean.")
    call(capsys, "plan", "create", "tidy", "request.md", "--workflow", "tidy", "--no-hitl", "--yes")
    task = call(capsys, "task", "show", "tidy")["steps"]["lint"]["spec"]
    assert task["tools"] == ["uv"]
    assert [t["name"] for t in task["optional"]] == ["noesis", "python-suite:ruff-linter"]
    content = call(capsys, "step", "brief", "tidy", "lint")["content"]
    assert "- If the skill `noesis` is available: Run `noesis search`" in content
    assert "- tool: uv" in content
