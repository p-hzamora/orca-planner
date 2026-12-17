"""`WorkerPlacement`: where a dispatched worker's worktree goes (contract section 2)."""

import pytest

from orca_planner.bounded_context.planning.domain.entities.worker_placement import (
    WorkerPlacement,
)
from orca_planner.exceptions.planning_errors import InvalidPlacement


@pytest.mark.parametrize("value", ["child", "current", "top-level"])
def test_parse_accepts_each_placement_by_its_value(value: str) -> None:
    """Kind: new. R1."""
    assert WorkerPlacement.parse(value).value == value


@pytest.mark.parametrize("value", ["sibling", "", "Child", "top_level", "new-child"])
def test_parse_refuses_anything_else_with_invalid_placement(value: str) -> None:
    """Kind: new. AC2. The error carries the bad value and the allowed list."""
    with pytest.raises(InvalidPlacement) as raised:
        WorkerPlacement.parse(value)
    assert value in str(raised.value)


@pytest.mark.parametrize(
    ("value", "needs_repo", "accepts_creation_flags"),
    [
        pytest.param("child", False, True, id="child"),
        pytest.param("current", False, False, id="current"),
        pytest.param("top-level", True, True, id="top-level"),
    ],
)
def test_placement_rules(value: str, needs_repo: bool, accepts_creation_flags: bool) -> None:
    """Kind: new. AC1b. Only top-level needs a repo; only current takes no creation flags.

    A child takes a repo when one is given (it nests under the coordinator from another repo);
    accepts_creation_flags is what lets it through.
    """
    parsed = WorkerPlacement.parse(value)
    assert parsed.needs_repo is needs_repo
    assert parsed.accepts_creation_flags is accepts_creation_flags
