"""Readiness cases 1 to 4 of contract 2.2 and the plan diagram snapshot.

Cases 5 to 7 live in `test_plan_compile_links.py`. Cases 1 to 3 run through the CLI; case 4 (a
producer that is not sealed) cannot be built from a plan file, which compiles every task from a
workflow, so it drives the domain service directly.
"""

import json
from pathlib import Path

import pytest
from rename_support import call, complete_step, link, plan_file
from rename_support import isolated as isolated  # noqa: F401  (fixture)

from orca_planner.bounded_context.planning.domain.entities.link import Link, LinkMode
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.entities.step import StepSpec
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.bounded_context.planning.domain.services.plan_readiness import cross_blockers

SNAPSHOT = Path(__file__).parent / "snapshots" / "plan_diagram.mmd"

APPROVE = "id: approve\nversion: 1\nkind: approval\ndescription: Approve.\nprompt: Ask.\n"
PICK = "id: pick\nversion: 1\nkind: decision\ndescription: Pick.\nprompt: Pick.\n"
GATED = """id: gated
version: 1
status: draft
description: A page, then an approval.
diagram: |
  flowchart TD
    page[Page] --> ok((Approve))
nodes:
  page: {uses: standalone@1}
  ok: {uses: approve@1}
"""
BRANCHY = """id: branchy
version: 1
status: draft
description: A page, then a choice of two pages.
diagram: |
  flowchart TD
    page[Page] --> pick{Pick}
    pick -->|left| lhs[Left]
    pick -->|right| rhs[Right]
nodes:
  page: {uses: standalone@1}
  pick: {uses: pick@1}
  lhs: {uses: standalone@1}
  rhs: {uses: standalone@1}
"""


@pytest.fixture
def gated_workflows(isolated: Path) -> None:  # noqa: F811
    root = Path(".orca-planner")
    (root / "steps" / "approve@1.yaml").write_text(APPROVE)
    (root / "steps" / "pick@1.yaml").write_text(PICK)
    (root / "workflows" / "gated@1.yaml").write_text(GATED)
    (root / "workflows" / "branchy@1.yaml").write_text(BRANCHY)


def _compile(capsys: pytest.CaptureFixture[str], name: str, tasks: dict[str, str]) -> None:
    """Compile an `after-task` plan whose consumer writes elsewhere; `hitl` keeps gates open."""
    file = plan_file(name, tasks, [link("prod", "cons", mode="after-task")], extra={"hitl": True})
    call(capsys, "plan", "compile", file, "--yes")


def test_case_1_an_open_gate_in_the_producer_blocks_the_consumer(
    capsys: pytest.CaptureFixture[str], gated_workflows: None
) -> None:
    """Kind: new. Contract 2.2 case 1. The open approval is a blocker named `TASK:NODE`."""
    _compile(capsys, "g", {"prod": "gated", "cons": "exclusive"})
    assert call(capsys, "plan", "show", "g")["blocked"]["cons:only"] == ["prod:page", "prod:ok"]
    complete_step(capsys, "prod", "page", "p-1")
    shown = call(capsys, "plan", "show", "g")
    assert shown["blocked"]["cons:only"] == ["prod:ok"]
    assert "cons:only" not in shown["ready"]
    call(capsys, "decision", "resolve", "prod", "ok", "approved", "--yes")
    shown = call(capsys, "plan", "show", "g")
    assert "cons:only" in shown["ready"] and "cons:only" not in shown["blocked"]


def test_case_2_unfinished_children_of_a_split_step_block_the_consumer(
    capsys: pytest.CaptureFixture[str],
    isolated: Path,  # noqa: F811
) -> None:
    """Kind: new. Contract 2.2 case 2. Blockers list the unfinished leaf children, not the parent."""
    file = plan_file(
        "s", {"prod": "producer", "cons": "exclusive"}, [link("prod", "cons", mode="after-task")]
    )
    call(capsys, "plan", "compile", file, "--yes")
    children = [
        {
            "id": key,
            "objective": f"Do {key}",
            "instructions": "Fixed prompt.",
            "inputs": [],
            "constraints": [],
            "outputs": outputs,
            "criteria": ["done"],
            "requires": requires,
        }
        for key, outputs, requires in (("x", ["contract"], []), ("y", ["y_out"], ["x"]))
    ]
    Path("children.json").write_text(json.dumps(children))
    call(capsys, "step", "split", "prod", "contract", "children.json", "--reason", "r", "--yes")
    blockers = call(capsys, "plan", "show", "s")["blocked"]["cons:only"]
    assert {"prod:x", "prod:y"} <= set(blockers)
    assert "prod:contract" not in blockers


def test_case_3_a_skipped_branch_of_the_producer_counts_as_done(
    capsys: pytest.CaptureFixture[str], gated_workflows: None
) -> None:
    """Kind: new. Contract 2.2 case 3. The branch not taken is skipped and no longer blocks."""
    _compile(capsys, "b", {"prod": "branchy", "cons": "exclusive"})
    blocked = call(capsys, "plan", "show", "b")["blocked"]["cons:only"]
    assert blocked == ["prod:page", "prod:pick", "prod:lhs", "prod:rhs"]
    complete_step(capsys, "prod", "page", "p-1")
    call(capsys, "decision", "resolve", "prod", "pick", "left", "--yes")
    shown = call(capsys, "plan", "show", "b")
    assert shown["blocked"]["cons:only"] == ["prod:lhs"]
    complete_step(capsys, "prod", "lhs", "l-1")
    shown = call(capsys, "plan", "show", "b")
    assert shown["tasks"]["prod"]["steps"]["rhs"]["status"] == "skipped"
    assert "cons:only" in shown["ready"]


def _spec(key: str) -> StepSpec:
    return StepSpec(
        id=key,
        objective=f"Do {key}",
        instructions="Fixed prompt.",
        inputs=(),
        constraints=(),
        outputs=(f"{key}_out",),
        criteria=("done",),
    )


def test_case_4_an_unsealed_producer_keeps_the_consumer_blocked() -> None:
    """Kind: new. Contract 2.2 case 4. Not sealed is not finished: pending steps are listed."""
    producer = Task.create("prod", "Build prod.", hitl=False)
    producer.put(_spec("a"))
    consumer = Task.create("cons", "Build cons.", hitl=False)
    consumer.put(_spec("c"))
    consumer.seal()
    plan = Plan.create(
        "p",
        hitl=False,
        tasks=["prod", "cons"],
        links=[Link(from_task="prod", to_task="cons", mode=LinkMode.AFTER_TASK)],
    )
    tasks = {"prod": producer, "cons": consumer}
    assert not producer.sealed
    assert cross_blockers(plan, tasks) == {"cons:c": ("prod:a",)}
    producer.steps.pop("a")  # nothing pending, still not sealed: blocked with no one to name
    assert cross_blockers(plan, tasks) == {"cons:c": ()}


def test_plan_diagram_matches_the_snapshot(
    capsys: pytest.CaptureFixture[str],
    isolated: Path,  # noqa: F811
) -> None:
    """Kind: new. Contract 2.4. Nodes in plan order, edges in link order, the three label forms.

    The snapshot was written by hand from the contract and is never regenerated.
    """
    file = plan_file(
        "d",
        {"a": "producer", "b": "consumer", "c": "standalone", "d": "consumer"},
        [
            link("a", "b", ["contract"]),
            link("b", "c", mode="after-task"),
            link("a", "d", ["contract"], mode="after-task"),
        ],
    )
    call(capsys, "plan", "compile", file, "--yes")
    assert call(capsys, "plan", "show", "d")["mermaid"] == SNAPSHOT.read_text().rstrip("\n")
