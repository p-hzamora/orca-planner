"""The coordinator prompt `coordinator_prompt@1` (contract section 7): AC6 and AC7.

The renderer is a pure function. It is imported inside each test, so a missing module fails
that test and not the whole file's collection. The snapshots were written by hand from the
contract's template wording and are frozen: never regenerate them from the renderer.
"""

from pathlib import Path
from typing import Any

import pytest
from _pending import pending

SNAPSHOTS = Path(__file__).parent / "snapshots"
MODULE = "orca_planner.bounded_context.planning.domain.services.coordinator_prompt"

PLAN = ("plan", "plan-x", "/store/.orca-planner", "/store", "file")
PROGRAM = ("program", "prog-y", "/store/.orca-planner", "/store", "file")
SQLITE = ("plan", "plan-x", "/store/.orca-planner/plans.sqlite3", "/store", "sqlite")


def render(*args: Any) -> str:
    return str(pending(MODULE, "render_coordinator_prompt")(*args))


@pytest.mark.parametrize(
    ("args", "snapshot"),
    [
        pytest.param(PLAN, "coordinator_prompt@1.plan.txt", id="plan"),
        pytest.param(PROGRAM, "coordinator_prompt@1.program.txt", id="program"),
        pytest.param(SQLITE, "coordinator_prompt@1.plan.sqlite.txt", id="plan-sqlite"),
    ],
)
def test_prompt_matches_the_frozen_snapshot_and_is_deterministic(
    args: tuple[str, ...], snapshot: str
) -> None:
    """Kind: new. TC5, AC7. Byte-identical to the snapshot; rendering twice gives the same text."""
    text = render(*args)
    assert text == (SNAPSHOTS / snapshot).read_text()
    assert render(*args) == text
    assert text.endswith("\n") and not text.endswith("\n\n")


def test_template_is_versioned() -> None:
    """Kind: new. AC7. The version constant is the one the header and the receipt carry."""
    version = pending(MODULE, "TEMPLATE_VERSION")
    assert version == "coordinator_prompt@1"
    assert render(*PLAN).splitlines()[0] == f"=== ORCA-PLANNER COORDINATOR ({version}) ==="


@pytest.mark.parametrize("args", [PLAN, PROGRAM, SQLITE], ids=["plan", "program", "sqlite"])
def test_prompt_carries_the_loop_in_order_and_the_store_on_every_command(
    args: tuple[str, ...],
) -> None:
    """Kind: new. TC5, AC6. The loop rules come in order; every command names store and project."""
    kind, subject, store, project, backend = args
    text = render(*args)
    marks = ("instructions", "orca dispatch", "end your turn", "worker_done", "task complete")
    positions = [text.index(s) for s in (*marks, "repeat")]
    assert positions == sorted(positions)
    globals_ = f"--store {store} --project {project}"
    if backend == "sqlite":
        globals_ = f"--backend sqlite --store {store} --project {project}"
    for line in (ln for ln in text.splitlines() if "orca-planner " in ln):
        assert globals_ in line, line
    assert f"Plan store: {store}" in text
    assert f"Project root: {project}" in text
    assert f"Storage backend: {backend}" in text
    assert subject in text
    assert "orchestration run-create" in text and "orchestration run-use" in text
    target = f"--program {subject}" if kind == "program" else f"instructions {subject}"
    assert target in text


def test_prompt_quotes_paths_with_spaces_in_commands_but_not_in_the_info_lines() -> None:
    """Kind: new. Contract section 7. `Q` is shlex.quote; the info lines use the raw value."""
    text = render("plan", "plan-x", "/my store/plans.db", "/my project", "file")
    assert "Plan store: /my store/plans.db" in text
    assert "Project root: /my project" in text
    assert "--store '/my store/plans.db' --project '/my project'" in text
    assert "--store /my store" not in text
