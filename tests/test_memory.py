"""Memory (O8): pluggable recall and remember, and the conclusion format."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from conftest import install_feature_tdd

from orca_planner.bounded_context.planning.domain.entities.conclusion import Conclusion
from orca_planner.exceptions.planning_errors import InvalidConclusion
from orca_planner.interfaces.cli.app import run

CONCLUSION = """---
outcome: delivered
---
# CSV import

## Decisions
- Parsed with the csv module instead of pandas, to keep dependencies small.
## Gotchas
- Empty files have no header row.
## Do differently
- Design the empty-file case first.
## Evidence
- logs/pytest.txt
"""

BEFORE_CONCLUDE = (
    "intake", "specify", "design", "plan", "contract", "tests", "impl", "integrate", "verify",
    "docs",
)  # fmt: skip

FAKE = """import json, pathlib, sys
log = pathlib.Path(sys.argv[1])
if sys.argv[2] == "remember":
    log.write_text(pathlib.Path(sys.argv[3]).read_text())
    print("note-42")
else:
    print(json.dumps({"results": [{"text": "Earlier: " + sys.argv[3]}, "plain note"]}))
"""


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    install_feature_tdd()
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    Path("request.md").write_text("Add CSV import with empty file handling.")
    Path("conclusion.md").write_text(CONCLUSION)


def configure(memory: str) -> None:
    Path(".orca-planner").mkdir(exist_ok=True)
    Path(".orca-planner/config.toml").write_text(f"[memory]\n{memory}\n")


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def finish(capsys: pytest.CaptureFixture[str], plan: str, key: str, **values: str) -> Any:
    task = call(capsys, "plan", "show", plan)["tasks"][key]["definition"]
    call(capsys, "task", "claim", plan, key, f"{key}-1", "--worker", "w", "--yes")
    evidence = {
        "outputs": {n: values.get(n, f"artifacts/{key}/{n}") for n in task["outputs"]},
        "criteria": dict.fromkeys(task["criteria"], f"logs/{key}"),
    }
    Path("evidence.json").write_text(json.dumps(evidence))
    return call(capsys, "task", "complete", plan, key, f"{key}-1", "evidence.json", "--yes")


def conclude(capsys: pytest.CaptureFixture[str], plan: str, conclusion: str) -> Any:
    call(
        capsys, "plan", "create", plan, "request.md", "--workflow", "feature-tdd", "--no-hitl",
        "--yes",
    )  # fmt: skip
    for key in BEFORE_CONCLUDE:
        finish(capsys, plan, key)
    return finish(capsys, plan, "conclude", conclusion=conclusion)


def plan_brief(capsys: pytest.CaptureFixture[str], plan: str) -> Any:
    for key in ("intake", "specify", "design"):
        finish(capsys, plan, key)
    return call(capsys, "task", "brief", plan, "plan")


def test_the_conclusion_format() -> None:
    conclusion = Conclusion.parse(CONCLUSION, plan_id="csv", workflow="feature-tdd@1")
    assert conclusion.outcome == "delivered"
    assert conclusion.render() == (
        "---\nplan: csv\nworkflow: feature-tdd@1\noutcome: delivered\n---\n"
        "## Decisions\n- Parsed with the csv module instead of pandas, to keep dependencies "
        "small.\n## Gotchas\n- Empty files have no header row.\n## Do differently\n"
        "- Design the empty-file case first.\n## Evidence\n- logs/pytest.txt\n"
    )
    with pytest.raises(InvalidConclusion) as missing:
        Conclusion.parse("## Decisions\n- x\n## Gotchas\n", plan_id="csv", workflow=None)
    assert missing.value.metadata == {"missing": ["Gotchas", "Do differently", "Evidence"]}
    with pytest.raises(InvalidConclusion):
        Conclusion.parse(CONCLUSION.replace("delivered", "done"), plan_id="c", workflow=None)


def test_file_memory_remembers_and_the_next_plan_recalls(
    capsys: pytest.CaptureFixture[str],
) -> None:
    done = conclude(capsys, "first", "conclusion.md")
    assert done["warnings"] == []
    (entry,) = Path(".orca-planner/memory/index.jsonl").read_text().splitlines()
    assert json.loads(entry)["plan"] == "first"
    assert Path(".orca-planner/memory/first.md").read_text().startswith("---\nplan: first\n")
    call(capsys, "plan", "create", "second", "request.md", "--workflow", "feature-tdd",
         "--no-hitl", "--yes")  # fmt: skip
    brief = plan_brief(capsys, "second")
    assert brief["prior_conclusions"][0].startswith("---\nplan: first\n")
    assert "## Prior conclusions\n\n---\nplan: first" in brief["content"]
    other = call(capsys, "task", "brief", "second", "contract", code=1)
    assert other["code"] == "workflow_gate"


def test_a_noesis_style_command_receives_the_conclusion(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    Path("fake.py").write_text(FAKE)
    script = f"{sys.executable} {tmp_path / 'fake.py'} {tmp_path / 'got.md'}"
    configure(
        f'adapter = "command"\nrecall = "{script} search {{query}}"\n'
        f'remember = "{script} remember {{path}}"'
    )
    assert conclude(capsys, "csv", "conclusion.md")["warnings"] == []
    received = (tmp_path / "got.md").read_text()
    assert received.startswith("---\nplan: csv\nworkflow: feature-tdd@1\noutcome: delivered")
    assert not Path(".orca-planner/memory").exists()
    call(capsys, "plan", "create", "next", "request.md", "--workflow", "feature-tdd",
         "--no-hitl", "--yes")  # fmt: skip
    brief = plan_brief(capsys, "next")
    assert brief["prior_conclusions"] == [
        "Earlier: Add CSV import with empty file handling.",
        "plain note",
    ]


def test_a_failing_memory_only_warns(capsys: pytest.CaptureFixture[str]) -> None:
    configure('adapter = "command"\nrecall = "false"\nremember = "false"')
    done = conclude(capsys, "csv", "conclusion.md")
    assert done["tasks"]["conclude"]["status"] == "completed"
    (warning,) = done["warnings"]
    assert warning.startswith("The conclusion was not remembered: Memory command 'false'")
    call(capsys, "plan", "create", "next", "request.md", "--workflow", "feature-tdd",
         "--no-hitl", "--yes")  # fmt: skip
    brief = plan_brief(capsys, "next")
    assert brief["prior_conclusions"] == []
    assert brief["warnings"][0].startswith("Prior conclusions are unavailable")
    assert run(["plan", "show", "csv"]) == 0


def test_a_malformed_conclusion_is_completed_but_not_remembered(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Path("bad.md").write_text("## Decisions\n- only this\n")
    done = conclude(capsys, "csv", "bad.md")
    assert done["tasks"]["conclude"]["status"] == "completed"
    assert "needs non-empty sections" in done["warnings"][0]
    assert not Path(".orca-planner/memory/index.jsonl").exists()


def test_memory_can_be_turned_off(capsys: pytest.CaptureFixture[str]) -> None:
    configure('adapter = "none"')
    assert conclude(capsys, "csv", "conclusion.md")["warnings"] == []
    assert not Path(".orca-planner/memory").exists()


def test_an_unknown_memory_adapter_is_a_settings_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure('adapter = "noesis"')
    error = call(capsys, "plan", "create", "csv", "request.md", "--hitl", "--yes", code=2)
    assert "Unknown memory adapter 'noesis'" in error["message"]
