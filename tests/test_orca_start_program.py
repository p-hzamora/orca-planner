"""`orca start --program`: one workspace for a whole program (AC5, TC10, contract D-R27, D-LOCK)."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from test_orca import Orca, config
from test_orca import orca as orca  # noqa: F401  (fixture)
from test_programs import call, compile_program, service
from test_programs import isolate as isolate  # noqa: F401  (autouse fixture)


@pytest.fixture
def program(capsys: pytest.CaptureFixture[str], orca: Orca) -> Orca:  # noqa: F811
    service()
    compile_program(capsys)
    config('[orca]\nrepo = "id:r1"\nmodel = "claude-sonnet-5-5"\n')
    return orca


def start(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    return call(capsys, "orca", "start", *args, "--yes", code=code)


def test_program_gets_one_workspace(capsys: pytest.CaptureFixture[str], program: Orca) -> None:
    """Kind: new. TC10, AC5. `program-svc`; the prompt points the coordinator at the program."""
    receipt = start(capsys, "--program", "svc")
    assert program.creates == ["worktree create"]
    (worktree,) = program.worktrees
    assert worktree["name"] == "program-svc"
    assert (receipt["kind"], receipt["subject"], receipt["name"]) == (
        "program",
        "svc",
        "program-svc",
    )
    assert "instructions --program svc" in worktree["prompt"]
    assert start(capsys, "--program", "svc") == receipt
    assert len(program.creates) == 1


def test_member_plan_of_a_started_program_is_refused(
    capsys: pytest.CaptureFixture[str], program: Orca
) -> None:
    """Kind: new. TC10, D-LOCK. The program's coordinator drives its plans: no second one."""
    start(capsys, "--program", "svc")
    error = start(capsys, "api", code=1)
    assert error["code"] == "workflow_gate"
    assert "program-svc" in error["message"]
    assert len(program.worktrees) == 1


def test_program_with_a_member_plan_workspace_is_refused(
    capsys: pytest.CaptureFixture[str], program: Orca
) -> None:
    """Kind: new. D-R27. A plan that already has its coordinator blocks the program start."""
    start(capsys, "api")
    error = start(capsys, "--program", "svc", code=1)
    assert error["code"] == "workflow_gate"
    assert "api" in error["message"] and "plan-api" in error["message"]
    assert [w["name"] for w in program.worktrees] == ["plan-api"]


def test_unknown_program_calls_nothing(capsys: pytest.CaptureFixture[str], program: Orca) -> None:
    """Kind: new. Contract 3.3 step 1."""
    error = start(capsys, "--program", "absent", code=1)
    assert error["code"] == "unknown_program"
    assert program.calls == []


def test_plan_and_program_start_racing_launch_one_coordinator(
    capsys: pytest.CaptureFixture[str], program: Orca
) -> None:
    """Kind: new. D-LOCK. Two processes start a member plan and its program: one wins, one is gated."""

    def launch(args: list[str]) -> int:
        command = [sys.executable, "-m", "orca_planner", "orca", "start", *args, "--yes", "--json"]
        return subprocess.run(command, capture_output=True, check=False, cwd=Path.cwd()).returncode

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(launch, (["api"], ["--program", "svc"])))
    assert codes == [0, 1]
    assert len(program.creates) == 1
    assert len(program.worktrees) == 1
