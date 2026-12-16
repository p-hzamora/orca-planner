# ruff: noqa: E501
"""Worker preference (model, effort) on steps and workflow nodes (designs A-G, AC1, AC5).

Each docstring starts with `[new]` (fails until the feature exists) or `[guard]` (passes today
and must keep passing). Everything is black-box: the CLI with --json plus a fake Orca binary
that records the argv of every call.
"""

import json
import stat
import sys
from pathlib import Path
from typing import Any

import pytest
from test_orca import FAKE_ORCA

from orca_planner.interfaces.cli.app import run

RECORDING = FAKE_ORCA.replace(
    "args = sys.argv[2:]\n",
    "args = sys.argv[2:]\n"
    "with open(os.environ['FAKE_ORCA_ARGV'], 'a') as handle:\n"
    "    handle.write(json.dumps(sys.argv[1:]) + '\\n')\n",
)
assert RECORDING != FAKE_ORCA

TAIL = "prompt: Do it.\ndone_when: [done]\n"


def step_text(step: str, kind: str = "task", worker: str = "") -> str:
    outputs = f"outputs: [{step}_out]\n" if kind == "task" else ""
    extra = f"worker: {worker}\n" if worker else ""
    return f"id: {step}\nversion: 1\nkind: {kind}\ndescription: {step}.\n{outputs}{extra}{TAIL}"


def workflow_text(wid: str, diagram: str, nodes: str) -> str:
    body = "".join(f"    {line}\n" for line in diagram.strip().splitlines())
    items = "".join(f"  {line}\n" for line in nodes.strip().splitlines())
    return (
        f"id: {wid}\nversion: 1\nstatus: draft\ndescription: {wid}.\n"
        f"diagram: |\n  flowchart TD\n{body}nodes:\n{items}"
    )


def store_step(step: str, text: str) -> None:
    path = Path(f".orca-planner/steps/{step}@1.yaml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def store_workflow(wid: str, text: str) -> None:
    path = Path(f".orca-planner/workflows/{wid}@1.yaml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    monkeypatch.setenv("EDITOR", "false")
    monkeypatch.setenv("VISUAL", "false")
    Path("request.md").write_text("Build the thing.")


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


class Orca:
    """A fake Orca CLI that records the argv of every call."""

    def __init__(self, path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.argv_file = path / "argv.log"
        script = path / "fake-orca"
        script.write_text(f"#!{sys.executable}\n{RECORDING}")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        monkeypatch.setenv("ORCA_CLI_COMMAND", str(script))
        monkeypatch.setenv("FAKE_ORCA_STATE", str(path / "orca.json"))
        monkeypatch.setenv("FAKE_ORCA_ARGV", str(self.argv_file))
        monkeypatch.delenv("FAKE_ORCA_LOSE_RECEIPT", raising=False)

    @property
    def calls(self) -> list[list[str]]:
        if not self.argv_file.exists():
            return []
        return [json.loads(line) for line in self.argv_file.read_text().splitlines()]

    @property
    def starts(self) -> list[list[str]]:
        return [c for c in self.calls if "worker-start" in c]

    def option(self, argv: list[str], flag: str) -> str | None:
        return argv[argv.index(flag) + 1] if flag in argv else None


@pytest.fixture
def orca(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Orca:
    return Orca(tmp_path, monkeypatch)


def single(step_worker: str = "", node_worker: str = "") -> None:
    """Store a one-task workflow `one` (node `t` uses step `s`)."""
    store_step("s", step_text("s", worker=step_worker))
    node = f", worker: {node_worker}" if node_worker else ""
    store_workflow("one", workflow_text("one", "t[T]", f"t: {{uses: s@1{node}}}"))


def make_plan(capsys: pytest.CaptureFixture[str], plan: str = "p", workflow: str = "one@1") -> Any:
    return call(
        capsys, "plan", "create", plan, "request.md", "--workflow", workflow, "--no-hitl", "--yes"
    )


def dispatch(
    capsys: pytest.CaptureFixture[str], *extra: str, code: int = 0, plan: str = "p"
) -> Any:
    return call(
        capsys, "orca", "dispatch", plan, "t", "t-1", "--run", "r", "--repo", "path:/repo",
        *extra, "--yes", code=code,
    )  # fmt: skip


def dispatch_command(capsys: pytest.CaptureFixture[str], plan: str = "p") -> str:
    (entry,) = [s for s in call(capsys, "instructions", plan)["actions"] if s["node"] == "t"]
    assert entry["kind"] == "dispatch"
    return str(entry["commands"][0])


# ----------------------------------------------------------------------------------------- A


def test_a_step_worker_reaches_brief_instructions_and_step_show(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[new] A: a step's worker is the effective worker when the node declares none."""
    single(step_worker="{model: gpt-6-luna, effort: high}")
    expected = {"model": "gpt-6-luna", "effort": "high"}
    assert call(capsys, "step-definition", "show", "s")["step"]["worker"] == expected
    make_plan(capsys)
    assert call(capsys, "step", "brief", "p", "t")["step"]["worker"] == expected
    command = dispatch_command(capsys)
    assert "--model gpt-6-luna --effort high" in command and "<model>" not in command


def test_a_step_worker_without_effort_omits_the_effort_flag(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[new] A (sub-case): model only -> effort None, command has --model and no --effort.

    Tagged new rather than guard: a `worker` key is rejected today, so it cannot pass yet."""
    single(step_worker="{model: gpt-6-luna}")
    make_plan(capsys)
    worker = call(capsys, "step", "brief", "p", "t")["step"]["worker"]
    assert (worker["model"], worker["effort"]) == ("gpt-6-luna", None)
    command = dispatch_command(capsys)
    assert "--model gpt-6-luna" in command and "--effort" not in command


# ----------------------------------------------------------------------------------------- B


def test_b_node_worker_replaces_the_step_worker_wholesale(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[new] B: node {model: claude-opus-5-5} wins over step {gpt-6-luna, high}; effort is not inherited."""
    single(step_worker="{model: gpt-6-luna, effort: high}", node_worker="{model: claude-opus-5-5}")
    make_plan(capsys)
    worker = call(capsys, "step", "brief", "p", "t")["step"]["worker"]
    assert (worker["model"], worker["effort"]) == ("claude-opus-5-5", None)
    command = dispatch_command(capsys)
    assert "--model claude-opus-5-5" in command and "--effort" not in command
    assert "gpt-6-luna" not in command


def test_b_empty_node_worker_clears_the_step_worker(capsys: pytest.CaptureFixture[str]) -> None:
    """[new] B (D-001): node `worker: {}` clears the step worker; the placeholder returns."""
    single(step_worker="{model: gpt-6-luna, effort: high}", node_worker="{}")
    make_plan(capsys)
    assert call(capsys, "step", "brief", "p", "t")["step"].get("worker") in (None, {})
    assert "--model <model> --yes" in dispatch_command(capsys)


# ----------------------------------------------------------------------------------------- C


def test_c_dispatch_flags_win_over_node_and_step(
    capsys: pytest.CaptureFixture[str], orca: Orca
) -> None:
    """[new] C: --model/--effort flags beat both node and step; --effort reaches worker-start."""
    single(step_worker="{model: gpt-6-luna, effort: high}", node_worker="{model: claude-opus-5-5}")
    make_plan(capsys)
    dispatch(capsys, "--model", "claude-haiku-5-5", "--effort", "low")
    (start,) = orca.starts
    assert orca.option(start, "--agent") == "claude"
    assert orca.option(start, "--model") == "claude-haiku-5-5"
    assert orca.option(start, "--effort") == "low"


# Rows: (step worker, node worker, flags, expected model, expected effort).
TABLE = [
    pytest.param("", "{model: gpt-6-luna, effort: high}", [], "gpt-6-luna", "high", id="node-only"),
    pytest.param(
        "", "{model: gpt-6-luna, effort: high}", ["--effort", "low"], "gpt-6-luna", "low", id="flag-effort"
    ),
    pytest.param(
        "", "{model: gpt-6-luna, effort: high}", ["--model", "gpt-6-luna"], "gpt-6-luna", "high",
        id="same-agent-inherits-effort",
    ),
    pytest.param(
        "", "{model: gpt-6-luna, effort: high}", ["--model", "claude-haiku-5-5"], "claude-haiku-5-5", None,
        id="other-agent-drops-effort",
    ),
    pytest.param(
        "", "{model: gpt-6-luna, effort: high}", ["--model", "claude-haiku-5-5", "--effort", "low"], "claude-haiku-5-5",
        "low", id="other-agent-own-effort",
    ),
    pytest.param(
        "", "{effort: high}", ["--model", "claude-haiku-5-5"], "claude-haiku-5-5", "high",
        id="worker-without-agent-keeps-effort",
    ),
    pytest.param("", "{model: claude-opus-5-5}", ["--model", "claude-haiku-5-5"], "claude-haiku-5-5", None, id="amended-row"),  # noqa: E501
    pytest.param("", "{model: claude-opus-5-5}", [], "claude-opus-5-5", None, id="agent-only"),
    pytest.param("{model: gpt-6-luna, effort: high}", "", [], "gpt-6-luna", "high", id="step-only"),
    pytest.param(
        "{model: gpt-6-luna, effort: high}", "{model: claude-opus-5-5}", ["--model", "claude-haiku-5-5"], "claude-haiku-5-5", None,
        id="node-claude-flag-gemini-no-inherited-effort",
    ),
    pytest.param("", "", ["--model", "claude-haiku-5-5", "--effort", "low"], "claude-haiku-5-5", "low", id="no-worker"),
]  # fmt: skip


@pytest.mark.parametrize(("step_worker", "node_worker", "flags", "model", "effort"), TABLE)
def test_c_dispatch_worker_precedence_table(
    step_worker: str,
    node_worker: str,
    flags: list[str],
    model: str,
    effort: str | None,
    capsys: pytest.CaptureFixture[str],
    orca: Orca,
) -> None:
    """[new] C: resolved model and effort handed to worker-start for every precedence row."""
    single(step_worker=step_worker, node_worker=node_worker)
    make_plan(capsys)
    dispatch(capsys, *flags)
    (start,) = orca.starts
    assert orca.option(start, "--model") == model
    assert orca.option(start, "--agent") == ("codex" if model.startswith("gpt-") else "claude")
    assert orca.option(start, "--effort") == effort


def test_c_repeating_a_dispatch_resolved_from_the_worker_is_unchanged(
    capsys: pytest.CaptureFixture[str], orca: Orca
) -> None:
    """[new] C: replay compares resolved values, so a flagless repeat starts no second worker."""
    single(node_worker="{model: gpt-6-luna, effort: high}")
    make_plan(capsys)
    assert dispatch(capsys)["outcome"] == "saved"
    assert dispatch(capsys)["outcome"] == "unchanged"
    assert dispatch(capsys, "--model", "gpt-6-luna", "--effort", "high")["outcome"] == "unchanged"
    assert len(orca.starts) == 1


# ----------------------------------------------------------------------------------------- D


def test_d_no_worker_and_no_flag_is_invalid_usage_and_changes_nothing(
    capsys: pytest.CaptureFixture[str], orca: Orca
) -> None:
    """[new] D: no model anywhere -> invalid_usage naming --model and worker; nothing reserved."""
    single()
    make_plan(capsys)
    error = dispatch(capsys, code=2)
    assert error["code"] == "invalid_usage"
    assert error["metadata"]["domain_code"] == "missing_worker_model"
    assert "--model" in error["message"] and "worker" in error["message"]
    assert call(capsys, "task", "show", "p")["steps"]["t"]["attempts"] == []
    assert orca.calls == []


def test_d_worker_without_model_and_no_flag_is_invalid_usage(
    capsys: pytest.CaptureFixture[str], orca: Orca
) -> None:
    """[new] D: a worker that only names effort still leaves the model unresolved."""
    single(node_worker="{effort: high}")
    make_plan(capsys)
    error = dispatch(capsys, code=2)
    assert error["code"] == "invalid_usage" and "--model" in error["message"]
    assert call(capsys, "task", "show", "p")["steps"]["t"]["attempts"] == []
    assert orca.calls == []


# ----------------------------------------------------------------------------------------- E


def test_e_decision_by_agent_carries_its_worker(capsys: pytest.CaptureFixture[str]) -> None:
    """[new] E: a `by: agent` decision node accepts a worker, shown in workflow show and decide."""
    for step, kind in (("s1", "task"), ("s2", "task"), ("s3", "task"), ("pick", "decision")):
        store_step(step, step_text(step, kind))
    text = workflow_text(
        "dec",
        "t[T] --> d{Pick}\nd -->|a| x[X]\nd -->|b| y[Y]",
        "t: {uses: s1@1}\n"
        "d: {uses: pick@1, by: agent, worker: {model: claude-opus-5-5, effort: medium}}\n"
        "x: {uses: s2@1}\ny: {uses: s3@1}",
    )
    store_workflow("dec", text)
    expected = {"model": "claude-opus-5-5", "effort": "medium"}
    call(capsys, "workflow", "validate", "dec@1")
    node = call(capsys, "workflow", "show", "dec@1")["workflow"]["nodes"]["d"]
    assert node["by"] == "agent" and node["worker"] == expected

    make_plan(capsys, "p", "dec@1")
    call(capsys, "step", "claim", "p", "t", "t-1", "--worker", "w", "--yes")
    output = Path("out.md")
    output.write_text("done")
    Path("evidence.json").write_text(
        json.dumps({"outputs": {"s1_out": str(output)}, "criteria": {"done": "ok"}})
    )
    call(capsys, "step", "complete", "p", "t", "t-1", "evidence.json", "--yes")
    (decide,) = [s for s in call(capsys, "instructions", "p")["actions"] if s["node"] == "d"]
    assert decide["kind"] == "decide"
    assert "decision brief" in decide["commands"][0]
    assert decide["worker"] == expected


# ----------------------------------------------------------------------------------------- F


def test_f_worker_only_edit_versions_a_pinned_step(capsys: pytest.CaptureFixture[str]) -> None:
    """[new] F: editing only `worker` of a pinned step writes s@2 and leaves s@1 untouched."""
    single()
    first = Path(".orca-planner/steps/s@1.yaml").read_text()
    edited = Path("edited.yaml")
    edited.write_text(first.replace("kind: task\n", "kind: task\nworker: {model: gpt-6-luna}\n"))
    result = call(capsys, "step-definition", "edit", "s", "--from", str(edited), "--yes")
    assert (result["outcome"], result["step"]["version"]) == ("versioned", 2)
    assert Path(".orca-planner/steps/s@1.yaml").read_text() == first
    assert "worker" in Path(".orca-planner/steps/s@2.yaml").read_text()
    assert call(capsys, "step-definition", "show", "s@2")["step"]["worker"]["model"] == "gpt-6-luna"
    saved = Path("saved.yaml")
    saved.write_text(Path(".orca-planner/steps/s@2.yaml").read_text())
    again = call(capsys, "step-definition", "edit", "s", "--from", str(saved), "--yes")
    assert again["outcome"] == "unchanged"


# ----------------------------------------------------------------------------------------- G


def test_g_old_files_and_plans_load_unchanged(capsys: pytest.CaptureFixture[str]) -> None:
    """[new] G (now --model): files without a worker validate; show keeps every old key; plans still work."""
    single()
    step = call(capsys, "step-definition", "validate", ".orca-planner/steps/s@1.yaml")
    call(capsys, "workflow", "validate", "one@1")
    shown = call(capsys, "step-definition", "show", "s")["step"]
    assert shown.get("worker") is None and step["step"].get("worker") is None
    old = {k: v for k, v in shown.items() if k != "worker"}
    assert old["id"] == "s" and old["version"] == 1 and old["kind"] == "task"
    assert old["description"] == "s." and old["outputs"] == ["s_out"]
    assert old["done_when"] == ["done"] and old["prompt"].strip() == "Do it."
    node = call(capsys, "workflow", "show", "one@1")["workflow"]["nodes"]["t"]
    assert node["uses"] == "s@1" and node.get("worker") is None
    make_plan(capsys)
    assert call(capsys, "step", "brief", "p", "t")["step"].get("worker") is None
    assert dispatch_command(capsys) == (
        "orca-planner orca dispatch p t t-1 --run <run-id> --model <model> --yes"
    )


# --------------------------------------------------------------------------------- validation


def validate_text(capsys: pytest.CaptureFixture[str], kind: str, worker: str, code: int) -> Any:
    if kind == "step":
        Path("v.yaml").write_text(step_text("v", worker=worker))
        return call(capsys, "step-definition", "validate", "v.yaml", code=code)
    store_step("s", step_text("s"))
    Path("v.yaml").write_text(workflow_text("v", "t[T]", f"t: {{uses: s@1, worker: {worker}}}"))
    return call(capsys, "workflow", "validate", "v.yaml", code=code)


@pytest.mark.parametrize("kind", ["step", "node"])
@pytest.mark.parametrize(
    ("worker", "fragment"),
    [
        pytest.param("{model: 1}", "worker.model", id="model-not-text"),
        pytest.param("{effort: [x]}", "worker.effort", id="effort-not-text"),
        pytest.param("{model: a, agent: x}", "worker.agent was replaced", id="legacy-agent"),
        pytest.param("{model: a, other: x}", "unknown keys", id="unknown-key"),
        pytest.param("codex", None, id="string"),
        pytest.param("[]", None, id="list"),
    ],
)
def test_ac1_invalid_worker_is_rejected_and_named(
    kind: str, worker: str, fragment: str | None, capsys: pytest.CaptureFixture[str]
) -> None:
    """[new] AC1: non-text values, unknown keys and non-maps fail validation naming the worker."""
    text = json.dumps(validate_text(capsys, kind, worker, 1))
    assert "worker" in text
    if fragment is None:
        assert "unknown" not in text.lower()
    else:
        assert fragment in text


@pytest.mark.parametrize("kind", ["step", "node"])
@pytest.mark.parametrize("worker", ["{}", "{model: m}", "{effort: e}", "{model: m, effort: e}"])
def test_ac1_valid_worker_shapes_are_accepted(
    kind: str, worker: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """[new] AC1: empty, model-only, effort-only and full workers validate."""
    validate_text(capsys, kind, worker, 0)


# ----------------------------------------------------------------------------------------- AC5


def test_ac5_effort_flag_is_appended_to_worker_start(
    capsys: pytest.CaptureFixture[str], orca: Orca
) -> None:
    """[new] AC5: `--effort high` follows the model in the worker-start argv."""
    single()
    make_plan(capsys)
    dispatch(capsys, "--model", "gpt-6-luna", "--effort", "high")
    (start,) = orca.starts
    assert start[start.index("--effort") : start.index("--effort") + 2] == ["--effort", "high"]


def test_ac5_no_effort_means_no_effort_argument(
    capsys: pytest.CaptureFixture[str], orca: Orca
) -> None:
    """[new] AC5 (now --model): without an effort the worker-start argv carries no --effort."""
    single()
    make_plan(capsys)
    dispatch(capsys, "--model", "gpt-6-luna")
    (start,) = orca.starts
    assert "--effort" not in start and orca.option(start, "--agent") == "codex"
