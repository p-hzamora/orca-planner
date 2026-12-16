"""Open programs: `program create`, `program add` and `program bind`, and `orca start` after a bind."""

from pathlib import Path
from typing import Any

import pytest
from test_orca import Orca, config
from test_orca import orca as orca  # noqa: F401  (fixture)
from test_programs import call, compile_program, service
from test_programs import isolate as isolate  # noqa: F401  (autouse fixture)

from orca_planner.interfaces.cli.commands.program_commands import check_workspace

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


def request(plan: str) -> str:
    path = Path(f"requests/{plan}.md")
    path.write_text(f"Build {plan}.")
    return str(path)


def create(capsys: pytest.CaptureFixture[str], program: str = "svc", *, code: int = 0) -> Any:
    return call(capsys, "program", "create", program, "--no-hitl", "--yes", code=code)


def add(capsys: pytest.CaptureFixture[str], plan: str, *args: str, code: int = 0) -> Any:
    return call(capsys, "program", "add", "svc", plan, request(plan), *args, "--yes", code=code)


def grown(capsys: pytest.CaptureFixture[str]) -> Any:
    """`svc` with the producer `api` and its consumer `backend`."""
    create(capsys)
    add(capsys, "api", "--workflow", "producer@1")
    return add(capsys, "backend", "--workflow", "consumer@1", "--takes", "api:contract")


def test_create_makes_an_empty_program_that_show_reads(capsys: pytest.CaptureFixture[str]) -> None:
    created = create(capsys)
    assert created["outcome"] == "saved"
    assert (created["id"], created["hitl"], created["open"]) == ("svc", False, True)
    assert (created["order"], created["links"], created["plans"]) == ([], [], {})
    assert (created["done"], created["ready"], created["blocked"]) == (False, [], {})
    shown = call(capsys, "program", "show", "svc")
    assert {**shown, "outcome": "saved"} == created
    assert shown["outcome"] == "current"


def test_create_is_idempotent_and_refuses_other_settings(
    capsys: pytest.CaptureFixture[str],
) -> None:
    create(capsys)
    assert create(capsys)["outcome"] == "unchanged"
    other = call(capsys, "program", "create", "svc", "--hitl", "--yes", code=1)
    assert other["code"] == "program_exists"
    add(capsys, "api", "--workflow", "producer@1")
    again = create(capsys)  # a retry after the first add is not a conflict
    assert (again["outcome"], again["order"]) == ("unchanged", ["api"])


def test_create_needs_a_setting_and_a_valid_id(capsys: pytest.CaptureFixture[str]) -> None:
    missing = call(capsys, "program", "create", "svc", "--yes", code=2)
    assert missing["code"] == "invalid_usage"
    bad = call(capsys, "program", "create", "Bad_ID", "--no-hitl", "--yes", code=1)
    assert bad["code"] == "invalid_id"
    refused = call(capsys, "program", "create", "svc", "--no-hitl", code=2)
    assert refused["code"] == "confirmation_required"
    assert call(capsys, "program", "show", "svc", code=1)["code"] == "unknown_program"


def test_add_records_the_plans_and_the_link(capsys: pytest.CaptureFixture[str]) -> None:
    create(capsys)
    first = add(capsys, "api", "--workflow", "producer@1")
    assert (first["outcome"], first["order"], first["links"]) == ("saved", ["api"], [])
    assert first["plans"]["api"]["workflow"] == "producer@1"
    second = add(capsys, "backend", "--workflow", "consumer", "--takes", "api:contract")
    assert second["order"] == ["api", "backend"]
    assert second["links"] == [{"producer": "api", "consumer": "backend", "output": "contract"}]
    assert second["ready"] == ["api:contract"]
    assert second["blocked"]["backend:use"] == ["api:contract"]
    assert {**call(capsys, "program", "show", "svc"), "outcome": "saved"} == second


def test_add_repeated_is_unchanged_and_changed_inputs_conflict(
    capsys: pytest.CaptureFixture[str],
) -> None:
    grown(capsys)
    same = add(capsys, "backend", "--workflow", "consumer@1", "--takes", "api:contract")
    assert (same["outcome"], same["order"]) == ("unchanged", ["api", "backend"])
    other = add(capsys, "backend", "--workflow", "producer@1", code=1)
    assert other["code"] == "plan_exists"
    no_link = add(capsys, "backend", "--workflow", "consumer@1", code=1)
    assert no_link["code"] in {"plan_exists", "invalid_program"}
    assert call(capsys, "program", "show", "svc")["order"] == ["api", "backend"]


def test_add_checks_what_compile_checks_and_changes_nothing_on_refusal(
    capsys: pytest.CaptureFixture[str],
) -> None:
    create(capsys)
    add(capsys, "api", "--workflow", "producer@1")
    unknown = add(capsys, "ui", "--workflow", "consumer@1", "--takes", "ghost:contract", code=1)
    assert unknown["code"] == "invalid_program"
    assert unknown["metadata"]["errors"][0]["message"] == "link names an unknown plan"
    undeclared = add(capsys, "ui", "--workflow", "consumer@1", "--takes", "api:nope", code=1)
    assert "declares no output 'nope'" in undeclared["metadata"]["errors"][0]["message"]
    untaken = add(capsys, "ui", "--workflow", "standalone@1", "--takes", "api:contract", code=1)
    assert untaken["code"] == "invalid_program"
    unsupplied = add(capsys, "ui", "--workflow", "consumer@1", code=1)
    assert unsupplied["code"] == "invalid_program"
    itself = add(capsys, "ui", "--workflow", "consumer@1", "--takes", "ui:contract", code=1)
    assert itself["code"] == "invalid_program"
    for plan in ("ui", "ghost"):
        assert call(capsys, "plan", "show", plan, code=1)["code"] == "unknown_plan"
    assert call(capsys, "program", "show", "svc")["order"] == ["api"]


def test_add_refuses_an_open_decision_without_a_human(capsys: pytest.CaptureFixture[str]) -> None:
    Path(".orca-planner/steps/pick@1.yaml").write_text(GATED_STEP)
    Path(".orca-planner/workflows/gated@1.yaml").write_text(GATED_FLOW)
    create(capsys)
    refused = add(capsys, "page", "--workflow", "gated@1", code=1)
    assert refused["code"] == "invalid_program"
    assert "decision 'pick' is open" in refused["metadata"]["errors"][0]["message"]
    call(capsys, "program", "create", "human", "--hitl", "--yes")
    kept = call(capsys, "program", "add", "human", "page", request("page"), "--workflow",
                "gated@1", "--yes")  # fmt: skip
    assert kept["order"] == ["page"]


def test_add_without_a_workflow_is_manual_decomposition(
    capsys: pytest.CaptureFixture[str],
) -> None:
    create(capsys)
    added = add(capsys, "notes")
    assert added["plans"]["notes"]["workflow"] is None
    assert call(capsys, "plan", "show", "notes")["workflow"] is None
    assert add(capsys, "late", "--takes", "notes:out", code=1)["code"] == "invalid_program"


def test_add_refuses_unknown_programs_and_compiled_ones(
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing = add(capsys, "api", "--workflow", "producer@1", code=1)
    assert missing["code"] == "unknown_program"
    service()
    compile_program(capsys)
    sealed = add(capsys, "extra", "--workflow", "standalone@1", code=1)
    assert sealed["code"] == "program_sealed"
    assert call(capsys, "plan", "show", "extra", code=1)["code"] == "unknown_plan"
    assert call(capsys, "program", "show", "svc")["order"] == ["api", "backend", "frontend"]
    assert compile_program(capsys)["outcome"] == "unchanged"
    clash = call(capsys, "program", "create", "svc", "--no-hitl", "--yes", code=1)
    assert clash["code"] == "program_exists"


def test_add_refuses_a_plan_of_another_program(capsys: pytest.CaptureFixture[str]) -> None:
    create(capsys, "other")
    call(capsys, "program", "add", "other", "api", request("api"), "--workflow", "producer@1",
         "--yes")  # fmt: skip
    create(capsys)
    clash = add(capsys, "api", "--workflow", "producer@1", code=1)
    assert clash["code"] == "plan_exists"


def test_add_bad_takes_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    create(capsys)
    bad = add(capsys, "api", "--workflow", "producer@1", "--takes", "nocolon", code=2)
    assert bad["code"] == "invalid_usage"


def test_instructions_follow_the_program_as_it_grows(capsys: pytest.CaptureFixture[str]) -> None:
    create(capsys)
    empty = call(capsys, "instructions", "--program", "svc")
    [wait] = empty["steps"]
    assert (wait["kind"], wait["plan"]) == ("wait", None)
    assert "program add svc" in wait["commands"][0]
    assert any("program add" in rule for rule in empty["protocol"])
    assert empty["blocked"] == []
    add(capsys, "api", "--workflow", "producer@1")
    add(capsys, "backend", "--workflow", "consumer@1", "--takes", "api:contract")
    grown_ = call(capsys, "instructions", "--program", "svc")
    first = next(s for s in grown_["steps"] if s["kind"] == "dispatch")
    assert (first["plan"], first["node"]) == ("api", "contract")
    waiting = [b for b in grown_["blocked"] if b["plan"] == "backend" and b["node"] == "use"]
    assert waiting[0]["waiting_for"] == ["api:contract"]
    compiled = call(capsys, "program", "show", "svc")
    assert compiled["ready"] == ["api:contract"]


def test_compiled_programs_keep_their_shape(capsys: pytest.CaptureFixture[str]) -> None:
    service()
    shown = compile_program(capsys)
    assert shown["open"] is False
    protocol = call(capsys, "instructions", "--program", "svc")["protocol"]
    assert not any("program add" in rule for rule in protocol)


def bind(capsys: pytest.CaptureFixture[str], workspace: str, *, code: int = 0) -> Any:
    return call(capsys, "program", "bind", "svc", "--workspace", workspace, "--yes", code=code)


def test_bind_saves_the_receipt_start_would_write(capsys: pytest.CaptureFixture[str]) -> None:
    grown(capsys)
    receipt = bind(capsys, "wt_abc")
    assert list(receipt) == [
        "kind", "subject", "name", "worktree", "terminal", "store", "project", "backend",
        "agent", "effort", "model", "repo", "launched", "template", "created_at",
    ]  # fmt: skip
    assert (receipt["kind"], receipt["subject"], receipt["worktree"]) == (
        "program",
        "svc",
        "wt_abc",
    )
    assert (receipt["launched"], receipt["template"]) == (False, "bound")
    assert (receipt["agent"], receipt["repo"], receipt["terminal"]) == (None, None, None)
    assert receipt["backend"] == __import__("os").environ["ORCA_PLANNER_BACKEND"]
    assert Path(receipt["store"]).is_absolute() and Path(receipt["project"]).is_absolute()
    saved = list(Path(".orca-planner").rglob("program-svc.json"))
    assert len(saved) == 1 and saved[0].parent.name == "workspaces"


def test_bind_is_idempotent_and_refuses_a_second_workspace(
    capsys: pytest.CaptureFixture[str],
) -> None:
    create(capsys)
    first = bind(capsys, "wt_abc")
    assert bind(capsys, "wt_abc") == first
    other = bind(capsys, "wt_other", code=1)
    assert other["code"] == "program_bound"
    assert other["metadata"] == {"program": "svc", "workspace": "wt_abc"}
    assert bind(capsys, "wt_abc") == first


def test_bind_refuses_a_workspace_that_coordinates_another_program(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    create(capsys)
    create(capsys, "other")
    first = bind(capsys, "wt_abc")
    taken = call(capsys, "program", "bind", "other", "--workspace", "wt_abc", "--yes", code=1)
    assert taken["code"] == "workspace_bound"
    assert taken["metadata"] == {"workspace": "wt_abc", "program": "svc"}
    assert bind(capsys, "wt_abc") == first  # the holder stays idempotent
    workspace = tmp_path / "ws"
    workspace.mkdir()
    call(capsys, "program", "bind", "other", "--workspace", str(workspace), "--yes")
    create(capsys, "third")
    again = call(capsys, "program", "bind", "third", "--workspace", str(workspace), "--yes", code=1)
    assert again["code"] == "workspace_bound"
    assert again["metadata"] == {"workspace": str(workspace), "program": "other"}
    free = call(capsys, "program", "bind", "other", "--workspace", str(workspace), "--yes")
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
    got = call(capsys, "program", "bind", "other", "--workspace", str(spaced), "--yes")
    assert (got["worktree"], got["name"]) == (str(spaced), "Application Support")
    for value in (
        f"wt1::{spaced}",
        "wt2::C:\\Users\\me\\proj",
        "wt3::/Users/me/Application Support/x",
    ):
        check_workspace(value)


def test_bind_unknown_program_and_member_plan_workspace(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811
) -> None:
    assert bind(capsys, "wt_abc", code=1)["code"] == "unknown_program"
    grown(capsys)
    config('[orca]\nrepo = "id:r1"\nmodel = "claude-sonnet-5-5"\n')
    call(capsys, "orca", "start", "api", "--yes")
    gated = bind(capsys, "wt_abc", code=1)
    assert gated["code"] == "workflow_gate"
    assert "plan-api" in gated["message"]


def test_start_returns_the_bound_receipt_and_opens_nothing(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811
) -> None:
    grown(capsys)  # no [orca] config: a start that opened a workspace would be refused
    receipt = bind(capsys, "wt_abc")
    started = call(capsys, "orca", "start", "--program", "svc", "--yes")
    assert started == receipt
    assert orca.calls == []
    add(capsys, "frontend", "--workflow", "consumer@1", "--takes", "api:contract")
    assert call(capsys, "orca", "start", "--program", "svc", "--yes") == receipt
    assert orca.calls == []
    member = call(capsys, "orca", "start", "api", "--yes", code=1)
    assert member["code"] == "workflow_gate"
    assert "wt_abc" in member["message"]
    assert orca.worktrees == []


def test_start_still_opens_a_workspace_for_an_unbound_open_program(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811
) -> None:
    create(capsys)
    config('[orca]\nrepo = "id:r1"\nmodel = "claude-sonnet-5-5"\n')
    receipt = call(capsys, "orca", "start", "--program", "svc", "--yes")
    assert (receipt["name"], receipt["launched"]) == ("program-svc", True)
    assert bind(capsys, "wt_abc", code=1)["code"] == "program_bound"
    assert bind(capsys, receipt["worktree"]) == receipt
