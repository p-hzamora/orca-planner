"""Sub-workflows: workflows used as nodes (T1-T12). Each docstring carries its design kind.

Kind `new` fails before the feature exists; kind `guard` passes today and must keep passing.
Everything is driven through the CLI with --json, on both storage backends (autouse fixture).
"""

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from orca_planner.interfaces.cli.app import run

TASK_TAIL = "prompt: Do it.\ndone_when: [done]\n"

STEPS: dict[str, tuple[str, str, list[str], list[str]]] = {
    # id: (kind, profile, inputs, outputs)
    "make-ticket": ("task", "", [], ["ticket"]),
    "make-x": ("task", "", [], ["x"]),
    "use-ticket": ("task", "", ["ticket"], ["spec"]),
    "use-x": ("task", "", ["x"], ["y"]),
    "use-y": ("task", "", ["y"], ["z"]),
    "use-ya": ("task", "", ["y_a"], ["w"]),
    "check": ("task", "verify", ["y"], ["report"]),
    "side": ("task", "", [], ["side_out"]),
    "ok": ("approval", "", [], []),
    "pick": ("decision", "", [], []),
}


def step_text(step: str) -> str:
    kind, profile, inputs, outputs = STEPS[step]
    text = f"id: {step}\nversion: 1\nkind: {kind}\ndescription: {step}.\n"
    if profile:
        text += f"profile: {profile}\n"
    if inputs:
        text += f"inputs: [{', '.join(inputs)}]\n"
    if outputs:
        text += f"outputs: [{', '.join(outputs)}]\n"
    if kind == "task":
        return text + TASK_TAIL
    return text + ("prompt: Approve it.\n" if kind == "approval" else "prompt: Choose.\n")


INNER = """id: inner
version: 1
status: draft
description: inner.
inputs: [ticket]
outputs: [y]
diagram: |
  flowchart TD
    spec[Spec] --> mk[Make x]
    mk --> use[Use x]
    use --> check[Check]
    check --> ok((Ok))
    spec --> side[Side]
nodes:
  spec: {uses: use-ticket@1}
  mk: {uses: make-x@1}
  use: {uses: use-x@1}
  check: {uses: check@1}
  ok: {uses: ok@1}
  side: {uses: side@1}
"""

OUTER = """id: outer
version: 1
status: draft
description: outer.
diagram: |
  flowchart TD
    intake[Intake] --> build[[Build]]
    build --> close[Close]
nodes:
  intake: {uses: make-ticket@1}
  build: {uses: workflow:inner@1}
  close: {uses: use-y@1}
"""

MID = """id: mid
version: 1
status: draft
description: mid.
diagram: |
  flowchart TD
    review[[Review]]
nodes:
  review: {uses: workflow:inner@1}
"""

DEEP = """id: deep
version: 1
status: draft
description: deep.
diagram: |
  flowchart TD
    start[Start] --> wrap[[Wrap]]
nodes:
  start: {uses: make-ticket@1}
  wrap: {uses: workflow:mid@1}
"""

INNER_P = """id: inner-p
version: 1
status: draft
description: inner-p.
params:
  fast: {type: bool, default: 'false'}
diagram: |
  flowchart TD
    mk[Make x] --> choice{Choice}
    choice -->|quick| q[Quick]
    choice -->|slow| s[Slow]
nodes:
  mk: {uses: make-x@1}
  choice: {uses: pick@1, resolve: quick if params.fast else slow}
  q: {uses: side@1}
  s: {uses: side@1}
"""

OUTER_P = """id: outer-p
version: 1
status: draft
description: outer-p.
params:
  fast: {type: bool, default: 'true'}
diagram: |
  flowchart TD
    intake[Intake] --> build[[Build]]
nodes:
  intake: {uses: make-ticket@1}
  build: {uses: workflow:inner-p@1, with: {fast: params.fast}}
"""


def wf(wid: str, diagram: str, nodes: str, extra: str = "") -> str:
    """A workflow file text; `diagram` and `nodes` are given unindented."""
    body = "".join(f"  {line}\n" for line in diagram.strip().splitlines())
    items = "".join(f"  {line}\n" for line in nodes.strip().splitlines())
    return (
        f"id: {wid}\nversion: 1\nstatus: draft\ndescription: {wid}.\n{extra}"
        f"diagram: |\n  flowchart TD\n{body}nodes:\n{items}"
    )


def store_step(step: str, text: str) -> None:
    path = Path(f".orca-planner/steps/{step}/1.yaml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def store_workflow(wid: str, text: str, version: int = 1) -> None:
    path = Path(f".orca-planner/workflows/{wid}/{version}.yaml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.replace("version: 1\n", f"version: {version}\n", 1))


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Project-store steps and the four core workflows; the feature-tdd example is not used."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    Path("request.md").write_text("Build the thing.")
    for step in STEPS:
        store_step(step, step_text(step))
    for wid, text in (("inner", INNER), ("outer", OUTER), ("mid", MID), ("deep", DEEP)):
        store_workflow(wid, text)


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def validate_file(capsys: pytest.CaptureFixture[str], text: str) -> list[tuple[str | None, str]]:
    Path("wf.yaml").write_text(text)
    error = call(capsys, "workflow", "validate", "wf.yaml", code=1)
    assert error["code"] == "invalid_workflow"
    return [(e["node"], e["message"]) for e in error["metadata"]["errors"]]


def validate_ref(capsys: pytest.CaptureFixture[str], ref: str) -> list[tuple[str | None, str]]:
    error = call(capsys, "workflow", "validate", ref, code=1)
    assert error["code"] == "invalid_workflow"
    return [(e["node"], e["message"]) for e in error["metadata"]["errors"]]


def has(found: list[tuple[str | None, str]], node: str, message: str) -> bool:
    return any(n == node and message in m for n, m in found)


def create(capsys: pytest.CaptureFixture[str], plan: str, workflow: str, *extra: str) -> Any:
    mode = () if "--hitl" in extra else ("--no-hitl",)
    return call(
        capsys, "plan", "create", plan, "request.md", "--workflow", workflow, *mode, *extra, "--yes"
    )


def finish(capsys: pytest.CaptureFixture[str], plan: str, key: str) -> Any:
    shown = call(capsys, "plan", "show", plan)["tasks"][key]
    attempt = f"{key}-{len(shown['attempts']) + 1}"
    definition = shown["definition"]
    call(capsys, "task", "claim", plan, key, attempt, "--worker", "w", "--yes")
    outputs: dict[str, str] = {}
    for name in definition["outputs"]:
        path = Path(f"artifacts/{plan}/{key}/{name}.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{name} of {plan}:{key}")
        outputs[name] = str(path)
    Path("evidence.json").write_text(
        json.dumps({"outputs": outputs, "criteria": dict.fromkeys(definition["criteria"], "ok")})
    )
    return call(capsys, "task", "complete", plan, key, attempt, "evidence.json", "--yes")


def archived(plan_result: dict[str, Any], key: str, output: str) -> str:
    return str(plan_result["tasks"][key]["attempts"][-1]["evidence"]["outputs"][output])


def lines(mermaid: str) -> set[str]:
    return {line.strip() for line in mermaid.splitlines()}


INNER_ORDER = ["build.spec", "build.mk", "build.use", "build.check", "build.side"]


def finish_all(capsys: pytest.CaptureFixture[str], plan: str, keys: list[str]) -> None:
    for key in keys:
        finish(capsys, plan, key)


# --------------------------------------------------------------------------------------- T1


def test_t1_sub_workflow_node_expands_into_prefixed_wired_tasks(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """T1. Kind: new. AC1, AC3, AC4."""
    entry = call(capsys, "workflow", "validate", "outer@1")
    assert entry["needs_human"] == []
    assert entry["paths"] == ["build"]
    assert entry["workflow"]["nodes"]["build"]["kind"] == "workflow"
    assert entry["workflow"]["nodes"]["build"]["uses"] == "workflow:inner@1"
    call(capsys, "workflow", "validate", "inner@1")

    plan = create(capsys, "p", "outer@1")
    tasks = plan["tasks"]
    assert set(tasks) == {
        "intake", "build.spec", "build.mk", "build.use", "build.check", "build.side", "close",
    }  # fmt: skip
    assert set(plan["gates"]) == {"build.ok"}
    assert tasks["build.spec"]["definition"]["requires"] == ["intake"]
    assert tasks["build.mk"]["definition"]["requires"] == ["build.spec"]
    assert tasks["build.side"]["definition"]["requires"] == ["build.spec"]
    assert plan["gates"]["build.ok"]["requires"] == ["build.check"]
    assert sorted(tasks["close"]["definition"]["requires"]) == ["build.ok", "build.side"]
    assert tasks["close"]["definition"]["bindings"] == {"y": {"task": "build.use", "output": "y"}}
    assert plan["ready"] == ["intake"]
    assert finish(capsys, "p", "intake")["ready"] == ["build.spec"]
    assert sorted(finish(capsys, "p", "build.spec")["ready"]) == ["build.mk", "build.side"]
    finish_all(capsys, "p", ["build.mk", "build.use", "build.check"])
    shown = call(capsys, "plan", "show", "p")
    assert shown["gates"]["build.ok"]["resolution"] == "approved"
    after = finish(capsys, "p", "build.side")
    assert after["ready"] == ["close"]
    assert call(capsys, "plan", "show", "p")["workflow"] == "outer@1"


# --------------------------------------------------------------------------------------- T2


def test_t2a_nested_sub_workflows_two_levels_deep(capsys: pytest.CaptureFixture[str]) -> None:
    """T2a. Kind: new."""
    plan = create(capsys, "d", "deep@1")
    tasks = plan["tasks"]
    assert set(tasks) == {
        "start", "wrap.review.spec", "wrap.review.mk", "wrap.review.use", "wrap.review.check",
        "wrap.review.side",
    }  # fmt: skip
    assert set(plan["gates"]) == {"wrap.review.ok"}
    assert tasks["wrap.review.spec"]["definition"]["requires"] == ["start"]
    assert tasks["wrap.review.use"]["definition"]["bindings"] == {
        "x": {"task": "wrap.review.mk", "output": "x"}
    }
    shown = call(capsys, "plan", "show", "d")
    assert shown["pins"] == ["deep@1", "mid@1", "inner@1"]
    assert shown["instances"] == {"": "deep@1", "wrap": "mid@1", "wrap.review": "inner@1"}
    assert shown["paths"] == ["wrap", "wrap.review"]


def test_t2b_pass_through_binds_ticket_to_outer_producer(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """T2b. Kind: new. Q-A, Q-I-001; validate and create give the same verdict."""
    error = call(capsys, "workflow", "validate", "mid@1", code=1)
    assert error["code"] == "invalid_workflow"
    pairs = [(e["node"], e["message"]) for e in error["metadata"]["errors"]]
    assert has(pairs, "review.spec", "needs inputs ['ticket'] that no enclosing context provides")

    entry = call(capsys, "workflow", "validate", "deep@1")
    assert entry["needs_human"] == []
    plan = create(capsys, "d", "deep@1")
    assert plan["tasks"]["wrap.review.spec"]["definition"]["bindings"] == {
        "ticket": {"task": "start", "output": "ticket"}
    }
    done = finish(capsys, "d", "start")
    brief = call(capsys, "task", "brief", "d", "wrap.review.spec")
    assert brief["inputs"] == {"ticket": archived(done, "start", "ticket")}
    assert Path(brief["inputs"]["ticket"]).read_text() == "ticket of d:start"
    assert brief["instance"] == "inner@1"


def test_t2c_pass_through_without_any_producer_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """T2c. Kind: new."""
    store_workflow("deep-bad", wf("deep-bad", "wrap[[Wrap]]", "wrap: {uses: workflow:mid@1}"))
    pairs = validate_ref(capsys, "deep-bad@1")
    assert has(
        pairs, "wrap.review.spec", "needs inputs ['ticket'] that no enclosing context provides"
    )


# --------------------------------------------------------------------------------------- T3


def test_t3a_workflow_cycle_is_refused_by_validate_and_create(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """T3a. Kind: new. AC2, Q-006."""
    store_workflow("a", wf("a", "n[[N]]", "n: {uses: workflow:b@1}"))
    store_workflow("b", wf("b", "n[[N]]", "n: {uses: workflow:a@1}"))
    store_workflow("a", wf("a", "n[[N]]", "n: {uses: workflow:a@1}"), version=2)
    for ref, text in (
        ("a@1", "workflow cycle: a@1 -> b@1 -> a@1"),
        ("b@1", "workflow cycle: b@1 -> a@1 -> b@1"),
        ("a@2", "workflow cycle: a@2 -> a@1"),
    ):
        assert has(validate_ref(capsys, ref), "n", text)
    error = call(
        capsys, "plan", "create", "c", "request.md", "--workflow", "a@1", "--no-hitl", "--yes",
        code=1,
    )  # fmt: skip
    assert error["code"] == "invalid_workflow"
    assert "workflow cycle: a@1 -> b@1 -> a@1" in json.dumps(error)
    assert call(capsys, "plan", "show", "c", code=1)["code"] == "unknown_plan"


@pytest.mark.parametrize(
    ("change", "node", "message"),
    [
        (("workflow:inner@1", "workflow:nope@1"), "build", "uses unknown workflow nope@1"),
        (("workflow:inner@1", "workflow:inner@9"), "build", "uses unknown workflow inner@9"),
        (("workflow:inner@1", "workflow:inner"), "build", "pin a workflow version"),
        (("build[[Build]]", "build[Build]"), "build", "uses a workflow, so draw it [[Label]]"),
        (
            ("{uses: workflow:inner@1}", "{uses: make-x@1}"),
            "build",
            "is drawn [[...]] but uses a step; use workflow:ID@V",
        ),
        (
            ("{uses: workflow:inner@1}", "{uses: workflow:inner@1, max_loops: 2}"),
            "build",
            "a workflow node allows only uses, with and outputs",
        ),
        (
            ("{uses: use-y@1}", "{uses: use-y@1, outputs: {z: q}}"),
            "close",
            "outputs is only for workflow nodes",
        ),
    ],
)
def test_t3b_bad_workflow_references_name_the_node(
    capsys: pytest.CaptureFixture[str], change: tuple[str, str], node: str, message: str
) -> None:
    """T3b. Kind: new."""
    assert has(validate_file(capsys, OUTER.replace(*change)), node, message)


# --------------------------------------------------------------------------------------- T4


def test_t4a_input_resolves_from_the_enclosing_context(capsys: pytest.CaptureFixture[str]) -> None:
    """T4a. Kind: new. AC5."""
    plan = create(capsys, "p", "outer@1")
    assert plan["tasks"]["build.spec"]["definition"]["bindings"] == {
        "ticket": {"task": "intake", "output": "ticket"}
    }
    done = finish(capsys, "p", "intake")
    brief = call(capsys, "task", "brief", "p", "build.spec")
    assert brief["inputs"] == {"ticket": archived(done, "intake", "ticket")}
    assert brief["instance"] == "inner@1"
    assert "build.spec (use-ticket@1, in inner@1)" in brief["content"]


def test_t4b_inner_producer_shadows_the_outer_one(capsys: pytest.CaptureFixture[str]) -> None:
    """T4b. Kind: new."""
    store_workflow(
        "inner-shadow",
        wf(
            "inner-shadow",
            "tk[Ticket] --> spec[Spec] --> mk[Make x] --> use[Use x]",
            "tk: {uses: make-ticket@1}\nspec: {uses: use-ticket@1}\n"
            "mk: {uses: make-x@1}\nuse: {uses: use-x@1}",
            "inputs: [ticket]\noutputs: [y]\n",
        ),
    )
    store_workflow(
        "outer-shadow",
        wf(
            "outer-shadow",
            "intake[Intake] --> build[[Build]] --> close[Close]",
            "intake: {uses: make-ticket@1}\nbuild: {uses: workflow:inner-shadow@1}\n"
            "close: {uses: use-y@1}",
        ),
    )
    plan = create(capsys, "s", "outer-shadow@1")
    assert plan["tasks"]["build.spec"]["definition"]["bindings"] == {
        "ticket": {"task": "build.tk", "output": "ticket"}
    }
    finish(capsys, "s", "intake")
    done = finish(capsys, "s", "build.tk")
    brief = call(capsys, "task", "brief", "s", "build.spec")
    assert brief["inputs"] == {"ticket": archived(done, "build.tk", "ticket")}
    assert Path(brief["inputs"]["ticket"]).read_text() == "ticket of s:build.tk"


def test_t4c_input_no_context_provides_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """T4c. Kind: new."""
    store_workflow("outer-bad", wf("outer-bad", "build[[Build]] --> close[Close]",
                                   "build: {uses: workflow:inner@1}\nclose: {uses: use-y@1}"))  # fmt: skip
    pairs = validate_ref(capsys, "outer-bad@1")
    assert has(pairs, "build.spec", "needs inputs ['ticket'] that no enclosing context provides")
    error = call(
        capsys, "plan", "create", "b", "request.md", "--workflow", "outer-bad@1", "--no-hitl",
        "--yes", code=1,
    )  # fmt: skip
    assert error["code"] == "invalid_workflow"


# --------------------------------------------------------------------------------------- T5


def test_t5_undeclared_inner_output_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """T5. Kind: new. AC6."""
    store_workflow(
        "outer-leak",
        wf(
            "outer-leak",
            "intake[Intake] --> build[[Build]] --> close[Close]",
            "intake: {uses: make-ticket@1}\nbuild: {uses: workflow:inner@1}\n"
            "close: {uses: use-x@1}",
        ),
    )
    pairs = validate_ref(capsys, "outer-leak@1")
    assert has(pairs, "close", "needs inputs ['x'] that no earlier node produces")
    assert not any(n == "build.mk" for n, _ in pairs)


# --------------------------------------------------------------------------------------- T6

TWICE_DIAGRAM = "intake[Intake] --> a[[A]]\nintake --> b[[B]]"


def test_t6a_same_sub_workflow_twice_without_renames_clashes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """T6a. Kind: new. AC7."""
    store_workflow(
        "twice",
        wf(
            "twice",
            TWICE_DIAGRAM,
            "intake: {uses: make-ticket@1}\na: {uses: workflow:inner@1}\n"
            "b: {uses: workflow:inner@1}",
        ),
    )
    pairs = validate_ref(capsys, "twice@1")
    assert (
        "b",
        "output 'y' is produced by both 'a' and 'b'; rename one with outputs: {y: NEW}",
    ) in pairs


TWICE_OK = wf(
    "twice-ok",
    "intake[Intake] --> a[[A]]\nintake --> b[[B]]\na --> fin[Fin]\nb --> fin",
    "intake: {uses: make-ticket@1}\na: {uses: workflow:inner@1, outputs: {y: y_a}}\n"
    "b: {uses: workflow:inner@1, outputs: {y: y_b}}\nfin: {uses: use-ya@1}",
)


def test_t6b_renamed_outputs_validate_and_bind_to_the_renamed_producer(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """T6b. Kind: new."""
    store_workflow("twice-ok", TWICE_OK)
    entry = call(capsys, "workflow", "validate", "twice-ok@1")
    assert entry["workflow"]["nodes"]["a"]["outputs"] == {"y": "y_a"}
    assert entry["paths"] == ["a", "b"]
    plan = create(capsys, "t", "twice-ok@1")
    assert {"a.use", "b.use", "a.spec", "b.spec"} <= set(plan["tasks"])
    assert set(plan["gates"]) == {"a.ok", "b.ok"}
    fin = plan["tasks"]["fin"]["definition"]
    assert fin["bindings"] == {"y_a": {"task": "a.use", "output": "y"}}
    assert sorted(fin["requires"]) == ["a.ok", "a.side", "b.ok", "b.side"]


def test_t6c_renaming_an_unpublished_output_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """T6c. Kind: new."""
    text = TWICE_OK.replace("outputs: {y: y_a}", "outputs: {nope: q}")
    assert has(
        validate_file(capsys, text), "a", "renames output 'nope' that inner@1 does not publish"
    )


# --------------------------------------------------------------------------------------- T7


def test_t7a_forwarded_param_drives_the_inner_decision(capsys: pytest.CaptureFixture[str]) -> None:
    """T7a. Kind: new. AC8."""
    store_workflow("inner-p", INNER_P)
    store_workflow("outer-p", OUTER_P)
    store_workflow(
        "outer-lit",
        OUTER_P.replace("id: outer-p", "id: outer-lit").replace(
            "with: {fast: params.fast}", "with: {fast: 'false'}"
        ),
    )
    f1 = create(capsys, "f1", "outer-p@1", "--param", "fast=false")
    assert f1["gates"]["build.choice"]["resolution"] == "slow"
    assert f1["params"] == {"fast": "false"}
    f2 = create(capsys, "f2", "outer-p@1", "--param", "fast=true")
    assert f2["gates"]["build.choice"]["resolution"] == "quick"
    f3 = create(capsys, "f3", "outer-p@1")
    assert f3["gates"]["build.choice"]["resolution"] == "quick"
    f4 = create(capsys, "f4", "outer-lit@1", "--param", "fast=true")
    assert f4["gates"]["build.choice"]["resolution"] == "slow"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ([("with: {fast: params.fast}", "with: {nope: 'true'}")],
         "sets parameters ['nope'] that inner-p@1 does not declare"),
        ([("with: {fast: params.fast}", "with: {fast: params.nope}")],
         "params.nope is not a parameter of this workflow"),
        ([("with: {fast: params.fast}", "with: {fast: maybe}")],
         "parameter 'fast' must be true or false"),
        ([("fast: {type: bool, default: 'true'}", "mode: {type: str, default: quick}"),
          ("params.fast", "params.mode")],
         "forwards str parameter 'mode' into bool parameter 'fast'"),
    ],
)  # fmt: skip
def test_t7b_bad_params_are_refused_with_the_same_message_by_create(
    capsys: pytest.CaptureFixture[str], changes: list[tuple[str, str]], message: str
) -> None:
    """T7b. Kind: new. AC8; `plan create` gives the same message as `workflow validate`."""
    store_workflow("inner-p", INNER_P)
    text = OUTER_P
    for change in changes:
        text = text.replace(*change)
    assert has(validate_file(capsys, text), "build", message)
    store_workflow("outer-bad-p", text.replace("id: outer-p", "id: outer-bad-p"))
    error = call(
        capsys, "plan", "create", "bp", "request.md", "--workflow", "outer-bad-p@1", "--no-hitl",
        "--yes", code=1,
    )  # fmt: skip
    assert error["code"] == "invalid_workflow"
    assert message in json.dumps(error)


def test_t7b_unset_required_param_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """T7b (required param). Kind: new."""
    store_workflow(
        "inner-req", INNER_P.replace("id: inner-p", "id: inner-req").replace(
            "fast: {type: bool, default: 'false'}", "level: {type: str}"
        ).replace("params.fast", "params.level")
    )  # fmt: skip
    store_workflow(
        "outer-req",
        wf(
            "outer-req",
            "intake[Intake] --> build[[Build]]",
            "intake: {uses: make-ticket@1}\nbuild: {uses: workflow:inner-req@1}",
        ),
    )
    pairs = validate_ref(capsys, "outer-req@1")
    assert has(pairs, "build", "needs a value for parameter 'level'")


# --------------------------------------------------------------------------------------- T8


def test_t8a_inner_approval_is_resolved_by_its_node_path(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """T8a. Kind: new. AC9."""
    create(capsys, "h", "outer@1", "--hitl")
    finish_all(capsys, "h", ["intake", *INNER_ORDER])
    shown = call(capsys, "plan", "show", "h")
    assert shown["ready"] == []
    assert shown["gates"]["build.ok"]["resolution"] is None
    assert "build.ok" in shown["tasks"]["close"]["blockers"]
    # An approval has no decision brief (main refuses one: "is not a decision"); it is
    # resolved by its node path.
    result = call(capsys, "decision", "resolve", "h", "build.ok", "approved", "--yes")
    assert result["gates"]["build.ok"]["resolution"] == "approved"
    assert result["ready"] == ["close"]


def test_t8b_inner_open_decision_under_no_hitl_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """T8b. Kind: new. AC9."""
    store_workflow(
        "inner-open",
        wf(
            "inner-open",
            "mk[Make x] --> choose{Choose}\nchoose -->|left| l[Left]\nchoose -->|right| r[Right]",
            "mk: {uses: make-x@1}\nchoose: {uses: pick@1}\nl: {uses: side@1}\nr: {uses: side@1}",
        ),
    )
    store_workflow(
        "outer-open",
        wf(
            "outer-open",
            "intake[Intake] --> build[[Build]]",
            "intake: {uses: make-ticket@1}\nbuild: {uses: workflow:inner-open@1}",
        ),
    )
    assert call(capsys, "workflow", "show", "outer-open@1")["needs_human"] == ["build.choose"]
    assert call(capsys, "workflow", "validate", "inner-open@1")["needs_human"] == ["choose"]
    error = call(
        capsys, "plan", "create", "o", "request.md", "--workflow", "outer-open@1", "--no-hitl",
        "--yes", code=1,
    )  # fmt: skip
    assert error["code"] == "workflow_gate"
    assert error["metadata"] == {"decisions": ["build.choose"]}
    assert call(capsys, "plan", "show", "o", code=1)["code"] == "unknown_plan"
    hitl = create(capsys, "o2", "outer-open@1", "--hitl")
    assert hitl["gates"]["build.choose"]["resolution"] is None


# --------------------------------------------------------------------------------------- T9


def test_t9a_workflow_show_collapsed_and_expanded(capsys: pytest.CaptureFixture[str]) -> None:
    """T9a. Kind: new. AC10."""
    collapsed = call(capsys, "workflow", "show", "outer@1")
    mermaid = collapsed["mermaid"]
    assert mermaid.splitlines()[0] == "flowchart TD"
    assert lines(mermaid) >= {
        'intake["Intake<br/>make-ticket@1"]', 'build[["Build<br/>inner@1"]]',
        'close["Close<br/>use-y@1"]', "intake --> build", "build --> close",
    }  # fmt: skip
    assert mermaid.count("build --> close") == 1
    assert not any(line.startswith("subgraph") for line in lines(mermaid))
    assert collapsed["paths"] == ["build"]

    expanded = call(capsys, "workflow", "show", "outer@1", "--expand", "build")["mermaid"]
    assert lines(expanded) >= {
        'subgraph build ["inner@1"]', 'build__spec["Spec<br/>use-ticket@1<br/>build.spec"]',
        'build__ok(("Ok<br/>ok@1<br/>build.ok"))', "intake --> build__spec",
        "build__spec --> build__mk", "build__spec --> build__side", "build__ok --> close",
        "build__side --> close", "end",
    }  # fmt: skip
    assert not any(line.startswith("build[[") for line in lines(expanded))

    error = call(capsys, "workflow", "show", "outer@1", "--expand", "nope", code=2)
    assert error["code"] == "invalid_usage"
    assert error["metadata"] == {"valid": ["build"]}
    assert error["message"] == "No workflow node 'nope' to expand."


def test_t9b_workflow_show_nested_and_all(capsys: pytest.CaptureFixture[str]) -> None:
    """T9b. Kind: new."""
    collapsed = call(capsys, "workflow", "show", "deep@1")
    assert 'wrap[["Wrap<br/>mid@1"]]' in lines(collapsed["mermaid"])
    assert collapsed["paths"] == ["wrap", "wrap.review"]
    one = lines(call(capsys, "workflow", "show", "deep@1", "--expand", "wrap")["mermaid"])
    assert 'subgraph wrap ["mid@1"]' in one
    assert 'wrap__review[["Review<br/>inner@1"]]' in one
    assert "start --> wrap__review" in one
    deepest = call(capsys, "workflow", "show", "deep@1", "--expand", "wrap.review")["mermaid"]
    assert lines(deepest) >= {
        'subgraph wrap ["mid@1"]', 'subgraph wrap__review ["inner@1"]',
        'wrap__review__spec["Spec<br/>use-ticket@1<br/>wrap.review.spec"]',
        "start --> wrap__review__spec",
    }  # fmt: skip
    assert [line.strip() for line in deepest.splitlines()].count("end") == 2
    everything = call(capsys, "workflow", "show", "deep@1", "--expand", "all")["mermaid"]
    both = call(
        capsys, "workflow", "show", "deep@1", "--expand", "wrap", "--expand", "wrap.review"
    )["mermaid"]
    assert everything == both


def test_t9c_plan_show_draws_inner_statuses(capsys: pytest.CaptureFixture[str]) -> None:
    """T9c. Kind: new."""
    create(capsys, "p", "outer@1")
    finish_all(capsys, "p", ["intake", "build.spec"])
    shown = call(capsys, "plan", "show", "p")
    assert shown["pins"] == ["outer@1", "inner@1"]
    assert shown["instances"] == {"": "outer@1", "build": "inner@1"}
    assert shown["paths"] == ["build"]
    assert lines(shown["mermaid"]) >= {
        'build[["build<br/>inner@1<br/>1/5 completed"]]', 'intake["intake<br/>completed"]',
        'close["close<br/>pending"]', "intake --> build", "build --> close",
    }  # fmt: skip
    expanded = call(capsys, "plan", "show", "p", "--expand", "build")["mermaid"]
    assert lines(expanded) >= {
        'subgraph build ["inner@1"]', 'build__spec["build.spec<br/>completed"]',
        'build__mk["build.mk<br/>pending"]', 'build__side["build.side<br/>pending"]',
    }  # fmt: skip
    error = call(capsys, "plan", "show", "p", "--expand", "nope", code=2)
    assert error["code"] == "invalid_usage"
    assert error["metadata"] == {"valid": ["build"]}
    call(capsys, "task", "claim", "p", "build.mk", "m1", "--worker", "w", "--yes")
    call(capsys, "task", "fail", "p", "build.mk", "m1", "broken", "--yes")
    failed = call(capsys, "plan", "show", "p")["mermaid"]
    assert 'build[["build<br/>inner@1<br/>1/5 completed, 1 failed"]]' in lines(failed)


def test_t9d_flat_plan_and_workflow_have_nothing_to_expand(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """T9d. Kind: new. Q-004."""
    store_workflow("flat", wf("flat", "t[Ticket] --> s[Spec]",
                              "t: {uses: make-ticket@1}\ns: {uses: use-ticket@1}"))  # fmt: skip
    create(capsys, "f", "flat@1")
    shown = call(capsys, "plan", "show", "f")
    assert shown["mermaid"] == ""
    assert shown["pins"] == []
    assert shown["instances"] == {}
    assert shown["paths"] == []
    for args in (("plan", "show", "f"), ("workflow", "show", "flat@1")):
        error = call(capsys, *args, "--expand", "x", code=2)
        assert error["code"] == "invalid_usage"
        assert error["metadata"] == {"valid": []}


def test_t9e_mermaid_id_collision_with_a_literal_double_underscore_key(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """T9e. Kind: new."""
    store_workflow(
        "clash",
        wf(
            "clash",
            "build__spec[Lit] --> build[[Build]] --> close[Close]",
            "build__spec: {uses: make-ticket@1}\nbuild: {uses: workflow:inner@1}\n"
            "close: {uses: use-y@1}",
        ),
    )
    found = lines(call(capsys, "workflow", "show", "clash@1", "--expand", "build")["mermaid"])
    assert 'build__spec["Lit<br/>make-ticket@1"]' in found
    assert 'build__spec_2["Spec<br/>use-ticket@1<br/>build.spec"]' in found
    assert "build__spec --> build__spec_2" in found


# -------------------------------------------------------------------------------------- T10


def test_t10a_promote_refuses_a_draft_sub_workflow(capsys: pytest.CaptureFixture[str]) -> None:
    """T10a. Kind: new. AC11, Q-002 (composed plans count profile verify)."""
    refused = call(capsys, "workflow", "promote", "deep@1", "--yes", code=1)
    assert refused["code"] == "promotion_refused"
    assert refused["metadata"] == {"drafts": ["mid@1", "inner@1"]}
    create(capsys, "p", "outer@1")
    keys = ["intake", *INNER_ORDER, "close"]
    for key in keys[:-1]:
        finish(capsys, "p", key)
    assert finish(capsys, "p", "close")["next_step"] == "review"
    stats = {"started": 1, "finished": 1, "passed": 1, "failed_attempts": 0}
    assert call(capsys, "workflow", "show", "outer@1")["stats"] == stats
    assert call(capsys, "workflow", "show", "inner@1")["stats"] == stats
    error = call(capsys, "workflow", "promote", "outer@1", "--yes", code=1)
    assert error["code"] == "promotion_refused"
    assert error["metadata"] == {"drafts": ["inner@1"]}
    inner = call(capsys, "workflow", "promote", "inner@1", "--yes")
    assert (inner["outcome"], inner["workflow"]["status"]) == ("promoted", "tested")
    outer = call(capsys, "workflow", "promote", "outer@1", "--yes")
    assert (outer["outcome"], outer["workflow"]["status"]) == ("promoted", "tested")


def test_t10b_flat_plans_keep_the_step_id_verify_rule(capsys: pytest.CaptureFixture[str]) -> None:
    """T10b. Kind: guard. Q-002, D-020."""
    store_workflow(
        "flatcheck",
        wf(
            "flatcheck",
            "mk[Make x] --> use[Use x] --> chk[Check]",
            "mk: {uses: make-x@1}\nuse: {uses: use-x@1}\nchk: {uses: check@1}",
        ),
    )
    create(capsys, "f", "flatcheck@1")
    finish_all(capsys, "f", ["mk", "use", "chk"])
    assert call(capsys, "workflow", "show", "flatcheck@1")["stats"]["passed"] == 0
    error = call(capsys, "workflow", "promote", "flatcheck@1", "--yes", code=1)
    assert error["code"] == "promotion_refused"
    assert error["metadata"] == {"runs": ["f"], "finished": ["f"]}


def test_t10c_export_bundles_every_sub_workflow_and_step(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T10c. Kind: new."""
    outer = call(capsys, "workflow", "export", "outer", "--output", "outer.bundle", "--yes")
    assert outer["workflows"] == ["outer@1", "inner@1"]
    assert sorted(outer["steps"]) == [
        "check@1", "make-ticket@1", "make-x@1", "ok@1", "side@1", "use-ticket@1", "use-x@1",
        "use-y@1",
    ]  # fmt: skip
    deep = call(capsys, "workflow", "export", "deep", "--output", "deep.bundle", "--yes")
    assert deep["workflows"] == ["deep@1", "mid@1", "inner@1"]
    assert sorted(deep["steps"]) == [
        "check@1", "make-ticket@1", "make-x@1", "ok@1", "side@1", "use-ticket@1", "use-x@1",
    ]  # fmt: skip
    other = tmp_path / "other"
    other.mkdir()
    (other / "outer.bundle").write_text(Path("outer.bundle").read_text())
    monkeypatch.chdir(other)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(other / "home"))
    imported = call(capsys, "workflow", "import", "outer.bundle", "--yes")
    assert imported["outcome"] == "imported"
    assert set(imported["added"]) == {
        "check@1", "make-ticket@1", "make-x@1", "ok@1", "side@1", "use-ticket@1", "use-x@1",
        "use-y@1", "outer@1", "inner@1",
    }  # fmt: skip
    call(capsys, "workflow", "validate", "outer@1")
    assert call(capsys, "workflow", "show", "inner@1")["layer"] == "project"


def test_t10d_delete_of_a_used_version_is_refused_with_in_use(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """T10d. Kind: new. AC11, Q-005."""
    inner_file = Path(".orca-planner/workflows/inner/1.yaml")
    original = inner_file.read_text()
    Path("inner2.yaml").write_text(
        original.replace("description: inner.", "description: inner, edited.")
    )
    edited = call(capsys, "workflow", "edit", "inner", "--from", "inner2.yaml", "--yes")
    assert (edited["outcome"], edited["workflow"]["version"]) == ("versioned", 2)
    assert inner_file.read_text() == original
    error = call(capsys, "workflow", "delete", "inner@1", "--yes", code=1)
    assert error["code"] == "in_use"
    assert sorted(error["metadata"]["pinned_by"]["inner@1"]) == [
        "workflow:mid@1",
        "workflow:outer@1",
    ]

    create(capsys, "p", "outer@1")
    assert "plan:p" in call(capsys, "workflow", "show", "inner@1")["pinned_by"]
    for flags in ((), ("--force",)):
        error = call(capsys, "workflow", "delete", "inner@1", *flags, "--yes", code=1)
        assert error["code"] == "in_use"
        pinned = error["metadata"]["pinned_by"]["inner@1"]
        assert pinned[0] == "plan:p"
        assert sorted(pinned) == ["plan:p", "workflow:mid@1", "workflow:outer@1"]
    assert inner_file.exists()
    error = call(capsys, "workflow", "delete", "mid@1", "--force", "--yes", code=1)
    assert error["code"] == "in_use"
    assert error["metadata"] == {"pinned_by": {"mid@1": ["workflow:deep@1"]}}
    assert call(capsys, "workflow", "delete", "deep@1", "--yes")["versions"] == [1]
    assert call(capsys, "workflow", "delete", "mid@1", "--yes")["versions"] == [1]
    forced = call(capsys, "workflow", "delete", "outer@1", "--force", "--yes")
    assert forced["versions"] == [1]
    assert forced["forgotten_pins"] == ["plan:p"]


# -------------------------------------------------------------------------------------- T11

REOPENED_OUTER = ["intake", "build.spec", "build.mk", "build.use", "build.check", "build.side"]


def reopened(capsys: pytest.CaptureFixture[str], plan: str) -> dict[str, Any]:
    events = call(capsys, "plan", "events", plan)
    events = events["events"] if isinstance(events, dict) else events
    return {e["node"]: e["detail"] for e in events if e["kind"] == "reopened"}


def test_t11a_outer_loop_reopens_every_inner_node(capsys: pytest.CaptureFixture[str]) -> None:
    """T11a. Kind: new. AC12, Q-001."""
    store_workflow(
        "outer-loop",
        wf(
            "outer-loop",
            "intake[Intake] --> build[[Build]]\nbuild --> more{More?}\nmore -->|again| intake\n"
            "more -->|done| close[Close]",
            "intake: {uses: make-ticket@1}\nbuild: {uses: workflow:inner@1}\n"
            "more: {uses: pick@1, by: agent}\nclose: {uses: use-y@1}",
        ),
    )
    create(capsys, "l", "outer-loop@1")
    finish_all(capsys, "l", REOPENED_OUTER)
    before = call(capsys, "plan", "show", "l")
    assert before["gates"]["build.ok"]["resolution"] == "approved"
    assert all(before["tasks"][k]["attempts"][-1]["generation"] == 1 for k in REOPENED_OUTER)
    result = call(capsys, "decision", "resolve", "l", "more", "again", "--reason", "r", "--yes")
    assert all(result["tasks"][k]["status"] == "pending" for k in REOPENED_OUTER)
    assert result["gates"]["build.ok"]["resolution"] is None
    assert result["gates"]["more"]["rounds"] == 1
    assert result["ready"] == ["intake"]
    assert result["tasks"]["close"]["status"] == "pending"
    assert reopened(capsys, "l") == {k: {"generation": "2"} for k in REOPENED_OUTER}
    again = finish(capsys, "l", "intake")
    assert again["tasks"]["intake"]["attempts"][-1]["generation"] == 2


def test_t11b_inner_loop_stays_inside_its_sub_workflow(capsys: pytest.CaptureFixture[str]) -> None:
    """T11b. Kind: new. AC12."""
    inner_loop = (
        INNER.replace("id: inner", "id: inner-loop")
        .replace(
            "    check --> ok((Ok))\n",
            "    check --> retry{Retry?}\n    retry -->|again| mk\n    retry -->|pass| ok((Ok))\n",
        )
        .replace("  ok: {uses: ok@1}\n", "  ok: {uses: ok@1}\n  retry: {uses: pick@1, by: agent}\n")
    )
    store_workflow("inner-loop", inner_loop)
    store_workflow(
        "outer-iloop",
        OUTER.replace("id: outer", "id: outer-iloop").replace(
            "workflow:inner@1", "workflow:inner-loop@1"
        ),
    )
    plan = create(capsys, "i", "outer-iloop@1")
    assert plan["gates"]["build.retry"]["loops"] == {"again": ["build.mk"]}
    finish_all(capsys, "i", REOPENED_OUTER)
    result = call(
        capsys, "decision", "resolve", "i", "build.retry", "again", "--reason", "r", "--yes"
    )
    assert result["ready"] == ["build.mk"]
    for key in ("build.mk", "build.use", "build.check"):
        assert result["tasks"][key]["status"] == "pending"
    for key in ("intake", "build.spec", "build.side"):
        assert result["tasks"][key]["status"] == "completed"
    assert reopened(capsys, "i") == {
        k: {"generation": "2"} for k in ("build.mk", "build.use", "build.check")
    }
    for key in ("intake", "build.spec", "build.side"):
        assert result["tasks"][key]["attempts"][-1]["generation"] == 1
    again = finish(capsys, "i", "build.mk")
    assert again["tasks"]["build.mk"]["attempts"][-1]["generation"] == 2


# -------------------------------------------------------------------------------------- T12

FLAT = wf("flat", "t[Ticket] --> s[Spec]", "t: {uses: make-ticket@1}\ns: {uses: use-ticket@1}")


def edit_record(backend: str) -> None:
    """Rewrite the stored plan the way an older version wrote it."""

    def strip(doc: dict[str, Any]) -> dict[str, Any]:
        for task in doc["tasks"].values():
            task["definition"].pop("bindings", None)
        doc.pop("exports", None)
        doc["workflow"].pop("instances", None)
        return doc

    if backend == "file":
        path = Path(".orca-planner/plans/old/plan.json")
        path.write_text(json.dumps(strip(json.loads(path.read_text()))))
        return
    with sqlite3.connect(Path(".orca-planner/plans.sqlite3")) as conn:
        row = conn.execute("SELECT document FROM plans WHERE id = 'old'").fetchone()
        conn.execute(
            "UPDATE plans SET document = ? WHERE id = 'old'",
            (json.dumps(strip(json.loads(row[0]))),),
        )


def test_t12a_old_plan_record_without_bindings_loads_and_resolves(
    capsys: pytest.CaptureFixture[str], backend: str
) -> None:
    """T12a. Kind: guard. AC13."""
    store_workflow("flat", FLAT)
    create(capsys, "old", "flat@1")
    done = finish(capsys, "old", "t")
    before = call(capsys, "plan", "show", "old")
    edit_record(backend)
    after = call(capsys, "plan", "show", "old")
    assert after["tasks"] == before["tasks"]
    assert after["tasks"]["s"]["definition"].get("bindings") is None
    assert after["tasks"]["s"]["definition"]["requires"] == ["t"]
    brief = call(capsys, "task", "brief", "old", "s")
    assert brief["inputs"] == {"ticket": archived(done, "t", "ticket")}
    assert finish(capsys, "old", "s")["next_step"] == "review"


def test_t12b_flat_workflows_behave_as_before(capsys: pytest.CaptureFixture[str]) -> None:
    """T12b. Kind: guard. AC14: the unchanged existing suite is checked by the whole run;
    this pins a flat workflow end to end (validate, create, brief, finish)."""
    store_workflow("flat", FLAT)
    assert call(capsys, "workflow", "validate", "flat@1")["needs_human"] == []
    plan = create(capsys, "f", "flat@1")
    assert set(plan["tasks"]) == {"t", "s"}
    assert plan["ready"] == ["t"]
    done = finish(capsys, "f", "t")
    brief = call(capsys, "task", "brief", "f", "s")
    assert brief["inputs"] == {"ticket": archived(done, "t", "ticket")}
    assert finish(capsys, "f", "s")["next_step"] == "review"
