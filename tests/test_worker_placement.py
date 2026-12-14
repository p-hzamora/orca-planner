"""`WorkerPlacement`: where a dispatched worker's worktree goes (contract section 2).

Imports sit inside the tests so a missing module fails each test, not the collection.
"""

from typing import Any

import pytest
from _pending import pending

MODULE = "orca_planner.bounded_context.planning.domain.entities.worker_placement"
ERRORS = "orca_planner.exceptions.planning_errors"


def placement() -> Any:
    return pending(MODULE, "WorkerPlacement")


@pytest.mark.parametrize("value", ["child", "current", "top-level"])
def test_parse_accepts_each_placement_by_its_value(value: str) -> None:
    """Kind: new. R1."""
    assert placement().parse(value).value == value


@pytest.mark.parametrize("value", ["sibling", "", "Child", "top_level", "new-child"])
def test_parse_refuses_anything_else_with_invalid_placement(value: str) -> None:
    """Kind: new. AC2. The error carries the bad value and the allowed list."""
    invalid = pending(ERRORS, "InvalidPlacement")
    with pytest.raises(invalid) as raised:
        placement().parse(value)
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
    """Kind: new. AC1b. Only top-level needs a repo; only current takes no creation flags."""
    parsed = placement().parse(value)
    assert parsed.needs_repo is needs_repo
    assert parsed.accepts_creation_flags is accepts_creation_flags
