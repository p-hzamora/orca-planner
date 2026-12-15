"""Stop a task whose required skills or agents are missing (AC1-AC6).

Each docstring starts with `[new]` (fails until the feature exists) or `[guard]` (passes today
and must keep passing). Everything is black-box: the CLI with --json, a configured capability
probe and a fake Orca binary that records the argv of every call.
"""

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from test_worker import Orca, store_step, store_workflow, workflow_text

from orca_planner.interfaces.cli.app import run

STOP = "do not start the work"
FAIL_COMMAND = 'task fail ID TASK ASSIGNMENT "missing: skill X, agent Y" --yes'


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    monkeypatch.setenv("EDITOR", "false")
    monkeypatch.setenv("VISUAL", "false")
    Path("request.md").write_text("Build the thing.")


@pytest.fixture
def orca(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Orca:
    return Orca(tmp_path, monkeypatch)


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def text_of(capsys: pytest.CaptureFixture[str], *args: str) -> str:
    assert run(list(args)) == 0
    return capsys.readouterr().out


def probe_command(command: str) -> None:
    Path(".orca-planner").mkdir(exist_ok=True)
    Path(".orca-planner/config.toml").write_text(f"[capabilities]\nprobe = '{command}'\n")


def installed(skills: tuple[str, ...] = (), agents: tuple[str, ...] = ()) -> None:
    """Configure a probe that reports exactly these skills and agents as installed."""
    payload = json.dumps({"skills": list(skills), "agents": list(agents)})
    Path("probe.py").write_text(f"print({payload!r})")
    probe_command(f"{sys.executable} {Path('probe.py').resolve()}")


def step_with(step: str, extra: str) -> str:
    return (
        f"id: {step}\nversion: 1\nkind: task\ndescription: {step}.\noutputs: [{step}_out]\n"
        f"{extra}prompt: Do it.\ndone_when: [done]\n"
    )


REQUIRES = "requires:\n  skills: [tdd]\n  agents: [rev]\n"


def make_plan(capsys: pytest.CaptureFixture[str], extra: str = REQUIRES) -> None:
    """Plan `p` with one task `t` whose step carries `extra`."""
    store_step("s", step_with("s", extra))
    store_workflow("one", workflow_text("one", "t[T]", "t: {uses: s@1}"))
    call(capsys, "plan", "create", "p", "request.md", "--workflow", "one@1", "--no-hitl", "--yes")


def claim(capsys: pytest.CaptureFixture[str], *extra: str, code: int = 0) -> Any:
    return call(
        capsys, "task", "claim", "p", "t", "t-1", "--worker", "w", *extra, "--yes", code=code
    )


def dispatch(capsys: pytest.CaptureFixture[str], *extra: str, code: int = 0) -> Any:
    return call(
        capsys, "orca", "dispatch", "p", "t", "t-1", "--run", "r", "--repo", "path:/repo",
        "--model", "gpt-6-luna", *extra, "--yes", code=code,
    )  # fmt: skip


def shown_task(capsys: pytest.CaptureFixture[str]) -> Any:
    return call(capsys, "plan", "show", "p")["tasks"]["t"]


def brief(capsys: pytest.CaptureFixture[str]) -> str:
    return str(call(capsys, "task", "brief", "p", "t")["content"])


def section(content: str, title: str) -> str:
    return content.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]


def dispatch_step(capsys: pytest.CaptureFixture[str], *args: str) -> Any:
    steps = call(capsys, "instructions", *(args or ("p",)))["steps"]
    return next(s for s in steps if s["kind"] == "dispatch")


# -------------------------------------------------------------------------------- AC1 brief


@pytest.mark.parametrize(
    "requires",
    [
        pytest.param("requires:\n  skills: [tdd]\n", id="skills"),
        pytest.param("requires:\n  agents: [rev]\n", id="agents"),
        pytest.param(REQUIRES, id="both"),
    ],
)
def test_ac1_brief_tells_the_executor_to_stop(
    requires: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """[new] AC1: required skills or agents add the stop sentence and the fail command."""
    make_plan(capsys, requires)
    text = " ".join(section(brief(capsys), "Required skills and agents").split())
    assert STOP in text.lower()
    assert FAIL_COMMAND in text
    assert "coordinator" in text


def test_ac1_tools_only_step_has_no_stop_sentence(capsys: pytest.CaptureFixture[str]) -> None:
    """[guard] AC1: a step requiring only tools keeps today's text."""
    make_plan(capsys, "requires:\n  tools: [uv]\n")
    content = brief(capsys)
    assert "uv" in content
    assert STOP not in content.lower() and "missing:" not in content


def test_ac1_optional_entries_do_not_tell_the_executor_to_stop(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[guard] AC1: optional skills keep their use text and add no stop sentence."""
    make_plan(capsys, "optional:\n  - skill: noesis\n    use: Search the notes.\n")
    content = brief(capsys)
    assert "Search the notes." in content
    assert STOP not in content.lower() and "missing:" not in content


# ------------------------------------------------------------------------------ AC2 report


@pytest.mark.parametrize(
    ("skills", "agents", "missing_skills", "missing_agents"),
    [
        pytest.param((), ("rev",), ["tdd"], [], id="skill"),
        pytest.param(("tdd",), (), [], ["rev"], id="agent"),
        pytest.param((), (), ["tdd"], ["rev"], id="both"),
    ],
)
def test_ac2_instructions_report_what_is_missing(
    skills: tuple[str, ...],
    agents: tuple[str, ...],
    missing_skills: list[str],
    missing_agents: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[new] AC2: the dispatch step lists exactly the missing skills and agents."""
    make_plan(capsys)
    installed(skills, agents)
    step = dispatch_step(capsys)
    assert step["missing_skills"] == missing_skills
    assert step["missing_agents"] == missing_agents


def test_ac2_text_instructions_name_what_is_missing(capsys: pytest.CaptureFixture[str]) -> None:
    """[new] R2: the text playbook names the missing skill and agent."""
    make_plan(capsys, "requires:\n  skills: [zz-skill]\n  agents: [zz-agent]\n")
    installed()
    out = text_of(capsys, "instructions", "p")
    assert "zz-skill" in out and "zz-agent" in out


def test_ac2_program_instructions_report_what_is_missing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[new] R2: program instructions carry the missing lists too."""
    store_step("s", step_with("s", REQUIRES))
    store_workflow("one", workflow_text("one", "t[T]", "t: {uses: s@1}"))
    Path("prog.yaml").write_text(
        "version: 1\nid: svc\nhitl: false\ndiagram: |\n  flowchart TD\n    p[p]\n"
        "plans:\n  p:\n    request: request.md\n    workflow: one@1\n"
    )
    call(capsys, "program", "compile", "prog.yaml", "--yes")
    installed()
    step = dispatch_step(capsys, "--program", "svc")
    assert (step["missing_skills"], step["missing_agents"]) == (["tdd"], ["rev"])


# ----------------------------------------------------------------------------- AC3 refusal


@pytest.mark.parametrize(
    ("skills", "agents", "missing_skills", "missing_agents"),
    [
        pytest.param((), ("rev",), ["tdd"], [], id="skill"),
        pytest.param(("tdd",), (), [], ["rev"], id="agent"),
    ],
)
def test_ac3_claim_is_refused_and_nothing_is_written(
    skills: tuple[str, ...],
    agents: tuple[str, ...],
    missing_skills: list[str],
    missing_agents: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[new] AC3: exit 1, code, metadata, next_steps; the task stays pending."""
    make_plan(capsys)
    installed(skills, agents)
    before = shown_task(capsys)
    error = claim(capsys, code=1)
    assert error["code"] == "missing_requirements"
    assert error["metadata"]["task_id"] == "t"
    assert error["metadata"]["missing_skills"] == missing_skills
    assert error["metadata"]["missing_agents"] == missing_agents
    assert "--allow-missing" in json.dumps(error["next_steps"])
    after = shown_task(capsys)
    assert after["status"] == "pending" and after == before


def test_ac3_dispatch_is_refused_and_no_worker_starts(
    capsys: pytest.CaptureFixture[str], orca: Orca
) -> None:
    """[new] AC3: orca dispatch refuses before reserving or starting a worker."""
    make_plan(capsys)
    installed()
    error = dispatch(capsys, code=1)
    assert error["code"] == "missing_requirements"
    assert error["metadata"]["missing_skills"] == ["tdd"]
    assert error["metadata"]["missing_agents"] == ["rev"]
    assert orca.starts == []
    task = shown_task(capsys)
    assert task["status"] == "pending" and task["attempts"] == []


def test_ac3_readiness_gate_is_reported_before_missing_requirements(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[guard] R3: a task that is not ready keeps its own error."""
    store_step("a", step_with("a", ""))
    store_step("s", step_with("s", REQUIRES))
    store_workflow("two", workflow_text("two", "a[A] --> t[T]", "a: {uses: a@1}\nt: {uses: s@1}"))
    call(capsys, "plan", "create", "p", "request.md", "--workflow", "two@1", "--no-hitl", "--yes")
    installed()
    assert claim(capsys, code=1)["code"] == "workflow_gate"


# ---------------------------------------------------------------------- AC4 override/replay


def test_ac4_allow_missing_claims_the_task_and_brief_keeps_the_stop(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[new] AC4: --allow-missing overrides; the brief still tells the executor to stop."""
    make_plan(capsys)
    installed()
    assert claim(capsys, "--allow-missing")["outcome"] == "saved"
    assert shown_task(capsys)["status"] == "claimed"
    assert STOP in " ".join(brief(capsys).split()).lower()


def test_ac4_replay_of_an_overridden_claim_is_unchanged_without_the_flag(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[new] AC4: repeating an existing claim is never re-checked."""
    make_plan(capsys)
    installed()
    claim(capsys, "--allow-missing")
    assert claim(capsys)["outcome"] == "unchanged"


def test_ac4_replay_after_an_uninstall_is_unchanged(capsys: pytest.CaptureFixture[str]) -> None:
    """[guard] AC4: a claim made while installed stays unchanged after a skill disappears."""
    make_plan(capsys)
    installed(("tdd",), ("rev",))
    claim(capsys)
    installed()
    assert claim(capsys)["outcome"] == "unchanged"


def test_ac4_allow_missing_dispatch_starts_one_worker_and_replays_unchanged(
    capsys: pytest.CaptureFixture[str], orca: Orca
) -> None:
    """[new] AC4: override on orca dispatch; a flagless repeat starts no second worker."""
    make_plan(capsys)
    installed()
    assert dispatch(capsys, "--allow-missing")["outcome"] == "saved"
    assert dispatch(capsys)["outcome"] == "unchanged"
    assert len(orca.starts) == 1


# ---------------------------------------------------------------- AC5 installed / unknown


def test_ac5_claim_succeeds_when_all_is_installed_under_namespaced_names(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[guard] AC5: a bare requirement matches a namespaced installed name."""
    make_plan(capsys)
    installed(("suite:tdd",), ("suite:rev",))
    assert claim(capsys)["outcome"] == "saved"


def test_ac5_tools_and_optional_entries_are_never_checked(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[guard] R3: missing tools and optional skills do not block a claim."""
    make_plan(capsys, "requires:\n  tools: [nope]\noptional:\n  - skill: noesis\n    use: Read.\n")
    installed()
    assert claim(capsys)["outcome"] == "saved"


PROBES = [
    pytest.param(None, id="no-probe"),
    pytest.param(f'{sys.executable} -c "import sys; sys.exit(3)"', id="probe-fails"),
    pytest.param(f'{sys.executable} -c "print(123456)"', id="bad-output"),
]


@pytest.mark.parametrize("command", PROBES)
def test_ac5_claim_succeeds_when_availability_cannot_be_told(
    command: str | None, capsys: pytest.CaptureFixture[str]
) -> None:
    """[guard] AC5: no probe, a failing probe or bad output refuses nothing."""
    make_plan(capsys)
    if command:
        probe_command(command)
    assert claim(capsys)["outcome"] == "saved"


def test_ac5_instructions_report_nothing_when_all_is_installed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[new] AC5: both lists are empty when everything is installed."""
    make_plan(capsys)
    installed(("suite:tdd",), ("rev",))
    step = dispatch_step(capsys)
    assert (step["missing_skills"], step["missing_agents"]) == ([], [])


@pytest.mark.parametrize("command", PROBES)
def test_ac5_instructions_report_nothing_when_availability_cannot_be_told(
    command: str | None, capsys: pytest.CaptureFixture[str]
) -> None:
    """[new] AC5: an unknown machine state yields empty lists."""
    make_plan(capsys)
    if command:
        probe_command(command)
    step = dispatch_step(capsys)
    assert (step["missing_skills"], step["missing_agents"]) == ([], [])


# ------------------------------------------------------------------------------ AC6 guide


@pytest.mark.parametrize(
    ("reference", "terms"),
    [
        pytest.param("tasks", ["missing_requirements", "--allow-missing"], id="tasks"),
        pytest.param("instructions", ["missing_skills", "missing_agents"], id="instructions"),
    ],
)
def test_ac6_guide_documents_missing_requirements(
    reference: str, terms: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """[new] AC6: the guide references mention the refusal, the flag and the fields."""
    out = text_of(capsys, "skills", "get", "orca-planner", "--reference", reference)
    for term in terms:
        assert term in out
