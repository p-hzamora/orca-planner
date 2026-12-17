"""Help pages of `plan list` and `plan delete` (F2)."""

import pytest

from orca_planner.interfaces.cli.app import run


def help_of(capsys: pytest.CaptureFixture[str], *argv: str) -> str:
    assert run([*argv, "--help"]) == 0
    captured = capsys.readouterr()
    return captured.out + captured.err


def test_plan_group_lists_the_new_commands(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. F2. `plan --help` shows `list` and `delete`."""
    text = help_of(capsys, "plan")
    assert "list" in text and "delete" in text


def test_plan_list_help_has_json(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. F2. `plan list` is a real command with `--json` and no old-name text."""
    text = help_of(capsys, "plan", "list")
    assert "--json" in text
    assert "renamed" not in text.lower()
    assert "program" not in text.lower()


def test_plan_delete_help_lists_its_options(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. F2. `PLAN_ID`, `--force`, `--yes`/`-y` and `--json`."""
    text = help_of(capsys, "plan", "delete")
    for fragment in ("plan_id", "--force", "--yes", "-y", "--json"):
        assert fragment in text
    assert "program" not in text.lower()
