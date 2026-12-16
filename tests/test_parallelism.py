"""Parallelism (O6): data dependencies, write conflicts, edge lint and tracked splits."""

import json
from pathlib import Path
from typing import Any

import pytest
from conftest import install_feature_tdd

from orca_planner.interfaces.cli.app import run
from orca_planner.shared.paths import overlaps, within


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    install_feature_tdd()
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    Path("request.md").write_text("Add CSV import.")


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def definition(key: str, *requires: str, **fields: Any) -> dict[str, Any]:
    return {
        "id": key,
        "objective": f"Do {key}",
        "instructions": "Fixed prompt.",
        "inputs": [],
        "constraints": [],
        "outputs": [f"{key}_out"],
        "criteria": ["done"],
        "requires": list(requires),
        **fields,
    }


def manual(capsys: pytest.CaptureFixture[str], *tasks: dict[str, Any]) -> Any:
    call(capsys, "plan", "create", "csv", "request.md", "--hitl", "--yes")
    for task in tasks:
        Path(f"{task['id']}.json").write_text(json.dumps(task))
        call(capsys, "step", "put", "csv", f"{task['id']}.json", "--yes")
    return call(capsys, "task", "seal", "csv", "--yes")


def finish(capsys: pytest.CaptureFixture[str], key: str) -> Any:
    task = call(capsys, "task", "show", "csv")["steps"][key]["spec"]
    call(capsys, "step", "claim", "csv", key, f"{key}-1", "--worker", "w", "--yes")
    evidence = {
        "outputs": {name: f"artifacts/{key}/{name}" for name in task["outputs"]},
        "criteria": dict.fromkeys(task["criteria"], f"logs/{key}"),
    }
    Path("evidence.json").write_text(json.dumps(evidence))
    return call(capsys, "step", "complete", "csv", key, f"{key}-1", "evidence.json", "--yes")


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("src/**", "src/importer.py", True),
        ("src", "src/importer.py", True),
        ("src/*.py", "src/importer.py", True),
        ("src/*.py", "src/sub/importer.py", False),
        ("tests/**", "src/**", False),
        ("docs/**", "README.md", False),
    ],
)
def test_write_scopes_overlap(a: str, b: str, expected: bool) -> None:
    assert overlaps(a, b) is expected and overlaps(b, a) is expected


def test_write_scope_containment() -> None:
    assert within("src/importer/csv.py", "src/**")
    assert within("src/importer", "src")
    assert not within("src", "src/importer")
    assert not within("tests/test_csv.py", "src/**")


def test_docs_and_conclude_are_ready_together_after_verify(
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = call(
        capsys, "plan", "create", "csv", "request.md", "--workflow", "feature-tdd", "--no-hitl",
        "--yes",
    )  # fmt: skip
    for key in ("intake", "specify", "design", "plan", "contract", "tests", "impl", "integrate"):
        plan = finish(capsys, key)
    assert plan["ready"] == ["verify"]
    assert sorted(finish(capsys, "verify")["ready"]) == ["conclude", "docs"]


def test_overlapping_writes_run_one_after_the_other(capsys: pytest.CaptureFixture[str]) -> None:
    plan = manual(
        capsys,
        definition("parser", writes=["src/importer/**"]),
        definition("cli", writes=["src/importer/cli.py"]),
        definition("fixtures", writes=["tests/fixtures/**"]),
    )
    assert plan["ready"] == ["parser", "fixtures"]
    assert plan["steps"]["cli"]["blockers"] == ["parser"]
    assert finish(capsys, "parser")["ready"] == ["cli", "fixtures"]


def test_ordered_tasks_never_wait_on_each_other_twice(capsys: pytest.CaptureFixture[str]) -> None:
    plan = manual(
        capsys,
        definition("late", "early", writes=["src/**"]),
        definition("early", writes=["src/**"]),
        definition("other", writes=["src/a.py"]),
    )
    assert plan["ready"] == ["early"]
    assert plan["steps"]["other"]["blockers"] == ["early", "late"]
    finish(capsys, "early")
    assert finish(capsys, "late")["ready"] == ["other"]


def test_split_children_run_in_parallel_and_complete_the_parent(
    capsys: pytest.CaptureFixture[str],
) -> None:
    manual(
        capsys,
        definition("impl", writes=["src/**"], outputs=["parser", "command"]),
        definition("docs", "impl", outputs=["docs"]),
    )
    children = [
        definition("parser", writes=["src/importer/parser.py"], outputs=["parser"]),
        definition("command", writes=["src/importer/cli.py"], outputs=["command"]),
    ]
    Path("split.json").write_text(json.dumps(children))
    reason = "parser and CLI are independent"
    args = ("step", "split", "csv", "impl", "split.json", "--reason", reason, "--yes")
    plan = call(capsys, *args)
    assert plan["steps"]["impl"]["status"] == "split"
    assert plan["steps"]["impl"]["children"] == ["parser", "command"]
    assert plan["steps"]["parser"]["spec"]["split_from"] == "impl"
    assert plan["ready"] == ["parser", "command"]
    steps = call(capsys, "instructions", "csv")["actions"]
    assert [(s["kind"], s["node"]) for s in steps] == [
        ("dispatch", "parser"),
        ("dispatch", "command"),
    ]
    assert call(capsys, *args)["outcome"] == "unchanged"
    error = call(capsys, "step", "claim", "csv", "impl", "x", "--worker", "w", "--yes", code=1)
    assert "not ready" in error["message"]
    finish(capsys, "parser")
    shown = call(capsys, "task", "show", "csv")
    assert shown["steps"]["impl"]["status"] == "split"
    assert shown["steps"]["docs"]["blockers"] == ["impl"]
    done = finish(capsys, "command")
    assert done["steps"]["impl"]["status"] == "completed"
    assert done["ready"] == ["docs"]
    brief = call(capsys, "step", "brief", "csv", "docs")
    assert brief["upstream_outputs"] == {
        "impl": {"parser": "artifacts/parser/parser", "command": "artifacts/command/command"}
    }
    assert run(["task", "show", "csv"]) == 0
    text = capsys.readouterr().out
    assert "  split: parser and CLI are independent\n  parser: Do parser (completed)" in text


def test_a_split_must_cover_the_parent_and_keep_siblings_apart(
    capsys: pytest.CaptureFixture[str],
) -> None:
    manual(capsys, definition("impl", writes=["src/**"], outputs=["parser", "command"]))
    bad = [
        definition("parser", writes=["src/importer/**"], outputs=["parser"]),
        definition("command", writes=["src/importer/cli.py", "tests/x.py"], outputs=["cmd"]),
    ]
    Path("split.json").write_text(json.dumps(bad))
    args = ("step", "split", "csv", "impl", "split.json", "--reason", "r", "--yes")
    error = call(capsys, *args, code=1)
    assert "command writes ['tests/x.py'] outside ['src/**']" in error["message"]
    assert "no child covers the parent's outputs ['command']" in error["message"]
    bad[1] = definition("command", writes=["src/importer/cli.py"], outputs=["command"])
    Path("split.json").write_text(json.dumps(bad))
    error = call(capsys, *args, code=1)
    assert error["metadata"]["conflicts"] == ["parser and command both write ['src/importer/**']"]
    shown = call(capsys, "task", "show", "csv")
    assert list(shown["steps"]) == ["impl"] and shown["ready"] == ["impl"]
    bad[1] = definition("command", "parser", writes=["src/importer/cli.py"], outputs=["command"])
    Path("split.json").write_text(json.dumps(bad))
    assert call(capsys, *args)["ready"] == ["parser"]


def test_only_pending_tasks_split(capsys: pytest.CaptureFixture[str]) -> None:
    manual(capsys, definition("impl"))
    call(capsys, "step", "claim", "csv", "impl", "a1", "--worker", "w", "--yes")
    Path("split.json").write_text(json.dumps([definition("x", outputs=["impl_out"])]))
    args = ("step", "split", "csv", "impl", "split.json", "--reason", "r", "--yes")
    assert "Only a pending step" in call(capsys, *args, code=1)["message"]


def test_step_inputs_need_an_upstream_producer(capsys: pytest.CaptureFixture[str]) -> None:
    call(capsys, "plan", "create", "csv", "request.md", "--hitl", "--yes")
    task = definition(
        "verify", step_definition="verify@1", inputs=["request", "integration_branch"]
    )
    Path("t.json").write_text(json.dumps(task))
    call(capsys, "step", "put", "csv", "t.json", "--yes")
    error = call(capsys, "task", "seal", "csv", "--yes", code=1)
    assert error["metadata"]["missing_inputs"] == {"verify": ["integration_branch"]}


def test_validate_reports_unnecessary_serialization(capsys: pytest.CaptureFixture[str]) -> None:
    builtin = call(capsys, "workflow", "validate", str(_builtin()))
    assert not [w for w in builtin["warnings"] if "serializes" in w]
    text = (
        _builtin()
        .read_text()
        .replace(
            "    approve --> docs[Write docs]\n    approve --> conclude[Conclude]\n",
            "    approve --> docs[Write docs]\n    docs --> conclude[Conclude]\n",
        )
    )
    Path("serial.yaml").write_text(text)
    warnings = call(capsys, "workflow", "validate", "serial.yaml")["warnings"]
    assert [w for w in warnings if "serializes" in w] == [
        "docs --> conclude serializes two steps that share no data and no write paths; "
        "drop the edge to run them in parallel"
    ]
    missing = text.replace("    intake[Intake] --> specify[Specify]\n", "    specify[Specify]\n")
    Path("missing.yaml").write_text(missing.replace("  intake: {uses: intake@1}\n", ""))
    error = call(capsys, "workflow", "validate", "missing.yaml", code=1)
    assert {"node": "specify", "line": None, "message": (
        "needs inputs ['acceptance_criteria'] that no earlier node produces"
    )} in error["metadata"]["errors"]  # fmt: skip


def _builtin() -> Path:
    return Path(__file__).parents[1] / "examples/feature-tdd/feature-tdd.yaml"
