"""Plans built from workflows (O5): pinning, the required HITL policy and declared outputs."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from conftest import install_feature_tdd

from orca_planner.interfaces.cli.app import run

BUILD = """id: build
version: 1
kind: task
description: Build the change on an integration branch.
inputs: [request]
outputs: [integration_branch]
writes: [src/**]
prompt: Build it with the ddd-implementer agent.
done_when: [the branch builds]
"""

CHECK = """id: check
version: 1
kind: task
description: Check the branch and conclude.
inputs: [integration_branch]
outputs: [conclusion]
prompt: Run uv run pytest and write the conclusion.
done_when: [all tests pass]
"""

REVIEW = """id: review
description: Build, check, approve and deliver.
params:
  merge_request: {type: bool, default: true}
diagram: |
  flowchart TD
    impl[Build] --> verify[Check]
    verify --> ok((Approve))
    ok --> deliver{Delivery}
    deliver -->|mr| mr[Open MR]
    deliver -->|direct| merge[Merge]
nodes:
  impl: {uses: build@1}
  verify: {uses: check@1}
  ok: {uses: approve@1}
  deliver: {uses: delivery-choice@1, resolve: mr if params.merge_request else direct}
  mr: {uses: merge-request@1}
  merge: {uses: merge@1}
"""


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    install_feature_tdd()
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    Path("request.md").write_text("Add CSV import in src/importer.py. Empty files import 0 rows.")
    for name, text in (("build", BUILD), ("check", CHECK)):
        Path(f"{name}.yaml").write_text(text)
        assert (
            run(["step-definition", "create", name, "--from", f"{name}.yaml", "--yes", "--json"])
            == 0
        )


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def create(capsys: pytest.CaptureFixture[str], *options: str, code: int = 0) -> Any:
    made = call(capsys, "plan", "create", "csv", "request.md", *options, "--yes", code=code)
    return call(capsys, "task", "show", "csv") if code == 0 else made


def evidence(plan: dict[str, Any], key: str, **values: str) -> str:
    definition = plan["steps"][key]["spec"]
    payload = {
        "outputs": {
            name: values.get(name, f"artifacts/{key}/{name}") for name in definition["outputs"]
        },
        "criteria": {check: f"logs/{key}.txt" for check in definition["criteria"]},
    }
    path = Path(f"{key}.evidence.json")
    path.write_text(json.dumps(payload))
    return str(path)


def finish(capsys: pytest.CaptureFixture[str], key: str, **values: str) -> Any:
    plan = call(capsys, "step", "claim", "csv", key, f"{key}-1", "--worker", "w", "--yes")
    return call(
        capsys, "step", "complete", "csv", key, f"{key}-1", evidence(plan, key, **values), "--yes"
    )


def test_the_human_in_the_loop_choice_is_required() -> None:
    process = subprocess.run(
        [sys.executable, "-m", "orca_planner", "--json", "plan", "create", "csv", "request.md",
         "--workflow", "feature-tdd", "--yes"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert process.returncode == 2
    assert json.loads(process.stdout)["error"]["code"] == "invalid_usage"
    assert "--hitl" in json.loads(process.stdout)["error"]["message"]
    assert not Path(".orca-planner/tasks").exists()


def test_feature_tdd_runs_to_review_without_a_human(capsys: pytest.CaptureFixture[str]) -> None:
    plan = create(capsys, "--workflow", "feature-tdd", "--no-hitl")
    assert (plan["workflow"], plan["hitl"], plan["sealed"]) == ("feature-tdd@1", False, True)
    assert plan["params"] == {"merge_request": "true"}
    assert plan["ready"] == ["intake"]
    assert plan["gates"]["deliver"]["resolution"] == "mr"
    assert plan["steps"]["merge"]["status"] == "skipped"
    finish(capsys, "intake", acceptance_criteria="Empty files import 0 rows.")
    for key in ("specify", "design", "plan", "contract"):
        finish(capsys, key)
    assert call(capsys, "task", "show", "csv")["ready"] == ["tests", "impl"]
    finish(capsys, "tests")
    finish(capsys, "impl")
    finish(capsys, "integrate")
    brief = call(capsys, "step", "brief", "csv", "verify")
    assert brief["inputs"] == {
        "integration_branch": "artifacts/integrate/integration_branch",
        "acceptance_criteria": "Empty files import 0 rows.",
    }
    content = brief["content"]
    assert content.startswith("# verify (verify@1): Run every check on the integrated result.")
    assert "### acceptance_criteria\n\nEmpty files import 0 rows." in content
    assert "- runner: uv run pytest" in content
    assert "- agent: python-suite:ddd-auditor" in content
    after = finish(capsys, "verify")
    assert after["gates"]["approve"]["resolution"] == "approved"
    assert sorted(after["ready"]) == ["conclude", "docs"]
    finish(capsys, "docs")
    assert call(capsys, "task", "show", "csv")["ready"] == ["conclude"]
    finish(capsys, "conclude")
    done = finish(capsys, "mr")
    assert done["next_step"] == "review"
    assert call(capsys, "instructions", "csv")["actions"][0]["kind"] == "done"


def test_completion_needs_every_declared_output(capsys: pytest.CaptureFixture[str]) -> None:
    create(capsys, "--workflow", "feature-tdd", "--no-hitl")
    plan = call(capsys, "step", "claim", "csv", "intake", "a1", "--worker", "w", "--yes")
    payload = json.loads(Path(evidence(plan, "intake")).read_text())
    del payload["outputs"]["requested_cases"]
    Path("partial.json").write_text(json.dumps(payload))
    error = call(capsys, "step", "complete", "csv", "intake", "a1", "partial.json", "--yes", code=1)
    assert error["code"] == "workflow_gate"
    assert "requested_cases" in error["message"]


def test_evidence_can_be_given_as_options(capsys: pytest.CaptureFixture[str]) -> None:
    create(capsys, "--workflow", "feature-tdd", "--no-hitl")
    call(capsys, "step", "claim", "csv", "intake", "a1", "--worker", "w", "--yes")
    brief = call(capsys, "step", "brief", "csv", "intake")["content"]
    assert "1. every acceptance criterion is observable" in brief
    outputs = [f"--output={name}=docs/{name}.md" for name in ("request", "acceptance_criteria")]
    checks = ["--check", "1=AC1-AC3 name a command", "--check", "2=cases.md lists 3 cases"]
    error = call(
        capsys, "step", "complete", "csv", "intake", "a1", *outputs, *checks, "--yes", code=1
    )
    assert error["code"] == "workflow_gate"
    assert error["metadata"] == {"missing": ["requested_cases"], "unexpected": []}
    plan = call(
        capsys,
        "step",
        "complete",
        "csv",
        "intake",
        "a1",
        *outputs,
        *checks,
        "--output",
        "requested_cases=docs/cases.md",
        "--check",
        "the paths in scope are named=src/importer.py",
        "--yes",
    )
    evidence = plan["steps"]["intake"]["attempts"][-1]["evidence"]
    assert evidence["outputs"]["requested_cases"] == "docs/cases.md"
    assert evidence["criteria"] == {
        "every acceptance criterion is observable": "AC1-AC3 name a command",
        "every requested test case is listed": "cases.md lists 3 cases",
        "the paths in scope are named": "src/importer.py",
    }


def test_options_are_laid_over_the_evidence_file(capsys: pytest.CaptureFixture[str]) -> None:
    plan = create(capsys, "--workflow", "feature-tdd", "--no-hitl")
    call(capsys, "step", "claim", "csv", "intake", "a1", "--worker", "w", "--yes")
    path = evidence(plan, "intake")
    done = call(
        capsys,
        "step",
        "complete",
        "csv",
        "intake",
        "a1",
        path,
        "--check",
        "3=src/importer.py",
        "--yes",
    )
    criteria = done["steps"]["intake"]["attempts"][-1]["evidence"]["criteria"]
    assert criteria["the paths in scope are named"] == "src/importer.py"
    assert criteria["every requested test case is listed"] == "logs/intake.txt"


@pytest.mark.parametrize(
    ("option", "fragment"),
    [
        ("--check=4=x", "not a check"),
        ("--check=no such check=x", "not a check"),
        ("--output=report=x", "this step has"),
        ("--output", "KEY=VALUE"),
    ],
)
def test_unknown_evidence_options_are_refused(
    capsys: pytest.CaptureFixture[str], option: str, fragment: str
) -> None:
    create(capsys, "--workflow", "feature-tdd", "--no-hitl")
    call(capsys, "step", "claim", "csv", "intake", "a1", "--worker", "w", "--yes")
    args = [option, "no-equals"] if option == "--output" else [option]
    error = call(capsys, "step", "complete", "csv", "intake", "a1", *args, "--yes", code=2)
    assert error["code"] == "invalid_usage"
    assert fragment in error["message"]


def test_completion_needs_a_file_or_options(capsys: pytest.CaptureFixture[str]) -> None:
    create(capsys, "--workflow", "feature-tdd", "--no-hitl")
    call(capsys, "step", "claim", "csv", "intake", "a1", "--worker", "w", "--yes")
    error = call(capsys, "step", "complete", "csv", "intake", "a1", "--yes", code=2)
    assert error["code"] == "invalid_usage"


def test_a_person_approves_and_settles_open_decisions(capsys: pytest.CaptureFixture[str]) -> None:
    text = REVIEW.replace(", resolve: mr if params.merge_request else direct", "")
    Path("w.yaml").write_text(text)
    call(capsys, "workflow", "create", "review", "--from", "w.yaml", "--yes")
    refused = create(capsys, "--workflow", "review", "--no-hitl", code=1)
    assert (refused["code"], refused["metadata"]) == ("workflow_gate", {"decisions": ["deliver"]})
    assert not Path(".orca-planner/pins").exists()
    plan = create(capsys, "--workflow", "review", "--hitl")
    assert plan["hitl"] is True
    finish(capsys, "impl")
    after = finish(capsys, "verify")
    assert after["gates"]["ok"]["resolution"] is None
    steps = {s["node"]: s for s in call(capsys, "instructions", "csv")["actions"]}
    assert steps["ok"]["kind"] == "approve"
    call(capsys, "decision", "resolve", "csv", "ok", "approved", "--yes")
    steps = {s["node"]: s for s in call(capsys, "instructions", "csv")["actions"]}
    assert steps["deliver"]["options"] == {"mr": ["mr"], "direct": ["merge"]}
    resolved = call(capsys, "decision", "resolve", "csv", "deliver", "direct", "--yes")
    assert resolved["ready"] == ["merge"]


def test_plan_list_shows_progress_and_waiting_gates(capsys: pytest.CaptureFixture[str]) -> None:
    assert call(capsys, "task", "list") == {"tasks": []}
    Path("w.yaml").write_text(REVIEW)
    call(capsys, "workflow", "create", "review", "--from", "w.yaml", "--yes")
    create(capsys, "--workflow", "review", "--hitl")
    finish(capsys, "impl")
    finish(capsys, "verify")
    [plan] = call(capsys, "task", "list")["tasks"]
    assert (plan["id"], plan["workflow"], plan["hitl"]) == ("csv", "review@1", True)
    assert plan["statuses"] == {"completed": 2, "pending": 1, "skipped": 1}
    assert (plan["ready"], plan["waiting"]) == ([], ["ok"])
    call(capsys, "decision", "resolve", "csv", "ok", "approved", "--yes")
    [plan] = call(capsys, "task", "list")["tasks"]
    assert (plan["ready"], plan["waiting"]) == (["mr"], [])


def test_approvals_cannot_be_forced_without_a_human(capsys: pytest.CaptureFixture[str]) -> None:
    Path("w.yaml").write_text(REVIEW)
    call(capsys, "workflow", "create", "review", "--from", "w.yaml", "--yes")
    create(capsys, "--workflow", "review", "--no-hitl")
    finish(capsys, "impl")
    error = call(capsys, "decision", "resolve", "csv", "ok", "approved", "--yes", code=1)
    assert "passes on evidence" in error["message"]


def test_parameters_choose_the_branch(capsys: pytest.CaptureFixture[str]) -> None:
    plan = create(
        capsys, "--workflow", "feature-tdd", "--no-hitl", "--param", "merge_request=false"
    )
    assert plan["gates"]["deliver"]["resolution"] == "direct"
    assert plan["steps"]["mr"]["status"] == "skipped"
    unknown = call(
        capsys, "plan", "create", "x", "request.md", "--workflow", "feature-tdd", "--no-hitl",
        "--param", "speed=fast", "--yes", code=1,
    )  # fmt: skip
    assert unknown["code"] == "invalid_parameter"
    bad = call(
        capsys, "plan", "create", "y", "request.md", "--workflow", "feature-tdd", "--no-hitl",
        "--param", "merge_request=maybe", "--yes", code=1,
    )  # fmt: skip
    assert bad["code"] == "invalid_parameter"


def test_plans_pin_their_workflow_version(capsys: pytest.CaptureFixture[str]) -> None:
    Path("w.yaml").write_text(REVIEW)
    call(capsys, "workflow", "create", "review", "--from", "w.yaml", "--yes")
    create(capsys, "--workflow", "review", "--no-hitl")
    again = call(
        capsys, "plan", "create", "csv", "request.md", "--workflow", "review", "--no-hitl", "--yes"
    )
    assert again["outcome"] == "unchanged"
    assert create(capsys, "--workflow", "review", "--hitl", code=1)["code"] == "plan_exists"
    assert call(capsys, "workflow", "show", "review")["pinned_by"] == ["task:csv"]
    Path("w.yaml").write_text(REVIEW.replace("Build, check", "Build, then check"))
    edited = call(capsys, "workflow", "edit", "review", "--from", "w.yaml", "--yes")
    assert (edited["outcome"], edited["workflow"]["version"]) == ("versioned", 2)
    assert call(capsys, "task", "show", "csv")["workflow"] == "review@1"


def test_manual_plans_still_decompose_by_hand(capsys: pytest.CaptureFixture[str]) -> None:
    plan = create(capsys, "--hitl")
    assert (plan["workflow"], plan["sealed"], plan["next_step"]) == (None, False, "decomposition")


def test_an_agent_decides_from_the_decision_brief(capsys: pytest.CaptureFixture[str]) -> None:
    text = REVIEW.replace("resolve: mr if params.merge_request else direct", "by: agent")
    Path("w.yaml").write_text(text)
    shown = call(capsys, "workflow", "create", "review", "--from", "w.yaml", "--yes")
    assert (shown["workflow"]["nodes"]["deliver"]["by"], shown["needs_human"]) == ("agent", [])
    plan = create(capsys, "--workflow", "review", "--no-hitl")
    assert plan["gates"]["deliver"]["decider"] == "agent"
    early = call(capsys, "decision", "brief", "csv", "deliver", code=1)
    assert "waiting on" in early["message"]
    finish(capsys, "impl", integration_branch="feat/csv")
    finish(capsys, "verify", conclusion="all green")
    steps = {s["node"]: s for s in call(capsys, "instructions", "csv")["actions"]}
    assert steps["deliver"]["commands"][0] == "orca-planner decision brief csv deliver --json"
    brief = call(capsys, "decision", "brief", "csv", "deliver")
    assert brief["branches"] == {"mr": ["mr"], "direct": ["merge"]}
    assert brief["upstream_outputs"]["verify"]["conclusion"] == "all green"
    content = brief["content"]
    assert content.startswith("# deliver (delivery-choice@1): Deliver through")
    assert "- `mr` Leads to mr." in content and "Choose 'mr' when" in content
    assert "verify produced conclusion: all green" in content
    refused = call(capsys, "decision", "resolve", "csv", "deliver", "mr", "--yes", code=1)
    assert "--reason" in refused["message"]
    done = call(
        capsys, "decision", "resolve", "csv", "deliver", "direct",
        "--reason", "The project merges straight to main.", "--yes",
    )  # fmt: skip
    assert done["gates"]["deliver"]["reason"] == "The project merges straight to main."
    assert done["ready"] == ["merge"]
    [event] = [e for e in call(capsys, "task", "events", "csv")["events"] if e["kind"] == "decided"]
    assert event["detail"]["by"] == "agent"


def test_by_and_resolve_exclude_each_other(capsys: pytest.CaptureFixture[str]) -> None:
    text = REVIEW.replace("resolve: mr if", "by: agent, resolve: mr if")
    Path("w.yaml").write_text(text)
    error = call(capsys, "workflow", "validate", "w.yaml", code=1)
    messages = [e["message"] for e in error["metadata"]["errors"]]
    assert "a decision has either a resolve rule or by, not both" in messages


SHIP = """id: ship
version: 1
kind: task
description: Ship the checked change.
inputs: [conclusion]
outputs: [release]
prompt: Tag and publish the release.
done_when: [the release is published]
"""

LOOP = """id: fix-loop
description: Build, check, and go back to the build until the checks pass.
diagram: |
  flowchart TD
    impl[Build] --> verify[Check]
    verify --> pass{Tests pass?}
    pass -->|pass| ship[Ship]
    pass -->|fail| impl
nodes:
  impl: {uses: build@1}
  verify: {uses: check@1}
  pass:
    uses: delivery-choice@1
    by: agent
    max_loops: 2
    when: {pass: every test passes, fail: a test fails and the build needs a fix}
  ship: {uses: ship@1}
"""


def attempt(capsys: pytest.CaptureFixture[str], key: str, n: int) -> Any:
    plan = call(capsys, "step", "claim", "csv", key, f"{key}-{n}", "--worker", "w", "--yes")
    return call(capsys, "step", "complete", "csv", key, f"{key}-{n}", evidence(plan, key), "--yes")


def test_a_failing_check_loops_back_to_the_build(capsys: pytest.CaptureFixture[str]) -> None:
    Path("ship.yaml").write_text(SHIP)
    call(capsys, "step-definition", "create", "ship", "--from", "ship.yaml", "--yes")
    Path("w.yaml").write_text(LOOP)
    shown = call(capsys, "workflow", "create", "fix-loop", "--from", "w.yaml", "--yes")
    assert shown["workflow"]["nodes"]["pass"]["max_loops"] == 2
    plan = create(capsys, "--workflow", "fix-loop", "--no-hitl")
    gate = plan["gates"]["pass"]
    assert (gate["requires"], gate["branches"], gate["loops"]) == (
        ["verify"],
        {"pass": ["ship"], "fail": []},
        {"fail": ["impl"]},
    )
    attempt(capsys, "impl", 1)
    attempt(capsys, "verify", 1)
    steps = {s["node"]: s for s in call(capsys, "instructions", "csv")["actions"]}
    assert steps["pass"]["options"] == {"pass": ["ship"], "fail": ["impl"]}
    content = call(capsys, "decision", "brief", "csv", "pass")["content"]
    assert "- `fail` when a test fails and the build needs a fix. Goes back to impl" in content
    assert "(loop 1 of 2)" in content
    why = "test_import fails on empty files"
    looped = call(capsys, "decision", "resolve", "csv", "pass", "fail", "--reason", why, "--yes")
    assert looped["ready"] == ["impl"]
    assert looped["gates"]["pass"]["resolution"] is None
    assert looped["gates"]["pass"]["rounds"] == 1
    assert looped["steps"]["verify"]["status"] == "pending"
    again = call(capsys, "decision", "resolve", "csv", "pass", "fail", "--reason", why, "--yes")
    assert again["gates"]["pass"]["rounds"] == 1  # the same call twice loops once
    events = call(capsys, "task", "events", "csv")["events"]
    [loop] = [e for e in events if e["kind"] == "looped"]
    assert loop["detail"] == {
        "branch": "fail",
        "to": "impl",
        "round": "1 of 2",
        "by": "agent",
        "reason": why,
    }
    assert {e["node"] for e in events if e["kind"] == "reopened"} == {"impl", "verify"}
    attempt(capsys, "impl", 2)
    attempt(capsys, "verify", 2)
    call(capsys, "decision", "resolve", "csv", "pass", "fail", "--reason", why, "--yes")
    attempt(capsys, "impl", 3)
    attempt(capsys, "verify", 3)
    content = call(capsys, "decision", "brief", "csv", "pass")["content"]
    assert "its 2 loops are used: do not choose it" in content
    refused = call(
        capsys, "decision", "resolve", "csv", "pass", "fail", "--reason", "x", "--yes", code=1
    )
    assert refused["metadata"] == {"options": ["pass"], "rounds": 2}
    done = call(capsys, "decision", "resolve", "csv", "pass", "pass", "--reason", "green", "--yes")
    assert done["ready"] == ["ship"]


def test_only_labelled_gate_branches_may_loop(capsys: pytest.CaptureFixture[str]) -> None:
    Path("ship.yaml").write_text(SHIP)
    call(capsys, "step-definition", "create", "ship", "--from", "ship.yaml", "--yes")
    bad = LOOP.replace(
        "    pass -->|fail| impl\n", "    pass -->|fail| ship\n    verify --> impl\n"
    )
    Path("w.yaml").write_text(bad)
    error = call(capsys, "workflow", "validate", "w.yaml", code=1)
    messages = [e["message"] for e in error["metadata"]["errors"]]
    assert any(
        "only a labelled branch of a decision or approval can loop back" in m for m in messages
    )
    rule = LOOP.replace("by: agent", "resolve: pass")
    Path("w.yaml").write_text(rule)
    error = call(capsys, "workflow", "validate", "w.yaml", code=1)
    messages = [e["message"] for e in error["metadata"]["errors"]]
    assert "a decision that loops back needs a person or an agent, not a rule" in messages


def test_a_person_can_reject_an_approval(capsys: pytest.CaptureFixture[str]) -> None:
    text = REVIEW.replace("    verify --> ok((Approve))\n    ok --> deliver{Delivery}\n", (
        "    verify --> ok((Approve))\n    ok -->|approved| deliver{Delivery}\n"
        "    ok -->|rejected| impl\n"
    ))  # fmt: skip
    Path("w.yaml").write_text(text)
    call(capsys, "workflow", "create", "review", "--from", "w.yaml", "--yes")
    create(capsys, "--workflow", "review", "--hitl")
    finish(capsys, "impl")
    finish(capsys, "verify")
    steps = {s["node"]: s for s in call(capsys, "instructions", "csv")["actions"]}
    assert steps["ok"]["options"] == {"approved": ["deliver"], "rejected": ["impl"]}
    rejected = call(capsys, "decision", "resolve", "csv", "ok", "rejected", "--yes")
    assert rejected["ready"] == ["impl"]
    assert rejected["gates"]["ok"]["rounds"] == 1
