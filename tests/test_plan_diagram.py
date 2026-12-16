"""The plan diagram is generated from `links:`, shown by `plan show`, never stored (D10, AC11)."""

import json
import re
from pathlib import Path

import pytest
from rename_support import call, link, plan_file, text_of
from rename_support import file_store as file_store  # noqa: F401  (fixture)
from rename_support import isolated as isolated  # noqa: F401  (fixture)

TASKS = {"a": "producer", "b": "consumer", "c": "standalone"}
LINKS = [link("a", "b", ["contract"]), link("b", "c", mode="after-task")]


def _edge(mermaid: str, source: str, target: str) -> str:
    """The one line of `mermaid` that connects `source` to `target`."""
    pattern = re.compile(rf"^\s*{source}\b.*>.*\b{target}\b")
    lines = [line for line in mermaid.splitlines() if pattern.match(line)]
    assert len(lines) == 1, mermaid
    return lines[0]


def test_plan_show_json_carries_a_flowchart_with_one_edge_per_link(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D10. Edges follow the labels: outputs for after-output, `after task` otherwise."""
    call(capsys, "plan", "compile", plan_file("p", TASKS, LINKS), "--yes")
    mermaid = call(capsys, "plan", "show", "p")["mermaid"]
    assert mermaid.startswith("flowchart")
    assert "contract" in _edge(mermaid, "a", "b")
    assert "after task" in _edge(mermaid, "b", "c")


def test_after_task_with_outputs_labels_them_after_the_words(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D10 (contract 2.4). `after task: contract` for an after-task link listing outputs."""
    links = [link("a", "b", ["contract"], mode="after-task")]
    call(
        capsys,
        "plan",
        "compile",
        plan_file("q", {"a": "producer", "b": "consumer"}, links),
        "--yes",
    )
    edge = _edge(call(capsys, "plan", "show", "q")["mermaid"], "a", "b")
    assert "after task" in edge
    assert "contract" in edge


def test_mermaid_flag_prints_only_the_diagram(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D10, AC11. `plan show --mermaid` prints exactly the `mermaid` value."""
    call(capsys, "plan", "compile", plan_file("p", TASKS, LINKS), "--yes")
    expected = call(capsys, "plan", "show", "p")["mermaid"]
    printed = text_of(capsys, "plan", "show", "p", "--mermaid")
    assert printed.strip() == expected.strip()
    assert printed.lstrip().startswith("flowchart")


def test_diagram_is_deterministic(capsys: pytest.CaptureFixture[str], isolated: Path) -> None:
    """Kind: new. D10. Showing twice gives identical text."""
    call(capsys, "plan", "compile", plan_file("p", TASKS, LINKS), "--yes")
    first = call(capsys, "plan", "show", "p")["mermaid"]
    assert call(capsys, "plan", "show", "p")["mermaid"] == first


def test_plan_without_tasks_has_an_empty_diagram(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. Contract 2.4. An open empty plan shows `mermaid == ""`."""
    call(capsys, "plan", "create", "empty", "--hitl", "--yes")
    assert call(capsys, "plan", "show", "empty")["mermaid"] == ""


def test_diagram_is_not_stored_with_the_plan(
    capsys: pytest.CaptureFixture[str], file_store: Path
) -> None:
    """Kind: new. D10, AC11. The stored plan has `links` and no `diagram` key or edge syntax."""
    call(capsys, "plan", "compile", plan_file("p", TASKS, LINKS), "--yes")
    text = (file_store / "plans" / "p" / "plan.json").read_text()
    assert "-->" not in text and "flowchart" not in text
    stored = json.loads(text)
    assert "diagram" not in stored and "mermaid" not in stored
    assert [entry["from_task"] for entry in stored["links"]] == ["a", "b"]


def test_task_show_mermaid_is_still_the_tasks_own_graph(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. Contract 1.G. `task show` keeps `mermaid`: the task's own graph, no link edges.

    The key is kept; its value stays empty until the task has sub-workflow instances or
    late-bound roles (unchanged behaviour of the old `plan show`).
    """
    call(capsys, "plan", "compile", plan_file("p", TASKS, LINKS), "--yes")
    shown = call(capsys, "task", "show", "a")
    assert "mermaid" in shown
    assert "after task" not in shown["mermaid"]
