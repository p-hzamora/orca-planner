"""The coordinator prompt `coordinator_prompt@2` (contract 2.8): AC7, AC12.

The snapshots were written by hand from the contract's frozen template and are never
regenerated from the renderer. `PromptSubject` is gone: the prompt is always for a plan.
"""

import importlib
from pathlib import Path

import pytest

MODULE = "orca_planner.bounded_context.planning.domain.services.coordinator_prompt"
SNAPSHOTS = Path(__file__).parent / "snapshots"

FILE = ("plan-x", "/store/.orca-planner", "/store", "file")
SQLITE = ("plan-x", "/store/.orca-planner/plans.sqlite3", "/store", "sqlite")


def render(*args: str) -> str:
    return importlib.import_module(MODULE).render_coordinator_prompt(*args)


@pytest.mark.parametrize(
    ("args", "snapshot"),
    [
        pytest.param(FILE, "coordinator_prompt@2.plan.txt", id="file"),
        pytest.param(SQLITE, "coordinator_prompt@2.plan.sqlite.txt", id="sqlite"),
    ],
)
def test_prompt_matches_the_frozen_snapshot_and_is_deterministic(
    args: tuple[str, ...], snapshot: str
) -> None:
    """Kind: new. AC12. Byte-identical to the snapshot; two renders agree; one trailing newline."""
    text = render(*args)
    assert text == (SNAPSHOTS / snapshot).read_text()
    assert render(*args) == text
    assert text.endswith("\n") and not text.endswith("\n\n")


def test_template_version_and_header() -> None:
    """Kind: new. AC12. Version bumped to @2; the header and the preamble marker carry it."""
    module = importlib.import_module(MODULE)
    assert module.TEMPLATE_VERSION == "coordinator_prompt@2"
    assert module.PREAMBLE_MARKER == "=== ORCA-PLANNER COORDINATOR (coordinator_prompt@2) ==="
    assert render(*FILE).splitlines()[0] == module.PREAMBLE_MARKER


def test_prompt_says_dispatch_ready_steps_and_record_worker_done_in_order() -> None:
    """Kind: new. AC12. The loop names its actions in order, with the new step commands."""
    text = render(*FILE)
    marks = (
        "instructions plan-x --json",
        "dispatch ready steps",
        "end your turn",
        "worker_done",
        "step complete TASK STEP ASSIGNMENT",
        "step fail TASK STEP ASSIGNMENT",
        "decision resolve TASK NODE BRANCH",
    )
    positions = [text.index(mark) for mark in marks]
    assert positions == sorted(positions)
    assert "task complete" not in text and "--program" not in text


def test_every_orca_planner_command_carries_the_global_options() -> None:
    """Kind: new. AC12. Store, project (and backend) follow `orca-planner` on every command line."""
    for args, globals_ in (
        (FILE, "--store /store/.orca-planner --project /store"),
        (SQLITE, "--backend sqlite --store /store/.orca-planner/plans.sqlite3 --project /store"),
    ):
        text = render(*args)
        commands = [ln for ln in text.splitlines() if "orca-planner --" in ln]
        assert commands
        assert all(globals_ in line for line in commands)


def test_prompt_quotes_paths_with_spaces_but_not_the_info_lines() -> None:
    """Kind: new. Contract 2.8. The commands use `shlex.quote`; the info lines print the raw value."""
    text = render("plan-x", "/my store/plans.db", "/my project", "file")
    assert "Plan store: /my store/plans.db" in text
    assert "--store '/my store/plans.db' --project '/my project'" in text


def test_prompt_subject_is_gone_and_there_is_no_program_wording() -> None:
    """Kind: new. AC2, AC12. No `PromptSubject`; the text never says program."""
    assert not hasattr(importlib.import_module(MODULE), "PromptSubject")
    assert "program" not in render(*FILE).lower()
