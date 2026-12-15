"""Reader selection and the reader value objects (domain, pure). Designs D3, D8, D9.

Contract@2 section 1. Modules of the feature are imported inside the tests, so a missing one
fails only that test.
"""

import importlib
from typing import Any

import pytest

DOMAIN = "orca_planner.bounded_context.workflow.domain"


def load(module: str, name: str) -> Any:
    try:
        return getattr(importlib.import_module(f"{DOMAIN}.{module}"), name)
    except (ModuleNotFoundError, AttributeError) as error:
        pytest.fail(f"behaviour missing: {module}.{name} not implemented ({error})")


def kinds() -> tuple[Any, Any]:
    """(ReaderKind, ReaderSetting): the contract lists both among the reader value objects."""
    return load("value_objects.reader_kind", "ReaderKind"), load(
        "value_objects.reader_kind", "ReaderSetting"
    )


@pytest.mark.parametrize(
    ("orca", "setting", "key", "expected"),
    [
        pytest.param(True, None, False, "worker", id="unset-orca-no-key"),
        pytest.param(True, None, True, "worker", id="unset-orca-key"),
        pytest.param(False, None, False, "none", id="unset-no-orca-no-key"),
        pytest.param(False, None, True, "none", id="unset-no-orca-key-never-selects-api"),
        pytest.param(True, "worker", False, "worker", id="worker-orca"),
        pytest.param(True, "worker", True, "worker", id="worker-orca-key"),
        pytest.param(False, "worker", False, "none", id="worker-no-orca"),
        pytest.param(False, "worker", True, "none", id="worker-no-orca-key"),
        pytest.param(True, "api", True, "api", id="api-key-orca"),
        pytest.param(False, "api", True, "api", id="api-key-no-orca"),
        pytest.param(True, "api", False, "none", id="api-no-key-orca"),
        pytest.param(False, "api", False, "none", id="api-no-key-no-orca"),
    ],
)
def test_d8_selection_table(orca: bool, setting: str | None, key: bool, expected: str) -> None:
    """[new] D8: ReaderSelection.choose picks worker, api or none from the three facts."""
    selection = load("services.reader_selection", "ReaderSelection")
    kind, reader_setting = kinds()

    chosen = selection.choose(
        orca_available=orca,
        reader_setting=None if setting is None else reader_setting(setting),
        key_present=key,
    )

    assert chosen == kind(expected)


@pytest.mark.parametrize(
    ("value", "needs_repo", "opens_worktree"),
    [
        pytest.param("child", False, True, id="child"),
        pytest.param("current", False, False, id="current"),
        pytest.param("top-level", True, True, id="top-level"),
    ],
)
def test_d3_reader_placement_rules(value: str, needs_repo: bool, opens_worktree: bool) -> None:
    """[new] D3: only top-level needs a repo; only current opens no worktree."""
    placement = load("value_objects.reader_placement", "ReaderPlacement")(value)

    assert placement.needs_repo is needs_repo
    assert placement.opens_worktree is opens_worktree


@pytest.mark.parametrize("value", ["rd-ab12cd34", "A_b-9", "x" * 64])
def test_d9_read_handle_accepts_safe_values(value: str) -> None:
    """[new] D9: letters, digits, underscore and dash up to 64 characters form a handle."""
    assert load("value_objects.read_handle", "ReadHandle")(value).value == value


@pytest.mark.parametrize("value", ["", "has space", "../escape", "x" * 65, "rd/ab"])
def test_d9_read_handle_refuses_unsafe_values(value: str) -> None:
    """[new] D9: anything else is InvalidReadHandle (a handle is later used as a path)."""
    from orca_planner.exceptions.workflow_errors import InvalidReadHandle

    handle = load("value_objects.read_handle", "ReadHandle")

    with pytest.raises(InvalidReadHandle):
        handle(value)


def test_d9_worker_errors_carry_their_message() -> None:
    """[new] D9: the timeout message names the limit; the failure keeps the worker's reason."""
    from orca_planner.exceptions.workflow_errors import VisionWorkerFailed, VisionWorkerTimeout

    assert "within 300 seconds" in str(VisionWorkerTimeout(300.0, "rd-ab12cd34"))
    assert "unreadable" in str(VisionWorkerFailed("unreadable", "worker_reported", "rd-ab12cd34"))
