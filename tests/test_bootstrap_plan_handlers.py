"""The composition root wires the new handlers (F4)."""

import dataclasses
from pathlib import Path

import pytest
from plan_cli_support import call, captured_handlers
from plan_cli_support import project as project  # noqa: F401  (fixture)

from orca_planner.interfaces.cli.bootstrap import Handlers


def test_handlers_end_with_the_three_new_fields() -> None:
    """Kind: new. F4. `list_plans`, `delete_plan` and `edit_task` are appended last."""
    names = [field.name for field in dataclasses.fields(Handlers)]
    assert names[-3:] == ["list_plans", "delete_plan", "edit_task"]


def test_build_wires_each_handler_with_its_ports(
    capsys: pytest.CaptureFixture[str], project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new. F4. `ListPlansHandler(adapter)`, `DeletePlanHandler(adapter, catalog,
    archive, receipts)` and `EditTaskHandler(adapter, catalog)`, sharing the catalog."""
    built = captured_handlers(monkeypatch)
    call(capsys, "task", "list")
    handlers = built[-1]
    assert type(handlers.list_plans).__name__ == "ListPlansHandler"
    assert type(handlers.delete_plan).__name__ == "DeletePlanHandler"
    assert type(handlers.edit_task).__name__ == "EditTaskHandler"
    delete = handlers.delete_plan
    assert type(delete.receipts).__name__ == "WorkspaceReceiptsAdapter"
    assert type(delete.catalog) is type(handlers.delete_task.catalog)
    assert type(delete.archive) is type(handlers.delete_task.archive)
    assert type(handlers.edit_task.catalog) is type(delete.catalog)
    assert type(handlers.bind_plan.receipts) is type(delete.receipts)
