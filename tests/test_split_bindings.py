"""Split children inherit the parent's bindings and bind to the tasks they require.

Each docstring starts with its design kind: `new` fails before the feature exists, `guard` passes
today and must keep passing. Everything is driven through the CLI with --json.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from orca_planner.interfaces.cli.app import run

Json = dict[str, Any]

STEPS = """\
id: {id}
version: 1
kind: task
description: {id}.
{io}prompt: Do it.
done_when: [done]
"""

STEP_IO: dict[str, tuple[list[str], list[str]]] = {
    "make-request": ([], ["request"]),
    "make-contract": (["request"], ["contract"]),
    "implement": (["request"], ["implementation"]),
    "implement-both": (["request", "contract"], ["implementation"]),
}

APPROVAL = "id: sign-off\nversion: 1\nkind: approval\ndescription: sign-off.\nprompt: Approve it.\n"

NO_INPUTS = ""
INNER_REQUEST = "inputs: [request]\n"
INNER_BOTH = "inputs: [request, contract]\n"

INNER = """id: {id}
version: 1
status: draft
description: {id}.
{inputs}diagram: |
  flowchart TD
    impl[Impl]
nodes:
  impl: {{uses: {step}@1}}
"""

HOST = """id: {id}
version: 1
status: draft
description: {id}.
diagram: |
  flowchart TD
    intake[Intake] --> contract[Contract]
    {middle}
nodes:
  intake: {{uses: make-request@1}}
  contract: {{uses: make-contract@1}}
{extra_nodes}  impl: {{uses: workflow:{inner}@1}}
"""

GATED_MIDDLE = "contract --> ok((Sign off))\n    ok --> impl[[Impl]]"
PLAIN_MIDDLE = "contract --> impl[[Impl]]"
GATE_NODE = "  ok: {uses: sign-off@1}\n"

PARENT_CONTRACT = {"contract": {"task": "contract", "output": "contract"}}


def bind(task: str, output: str) -> Json:
    """The stored binding JSON shape."""
    return {"task": task, "output": output}


def write_yaml(path: str, text: str) -> None:
    target = Path(f".orca-planner/{path}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Project-store steps and workflows: intake -> contract -> impl[[sub-workflow]]."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    Path("request.md").write_text("Build the thing.")
    for step, (inputs, outputs) in STEP_IO.items():
        io = ""
        if inputs:
            io += f"inputs: [{', '.join(inputs)}]\n"
        io += f"outputs: [{', '.join(outputs)}]\n"
        write_yaml(f"steps/{step}@1.yaml", STEPS.format(id=step, io=io))
    write_yaml("steps/sign-off@1.yaml", APPROVAL)
    for wid, wf_inputs, step in (
        ("impl-inner", NO_INPUTS, "implement"),
        ("impl-inner-bound", INNER_REQUEST, "implement"),
        ("impl-inner-both", INNER_BOTH, "implement-both"),
    ):
        write_yaml(f"workflows/{wid}@1.yaml", INNER.format(id=wid, inputs=wf_inputs, step=step))
    for wid, inner, middle, extra in (
        ("host", "impl-inner", PLAIN_MIDDLE, ""),
        ("host-bound", "impl-inner-bound", PLAIN_MIDDLE, ""),
        ("host-both", "impl-inner-both", PLAIN_MIDDLE, ""),
        ("host-gated", "impl-inner", GATED_MIDDLE, GATE_NODE),
    ):
        write_yaml(
            f"workflows/{wid}@1.yaml",
            HOST.format(id=wid, inner=inner, middle=middle, extra_nodes=extra),
        )


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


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


def archived(plan_result: Json, key: str, output: str) -> str:
    return str(plan_result["tasks"][key]["attempts"][-1]["evidence"]["outputs"][output])


def child(
    key: str,
    *requires: str,
    inputs: list[str],
    outputs: list[str],
    bindings: dict[str, Json] | None = None,
) -> Json:
    definition: Json = {
        "id": key,
        "objective": f"Do {key}",
        "instructions": "Fixed prompt.",
        "constraints": [],
        "criteria": ["done"],
        "requires": list(requires),
        "inputs": inputs,
        "outputs": outputs,
    }
    if bindings is not None:
        definition["bindings"] = bindings
    return definition


def write_children(name: str, children: list[Json]) -> None:
    Path(name).write_text(json.dumps(children))


def split(
    capsys: pytest.CaptureFixture[str],
    plan: str,
    file: str,
    reason: str = "r",
    code: int = 0,
) -> Any:
    return call(
        capsys, "task", "split", plan, "impl.impl", file, "--reason", reason, "--yes", code=code
    )


def event_count(capsys: pytest.CaptureFixture[str], plan: str) -> int:
    return len(call(capsys, "plan", "events", plan)["events"])


def parent_bindings(capsys: pytest.CaptureFixture[str], plan: str) -> Any:
    return call(capsys, "plan", "show", plan)["tasks"]["impl.impl"]["definition"]["bindings"]


def a_file() -> list[Json]:
    return [
        child("x", inputs=["request"], outputs=["x_out"]),
        child("y", "x", inputs=["request", "x_out"], outputs=["implementation"]),
    ]


def d_file() -> list[Json]:
    both = {"request": bind("intake", "request"), "contract": bind("contract", "contract")}
    return [
        child("d1", inputs=["request", "contract"], outputs=["d1_out"], bindings=both),
        child(
            "d2",
            "d1",
            inputs=["request", "contract", "d1_out"],
            outputs=["implementation"],
            bindings={**both, "d1_out": bind("d1", "d1_out")},
        ),
        child(
            "d3",
            "d2",
            inputs=["contract", "implementation"],
            outputs=["d3_out"],
            bindings={
                "contract": bind("contract", "contract"),
                "implementation": bind("d2", "implementation"),
            },
        ),
    ]


# --------------------------------------------------------------------------------------- A


def test_a_child_takes_a_required_siblings_output_without_bindings(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. AC1, AC2: `y` reads `x_out` from the required sibling `x` with no bindings."""
    create(capsys, "p", "host@1")
    assert parent_bindings(capsys, "p") == {}
    write_children("a.json", a_file())
    result = split(capsys, "p", "a.json")
    assert result["tasks"]["impl.impl"]["status"] == "split"
    assert result["tasks"]["impl.impl"]["children"] == ["x", "y"]
    assert result["tasks"]["y"]["definition"]["bindings"] == {"x_out": bind("x", "x_out")}
    assert result["tasks"]["x"]["definition"]["bindings"] == {}
    assert result["tasks"]["y"]["definition"]["requires"] == ["contract", "x"]
    finish(capsys, "p", "intake")
    finish(capsys, "p", "contract")
    done_x = finish(capsys, "p", "x")
    brief = call(capsys, "task", "brief", "p", "y")
    assert brief["inputs"]["x_out"] == archived(done_x, "x", "x_out")


# --------------------------------------------------------------------------------------- B


@pytest.mark.parametrize(
    ("workflow", "name", "parent", "expected"),
    [
        pytest.param("host@1", "request", {}, {"x_out": bind("x", "x_out")}, id="plan_request"),
        pytest.param(
            "host-both@1",
            "contract",
            PARENT_CONTRACT,
            {**PARENT_CONTRACT, "x_out": bind("x", "x_out")},
            id="intake_bound",
        ),
    ],
)
def test_b_child_input_resolves_as_the_parents(
    capsys: pytest.CaptureFixture[str],
    workflow: str,
    name: str,
    parent: dict[str, Json],
    expected: dict[str, Json],
) -> None:
    """Kind: plan_request=guard, intake_bound=new. A child inherits the parent's binding of `name`.

    The composer never binds `request` (it stays the plan's request), so the bound case uses the
    `contract` input, which it binds to the contract task (deviation from the design's `request`).
    """
    create(capsys, "p", workflow)
    assert parent_bindings(capsys, "p") == parent
    write_children(
        "b.json",
        [
            child("x", inputs=["request"], outputs=["x_out"]),
            child(
                "y",
                "x",
                inputs=[name, "x_out"],
                outputs=["implementation"],
                bindings={"x_out": bind("x", "x_out")},
            ),
        ],
    )
    split(capsys, "p", "b.json")
    finish(capsys, "p", "intake")
    done_contract = finish(capsys, "p", "contract")
    finish(capsys, "p", "x")
    shown = call(capsys, "plan", "show", "p")
    brief = call(capsys, "task", "brief", "p", "y")
    if name == "request":
        assert brief["inputs"]["request"] == shown["request"]
    else:
        assert brief["inputs"]["contract"] == archived(done_contract, "contract", "contract")
    assert shown["tasks"]["y"]["definition"]["bindings"] == expected


def test_b_child_receives_contract_from_the_parents_prerequisite(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. R2.5: `contract` is found through the parent's `requires` (the prerequisite)."""
    create(capsys, "p", "host@1")
    assert parent_bindings(capsys, "p") == {}
    write_children(
        "b.json", [child("x", inputs=["request", "contract"], outputs=["implementation"])]
    )
    result = split(capsys, "p", "b.json")
    assert result["tasks"]["x"]["definition"]["bindings"] == {
        "contract": bind("contract", "contract")
    }
    finish(capsys, "p", "intake")
    done_contract = finish(capsys, "p", "contract")
    brief = call(capsys, "task", "brief", "p", "x")
    assert brief["inputs"]["contract"] == archived(done_contract, "contract", "contract")


# --------------------------------------------------------------------------------------- C


@pytest.mark.parametrize(
    ("children", "fragment", "missing"),
    [
        pytest.param(
            [
                child("x", inputs=["request"], outputs=["implementation"]),
                child("z", "x", inputs=["request", "ghost"], outputs=["z_out"]),
            ],
            "z needs ['ghost'], which no earlier task produces",
            {"z": ["ghost"]},
            id="ghost",
        ),
        pytest.param(
            [
                child("x", inputs=["request"], outputs=["x_out"]),
                child("y", inputs=["request", "x_out"], outputs=["implementation"]),
            ],
            "y needs ['x_out'], which no earlier task produces",
            {"y": ["x_out"]},
            id="sibling_not_required",
        ),
    ],
)
def test_c_input_no_one_provides_is_refused(
    capsys: pytest.CaptureFixture[str],
    children: list[Json],
    fragment: str,
    missing: dict[str, list[str]],
) -> None:
    """Kind: guard. An input no required task produces refuses the split and changes nothing."""
    create(capsys, "p", "host@1")
    before = call(capsys, "plan", "show", "p")
    events = event_count(capsys, "p")
    write_children("c.json", children)
    error = split(capsys, "p", "c.json", code=1)
    assert error["code"] == "workflow_gate"
    assert error["message"] == f"Cannot split impl.impl: {fragment}."
    assert error["metadata"] == {"conflicts": [], "missing_inputs": missing}
    assert call(capsys, "plan", "show", "p") == before
    assert event_count(capsys, "p") == events


# --------------------------------------------------------------------------------------- D


def test_d_explicit_bindings_store_exactly_what_they_say(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: guard. R4.1: a child with a full explicit map keeps it as is."""
    create(capsys, "p", "host@1")
    assert parent_bindings(capsys, "p") == {}
    file = d_file()
    write_children("d.json", file)
    result = split(capsys, "p", "d.json")
    for entry in file:
        stored = result["tasks"][entry["id"]]["definition"]
        assert stored["bindings"] == entry["bindings"]
        assert stored["requires"] == ["contract", *entry["requires"]]
    done_intake = finish(capsys, "p", "intake")
    done_contract = finish(capsys, "p", "contract")
    done_d1 = finish(capsys, "p", "d1")
    finish(capsys, "p", "d2")
    brief = call(capsys, "task", "brief", "p", "d2")
    assert brief["inputs"] == {
        "request": archived(done_intake, "intake", "request"),
        "contract": archived(done_contract, "contract", "contract"),
        "d1_out": archived(done_d1, "d1", "d1_out"),
    }


# --------------------------------------------------------------------------------------- E


def test_e_chain_resolves_nearest_first_through_siblings(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. R2.3: in a -> b -> c, `c` finds `b_out` at level 1 and `a_out` at level 2."""
    create(capsys, "p", "host@1")
    write_children(
        "e.json",
        [
            child("a", inputs=["request"], outputs=["a_out"]),
            child("b", "a", inputs=["a_out"], outputs=["b_out"]),
            child("c", "b", inputs=["b_out", "a_out"], outputs=["implementation"]),
        ],
    )
    result = split(capsys, "p", "e.json")
    tasks = result["tasks"]
    assert tasks["b"]["definition"]["bindings"] == {"a_out": bind("a", "a_out")}
    assert tasks["c"]["definition"]["bindings"] == {
        "b_out": bind("b", "b_out"),
        "a_out": bind("a", "a_out"),
    }
    assert tasks["c"]["definition"]["requires"] == ["contract", "b"]
    finish(capsys, "p", "intake")
    finish(capsys, "p", "contract")
    done_a = finish(capsys, "p", "a")
    done_b = finish(capsys, "p", "b")
    brief = call(capsys, "task", "brief", "p", "c")
    assert brief["inputs"] == {
        "b_out": archived(done_b, "b", "b_out"),
        "a_out": archived(done_a, "a", "a_out"),
    }


# --------------------------------------------------------------------------------------- F


@pytest.mark.parametrize(
    "file",
    [pytest.param("a.json", id="no_bindings"), pytest.param("d.json", id="explicit")],
)
def test_f_same_children_file_twice_is_unchanged(
    capsys: pytest.CaptureFixture[str], file: str
) -> None:
    """Kind: no_bindings=new, explicit=guard. R4.3: the same split twice changes nothing."""
    create(capsys, "p", "host@1")
    write_children("a.json", a_file())
    write_children("d.json", d_file())
    first = split(capsys, "p", file, reason="same")
    assert first["tasks"]["impl.impl"]["status"] == "split"
    shown = call(capsys, "plan", "show", "p")
    events = event_count(capsys, "p")
    second = split(capsys, "p", file, reason="same")
    assert second["outcome"] == "unchanged"
    assert call(capsys, "plan", "show", "p") == shown
    assert event_count(capsys, "p") == events


# --------------------------------------------------------------------------------------- G

X_PRODUCES_CONTRACT = child("x", inputs=["request"], outputs=["contract", "x_out"])


def finish_upstream(capsys: pytest.CaptureFixture[str]) -> tuple[Any, Any]:
    finish(capsys, "p", "intake")
    done_contract = finish(capsys, "p", "contract")
    return done_contract, finish(capsys, "p", "x")


def test_g_parent_binding_beats_a_derived_one_and_open_inputs_are_derived(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. R1.2: parent's `contract` beats sibling `x` (also a `contract` output)."""
    create(capsys, "p", "host-both@1")
    assert parent_bindings(capsys, "p") == PARENT_CONTRACT
    write_children(
        "g.json",
        [
            X_PRODUCES_CONTRACT,
            child("y", "x", inputs=["contract", "x_out"], outputs=["implementation"]),
        ],
    )
    result = split(capsys, "p", "g.json")
    assert result["tasks"]["y"]["definition"]["bindings"] == {
        **PARENT_CONTRACT,
        "x_out": bind("x", "x_out"),
    }
    done_contract, done_x = finish_upstream(capsys)
    brief = call(capsys, "task", "brief", "p", "y")
    assert brief["inputs"] == {
        "contract": archived(done_contract, "contract", "contract"),
        "x_out": archived(done_x, "x", "x_out"),
    }


def test_g_explicit_child_binding_beats_the_parents(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: guard. R1.2: the child's explicit `contract` -> `x` beats the parent's binding."""
    create(capsys, "p", "host-both@1")
    assert parent_bindings(capsys, "p") == PARENT_CONTRACT
    write_children(
        "g.json",
        [
            X_PRODUCES_CONTRACT,
            child(
                "y",
                "x",
                inputs=["contract"],
                outputs=["implementation"],
                bindings={"contract": bind("x", "contract")},
            ),
        ],
    )
    result = split(capsys, "p", "g.json")
    assert result["tasks"]["y"]["definition"]["bindings"] == {"contract": bind("x", "contract")}
    _, done_x = finish_upstream(capsys)
    brief = call(capsys, "task", "brief", "p", "y")
    assert brief["inputs"] == {"contract": archived(done_x, "x", "contract")}


def test_g_parent_map_is_copied_whole_including_undeclared_names(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. R1.2: `y` does not declare `contract` yet stores it; its brief omits it."""
    create(capsys, "p", "host-both@1")
    assert parent_bindings(capsys, "p") == PARENT_CONTRACT
    write_children(
        "g.json",
        [
            X_PRODUCES_CONTRACT,
            child(
                "y",
                "x",
                inputs=["x_out"],
                outputs=["implementation"],
                bindings={"x_out": bind("x", "x_out")},
            ),
        ],
    )
    result = split(capsys, "p", "g.json")
    assert result["tasks"]["y"]["definition"]["bindings"] == {
        **PARENT_CONTRACT,
        "x_out": bind("x", "x_out"),
    }
    _, done_x = finish_upstream(capsys)
    brief = call(capsys, "task", "brief", "p", "y")
    assert brief["inputs"] == {"x_out": archived(done_x, "x", "x_out")}


# --------------------------------------------------------------------------------------- H


def test_h_a_gate_in_front_of_the_parent_is_transparent_to_the_search(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. D-010: `impl.impl` requires the gate; `contract` behind it is still found."""
    create(capsys, "p", "host-gated@1", "--hitl")
    shown = call(capsys, "plan", "show", "p")
    assert "ok" in shown["gates"]
    assert "ok" in shown["tasks"]["impl.impl"]["definition"]["requires"]
    assert "contract" not in shown["tasks"]["impl.impl"]["definition"]["requires"]
    write_children("h.json", [child("x", inputs=["contract"], outputs=["implementation"])])
    result = split(capsys, "p", "h.json")
    assert result["tasks"]["x"]["definition"]["bindings"] == {
        "contract": bind("contract", "contract")
    }
    finish(capsys, "p", "intake")
    done_contract = finish(capsys, "p", "contract")
    call(capsys, "decision", "resolve", "p", "ok", "approved", "--yes")
    brief = call(capsys, "task", "brief", "p", "x")
    assert brief["inputs"]["contract"] == archived(done_contract, "contract", "contract")
