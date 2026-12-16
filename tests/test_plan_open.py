"""Open plans: `plan create`, `task create --plan` and `plan bind`, and `orca start` after a bind."""

from pathlib import Path
from typing import Any

import pytest
from rename_support import call, compile_service
from rename_support import isolated as isolated  # noqa: F401  (fixture)
from test_orca import Orca, config
from test_orca import orca as orca  # noqa: F401  (fixture)

from orca_planner.interfaces.cli.commands.plan_commands import check_workspace

GATED_STEP = """id: pick
version: 1
kind: decision
description: Pick a side.
prompt: Pick.
"""

GATED_FLOW = """id: gated
version: 1
status: draft
description: gated.
diagram: |
  flowchart TD
    page[Page] --> pick{Pick}
    pick -->|left| lhs[Left]
    pick -->|right| rhs[Right]
nodes:
  page: {uses: standalone@1}
  pick: {uses: pick@1}
  lhs: {uses: standalone@1}
  rhs: {uses: standalone@1}
"""


@pytest.fixture(autouse=True)
def _project(isolated: Path) -> None:  # noqa: F811
    """Every test runs in an isolated project with the shared workflows."""


def request(task: str) -> str:
    path = Path(f"requests/{task}.md")
    path.write_text(f"Build {task}.")
    return str(path)


def create(capsys: pytest.CaptureFixture[str], plan: str = "svc", *, code: int = 0) -> Any:
    return call(capsys, "plan", "create", plan, "--no-hitl", "--yes", code=code)


def add(capsys: pytest.CaptureFixture[str], task: str, *args: str, code: int = 0) -> Any:
    return call(
        capsys, "task", "create", task, request(task), "--plan", "svc", *args, "--yes", code=code
    )


def grown(capsys: pytest.CaptureFixture[str]) -> Any:
    """`svc` with the producer `api` and its consumer `backend`."""
    create(capsys)
    add(capsys, "api", "--workflow", "producer@1")
    return add(capsys, "backend", "--workflow", "consumer@1", "--takes", "api:contract")


def test_create_makes_an_empty_plan_that_show_reads(capsys: pytest.CaptureFixture[str]) -> None:
    created = create(capsys)
    assert created["outcome"] == "saved"
    assert (created["id"], created["hitl"], created["open"]) == ("svc", False, True)
    assert (created["order"], created["links"], created["tasks"]) == ([], [], {})
    assert (created["done"], created["ready"], created["blocked"]) == (False, [], {})
    shown = call(capsys, "plan", "show", "svc")
    assert {**shown, "outcome": "saved"} == created
    assert shown["outcome"] == "current"


def test_create_is_idempotent_and_refuses_other_settings(
    capsys: pytest.CaptureFixture[str],
) -> None:
    create(capsys)
    assert create(capsys)["outcome"] == "unchanged"
    other = call(capsys, "plan", "create", "svc", "--hitl", "--yes", code=1)
    assert other["code"] == "plan_exists"
    add(capsys, "api", "--workflow", "producer@1")
    again = create(capsys)  # a retry after the first add is not a conflict
    assert (again["outcome"], again["order"]) == ("unchanged", ["api"])


def test_create_needs_a_setting_and_a_valid_id(capsys: pytest.CaptureFixture[str]) -> None:
    missing = call(capsys, "plan", "create", "svc", "--yes", code=2)
    assert missing["code"] == "invalid_usage"
    bad = call(capsys, "plan", "create", "Bad_ID", "--no-hitl", "--yes", code=1)
    assert bad["code"] == "invalid_id"
    refused = call(capsys, "plan", "create", "svc", "--no-hitl", code=2)
    assert refused["code"] == "confirmation_required"
    assert call(capsys, "plan", "show", "svc", code=1)["code"] == "unknown_plan"


def test_add_records_the_tasks_and_the_link(capsys: pytest.CaptureFixture[str]) -> None:
    create(capsys)
    first = add(capsys, "api", "--workflow", "producer@1")
    assert (first["outcome"], first["order"], first["links"]) == ("saved", ["api"], [])
    assert first["tasks"]["api"]["workflow"] == "producer@1"
    second = add(capsys, "backend", "--workflow", "consumer", "--takes", "api:contract")
    assert second["order"] == ["api", "backend"]
    assert second["links"] == [
        {
            "from_task": "api",
            "to_task": "backend",
            "outputs": ["contract"],
            "mode": "after-output",
            "metadata": {},
        }
    ]
    assert second["ready"] == ["api:contract"]
    assert second["blocked"]["backend:use"] == ["api:contract"]
    shown = call(capsys, "plan", "show", "svc")
    # Only `plan show` draws the diagram; the write receipts carry an empty `mermaid`.
    assert {**shown, "outcome": "saved", "mermaid": ""} == second
    assert "api -->|contract| backend" in shown["mermaid"]


def test_add_repeated_is_unchanged_and_changed_inputs_conflict(
    capsys: pytest.CaptureFixture[str],
) -> None:
    grown(capsys)
    same = add(capsys, "backend", "--workflow", "consumer@1", "--takes", "api:contract")
    assert (same["outcome"], same["order"]) == ("unchanged", ["api", "backend"])
    other = add(capsys, "backend", "--workflow", "producer@1", code=1)
    assert other["code"] == "task_exists"
    no_link = add(capsys, "backend", "--workflow", "consumer@1", code=1)
    assert no_link["code"] in {"task_exists", "invalid_plan"}
    assert call(capsys, "plan", "show", "svc")["order"] == ["api", "backend"]


def test_add_checks_what_compile_checks_and_changes_nothing_on_refusal(
    capsys: pytest.CaptureFixture[str],
) -> None:
    create(capsys)
    add(capsys, "api", "--workflow", "producer@1")
    unknown = add(capsys, "ui", "--workflow", "consumer@1", "--takes", "ghost:contract", code=1)
    assert unknown["code"] == "invalid_plan"
    assert unknown["metadata"]["errors"][0]["message"] == "link names an unknown task"
    undeclared = add(capsys, "ui", "--workflow", "consumer@1", "--takes", "api:nope", code=1)
    assert "declares no output 'nope'" in undeclared["metadata"]["errors"][0]["message"]
    untaken = add(capsys, "ui", "--workflow", "standalone@1", "--takes", "api:contract", code=1)
    assert untaken["code"] == "invalid_plan"
    unsupplied = add(capsys, "ui", "--workflow", "consumer@1", code=1)
    assert unsupplied["code"] == "invalid_plan"
    itself = add(capsys, "ui", "--workflow", "consumer@1", "--takes", "ui:contract", code=1)
    assert itself["code"] == "invalid_plan"
    for task in ("ui", "ghost"):
        assert call(capsys, "task", "show", task, code=1)["code"] == "unknown_task"
    assert call(capsys, "plan", "show", "svc")["order"] == ["api"]


def test_add_refuses_an_open_decision_without_a_human(capsys: pytest.CaptureFixture[str]) -> None:
    Path(".orca-planner/steps/pick@1.yaml").write_text(GATED_STEP)
    Path(".orca-planner/workflows/gated@1.yaml").write_text(GATED_FLOW)
    create(capsys)
    refused = add(capsys, "page", "--workflow", "gated@1", code=1)
    assert refused["code"] == "invalid_plan"
    assert "decision 'pick' is open" in refused["metadata"]["errors"][0]["message"]
    call(capsys, "plan", "create", "human", "--hitl", "--yes")
    kept = call(capsys, "task", "create", "page", request("page"), "--plan", "human", "--workflow",
                "gated@1", "--yes")  # fmt: skip
    assert kept["order"] == ["page"]


def test_add_without_a_workflow_is_manual_decomposition(
    capsys: pytest.CaptureFixture[str],
) -> None:
    create(capsys)
    added = add(capsys, "notes")
    assert added["tasks"]["notes"]["workflow"] is None
    assert call(capsys, "task", "show", "notes")["workflow"] is None
    assert add(capsys, "late", "--takes", "notes:out", code=1)["code"] == "invalid_plan"


def test_add_refuses_unknown_plans_and_compiled_ones(
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing = add(capsys, "api", "--workflow", "producer@1", code=1)
    assert missing["code"] == "unknown_plan"
    compile_service(capsys)
    sealed = add(capsys, "extra", "--workflow", "standalone@1", code=1)
    assert sealed["code"] == "plan_sealed"
    assert call(capsys, "task", "show", "extra", code=1)["code"] == "unknown_task"
    assert call(capsys, "plan", "show", "svc")["order"] == ["api", "backend", "frontend"]
    assert compile_service(capsys)["outcome"] == "unchanged"
    clash = call(capsys, "plan", "create", "svc", "--no-hitl", "--yes", code=1)
    assert clash["code"] == "plan_exists"


def test_add_refuses_a_task_of_another_plan(capsys: pytest.CaptureFixture[str]) -> None:
    create(capsys, "other")
    call(capsys, "task", "create", "api", request("api"), "--plan", "other", "--workflow",
         "producer@1", "--yes")  # fmt: skip
    create(capsys)
    clash = add(capsys, "api", "--workflow", "producer@1", code=1)
    assert clash["code"] == "task_exists"


def test_add_bad_takes_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    create(capsys)
    bad = add(capsys, "api", "--workflow", "producer@1", "--takes", "nocolon", code=2)
    assert bad["code"] == "invalid_usage"


def test_instructions_follow_the_plan_as_it_grows(capsys: pytest.CaptureFixture[str]) -> None:
    create(capsys)
    empty = call(capsys, "instructions", "svc")
    [wait] = empty["actions"]
    assert (wait["kind"], wait["task"]) == ("wait", None)
    assert "task create" in wait["commands"][0]
    assert any("task create" in rule for rule in empty["protocol"])
    assert empty["blocked"] == []
    add(capsys, "api", "--workflow", "producer@1")
    add(capsys, "backend", "--workflow", "consumer@1", "--takes", "api:contract")
    grown_ = call(capsys, "instructions", "svc")
    first = next(s for s in grown_["actions"] if s["kind"] == "dispatch")
    assert (first["task"], first["node"]) == ("api", "contract")
    waiting = [b for b in grown_["blocked"] if b["task"] == "backend" and b["node"] == "use"]
    assert waiting[0]["waiting_for"] == ["api:contract"]
    compiled = call(capsys, "plan", "show", "svc")
    assert compiled["ready"] == ["api:contract"]


def test_compiled_plans_keep_their_shape(capsys: pytest.CaptureFixture[str]) -> None:
    shown = compile_service(capsys)
    assert shown["open"] is False
    protocol = call(capsys, "instructions", "svc")["protocol"]
    assert not any("task create" in rule for rule in protocol)


def bind(capsys: pytest.CaptureFixture[str], workspace: str, *, code: int = 0) -> Any:
    return call(capsys, "plan", "bind", "svc", "--workspace", workspace, "--yes", code=code)


def test_bind_saves_the_receipt_start_would_write(capsys: pytest.CaptureFixture[str]) -> None:
    grown(capsys)
    receipt = bind(capsys, "wt_abc")
    assert list(receipt) == [
        "plan_id", "name", "worktree", "terminal", "store", "project", "backend",
        "agent", "effort", "model", "repo", "launched", "template", "created_at",
    ]  # fmt: skip
    assert (receipt["plan_id"], receipt["worktree"]) == ("svc", "wt_abc")
    assert "kind" not in receipt and "subject" not in receipt
    assert (receipt["launched"], receipt["template"]) == (False, "bound")
    assert (receipt["agent"], receipt["repo"], receipt["terminal"]) == (None, None, None)
    assert receipt["backend"] == __import__("os").environ["ORCA_PLANNER_BACKEND"]
    assert Path(receipt["store"]).is_absolute() and Path(receipt["project"]).is_absolute()
    saved = list(Path(".orca-planner").rglob("plan-svc.json"))
    assert len(saved) == 1 and saved[0].parent.name == "workspaces"


def test_bind_is_idempotent_and_refuses_a_second_workspace(
    capsys: pytest.CaptureFixture[str],
) -> None:
    create(capsys)
    first = bind(capsys, "wt_abc")
    assert bind(capsys, "wt_abc") == first
    other = bind(capsys, "wt_other", code=1)
    assert other["code"] == "plan_bound"
    assert other["metadata"] == {"plan": "svc", "workspace": "wt_abc"}
    assert bind(capsys, "wt_abc") == first


def test_bind_refuses_a_workspace_that_coordinates_another_plan(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    create(capsys)
    create(capsys, "other")
    first = bind(capsys, "wt_abc")
    taken = call(capsys, "plan", "bind", "other", "--workspace", "wt_abc", "--yes", code=1)
    assert taken["code"] == "workspace_bound"
    assert taken["metadata"] == {"workspace": "wt_abc", "plan": "svc"}
    assert bind(capsys, "wt_abc") == first  # the holder stays idempotent
    workspace = tmp_path / "ws"
    workspace.mkdir()
    call(capsys, "plan", "bind", "other", "--workspace", str(workspace), "--yes")
    create(capsys, "third")
    again = call(capsys, "plan", "bind", "third", "--workspace", str(workspace), "--yes", code=1)
    assert again["code"] == "workspace_bound"
    assert again["metadata"] == {"workspace": str(workspace), "plan": "other"}
    free = call(capsys, "plan", "bind", "other", "--workspace", str(workspace), "--yes")
    assert free["worktree"] == str(workspace)


def test_bind_takes_an_absolute_path_and_checks_the_workspace(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    create(capsys)
    workspace = tmp_path / "ws"
    workspace.mkdir()
    receipt = bind(capsys, str(workspace))
    assert (receipt["worktree"], receipt["name"]) == (str(workspace), "ws")
    for bad in ("", "has space", "relative/path", str(tmp_path / "missing")):
        assert bind(capsys, bad, code=2)["code"] == "invalid_usage"


def test_bind_takes_orca_worktree_ids_and_paths_with_spaces(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    create(capsys)
    sample = "4c7f857a-663e-443c-ba5d-3d5035dfab00::/tmp/x/plantest"  # not on disk: Orca owns it
    receipt = bind(capsys, sample)
    assert (receipt["worktree"], receipt["name"]) == (sample, "plantest")
    assert bind(capsys, sample) == receipt
    for bad in (
        "::/tmp/x",
        "id::relative/path",
        "a/b::/tmp/x",
        "a:b::/tmp/x",
        "id::",
        " id::/tmp/x",
        "id::/tmp/x ",
        "id::/tmp/x\ny",
        "two words",
        "relative/path",
    ):
        assert bind(capsys, bad, code=2)["code"] == "invalid_usage", bad
    create(capsys, "other")
    spaced = tmp_path / "Application Support"
    spaced.mkdir()
    got = call(capsys, "plan", "bind", "other", "--workspace", str(spaced), "--yes")
    assert (got["worktree"], got["name"]) == (str(spaced), "Application Support")
    for value in (
        f"wt1::{spaced}",
        "wt2::C:\\Users\\me\\proj",
        "wt3::/Users/me/Application Support/x",
    ):
        check_workspace(value)


def test_bind_unknown_plan_and_a_task_id_is_not_a_plan(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811
) -> None:
    assert bind(capsys, "wt_abc", code=1)["code"] == "unknown_plan"
    grown(capsys)
    config('[orca]\nrepo = "id:r1"\nmodel = "claude-sonnet-5-5"\n')
    task_as_plan = call(capsys, "plan", "bind", "api", "--workspace", "wt_abc", "--yes", code=1)
    assert task_as_plan["code"] == "unknown_plan"


def test_start_returns_the_bound_receipt_and_opens_nothing(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811
) -> None:
    grown(capsys)  # no [orca] config: a start that opened a workspace would be refused
    receipt = bind(capsys, "wt_abc")
    started = call(capsys, "orca", "start", "svc", "--yes")
    assert started == receipt
    assert orca.calls == []
    add(capsys, "frontend", "--workflow", "consumer@1", "--takes", "api:contract")
    assert call(capsys, "orca", "start", "svc", "--yes") == receipt
    assert orca.calls == []
    member = call(capsys, "orca", "start", "api", "--yes", code=1)
    assert member["code"] == "unknown_plan"
    assert orca.worktrees == []


def test_start_still_opens_a_workspace_for_an_unbound_open_plan(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811
) -> None:
    create(capsys)
    config('[orca]\nrepo = "id:r1"\nmodel = "claude-sonnet-5-5"\n')
    receipt = call(capsys, "orca", "start", "svc", "--yes")
    assert (receipt["name"], receipt["launched"]) == ("plan-svc", True)
    assert bind(capsys, "wt_abc", code=1)["code"] == "plan_bound"
    assert bind(capsys, receipt["worktree"]) == receipt
