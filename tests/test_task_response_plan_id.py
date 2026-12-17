"""CLI responses of `task show` and `task list` carry `plan_id` second (F1)."""

from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    TaskDto,
    TaskSummaryDto,
)
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.interfaces.cli.responses.task_response import TaskResponse, TaskSummaryResponse


def a_task() -> Task:
    return Task.create("t", "Build t.", hitl=False)


def test_task_response_has_the_plan_id_after_the_id() -> None:
    """Kind: new. F1. The JSON of `task show` names the plan right after the task."""
    response = TaskResponse.model_validate(TaskDto.from_task(a_task(), "current", plan_id="p"))  # type: ignore[call-arg]
    dumped = response.model_dump(mode="json")
    assert list(dumped)[:2] == ["id", "plan_id"]
    assert dumped["plan_id"] == "p"


def test_task_summary_response_has_the_plan_id_after_the_id() -> None:
    """Kind: new. F1. Each entry of `task list` names its plan."""
    response = TaskSummaryResponse.model_validate(TaskSummaryDto.from_task(a_task(), plan_id="p"))  # type: ignore[call-arg]
    dumped = response.model_dump(mode="json")
    assert list(dumped)[:2] == ["id", "plan_id"]
    assert dumped["plan_id"] == "p"


def test_responses_keep_a_null_plan_id_for_an_orphan() -> None:
    """Kind: new. F1, Q-003. The key stays and its value is `null`."""
    shown = TaskResponse.model_validate(TaskDto.from_task(a_task(), "current", plan_id=None))  # type: ignore[arg-type]
    listed = TaskSummaryResponse.model_validate(TaskSummaryDto.from_task(a_task(), plan_id=None))  # type: ignore[arg-type]
    assert shown.model_dump(mode="json")["plan_id"] is None
    assert listed.model_dump(mode="json")["plan_id"] is None
