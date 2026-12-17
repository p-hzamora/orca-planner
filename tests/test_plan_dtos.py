"""Application DTOs of the follow-up (P2): `plan_id` on task DTOs and the new plan DTOs."""

import dataclasses
import importlib
from typing import Any

import pytest

from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    TaskDto,
    TaskSummaryDto,
)
from orca_planner.bounded_context.planning.domain.entities.task import Task

DTOS = "orca_planner.bounded_context.planning.application.dtos"


def field_names(cls: type) -> list[str]:
    """Declared fields in order, for a dataclass or a pydantic model."""
    if dataclasses.is_dataclass(cls):
        return [f.name for f in dataclasses.fields(cls)]
    return list(cls.model_fields)  # type: ignore[attr-defined]


def dto(module: str, name: str) -> Any:
    return getattr(importlib.import_module(f"{DTOS}.{module}"), name)


def a_task() -> Task:
    return Task.create("t", "Build t.", hitl=False)


def test_task_dto_carries_the_plan_id_second() -> None:
    """Kind: new. P2. `from_task(..., plan_id=...)` fills `plan_id`, declared right after `id`."""
    built = TaskDto.from_task(a_task(), "current", plan_id="p")
    assert (built.id, built.plan_id) == ("t", "p")
    assert field_names(TaskDto)[:2] == ["id", "plan_id"]


def test_task_dto_needs_the_plan_id_by_keyword() -> None:
    """Kind: new. P2. No default: a caller that forgets the plan fails loudly."""
    with pytest.raises(TypeError):
        TaskDto.from_task(a_task(), "current")  # type: ignore[call-arg]


def test_task_dto_of_an_orphan_has_no_plan() -> None:
    """Kind: new. P2, Q-003. `plan_id=None` is kept as `None`."""
    assert TaskDto.from_task(a_task(), "current", plan_id=None).plan_id is None  # type: ignore[arg-type]


def test_task_summary_dto_carries_the_plan_id_second() -> None:
    """Kind: new. P2. Same for the list entry."""
    built = TaskSummaryDto.from_task(a_task(), plan_id="p")
    assert (built.id, built.plan_id) == ("t", "p")
    assert field_names(TaskSummaryDto)[:2] == ["id", "plan_id"]
    with pytest.raises(TypeError):
        TaskSummaryDto.from_task(a_task())  # type: ignore[call-arg]


@pytest.mark.parametrize(
    ("module", "name", "fields"),
    [
        ("plan_dto", "PlanSummaryDto", ["plan_id", "open", "hitl", "task_count", "finished_count"]),
        ("plan_dto", "PlanListDto", ["plans"]),
        (
            "deleted_plan_dto",
            "DeletedPlanDto",
            ["plan_id", "tasks", "links", "evidence_files", "pins", "runs", "receipt", "outcome"],
        ),
        ("edited_task_dto", "EditedTaskDto", ["id", "plan_id", "outcome", "workflow"]),
    ],
)
def test_new_dtos_have_the_contract_fields(module: str, name: str, fields: list[str]) -> None:
    """Kind: new. P2. Field names and order are the JSON keys of the new commands."""
    assert field_names(dto(module, name)) == fields


def test_deleted_plan_dto_is_frozen_and_holds_what_was_removed() -> None:
    """Kind: new. P2. An immutable record of one deletion (or of the dry run: `planned`)."""
    deleted = dto("deleted_plan_dto", "DeletedPlanDto")(
        plan_id="p", tasks=2, links=1, evidence_files=3, pins=2, runs=1, receipt=True,
        outcome="deleted",
    )  # fmt: skip
    assert (deleted.plan_id, deleted.tasks, deleted.receipt, deleted.outcome) == (
        "p", 2, True, "deleted",
    )  # fmt: skip
    with pytest.raises(Exception):  # noqa: B017  (frozen: pydantic or dataclass error)
        deleted.tasks = 5


def test_plan_list_dto_holds_its_summaries_in_order() -> None:
    """Kind: new. P2. `PlanListDto.plans` is a tuple of `PlanSummaryDto`."""
    summary = dto("plan_dto", "PlanSummaryDto")
    listed = dto("plan_dto", "PlanListDto")(
        plans=(
            summary(plan_id="a", open=True, hitl=False, task_count=1, finished_count=0),
            summary(plan_id="b", open=False, hitl=True, task_count=2, finished_count=2),
        )
    )
    assert [p.plan_id for p in listed.plans] == ["a", "b"]
    assert isinstance(listed.plans, tuple)
