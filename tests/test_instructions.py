"""`orca-planner instructions`: coordinator playbook computed from saved state (AC-001..AC-006)."""

from typing import Any

import pytest
from test_diagram import Flow, harness
from test_diagram import flow as flow
from test_orca import Orca
from test_orca import orca as orca

from orca_planner.interfaces.cli.app import run

CSV = harness(
    "flowchart TD\n"
    " parser[Parser] --> import[Import]\n"
    " fixtures[Fixtures] --> import\n"
    " import --> size{Large file?}\n"
    " size -->|small| done[Report]\n"
    " size -->|large| stream[Streaming import] --> done\n"
    " done --> ok((Approve release))",
    ["parser", "fixtures", "import", "stream", "done"],
)


@pytest.fixture
def csv(flow: Flow) -> Flow:
    flow.compile(CSV)
    return flow


def playbook(flow: Flow) -> dict[str, Any]:
    return flow.call("instructions", "csv")


def steps(flow: Flow) -> dict[str, dict[str, Any]]:
    return {s["node"]: s for s in playbook(flow)["actions"]}


def test_ac001_roots_dispatch_and_join_blocked(csv: Flow) -> None:
    """Kind: new (was guard). T-5. The dispatch command carries `--model <model>`, not `--agent`."""
    result = playbook(csv)
    assert result["plan_id"] == "csv" and result["protocol"]
    assert [(s["kind"], s["node"]) for s in result["actions"]] == [
        ("dispatch", "parser"),
        ("dispatch", "fixtures"),
    ]
    commands = result["actions"][0]["commands"]
    assert commands[0] == (
        "orca-planner orca dispatch csv parser parser-1 --run <run-id> --model <model> --yes"
    )
    assert "orca-planner step brief csv parser --json" in commands
    assert any(c.startswith("orca-planner step complete csv parser parser-1 ") for c in commands)
    assert any(c.startswith("orca-planner step fail csv parser parser-1 ") for c in commands)
    blocked = {b["node"]: b["waiting_for"] for b in result["blocked"]}
    assert blocked["import"] == ["csv:parser", "csv:fixtures"]
    assert blocked["size"] == ["csv:import"]


def test_ac002_join_then_decision(csv: Flow) -> None:
    csv.finish("parser")
    assert [s["node"] for s in playbook(csv)["actions"]] == ["fixtures"]
    csv.finish("fixtures")
    assert [(s["kind"], s["node"]) for s in playbook(csv)["actions"]] == [("dispatch", "import")]
    csv.finish("import")
    result = playbook(csv)
    (decide,) = result["actions"]
    assert (decide["kind"], decide["node"]) == ("decide", "size")
    assert decide["title"] == "Large file?"
    assert decide["options"] == {"small": ["done"], "large": ["stream"]}
    assert decide["commands"] == ["orca-planner decision resolve csv size <option> --yes"]
    blocked = {b["node"]: b["waiting_for"] for b in result["blocked"]}
    assert blocked == {
        "stream": ["csv:size"],
        "done": ["csv:size", "csv:stream"],
        "ok": ["csv:done"],
    }


def test_ac003_resolved_branch_skips_and_approval(csv: Flow) -> None:
    for task in ("parser", "fixtures", "import"):
        csv.finish(task)
    csv.call("decision", "resolve", "csv", "size", "small", "--yes")
    result = playbook(csv)
    assert [(s["kind"], s["node"]) for s in result["actions"]] == [("dispatch", "done")]
    assert "stream" not in {s["node"] for s in result["actions"]}
    assert "stream" not in {b["node"] for b in result["blocked"]}
    csv.finish("done")
    (approve,) = playbook(csv)["actions"]
    assert (approve["kind"], approve["node"]) == ("approve", "ok")
    assert approve["title"] == "Approve release"
    assert approve["commands"] == ["orca-planner decision resolve csv ok approved --yes"]
    csv.call("decision", "resolve", "csv", "ok", "approved", "--yes")
    final = playbook(csv)
    assert [s["kind"] for s in final["actions"]] == ["done"] and final["blocked"] == []


def test_ac004_dispatched_waits_and_failed_retries(csv: Flow, orca: Orca) -> None:
    """Kind: new (was guard). T-5. The dispatch is made with `--model gpt-6-luna`."""
    csv.call(
        "orca", "dispatch", "csv", "parser", "parser-1",
        "--run", "run_1", "--repo", "path:/repo", "--model", "gpt-6-luna", "--yes",
    )  # fmt: skip
    csv.finish("fixtures")
    by_node = steps(csv)
    wait = by_node["parser"]
    assert wait["kind"] == "wait" and "ctx_1" in wait["title"]
    assert wait["commands"][0] == "orca-planner orca reconcile csv parser parser-1 --yes"
    csv.call("step", "fail", "csv", "parser", "parser-1", "boom", "--yes")
    retry = steps(csv)["parser"]
    assert retry["kind"] == "retry"
    assert retry["commands"] == ["orca-planner step retry csv parser parser-1 --yes"]
    csv.call("step", "retry", "csv", "parser", "parser-1", "--yes")
    again = steps(csv)["parser"]
    assert again["kind"] == "dispatch" and "parser-2" in again["commands"][0]


def test_ac005_byte_identical_output(csv: Flow, capsys: pytest.CaptureFixture[str]) -> None:
    csv.finish("parser")
    outputs = []
    for _ in range(2):
        assert run(["--store", csv.db, "--json", "instructions", "csv"]) == 0
        outputs.append(capsys.readouterr().out)
    assert outputs[0] == outputs[1] and outputs[0].count("\n") == 1


def test_ac006_text_is_markdown_naming_json_commands(
    csv: Flow, capsys: pytest.CaptureFixture[str]
) -> None:
    for task in ("parser", "fixtures", "import"):
        csv.finish(task)
    data = playbook(csv)
    assert run(["--store", csv.db, "instructions", "csv"]) == 0
    text = capsys.readouterr().out
    assert text.startswith("# Coordinator instructions for plan csv")
    assert "## Protocol" in text and "## Actions" in text
    for s in data["actions"]:
        assert f"{s['kind']}: [{s['task']}] {s['title']}" in text
        for command in s["commands"]:
            assert command in text
    assert "`small` leads to: done" in text


def test_unsealed_plan_is_refused(flow: Flow) -> None:
    assert flow.call("instructions", "csv", code=1)["code"] == "workflow_gate"


def test_protocol_tells_the_coordinator_to_fill_the_model(csv: Flow) -> None:
    """Kind: new. Contract 4.2. The protocol sentence for dispatch names `<model>` and `[orca]`."""
    protocol = playbook(csv)["protocol"]
    assert (
        "orca-planner never starts workers itself: for a dispatch action run its "
        "`orca-planner orca dispatch` command (replace <run-id> with your Orca run, and <repo> "
        "and <model>, when shown, with the repository and worker model; `[orca]` in "
        ".orca-planner/config.toml fills them in)."
    ) in protocol
    assert not any("<agent>" in line for line in protocol)
