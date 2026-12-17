"""Step and decision commands answer with the owning plan (B4).

`WorkflowHandler` feeds `step claim|complete|fail|retry`, `decision resolve` and friends; each
now names the plan of the task in its answer, and a task with no plan is `unknown_plan`.
"""

from pathlib import Path

import pytest
from plan_cli_support import call, make_orphan, make_plan, snapshot
from plan_cli_support import project as project  # noqa: F401  (fixture)


def test_step_commands_name_the_plan(capsys: pytest.CaptureFixture[str], project: Path) -> None:
    """Kind: new. B4. Claim, fail, retry and complete answer with `plan_id`."""
    make_plan(capsys, "p", {"a": "one"})
    claimed = call(capsys, "step", "claim", "a", "one", "c-1", "--worker", "w", "--yes")
    assert claimed["steps"]["one"]["status"] == "claimed"
    assert claimed.get("plan_id") == "p"
    failed = call(capsys, "step", "fail", "a", "one", "c-1", "boom", "--yes")
    assert failed.get("plan_id") == "p"
    retried = call(capsys, "step", "retry", "a", "one", "c-1", "--yes")
    assert retried.get("plan_id") == "p"
    call(capsys, "step", "claim", "a", "one", "c-2", "--worker", "w", "--yes")
    Path("evidence.json").write_text('{"outputs": {"done_out": "x"}, "criteria": {"done": "ok"}}')
    done = call(capsys, "step", "complete", "a", "one", "c-2", "evidence.json", "--yes")
    assert done["steps"]["one"]["status"] == "completed"
    assert done.get("plan_id") == "p"


def test_decision_resolve_names_the_plan(capsys: pytest.CaptureFixture[str], project: Path) -> None:
    """Kind: new. B4. `decision resolve` answers with `plan_id`."""
    make_plan(capsys, "h", {"d": "choose"}, hitl=True)
    resolved = call(capsys, "decision", "resolve", "d", "pick", "left", "--yes")
    assert resolved["gates"]["pick"]["resolution"] == "left"
    assert resolved.get("plan_id") == "h"


@pytest.mark.parametrize(
    ("workflow", "argv"),
    [
        ("one", ("step", "claim", "lost", "one", "c-1", "--worker", "w", "--yes")),
        ("choose", ("decision", "resolve", "lost", "pick", "left", "--yes")),
    ],
    ids=["step-claim", "decision-resolve"],
)
def test_a_task_without_a_plan_is_unknown_plan(
    capsys: pytest.CaptureFixture[str], project: Path, workflow: str, argv: tuple[str, ...]
) -> None:
    """Kind: new. B4, contract 5. Working on an orphan task is `unknown_plan` and changes nothing."""
    make_orphan(capsys, "lost", workflow, hitl=workflow == "choose")
    before = snapshot()
    assert call(capsys, *argv, code=1)["code"] == "unknown_plan"
    assert snapshot() == before
