"""Help page of `task edit` (F3)."""

import pytest

from orca_planner.interfaces.cli.app import run


def help_of(capsys: pytest.CaptureFixture[str], *argv: str) -> str:
    assert run([*argv, "--help"]) == 0
    captured = capsys.readouterr()
    return captured.out + captured.err


def test_task_group_lists_edit(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. F3. `task --help` shows `edit`."""
    assert "edit" in help_of(capsys, "task")


def test_task_edit_help_lists_its_options(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. F3. `TASK_ID`, `--request`, `--workflow`, `--param`, `--yes`/`-y`, `--json`."""
    text = help_of(capsys, "task", "edit")
    for fragment in ("task_id", "--request", "--workflow", "--param", "--yes", "-y", "--json"):
        assert fragment in text
    assert "program" not in text.lower()
