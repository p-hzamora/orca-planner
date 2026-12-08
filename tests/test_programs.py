"""Programs: plans linked by outputs, compiled from one diagram file (AC1-AC9)."""

import json
import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from orca_planner.interfaces.cli.app import run

PRODUCER = """id: producer
version: 1
kind: task
description: Produces a contract.
outputs: [contract, api_done]
writes: ["api/**"]
prompt: Produce it.
done_when: [done]
"""

CONSUMER = """id: consumer
version: 1
kind: task
description: Uses a contract.
inputs: [contract]
outputs: [client, done]
prompt: Use it.
done_when: [done]
"""

STANDALONE = """id: standalone
version: 1
kind: task
description: One page.
outputs: [page]
writes: ["site/**"]
prompt: Write it.
done_when: [done]
"""

EXCLUSIVE = """id: exclusive
version: 1
kind: task
description: Owns the shared directory.
outputs: [only_out]
writes: ["shared/**"]
prompt: Write it.
done_when: [done]
"""


def _write_workflows() -> None:
    steps = Path(".orca-planner/steps")
    flows = Path(".orca-planner/workflows")
    # One step per node, so each node declares exactly the outputs it should.
    defs: dict[str, tuple[str, str]] = {
        "pcontract": (
            PRODUCER.replace("id: producer", "id: pcontract").replace(
                "outputs: [contract, api_done]", "outputs: [contract]"
            ),
            "api/contract/**",
        ),
        "prest": (
            PRODUCER.replace("id: producer", "id: prest").replace(
                "outputs: [contract, api_done]", "outputs: [api_done]"
            ),
            "api/**",
        ),
        "cuse": (CONSUMER.replace("id: consumer", "id: cuse").replace(", done]", "]"), ""),
        "cfinish": (
            CONSUMER.replace("id: consumer", "id: cfinish")
            .replace("inputs: [contract]\n", "")
            .replace("[client, done]", "[done]"),
            "",
        ),
        "standalone": (STANDALONE, ""),
        "exclusive": (EXCLUSIVE, ""),
    }
    for name, (text, _) in defs.items():
        path = steps / name / "1.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.replace('writes: ["api/**"]', 'writes: ["api/**"]'))
    # The contract node writes api/contract/**, the rest node writes api/**.
    contract = steps / "pcontract" / "1.yaml"
    contract.write_text(contract.read_text().replace('["api/**"]', '["api/contract/**"]'))
    workflows = {
        "producer": (
            "flowchart TD\n  contract[Contract] --> rest[Rest]\n",
            "  contract: {uses: pcontract@1}\n  rest: {uses: prest@1}\n",
        ),
        "consumer": (
            "flowchart TD\n  use[Use contract] --> finish[Finish]\n",
            "  use: {uses: cuse@1}\n  finish: {uses: cfinish@1}\n",
        ),
        "standalone": ("flowchart TD\n  page[Page]\n", "  page: {uses: standalone@1}\n"),
        "exclusive": ("flowchart TD\n  only[Only]\n", "  only: {uses: exclusive@1}\n"),
    }
    for name, (diagram, nodes) in workflows.items():
        body = "".join(f"  {line}\n" for line in diagram.splitlines())
        path = flows / name / "1.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"id: {name}\nversion: 1\nstatus: draft\ndescription: {name}.\n"
            f"diagram: |\n{body}nodes:\n{nodes}"
        )


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    Path("requests").mkdir()
    _write_workflows()


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def program_file(
    name: str, plans: dict[str, str], edges: list[str], program_id: str = "svc"
) -> str:
    """Write a program file; `plans` maps plan ID to workflow name."""
    nodes = "\n".join(f"    {p}[{p}]" for p in plans)
    entries = ""
    for plan, workflow in plans.items():
        Path(f"requests/{plan}.md").write_text(f"Build {plan}.")
        entries += f"  {plan}:\n    request: requests/{plan}.md\n    workflow: {workflow}@1\n"
    lines = "\n".join(f"    {e}" for e in edges)
    Path(name).write_text(
        f"version: 1\nid: {program_id}\nhitl: false\ndiagram: |\n  flowchart TD\n{nodes}\n"
        f"{lines}\nplans:\n{entries}"
    )
    return name


SERVICE = {"api": "producer", "backend": "consumer", "frontend": "consumer"}
SERVICE_EDGES = ["api -->|contract| backend", "api -->|contract| frontend"]


def service(name: str = "svc.yaml", extra: dict[str, str] | None = None) -> str:
    return program_file(name, {**SERVICE, **(extra or {})}, SERVICE_EDGES)


def compile_program(capsys: pytest.CaptureFixture[str], name: str = "svc.yaml") -> Any:
    return call(capsys, "program", "compile", name, "--yes")


def complete(capsys: pytest.CaptureFixture[str], plan: str, key: str, attempt: str) -> Any:
    """Claim and complete a task, archiving a real file for every output."""
    task = call(capsys, "plan", "show", plan)["tasks"][key]["definition"]
    call(capsys, "task", "claim", plan, key, attempt, "--worker", "w", "--yes")
    outputs: dict[str, str] = {}
    for name in task["outputs"]:
        path = Path(f"artifacts/{plan}/{key}/{name}.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{name} of {plan}:{key}")
        outputs[name] = str(path)
    Path("evidence.json").write_text(
        json.dumps({"outputs": outputs, "criteria": dict.fromkeys(task["criteria"], "ok")})
    )
    return call(capsys, "task", "complete", plan, key, attempt, "evidence.json", "--yes")


def test_cycle_between_three_plans_is_refused_and_nothing_is_created(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """AC1 / T1."""
    program_file(
        "cycle.yaml",
        {"a": "producer", "b": "producer", "c": "producer"},
        ["a -->|api_done| b", "b -->|api_done| c", "c -->|api_done| a"],
        program_id="cycle",
    )
    error = call(capsys, "program", "compile", "cycle.yaml", "--yes", code=1)
    assert error["code"] == "invalid_program"
    assert {e["plan"] for e in error["metadata"]["errors"]} == {"a", "b", "c"}
    missing = call(capsys, "program", "show", "cycle", code=1)
    assert missing["code"] == "unknown_program"


def test_edge_with_unknown_output_names_producer_and_output(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """AC2 / T2."""
    program_file("bad.yaml", {"api": "producer", "backend": "consumer"}, ["api -->|nope| backend"])
    error = call(capsys, "program", "compile", "bad.yaml", "--yes", code=1)
    assert error["code"] == "invalid_program"
    [issue] = error["metadata"]["errors"]
    assert issue["plan"] == "api"
    assert issue["output"] == "nope"
    assert "producer@1 declares no output 'nope'" in issue["message"]


def test_consumer_is_ready_as_soon_as_the_output_exists(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """AC3, AC4 / T3."""
    service()
    outcome = compile_program(capsys)
    assert outcome["outcome"] == "saved"
    assert outcome["ready"] == ["api:contract"]
    assert set(outcome["blocked"]) >= {"backend:use", "frontend:use"}
    complete(capsys, "api", "contract", "contract-1")
    shown = call(capsys, "program", "show", "svc")
    assert shown["outcome"] == "current"
    assert {"backend:use", "frontend:use"} <= set(shown["ready"])
    assert shown["plans"]["api"]["tasks"]["rest"]["status"] == "pending"
    steps = call(capsys, "instructions", "--program", "svc")["steps"]
    dispatched = {s["plan"] for s in steps if s["kind"] == "dispatch"}
    assert dispatched >= {"api", "backend", "frontend"}


def test_overlapping_writes_across_plans_run_one_after_the_other(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """AC5 / T4."""
    program_file("x.yaml", {"left": "exclusive", "right": "exclusive"}, [], program_id="x")
    call(capsys, "program", "compile", "x.yaml", "--yes")
    call(capsys, "task", "claim", "left", "only", "a-1", "--worker", "w", "--yes")
    # left has only been claimed here, so right must wait for it.
    error = call(capsys, "task", "claim", "right", "only", "b-1", "--worker", "w", "--yes", code=1)
    assert error["code"] == "workflow_gate"
    assert "left:only" in error["message"]
    Path("out.md").write_text("x")
    task = call(capsys, "plan", "show", "left")["tasks"]["only"]["definition"]
    Path("evidence.json").write_text(
        json.dumps(
            {
                "outputs": dict.fromkeys(task["outputs"], "out.md"),
                "criteria": dict.fromkeys(task["criteria"], "ok"),
            }
        )
    )
    call(capsys, "task", "complete", "left", "only", "a-1", "evidence.json", "--yes")
    call(capsys, "task", "claim", "right", "only", "b-1", "--worker", "w", "--yes")


def test_failed_producer_blocks_consumers_but_not_unrelated_plans(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """AC6 / T5."""
    program_file(
        "svc.yaml",
        {**SERVICE, "site": "standalone"},
        SERVICE_EDGES,
    )
    compile_program(capsys)
    call(capsys, "task", "claim", "api", "contract", "contract-1", "--worker", "w", "--yes")
    call(capsys, "task", "fail", "api", "contract", "contract-1", "broke", "--yes")
    shown = call(capsys, "program", "show", "svc")
    assert "api:contract" in shown["blocked"]["backend:use"]
    assert "api:contract" in shown["blocked"]["frontend:use"]
    assert "site:page" in shown["ready"]


def test_compile_is_idempotent_and_refuses_a_different_file_with_the_same_id(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """AC7 / T6."""
    service()
    assert compile_program(capsys)["outcome"] == "saved"
    assert compile_program(capsys)["outcome"] == "unchanged"
    program_file("other.yaml", {**SERVICE, "site": "standalone"}, SERVICE_EDGES)
    error = call(capsys, "program", "compile", "other.yaml", "--yes", code=1)
    assert error["code"] == "program_exists"
    assert set(call(capsys, "program", "show", "svc")["plans"]) == set(SERVICE)
    missing = call(capsys, "plan", "show", "site", code=1)
    assert missing["code"] == "unknown_plan"


def test_brief_shows_the_archived_output_of_the_producing_attempt(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """AC8 / T7."""
    service()
    compile_program(capsys)
    complete(capsys, "api", "contract", "contract-1")
    brief = call(capsys, "task", "brief", "backend", "use")
    path = brief["inputs"]["contract"]
    assert path.endswith("plans/api/evidence/contract/contract-1/contract/contract.md")
    assert Path(path).is_file() or Path(".orca-planner", path).is_file()
    assert brief["imports"]["contract"] == "api:contract"


def test_unlabeled_edge_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """AC9 / T8."""
    program_file("svc.yaml", SERVICE, ["api --> backend", "api -->|contract| frontend"])
    error = call(capsys, "program", "compile", "svc.yaml", "--yes", code=1)
    assert error["code"] == "invalid_program"
    [issue] = error["metadata"]["errors"]
    assert issue["plan"] == "api"
    assert isinstance(issue["line"], int)
    assert "edges name the outputs they hand over" in issue["message"]
    assert call(capsys, "program", "show", "svc", code=1)["code"] == "unknown_program"


def _drop_program_record(backend: str, program_id: str) -> None:
    if backend == "file":
        shutil.rmtree(Path(".orca-planner/programs") / program_id)
        return
    db = Path(".orca-planner/plans.sqlite3")
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM programs WHERE id = ?", (program_id,))
        conn.execute("DELETE FROM program_plans WHERE program_id = ?", (program_id,))


def test_compile_adopts_plans_left_without_their_program(
    capsys: pytest.CaptureFixture[str], backend: str
) -> None:
    """T9: plans exist, the program record is gone (crash between the two writes)."""
    service()
    compile_program(capsys)
    complete(capsys, "api", "contract", "contract-1")
    api_before = call(capsys, "plan", "show", "api")
    _drop_program_record(backend, "svc")
    assert call(capsys, "program", "show", "svc", code=1)["code"] == "unknown_program"
    assert compile_program(capsys)["outcome"] == "saved"
    shown = call(capsys, "program", "show", "svc")
    assert set(shown["plans"]) == set(SERVICE)
    assert shown["plans"]["api"]["tasks"]["contract"]["status"] == "completed"
    assert (
        call(capsys, "plan", "show", "api")["tasks"]["contract"]
        == (api_before["tasks"]["contract"])
    )


def test_program_instructions_name_the_plan_of_every_step(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """AC4 / T10."""
    service()
    compile_program(capsys)
    result = call(capsys, "instructions", "--program", "svc")
    assert result["program_id"] == "svc"
    first = next(s for s in result["steps"] if s["kind"] == "dispatch")
    assert (first["plan"], first["node"]) == ("api", "contract")
    waiting = [b for b in result["blocked"] if b["plan"] == "backend" and b["node"] == "use"]
    assert waiting
    assert "api:contract" in waiting[0]["waiting_for"]


def test_single_plan_instructions_carry_a_null_plan(capsys: pytest.CaptureFixture[str]) -> None:
    Path("requests/api.md").write_text("Build api.")
    call(
        capsys,
        "plan",
        "create",
        "api",
        "requests/api.md",
        "--workflow",
        "producer",
        "--no-hitl",
        "--yes",
    )
    result = call(capsys, "instructions", "api")
    assert result["steps"]
    assert all(s["plan"] is None for s in result["steps"])


def test_instructions_need_exactly_one_of_plan_and_program(
    capsys: pytest.CaptureFixture[str],
) -> None:
    both = call(capsys, "instructions", "api", "--program", "svc", code=2)
    assert both["code"] == "invalid_usage"
    assert "exactly one" in both["message"].lower()
    neither = call(capsys, "instructions", code=2)
    assert neither["code"] == "invalid_usage"
    assert "exactly one" in neither["message"].lower()
