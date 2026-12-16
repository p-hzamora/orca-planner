"""`plan create` (empty plan or one-task shortcut), `task create --plan` and `task delete` (D9, AC4).

Guards drive only the one-task shortcut `plan create ID request.md --workflow W`, which works
before and after the rename. Everything else is new vocabulary.
"""

from pathlib import Path
from typing import Any

import pytest
from rename_support import call, plan_file, request, text_of
from rename_support import isolated as isolated  # noqa: F401  (fixture)


def _shortcut(capsys: pytest.CaptureFixture[str], plan_id: str, *extra: str, code: int = 0) -> Any:
    return call(
        capsys, "plan", "create", plan_id, request(plan_id), "--workflow", "standalone@1",
        *extra, "--yes", code=code,
    )  # fmt: skip


def test_one_task_shortcut_is_saved_then_unchanged(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: guard. D9 (shortcut). `plan create ID file --workflow W` saves once, repeats as unchanged."""
    first = _shortcut(capsys, "solo", "--no-hitl")
    assert first["outcome"] == "saved"
    assert _shortcut(capsys, "solo", "--no-hitl")["outcome"] == "unchanged"


def test_one_task_shortcut_with_another_hitl_is_refused(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: guard. D9 (shortcut). A different `--hitl` for the same ID is `plan_exists`."""
    _shortcut(capsys, "solo", "--no-hitl")
    error = _shortcut(capsys, "solo", "--hitl", code=1)
    assert error["code"] == "plan_exists"


def test_one_task_shortcut_makes_a_plan_with_one_task_of_the_same_name(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D9 A. Plan `solo` has exactly one task `solo`; the plan stays open."""
    _shortcut(capsys, "solo", "--no-hitl")
    shown = call(capsys, "plan", "show", "solo")
    assert list(shown["tasks"]) == ["solo"]
    assert shown["order"] == ["solo"]
    assert shown["open"] is True
    assert [t["id"] for t in call(capsys, "task", "list")["tasks"]] == ["solo"]


def test_plan_create_without_a_file_makes_an_empty_open_plan(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D9, contract 3. No request file: an open plan with no tasks and no links."""
    created = call(capsys, "plan", "create", "svc", "--no-hitl", "--yes")
    assert created["outcome"] == "saved"
    shown = call(capsys, "plan", "show", "svc")
    assert (shown["open"], shown["tasks"], shown["links"], shown["hitl"]) == (True, {}, [], False)
    assert call(capsys, "plan", "create", "svc", "--no-hitl", "--yes")["outcome"] == "unchanged"
    assert call(capsys, "plan", "create", "svc", "--hitl", "--yes", code=1)["code"] == "plan_exists"


def test_task_create_grows_an_open_plan_and_takes_creates_a_link(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D9 B. Two tasks; `--takes FROM:OUTPUT` records an after-output link."""
    call(capsys, "plan", "create", "svc", "--no-hitl", "--yes")
    call(capsys, "task", "create", "api", request("api"), "--workflow", "producer@1",
         "--plan", "svc", "--yes")  # fmt: skip
    call(capsys, "task", "create", "backend", request("backend"), "--workflow", "consumer@1",
         "--plan", "svc", "--takes", "api:contract", "--yes")  # fmt: skip
    shown = call(capsys, "plan", "show", "svc")
    assert list(shown["tasks"]) == ["api", "backend"]
    assert shown["links"] == [
        {"from_task": "api", "to_task": "backend", "outputs": ["contract"],
         "mode": "after-output", "metadata": {}}
    ]  # fmt: skip
    assert shown["ready"] == ["api:contract"]
    assert "backend:use" in shown["blocked"]


def test_task_create_repeated_is_unchanged(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. Contract 7. Repeating the same `task create` adds nothing."""
    call(capsys, "plan", "create", "svc", "--no-hitl", "--yes")
    args = ("task", "create", "api", request("api"), "--workflow", "producer@1")
    args = (*args, "--plan", "svc", "--yes")
    assert call(capsys, *args)["outcome"] == "saved"
    assert call(capsys, *args)["outcome"] == "unchanged"
    assert list(call(capsys, "plan", "show", "svc")["tasks"]) == ["api"]


def test_task_create_without_plan_is_a_usage_error(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D9 C. Every task belongs to a plan: `--plan` is required, nothing is written."""
    output = text_of(capsys, "task", "create", "t3", request("t3"), "--workflow", "standalone@1",
                     "--yes", code=2)  # fmt: skip
    assert "--plan" in output
    assert call(capsys, "task", "list")["tasks"] == []


def test_task_create_for_an_unknown_plan_is_refused(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D9 D. `unknown_plan`, naming `nope`; no task is written."""
    error = call(capsys, "task", "create", "t", request("t"), "--workflow", "standalone@1",
                 "--plan", "nope", "--yes", code=1)  # fmt: skip
    assert error["code"] == "unknown_plan"
    assert "nope" in error["message"]
    assert call(capsys, "task", "list")["tasks"] == []


def test_task_create_in_a_compiled_plan_is_refused_as_sealed(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. Contract 7. A compiled plan is closed: `plan_sealed`, exit 1."""
    call(capsys, "plan", "compile", plan_file("p", {"a": "standalone"}), "--yes")
    error = call(capsys, "task", "create", "late", request("late"), "--workflow", "standalone@1",
                 "--plan", "p", "--yes", code=1)  # fmt: skip
    assert error["code"] == "plan_sealed"
    assert [t["id"] for t in call(capsys, "task", "list")["tasks"]] == ["a"]


def test_task_create_with_a_takes_nobody_produces_is_refused_and_leaves_nothing(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. Contract 1.A. `--takes` an output the producer lacks: `invalid_plan`, no task."""
    call(capsys, "plan", "create", "svc", "--no-hitl", "--yes")
    call(capsys, "task", "create", "api", request("api"), "--workflow", "producer@1",
         "--plan", "svc", "--yes")  # fmt: skip
    error = call(capsys, "task", "create", "backend", request("backend"), "--workflow",
                 "consumer@1", "--plan", "svc", "--takes", "api:nope", "--yes", code=1)  # fmt: skip
    assert error["code"] == "invalid_plan"
    assert list(call(capsys, "plan", "show", "svc")["tasks"]) == ["api"]


def test_task_in_a_plan_is_never_deleted(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. Q-003. `task delete` of a task in a plan is `task_in_plan`, `--force` or not."""
    call(capsys, "plan", "compile", plan_file("p", {"a": "standalone"}), "--yes")
    for extra in ((), ("--force",)):
        error = call(capsys, "task", "delete", "a", *extra, "--yes", code=1)
        assert error["code"] == "task_in_plan"
        assert error["metadata"] == {"task_id": "a", "plan_id": "p"}
    assert call(capsys, "task", "show", "a")["id"] == "a"


def test_deleting_an_unknown_task_is_unknown_task(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. Contract 6. The refusal order starts with `unknown_task`."""
    assert call(capsys, "task", "delete", "ghost", "--yes", code=1)["code"] == "unknown_task"
