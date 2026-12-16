"""Workflows (O4): decision diagrams whose nodes pin step versions."""

import json
from pathlib import Path
from typing import Any

import pytest
from conftest import install_feature_tdd

from orca_planner.interfaces.cli.app import run

EXAMPLE = Path(__file__).parents[1] / "examples/feature-tdd/feature-tdd.yaml"

WORKFLOW = """id: review
description: Implement, verify and deliver.
params:
  merge_request: {type: bool, default: true}
diagram: |
  flowchart TD
    prep[Prepare] --> impl[Implement]
    impl[Implement] --> verify[Verify]
    verify --> deliver{Delivery}
    deliver -->|mr| mr[Open MR]
    deliver -->|direct| merge[Merge]
nodes:
  prep: {uses: prepare@1}
  impl: {uses: implement@1}
  verify: {uses: verify@1, with: {runner: make test}}
  deliver: {uses: delivery-choice@1, resolve: mr if params.merge_request else direct}
  mr: {uses: merge-request@1}
  merge: {uses: merge@1}
"""


PREPARE = """id: prepare
version: 1
kind: task
description: Gather the inputs.
outputs: [contract, specification, acceptance_criteria, integration_branch, conclusion]
prompt: Gather them.
done_when: [all gathered]
"""


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    install_feature_tdd()
    monkeypatch.setenv("EDITOR", "false")
    monkeypatch.setenv("VISUAL", "false")
    # Supplies every artifact the built-in steps below consume.
    Path("prepare.yaml").write_text(PREPARE)
    assert (
        run(["step-definition", "create", "prepare", "--from", "prepare.yaml", "--yes", "--json"])
        == 0
    )


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def write(text: str, name: str = "wf.yaml") -> str:
    Path(name).write_text(text)
    return name


def errors(capsys: pytest.CaptureFixture[str], text: str) -> list[tuple[str | None, str]]:
    error = call(capsys, "workflow", "validate", write(text), code=1)
    assert error["code"] == "invalid_workflow"
    return [(e["node"], e["message"]) for e in error["metadata"]["errors"]]


def test_example_feature_tdd_validates_and_renders(capsys: pytest.CaptureFixture[str]) -> None:
    listed = call(capsys, "workflow", "list")["workflows"]
    assert [(w["workflow"]["id"], w["layer"]) for w in listed] == [("feature-tdd", "user")]
    entry = call(capsys, "workflow", "validate", str(EXAMPLE))
    assert entry["needs_human"] == []
    assert len(entry["workflow"]["nodes"]) == 15
    run(["workflow", "show", "feature-tdd", "--mermaid"])
    mermaid = capsys.readouterr().out
    assert mermaid.startswith("flowchart TD\n")
    assert '  deliver{"Delivery<br/>delivery-choice@1"}' in mermaid
    assert '  approve(("Approve<br/>approve@1"))' in mermaid
    assert "  deliver -->|mr| mr" in mermaid
    assert call(capsys, "step-definition", "show", "write-tests")["pinned_by"] == [
        "workflow:feature-tdd@1"
    ]


@pytest.mark.parametrize(
    ("change", "node", "message"),
    [
        (("implement@1", "implement@9"), "impl", "uses unknown step implement@9"),
        (("implement@1", "implement"), "impl", "pin a step version"),
        (("implement@1", "nothing@1"), "impl", "uses unknown step nothing@1"),
        (("impl[Implement]", "impl{Implement}"), None, "a decision needs at least two branches"),
        (("mr if params", "pr if params"), "deliver", "resolve names branches ['pr']"),
        (("params.merge_request", "params.other"), "deliver", "undeclared parameter 'other'"),
        (("{runner: make test}", "{speed: fast}"), "verify", "does not declare"),
        (
            ("{uses: verify@1, with", "{uses: verify@1, resolve: mr, with"),
            "verify",
            "only decision",
        ),
        (("{uses: merge@1}", "{uses: approve@1}"), "merge", "is drawn as a task"),
    ],
)
def test_invalid_workflows_name_the_node(
    change: tuple[str, str],
    node: str | None,
    message: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    found = errors(capsys, WORKFLOW.replace(*change))
    assert any((node is None or n == node) and message in m for n, m in found), found


def test_structural_errors_report_lines(capsys: pytest.CaptureFixture[str]) -> None:
    found = errors(
        capsys, WORKFLOW.replace("  merge: {uses: merge@1}\n", "  ghost: {uses: merge@1}\n")
    )
    error = call(capsys, "workflow", "validate", "wf.yaml", code=1)
    lines = {e["node"]: e["line"] for e in error["metadata"]["errors"]}
    assert lines["merge"] == 11  # the diagram line that draws the node
    assert any(n == "ghost" and "not in the diagram" in m for n, m in found)


def test_decision_without_rule_needs_a_human(capsys: pytest.CaptureFixture[str]) -> None:
    text = WORKFLOW.replace(", resolve: mr if params.merge_request else direct", "")
    assert call(capsys, "workflow", "validate", write(text))["needs_human"] == ["deliver"]


def test_string_parameters_compare_with_equals(capsys: pytest.CaptureFixture[str]) -> None:
    text = WORKFLOW.replace("{type: bool, default: true}", "{type: str, default: gitlab}")
    assert any("must compare" in m for _, m in errors(capsys, text))
    fixed = text.replace("params.merge_request else", "params.merge_request == 'gitlab' else")
    entry = call(capsys, "workflow", "validate", write(fixed))
    assert entry["workflow"]["nodes"]["deliver"]["resolve"] == (
        "mr if params.merge_request == 'gitlab' else direct"
    )


def test_create_edit_and_freeze(capsys: pytest.CaptureFixture[str]) -> None:
    created = call(capsys, "workflow", "create", "review", "--from", write(WORKFLOW), "--yes")
    assert (created["outcome"], created["workflow"]["status"]) == ("created", "draft")
    assert Path(".orca-planner/workflows/review@1.yaml").is_file()
    assert sorted(call(capsys, "step-definition", "show", "merge")["pinned_by"]) == [
        "workflow:feature-tdd@1",
        "workflow:review@1",
    ]
    again = call(capsys, "workflow", "create", "review", "--from", write(WORKFLOW), "--yes")
    assert again["outcome"] == "unchanged"
    edited = WORKFLOW.replace("Implement, verify", "Build, verify")
    saved = call(capsys, "workflow", "edit", "review", "--from", write(edited), "--yes")
    assert (saved["outcome"], saved["workflow"]["version"]) == ("saved", 1)
    path = Path(".orca-planner/workflows/review@1.yaml")
    path.write_text(path.read_text().replace("status: draft", "status: tested"))
    frozen = path.read_text()
    changed = edited.replace("Build, verify", "Build, check")
    versioned = call(capsys, "workflow", "edit", "review", "--from", write(changed), "--yes")
    assert (versioned["outcome"], versioned["workflow"]["version"]) == ("versioned", 2)
    assert versioned["workflow"]["status"] == "draft"
    assert path.read_text() == frozen
    assert call(capsys, "workflow", "show", "review@1")["workflow"]["status"] == "tested"
    clash = call(
        capsys,
        "workflow",
        "create",
        "feature-tdd",
        "--from",
        write(WORKFLOW.replace("id: review", "id: feature-tdd")),
        "--yes",
        code=1,
    )
    assert clash["code"] == "workflow_exists"


def test_editing_a_user_workflow_from_the_project_starts_a_project_draft(
    capsys: pytest.CaptureFixture[str],
) -> None:
    text = EXAMPLE.read_text().replace("test-first", "test first")
    entry = call(capsys, "workflow", "edit", "feature-tdd", "--from", write(text), "--yes")
    assert (entry["layer"], entry["workflow"]["version"]) == ("project", 2)
    assert call(capsys, "workflow", "show", "feature-tdd@1")["layer"] == "user"


def test_unknown_workflow(capsys: pytest.CaptureFixture[str]) -> None:
    assert call(capsys, "workflow", "show", "nothing", code=1)["code"] == "unknown_workflow"
    assert call(capsys, "workflow", "show", "feature-tdd@7", code=1)["code"] == "unknown_workflow"


SHARED = """id: shared
description: Capture a request.
diagram: |
  flowchart TD
    intake[Intake]
nodes:
  intake: {uses: intake@1}
"""


def test_user_workflow_pins_are_seen_from_every_project(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Project A creates a user-store workflow and pins it with a plan.
    first, second = tmp_path / "a", tmp_path / "b"
    first.mkdir()
    second.mkdir()
    monkeypatch.chdir(first)
    Path("shared.yaml").write_text(SHARED)
    Path("request.md").write_text("Capture it.")
    call(capsys, "workflow", "create", "shared", "--from", "shared.yaml", "--user", "--yes")
    call(capsys, "plan", "create", "p1", "request.md", "--workflow", "shared", "--no-hitl", "--yes")
    assert call(capsys, "workflow", "show", "shared@1")["pinned_by"] == ["task:p1"]

    # Project B sees the pin, so its edit writes version 2 and leaves version 1 intact.
    monkeypatch.chdir(second)
    origin = str((first / ".orca-planner").resolve())
    assert call(capsys, "workflow", "show", "shared@1")["pinned_by"] == [f"task:p1 ({origin})"]
    Path("edit.yaml").write_text(SHARED.replace("Capture a request.", "Changed from B."))
    edited = call(capsys, "workflow", "edit", "shared", "--from", "edit.yaml", "--user", "--yes")
    assert (edited["outcome"], edited["workflow"]["version"]) == ("versioned", 2)
    original = tmp_path / "home/workflows/shared@1.yaml"
    assert "Capture a request." in original.read_text()

    # A plan with the same ID in project B is a separate pin.
    Path("request.md").write_text("Capture it too.")
    call(
        capsys, "plan", "create", "p1", "request.md", "--workflow", "shared@1", "--no-hitl", "--yes"
    )
    assert len(call(capsys, "workflow", "show", "shared@1")["pinned_by"]) == 2
    assert call(capsys, "workflow", "show", "shared@1")["stats"]["started"] == 2


def test_delete_respects_what_uses_a_version(capsys: pytest.CaptureFixture[str]) -> None:
    Path("request.md").write_text("Capture it.")
    call(
        capsys,
        "plan",
        "create",
        "p1",
        "request.md",
        "--workflow",
        "feature-tdd",
        "--no-hitl",
        "--yes",
    )

    # A step a workflow uses cannot go: the workflow would stop validating.
    error = call(capsys, "step-definition", "delete", "verify", "--user", "--yes", code=1)
    assert (error["code"], error["metadata"]["pinned_by"]) == (
        "in_use",
        {"verify@1": ["workflow:feature-tdd@1"]},
    )
    # A workflow a plan pins needs --force; the plan keeps its own tasks.
    error = call(capsys, "workflow", "delete", "feature-tdd", "--user", "--yes", code=1)
    assert error["metadata"]["pinned_by"] == {"feature-tdd@1": ["task:p1"]}
    deleted = call(capsys, "workflow", "delete", "feature-tdd@1", "--user", "--force", "--yes")
    assert (deleted["versions"], deleted["forgotten_pins"]) == ([1], ["task:p1"])
    assert not Path("home/workflows/feature-tdd").exists()
    assert call(capsys, "workflow", "show", "feature-tdd", code=1)["code"] == "unknown_workflow"
    assert call(capsys, "step", "brief", "p1", "intake")["step"]["step_definition"] == "intake@1"
    assert call(capsys, "task", "show", "p1")["workflow"] == "feature-tdd@1"

    # Nothing uses the step now, so it goes; deleting it again names what is missing.
    assert call(capsys, "step-definition", "delete", "verify", "--user", "--yes")["versions"] == [1]
    assert call(capsys, "step-definition", "delete", "verify", "--user", "--yes", code=1)[
        "code"
    ] == ("unknown_step")
    # A delete only touches the layer it names.
    assert (
        call(capsys, "step-definition", "delete", "intake", "--yes", code=1)["code"]
        == "unknown_step"
    )
    assert run(["step-definition", "delete", "intake", "--user", "--json"]) == 2  # needs --yes
    capsys.readouterr()


def test_recreating_a_deleted_workflow_starts_clean(capsys: pytest.CaptureFixture[str]) -> None:
    Path("request.md").write_text("Capture it.")
    call(
        capsys,
        "plan",
        "create",
        "p1",
        "request.md",
        "--workflow",
        "feature-tdd",
        "--no-hitl",
        "--yes",
    )
    call(capsys, "workflow", "delete", "feature-tdd", "--user", "--force", "--yes")
    call(capsys, "workflow", "create", "feature-tdd", "--from", str(EXAMPLE), "--user", "--yes")
    entry = call(capsys, "workflow", "show", "feature-tdd@1")
    assert (entry["pinned_by"], entry["stats"]["started"]) == ([], 0)
