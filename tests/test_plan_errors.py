"""Error classes of `plan delete` and `task edit` (P1, contract 4)."""

import importlib
from typing import Any

import pytest


def errors() -> Any:
    """The error module, imported when a test runs so a missing class fails that test only."""
    return importlib.import_module("orca_planner.exceptions.planning_errors")


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("PlanStepActive", "plan_step_active"),
        ("PlanUnfinished", "plan_unfinished"),
        ("PlanFinished", "plan_finished"),
        ("PlanBoundToWorkspace", "plan_bound"),
        ("TaskStarted", "task_started"),
    ],
)
def test_new_errors_carry_their_code(name: str, code: str) -> None:
    """Kind: new. P1. Each new refusal has the code the CLI prints."""
    assert getattr(errors(), name).__error_code__ == code


def test_task_started_carries_task_and_reason() -> None:
    """Kind: new. P1. `TaskStarted(task_id, reason)`: both in the metadata and the message."""
    error = errors().TaskStarted("a", "claim on step 'one'")
    assert error.metadata == {"task_id": "a", "reason": "claim on step 'one'"}
    assert "a" in str(error) and "claim on step 'one'" in str(error)


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("UnknownPlan", "unknown_plan"),
        ("UnknownTask", "unknown_task"),
        ("PlanSealed", "plan_sealed"),
        ("InvalidPlan", "invalid_plan"),
        ("TaskInPlan", "task_in_plan"),
        ("PlanBound", "plan_bound"),
        ("InvalidRecord", "invalid_record"),
    ],
)
def test_existing_errors_keep_their_code(name: str, code: str) -> None:
    """Kind: guard. P1. The codes of the errors the new commands reuse do not change."""
    assert getattr(errors(), name).__error_code__ == code
