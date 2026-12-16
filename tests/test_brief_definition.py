"""The brief is defined once, in the same words, in the help and in the guides."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
import typer
from conftest import install_feature_tdd
from typer.testing import CliRunner

from orca_planner.interfaces.cli.app import app, run

DEFINITION = (
    "The brief is the full message an executor receives, not a summary: the step's "
    "instructions plus the task's request, inputs, parameters and checks."
)
ROOT = Path(__file__).parents[1]
SNAPSHOTS = Path(__file__).parent / "snapshots"
GUIDES = [
    "skill_guides/orca-planner.md",
    "skill_guides/orca-planner/references/tasks.md",
    "skill_guides/orca-planner/references/steps.md",
    "skill_guides/orca-planner/references/instructions.md",
    "docs/cheatsheet.md",
]
HELP_COMMANDS = [["step-definition", "brief"], ["step", "brief"], ["decision", "brief"]]


def normalise(text: str) -> str:
    return " ".join(text.split())


def help_text(command: list[str]) -> str:
    result = CliRunner().invoke(app, [*command, "--help"], env={"COLUMNS": "200"})
    assert result.exit_code == 0, result.output
    return normalise(result.output)


def surface() -> dict[str, list[str]]:
    """Map every command path to its sorted option names."""
    found: dict[str, list[str]] = {}

    def walk(command: Any, path: list[str]) -> None:
        names = {name for param in command.params for name in (*param.opts, *param.secondary_opts)}
        found[" ".join(path)] = sorted(names)
        for name, child in getattr(command, "commands", {}).items():
            walk(child, [*path, name])

    walk(typer.main.get_command(app), [])
    return found


@pytest.mark.parametrize("command", HELP_COMMANDS, ids=" ".join)
def test_help_states_definition(command: list[str]) -> None:
    """Kind: new. Each brief command's help carries the definition."""
    assert DEFINITION in help_text(command)


@pytest.mark.parametrize("guide", GUIDES)
def test_guides_carry_definition(guide: str) -> None:
    """Kind: new. Each guide states the definition exactly once."""
    text = normalise((ROOT / guide).read_text())
    assert text.count(DEFINITION) == 1


def test_no_text_calls_brief_a_summary() -> None:
    """Kind: new. No guide or help calls the brief a summary, except in the definition."""
    pattern = re.compile(r"brief (is|as) (a )?summar|summary of the brief|brief summary", re.I)
    texts = [normalise((ROOT / guide).read_text()) for guide in GUIDES]
    texts += [help_text(command) for command in HELP_COMMANDS]
    for text in texts:
        assert not pattern.findall(text.replace(DEFINITION, ""))


def test_cli_surface_snapshot() -> None:
    """Kind: new (plan-workspace, contract 5.4). The surface must match the snapshot, which now
    carries `orca start`, `--placement` and `--project`; it guards the surface again once built.
    """
    stored = json.loads((SNAPSHOTS / "cli_surface.json").read_text())
    assert surface() == stored


def test_task_brief_json_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Kind: guard. The task brief JSON keeps its key set."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    install_feature_tdd()
    Path("request.md").write_text("Add CSV import.")
    args = ["plan", "create", "csv", "request.md", "--workflow", "feature-tdd", "--no-hitl"]
    assert run([*args, "--yes", "--json"]) == 0
    capsys.readouterr()
    assert run(["step", "brief", "csv", "intake", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)["result"]
    stored = json.loads((SNAPSHOTS / "task_brief_keys.json").read_text())
    assert sorted(result) == stored
