"""`plan compile` with `links:`: every task is created, and both link modes gate readiness.

Docstrings start with the design kind (`new` fails before the rename, `guard` passes before
and after) and the design id (D2..D5, AC4..AC6). Black-box through the CLI, both backends.
"""

import shutil
import sqlite3
from pathlib import Path

import pytest
from rename_support import (
    SERVICE_LINKS,
    SERVICE_TASKS,
    call,
    compile_service,
    complete_step,
    link,
    plan_file,
)
from rename_support import isolated as isolated  # noqa: F401  (fixture)


def test_compile_creates_every_task_of_the_plan(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D2, AC4. One task per plan node, all reachable by `task show`."""
    name = plan_file(
        "chain",
        {"a": "producer", "b": "consumer", "c": "consumer"},
        [link("a", "b", ["contract"]), link("a", "c", ["contract"])],
    )
    outcome = call(capsys, "plan", "compile", name, "--yes")
    assert outcome["id"] == "chain"
    assert outcome["outcome"] == "saved"
    assert sorted(outcome["tasks"]) == ["a", "b", "c"]
    for task in ("a", "b", "c"):
        assert call(capsys, "task", "show", task)["id"] == task
    assert [t["id"] for t in call(capsys, "task", "list")["tasks"]] == ["a", "b", "c"]


def test_compile_twice_is_unchanged_and_a_different_file_for_the_id_is_refused(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D2 (compile idempotent). Same file: unchanged; other content, same id: refused."""
    name = plan_file("svc", SERVICE_TASKS, SERVICE_LINKS)
    assert call(capsys, "plan", "compile", name, "--yes")["outcome"] == "saved"
    assert call(capsys, "plan", "compile", name, "--yes")["outcome"] == "unchanged"
    other = plan_file("svc", {"api": "producer"}, [], name="other.yaml")
    error = call(capsys, "plan", "compile", other, "--yes", code=1)
    assert error["code"] == "plan_exists"


def test_cycle_between_three_tasks_is_refused_and_nothing_is_created(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D2 (cycle refused). `invalid_plan` names every task of the cycle."""
    name = plan_file(
        "cycle",
        {"a": "producer", "b": "producer", "c": "producer"},
        [
            link("a", "b", ["api_done"]),
            link("b", "c", ["api_done"]),
            link("c", "a", ["api_done"]),
        ],
    )
    error = call(capsys, "plan", "compile", name, "--yes", code=1)
    assert error["code"] == "invalid_plan"
    assert {e["task"] for e in error["metadata"]["errors"]} == {"a", "b", "c"}
    assert call(capsys, "plan", "show", "cycle", code=1)["code"] == "unknown_plan"
    assert call(capsys, "task", "list")["tasks"] == []


def test_link_to_an_output_nobody_produces_names_task_and_output(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. AC4. Issue items carry `task` and `output`, not `plan`."""
    name = plan_file(
        "bad", {"api": "producer", "backend": "consumer"}, [link("api", "backend", ["nope"])]
    )
    error = call(capsys, "plan", "compile", name, "--yes", code=1)
    assert error["code"] == "invalid_plan"
    [issue] = error["metadata"]["errors"]
    assert (issue["task"], issue["output"]) == ("api", "nope")
    assert "plan" not in issue


def test_default_link_mode_is_after_output_and_shown_by_plan_show(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D5, AC6, AC11. A link without `mode` is `after-output`; keys use from_task/to_task."""
    compile_service(capsys)
    shown = call(capsys, "plan", "show", "svc")
    assert shown["links"][0] == {
        "from_task": "api",
        "to_task": "backend",
        "outputs": ["contract"],
        "mode": "after-output",
        "metadata": {},
    }
    assert shown["order"][0] == "api"


def test_link_metadata_is_carried_unchanged(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D5, AC11. Free metadata survives compile and is shown, never interpreted."""
    meta = {"owner": "platform", "nested": {"n": [1, 2]}}
    name = plan_file(
        "meta",
        {"api": "producer", "backend": "consumer"},
        [link("api", "backend", ["contract"], metadata=meta)],
    )
    call(capsys, "plan", "compile", name, "--yes")
    assert call(capsys, "plan", "show", "meta")["links"][0]["metadata"] == meta


def test_plan_show_payload_keys_and_order(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. AC11 (contract 2.6). The plan view has the frozen keys in the frozen order."""
    compile_service(capsys)
    shown = call(capsys, "plan", "show", "svc")
    assert list(shown) == [
        "id", "outcome", "hitl", "open", "order", "links", "done", "ready", "blocked",
        "tasks", "mermaid",
    ]  # fmt: skip
    assert shown["open"] is False
    assert set(shown["tasks"]) == {"api", "backend", "frontend"}
    api = shown["tasks"]["api"]
    assert list(api) == ["next_step", "workflow", "finished", "ready", "steps"]
    assert set(api["steps"]["contract"]) == {"status", "blockers"}
    assert shown["ready"] == ["api:contract"]
    assert set(shown["blocked"]) >= {"backend:use", "frontend:use"}


def test_after_output_consumer_is_ready_once_the_output_exists(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D4, AC6. The consumer waits only for the producing step, not the whole task."""
    compile_service(capsys)
    complete_step(capsys, "api", "contract", "c-1")
    shown = call(capsys, "plan", "show", "svc")
    assert {"backend:use", "frontend:use"} <= set(shown["ready"])
    assert shown["tasks"]["api"]["steps"]["rest"]["status"] == "pending"
    assert shown["tasks"]["api"]["finished"] is False


def test_after_task_gates_every_consumer_step_until_the_producer_task_is_finished(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D3, AC5. A consumer step that imports nothing still waits for the whole producer."""
    name = plan_file(
        "gate",
        {"api": "producer", "site": "standalone"},
        [link("api", "site", mode="after-task")],
    )
    call(capsys, "plan", "compile", name, "--yes")
    shown = call(capsys, "plan", "show", "gate")
    assert shown["links"][0]["mode"] == "after-task"
    assert "site:page" in shown["blocked"]
    assert "api:contract" in shown["blocked"]["site:page"]
    error = call(capsys, "step", "claim", "site", "page", "s-1", "--worker", "w", "--yes", code=1)
    assert error["code"] == "workflow_gate"
    complete_step(capsys, "api", "contract", "c-1")
    shown = call(capsys, "plan", "show", "gate")
    assert shown["blocked"]["site:page"] == ["api:rest"]
    complete_step(capsys, "api", "rest", "r-1")
    shown = call(capsys, "plan", "show", "gate")
    assert shown["tasks"]["api"]["finished"] is True
    assert "site:page" in shown["ready"]


def test_after_output_does_not_gate_a_consumer_step_that_imports_nothing(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D4, AC6. Contrast with after-task: an independent consumer step is ready at once."""
    name = plan_file(
        "loose",
        {"api": "producer", "backend": "consumer"},
        [link("api", "backend", ["contract"])],
    )
    call(capsys, "plan", "compile", name, "--yes")
    shown = call(capsys, "plan", "show", "loose")
    assert shown["blocked"]["backend:use"] == ["api:contract"]
    assert shown["tasks"]["backend"]["steps"]["finish"]["status"] == "pending"


def test_after_task_with_outputs_imports_them_once_the_producer_is_finished(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D3 (contract 2.2 case 6). Listed outputs add no wait beyond the finished task."""
    name = plan_file(
        "both",
        {"api": "producer", "backend": "consumer"},
        [link("api", "backend", ["contract"], mode="after-task")],
    )
    call(capsys, "plan", "compile", name, "--yes")
    complete_step(capsys, "api", "contract", "c-1")
    assert "backend:use" not in call(capsys, "plan", "show", "both")["ready"]
    complete_step(capsys, "api", "rest", "r-1")
    assert "backend:use" in call(capsys, "plan", "show", "both")["ready"]


def test_failed_producer_step_blocks_after_task_consumers_and_names_the_failed_step(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D3 variant (contract 2.2 case 5). A failed producer step is a blocker."""
    name = plan_file(
        "fail",
        {"api": "producer", "site": "standalone", "other": "exclusive"},
        [link("api", "site", mode="after-task")],
    )
    call(capsys, "plan", "compile", name, "--yes")
    call(capsys, "step", "claim", "api", "contract", "c-1", "--worker", "w", "--yes")
    call(capsys, "step", "fail", "api", "contract", "c-1", "broke", "--yes")
    shown = call(capsys, "plan", "show", "fail")
    assert "api:contract" in shown["blocked"]["site:page"]
    assert "other:only" in shown["ready"]


def test_failed_producer_blocks_consumers_but_not_unrelated_tasks(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D2 (failed producer blocks consumers only), new vocabulary."""
    name = plan_file(
        "svc",
        {**SERVICE_TASKS, "site": "standalone"},
        SERVICE_LINKS,
    )
    call(capsys, "plan", "compile", name, "--yes")
    call(capsys, "step", "claim", "api", "contract", "c-1", "--worker", "w", "--yes")
    call(capsys, "step", "fail", "api", "contract", "c-1", "broke", "--yes")
    shown = call(capsys, "plan", "show", "svc")
    assert "api:contract" in shown["blocked"]["backend:use"]
    assert "api:contract" in shown["blocked"]["frontend:use"]
    assert "site:page" in shown["ready"]


def test_transitive_after_task_then_after_output_keeps_the_last_consumer_blocked(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D3 (contract 2.2 case 7). A after-task B, B after-output C: C waits for A."""
    name = plan_file(
        "chain",
        {"a": "producer", "b": "producer", "c": "consumer"},
        [link("a", "b", mode="after-task"), link("b", "c", ["contract"])],
    )
    call(capsys, "plan", "compile", name, "--yes")
    shown = call(capsys, "plan", "show", "chain")
    assert shown["ready"] == ["a:contract"]
    assert "c:use" in shown["blocked"]
    complete_step(capsys, "a", "contract", "a-1")
    complete_step(capsys, "a", "rest", "a-2")
    shown = call(capsys, "plan", "show", "chain")
    assert "b:contract" in shown["ready"]
    assert "c:use" not in shown["ready"]
    complete_step(capsys, "b", "contract", "b-1")
    assert "c:use" in call(capsys, "plan", "show", "chain")["ready"]


def test_overlapping_writes_across_tasks_run_one_after_the_other(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D2 (write overlap serialises), new vocabulary."""
    name = plan_file("x", {"left": "exclusive", "right": "exclusive"}, [])
    call(capsys, "plan", "compile", name, "--yes")
    call(capsys, "step", "claim", "left", "only", "a-1", "--worker", "w", "--yes")
    error = call(capsys, "step", "claim", "right", "only", "b-1", "--worker", "w", "--yes", code=1)
    assert error["code"] == "workflow_gate"
    assert "left:only" in error["message"]
    Path("out.md").write_text("x")
    spec = call(capsys, "task", "show", "left")["steps"]["only"]["spec"]
    Path("evidence.json").write_text(
        '{"outputs": {"only_out": "out.md"}, "criteria": {"' + spec["criteria"][0] + '": "ok"}}'
    )
    call(capsys, "step", "complete", "left", "only", "a-1", "evidence.json", "--yes")
    call(capsys, "step", "claim", "right", "only", "b-1", "--worker", "w", "--yes")


def test_instructions_for_a_plan_list_actions_not_steps(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. AC11 (contract 1.G). `instructions PLAN_ID` returns `actions`."""
    compile_service(capsys)
    result = call(capsys, "instructions", "svc")
    assert result["actions"]
    assert "steps" not in result
    assert "program_id" not in result


def test_brief_shows_the_archived_output_of_the_producing_step(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: guard (ported from the old multi-plan suite). Imports resolve to archived evidence."""
    compile_service(capsys)
    complete_step(capsys, "api", "contract", "contract-1")
    brief = call(capsys, "step", "brief", "backend", "use")
    path = brief["inputs"]["contract"]
    assert path.endswith("tasks/api/evidence/contract/contract-1/contract.md")
    assert Path(path).is_file() or Path(".orca-planner", path).is_file()
    assert brief["imports"]["contract"] == "api:contract"


def _drop_plan_record(backend: str, plan_id: str) -> None:
    if backend == "file":
        shutil.rmtree(Path(".orca-planner/plans") / plan_id)
        return
    with sqlite3.connect(Path(".orca-planner/plans.sqlite3")) as conn:
        conn.execute("DELETE FROM plan_tasks WHERE plan_id = ?", (plan_id,))
        conn.execute("DELETE FROM plans WHERE id = ?", (plan_id,))


def test_compile_adopts_tasks_left_without_their_plan(
    capsys: pytest.CaptureFixture[str], isolated: Path, backend: str
) -> None:
    """Kind: guard (ported). The plan record is gone after a crash: the same compile repairs it."""
    compile_service(capsys)
    complete_step(capsys, "api", "contract", "contract-1")
    before = call(capsys, "task", "show", "api")["steps"]["contract"]
    _drop_plan_record(backend, "svc")
    assert call(capsys, "plan", "show", "svc", code=1)["code"] == "unknown_plan"
    assert compile_service(capsys)["outcome"] == "saved"
    shown = call(capsys, "plan", "show", "svc")
    assert set(shown["tasks"]) == set(SERVICE_TASKS)
    assert shown["tasks"]["api"]["steps"]["contract"]["status"] == "completed"
    assert call(capsys, "task", "show", "api")["steps"]["contract"] == before
