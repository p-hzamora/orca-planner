"""Every refusal of `plan delete` and `task edit` leaves the store byte-equal (T23).

One parametrised test: each case builds the state that triggers one refusal, runs the command
and compares a snapshot of the whole project store (records, events, evidence, pins, runs,
receipts, SQLite dump) before and after. The dry run of `plan delete` is no refusal but must
not change anything either.
"""

from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pytest
from plan_cli_support import (
    bind_receipt,
    call,
    claim_step,
    compile_plan,
    finish_task,
    make_orphan,
    make_plan,
    populated,
    snapshot,
    write_request,
)
from plan_cli_support import project as project  # noqa: F401  (fixture)

Setup = Callable[[pytest.CaptureFixture[str]], None]


class Refusal(NamedTuple):
    setup: Setup
    argv: tuple[str, ...]
    status: int
    code: str
    fragment: str = ""


def nothing(capsys: pytest.CaptureFixture[str]) -> None:
    write_request("r2.md", "Changed.")


def step_active(capsys: pytest.CaptureFixture[str]) -> None:
    make_plan(capsys, "p", {"a": "one"})
    claim_step(capsys, "a", "one")


def unfinished(capsys: pytest.CaptureFixture[str]) -> None:
    populated(capsys, "p", finished=False)


def finished(capsys: pytest.CaptureFixture[str]) -> None:
    populated(capsys, "p")


def bound_empty(capsys: pytest.CaptureFixture[str]) -> None:
    make_plan(capsys, "p")
    bind_receipt(capsys, "p")


def editable(capsys: pytest.CaptureFixture[str]) -> None:
    make_plan(capsys, "p", {"a": "one", "b": "takes-done"}, takes={"b": "a:done_out"})
    write_request("r2.md", "Changed.")


def started(capsys: pytest.CaptureFixture[str]) -> None:
    editable(capsys)
    claim_step(capsys, "a", "one")


def evidence(capsys: pytest.CaptureFixture[str]) -> None:
    editable(capsys)
    finish_task(capsys, "a")


def sealed(capsys: pytest.CaptureFixture[str]) -> None:
    compile_plan(capsys, "p", {"a": "one"})
    write_request("r2.md", "Changed.")


def breaks_a_link(capsys: pytest.CaptureFixture[str]) -> None:
    make_plan(capsys, "p", {"a": "two-out", "b": "takes-extra"}, takes={"b": "a:extra_out"})


def orphan(capsys: pytest.CaptureFixture[str]) -> None:
    make_orphan(capsys, "a")
    write_request("r2.md", "Changed.")


REFUSALS: dict[str, Refusal] = {
    "delete-unknown-plan": Refusal(
        nothing, ("plan", "delete", "ghost", "--yes"), 1, "unknown_plan"
    ),
    "delete-step-active": Refusal(
        step_active, ("plan", "delete", "p", "--force", "--yes"), 1, "plan_step_active"
    ),
    "delete-unfinished": Refusal(
        unfinished, ("plan", "delete", "p", "--yes"), 1, "plan_unfinished"
    ),
    "delete-finished": Refusal(finished, ("plan", "delete", "p", "--yes"), 1, "plan_finished"),
    "delete-bound": Refusal(bound_empty, ("plan", "delete", "p", "--yes"), 1, "plan_bound"),
    "delete-dry-run": Refusal(
        finished, ("plan", "delete", "p", "--force"), 2, "confirmation_required"
    ),
    "edit-unknown-task": Refusal(
        nothing, ("task", "edit", "ghost", "--request", "r2.md", "--yes"), 1, "unknown_task"
    ),
    "edit-without-option": Refusal(
        editable, ("task", "edit", "a", "--yes"), 2, "invalid_usage", fragment="--request"
    ),
    "edit-without-yes": Refusal(
        editable, ("task", "edit", "a", "--request", "r2.md"), 2, "confirmation_required"
    ),
    "edit-claimed": Refusal(
        started, ("task", "edit", "a", "--request", "r2.md", "--yes"), 1, "task_started"
    ),
    "edit-evidence": Refusal(
        evidence, ("task", "edit", "a", "--request", "r2.md", "--yes"), 1, "task_started"
    ),
    "edit-sealed-plan": Refusal(
        sealed, ("task", "edit", "a", "--request", "r2.md", "--yes"), 1, "plan_sealed"
    ),
    "edit-breaks-a-link": Refusal(
        breaks_a_link, ("task", "edit", "a", "--workflow", "one@1", "--yes"), 1, "invalid_plan"
    ),
    "edit-without-plan": Refusal(
        orphan, ("task", "edit", "a", "--request", "r2.md", "--yes"), 1, "unknown_plan"
    ),
}


@pytest.mark.parametrize("case", REFUSALS)
def test_refusals_change_nothing(
    capsys: pytest.CaptureFixture[str], project: Path, case: str
) -> None:
    """Kind: new. T23. The refusal carries its code and exit status, and the store is equal."""
    refusal = REFUSALS[case]
    refusal.setup(capsys)
    before = snapshot()
    error = call(capsys, *refusal.argv, code=refusal.status)
    assert error["code"] == refusal.code
    assert refusal.fragment in error["message"]
    assert snapshot() == before
