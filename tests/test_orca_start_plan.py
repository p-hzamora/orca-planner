"""`orca start PLAN_ID`: one coordinator, one workspace `plan-<id>`, one receipt (D6, D7, AC7).

Black-box through the CLI with the fake Orca of `test_orca`. Guards use only the one-task
shortcut `plan create ID file --workflow W`, which exists before and after the rename.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from rename_support import call, compile_service, request
from rename_support import isolated as isolated  # noqa: F401  (fixture)
from test_orca import Orca, config
from test_orca import orca as orca  # noqa: F401  (fixture)

BASE = '[orca]\nrepo = "id:r1"\nbase = "main"\nmodel = "claude-sonnet-5-5"\n'
MARKER = "=== ORCA-PLANNER COORDINATOR (coordinator_prompt@2) ==="


@pytest.fixture
def solo(capsys: pytest.CaptureFixture[str], isolated: Path, orca: Orca) -> Orca:  # noqa: F811
    """One-task plan `rename` made with the shortcut; Orca config with repo and model."""
    config(BASE)
    call(capsys, "plan", "create", "rename", request("rename"), "--workflow", "standalone@1",
         "--no-hitl", "--yes")  # fmt: skip
    return orca


@pytest.fixture
def service(capsys: pytest.CaptureFixture[str], isolated: Path, orca: Orca) -> Orca:  # noqa: F811
    """Orca config with repo and model; each test compiles plan `svc` itself."""
    config(BASE)
    return orca


def start(capsys: pytest.CaptureFixture[str], plan: str, *extra: str, code: int = 0) -> Any:
    return call(capsys, "orca", "start", plan, *extra, "--yes", code=code)


def receipts(root: Path) -> list[Path]:
    folder = root / ".orca-planner" / "workspaces"
    return sorted(folder.iterdir()) if folder.exists() else []


def test_second_start_returns_the_same_receipt_and_launches_once(
    capsys: pytest.CaptureFixture[str], solo: Orca, isolated: Path
) -> None:
    """Kind: guard. D7, AC7. Equal receipts, one `worktree create`, one receipt file `plan-rename.json`."""
    first = start(capsys, "rename")
    second = start(capsys, "rename")
    assert first == second
    assert solo.creates == ["worktree create"]
    assert [p.name for p in receipts(isolated)] == ["plan-rename.json"]
    assert json.loads(receipts(isolated)[0].read_text()) == first
    assert [w["name"] for w in solo.worktrees] == ["plan-rename"]


def test_unknown_plan_calls_orca_not_at_all(capsys: pytest.CaptureFixture[str], solo: Orca) -> None:
    """Kind: guard. Contract 2.9 step 1. `unknown_plan`; Orca is never called."""
    error = start(capsys, "absent", code=1)
    assert error["code"] == "unknown_plan"
    assert solo.calls == []


def test_start_opens_one_workspace_for_a_multi_task_plan(
    capsys: pytest.CaptureFixture[str], service: Orca
) -> None:
    """Kind: new. D6, AC7. A plan of three tasks gets exactly one coordinator, named `plan-svc`."""
    compile_service(capsys)
    receipt = start(capsys, "svc")
    assert service.creates == ["worktree create"]
    (worktree,) = service.worktrees
    assert worktree["name"] == "plan-svc"
    assert receipt["name"] == "plan-svc"
    assert receipt["plan_id"] == "svc"
    assert start(capsys, "svc") == receipt
    assert len(service.worktrees) == 1


def test_receipt_has_the_new_fields_and_template(
    capsys: pytest.CaptureFixture[str], service: Orca
) -> None:
    """Kind: new. D6, AC12 (contract 1.B). `plan_id` replaces `subject`; `kind` is gone; template @2."""
    compile_service(capsys)
    receipt = start(capsys, "svc")
    assert list(receipt)[:3] == ["plan_id", "name", "worktree"]
    assert "kind" not in receipt and "subject" not in receipt
    assert receipt["template"] == "coordinator_prompt@2"
    assert receipt["launched"] is True


def test_coordinator_prompt_is_the_v2_text_for_the_plan(
    capsys: pytest.CaptureFixture[str], service: Orca
) -> None:
    """Kind: new. D6, AC12. The prompt launched in Orca carries the @2 marker and says what to do."""
    compile_service(capsys)
    start(capsys, "svc")
    prompt = service.worktrees[0]["prompt"]
    assert prompt.startswith(MARKER)
    assert "dispatch ready steps" in prompt
    assert "worker_done" in prompt
    assert "instructions svc --json" in prompt
    assert "program" not in prompt.lower()


def test_a_task_of_a_started_plan_is_not_a_plan(
    capsys: pytest.CaptureFixture[str], service: Orca
) -> None:
    """Kind: new. D6, contract 2.9. `orca start TASK_ID` is `unknown_plan`: no second coordinator."""
    compile_service(capsys)
    start(capsys, "svc")
    error = start(capsys, "api", code=1)
    assert error["code"] == "unknown_plan"
    assert len(service.worktrees) == 1


def test_start_has_no_program_option_and_dispatch_keeps_run(
    capsys: pytest.CaptureFixture[str], service: Orca
) -> None:
    """Kind: new. D6, AC7. `--program` is gone from `orca start` (exit 2, renamed_name)."""
    compile_service(capsys)
    error = start(capsys, "svc", "--program", "svc", code=2)
    assert error["code"] == "renamed_name"
    assert service.calls == []


def test_orca_dispatch_still_has_the_run_option(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: guard. AC7. Orca's own `--run` is kept on `orca dispatch`."""
    from orca_planner.interfaces.cli.app import run

    assert run(["orca", "dispatch", "--help"]) == 0
    assert "--run" in capsys.readouterr().out


def test_start_help_has_no_program_option(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. AC7. `orca start --help` takes PLAN_ID and no `--program`."""
    from orca_planner.interfaces.cli.app import run

    assert run(["orca", "start", "--help"]) == 0
    text = capsys.readouterr().out
    assert "--program" not in text
    assert "plan_id" in text.lower()


def test_a_failed_start_leaves_no_receipt(
    capsys: pytest.CaptureFixture[str], service: Orca, isolated: Path
) -> None:
    """Kind: new. Contract 2.9 step 4. Orca down: error, no receipt saved, a retry can start."""
    compile_service(capsys)
    service.fail()
    start(capsys, "svc", code=1)
    assert receipts(isolated) == []
    service.fail(False)
    assert start(capsys, "svc")["name"] == "plan-svc"


def test_bound_plan_gets_its_receipt_from_bind(
    capsys: pytest.CaptureFixture[str],
    isolated: Path,
    orca: Orca,  # noqa: F811
) -> None:
    """Kind: new. Contract 1.B. `plan bind` records `template: bound` under `plan-<id>.json`."""
    config(BASE)
    call(capsys, "plan", "create", "grow", "--no-hitl", "--yes")
    receipt = call(capsys, "plan", "bind", "grow", "--workspace", "wt_x", "--yes")
    assert receipt["plan_id"] == "grow"
    assert receipt["template"] == "bound"
    assert [p.name for p in receipts(isolated)] == ["plan-grow.json"]
    assert start(capsys, "grow") == receipt
    assert orca.calls == []
