"""Role/variant late binding (designs A-F, AC1-AC6), driven through the CLI with --json.

Kind `new` fails before the feature exists; kind `guard` passes today and must keep passing.
"""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from orca_planner.interfaces.cli.app import run

ROLE = "write-code"


def step_text(
    step: str,
    role: str | None = None,
    variant: str | None = None,
    *,
    outputs: tuple[str, ...] = ("code",),
    prompt: str = "Do it.",
    kind: str = "task",
) -> str:
    text = f"id: {step}\nversion: 1\nkind: {kind}\ndescription: {step}.\n"
    if role:
        text += f"implements: {role}\n"
    if variant:
        text += f"variant: {variant}\n"
    text += "inputs: [spec]\n"
    if outputs:
        text += f"outputs: [{', '.join(outputs)}]\n"
    return text + f"prompt: {prompt}\ndone_when: [done]\n"


def put_step(text: str, step: str, *, layer: str = "project", name: str | None = None) -> None:
    base = Path(".orca-planner") if layer == "project" else Path(os.environ["ORCA_PLANNER_HOME"])
    path = base / "steps" / f"{name or step}@1.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def put_workflow(wid: str, nodes: str, params: str = "") -> None:
    text = (
        f"id: {wid}\nversion: 1\nstatus: draft\ndescription: {wid}.\n{params}"
        "diagram: |\n  flowchart TD\n    seed[Seed] --> impl[Implement]\n"
        f"nodes:\n  seed: {{uses: seed@1}}\n  impl: {nodes}\n"
    )
    path = Path(f".orca-planner/workflows/{wid}@1.yaml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


SEED = "id: seed\nversion: 1\nkind: task\ndescription: seed.\noutputs: [spec]\nprompt: Seed.\ndone_when: [done]\n"
PARAM_NODE = f"{{uses: 'role:{ROLE}', variant: params.code}}"
CODE_PARAM = "params:\n  code: {type: str, default: python}\n"


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    Path("request.md").write_text("Build the thing.")
    put_step(SEED, "seed")


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def create(
    capsys: pytest.CaptureFixture[str], plan: str, wid: str, *extra: str, code: int = 0
) -> Any:
    return call(
        capsys, "plan", "create", plan, "request.md", "--workflow", wid, "--no-hitl", *extra,
        "--yes", code=code,
    )  # fmt: skip


def two_variants() -> None:
    put_step(step_text("implement-py", ROLE, "python"), "implement-py")
    put_step(step_text("implement-ts", ROLE, "typescript"), "implement-ts")


def pinned(capsys: pytest.CaptureFixture[str], plan: str) -> str:
    return str(call(capsys, "task", "show", plan)["steps"]["impl"]["spec"]["step_definition"])


def show_text(capsys: pytest.CaptureFixture[str], *args: str) -> str:
    assert run(list(args)) == 0
    return capsys.readouterr().out


# ----------------------------------------------------------------------------- A / AC1 / AC3


def test_a_param_variant_pins_the_matching_step(capsys: pytest.CaptureFixture[str]) -> None:
    """A. Kind: new. AC2, AC3."""
    two_variants()
    put_workflow("wf", PARAM_NODE, CODE_PARAM)
    call(capsys, "workflow", "validate", "wf@1")
    create(capsys, "p1", "wf@1", "--param", "code=python")
    create(capsys, "p2", "wf@1", "--param", "code=typescript")
    assert pinned(capsys, "p1") == "implement-py@1"
    assert pinned(capsys, "p2") == "implement-ts@1"


def test_a_plain_step_nodes_keep_their_pinned_step(capsys: pytest.CaptureFixture[str]) -> None:
    """F. Kind: guard. A `uses: step@N` node is pinned as before."""
    put_step(step_text("plain"), "plain")
    put_workflow("plainwf", "{uses: plain@1}")
    create(capsys, "pp", "plainwf@1")
    assert pinned(capsys, "pp") == "plain@1"


# ----------------------------------------------------------------------------- B / AC1


def test_b_two_variants_with_one_interface_are_accepted(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """B. Kind: new. AC1 (accepted half): variants are listed with role and variant."""
    two_variants()
    Path("go.yaml").write_text(step_text("implement-go", ROLE, "go"))
    created = call(
        capsys, "step-definition", "create", "implement-go", "--from", "go.yaml", "--yes"
    )
    assert created["step"]["implements"] == ROLE
    assert created["step"]["variant"] == "go"


def test_b_a_variant_with_a_different_interface_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """B. Kind: new. AC1: invalid_step names the role and the differing output; not stored."""
    two_variants()
    Path("extra.yaml").write_text(
        step_text("implement-rs", ROLE, "rust", outputs=("code", "bonus_report"))
    )
    error = call(
        capsys, "step-definition", "create", "implement-rs", "--from", "extra.yaml", "--yes", code=1
    )
    assert error["code"] == "invalid_step"
    assert ROLE in json.dumps(error)
    assert "bonus_report" in json.dumps(error)
    call(capsys, "step-definition", "show", "implement-rs", code=1)
    assert not Path(".orca-planner/steps/implement-rs@1.yaml").exists()


def test_b_the_first_variant_of_a_role_is_accepted_alone(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """B. Kind: new. No siblings means nothing to compare."""
    Path("py.yaml").write_text(step_text("implement-py", ROLE, "python"))
    created = call(
        capsys, "step-definition", "create", "implement-py", "--from", "py.yaml", "--yes"
    )
    assert created["step"]["variant"] == "python"


@pytest.mark.parametrize(
    ("role", "variant", "kind"),
    [
        (ROLE, None, "task"),
        (None, "python", "task"),
        ("Bad_Role", "python", "task"),
        (ROLE, "Bad Variant", "task"),
        (ROLE, "python", "approval"),
    ],
)
def test_b_step_files_need_both_fields_valid_and_a_task_kind(
    capsys: pytest.CaptureFixture[str], role: str | None, variant: str | None, kind: str
) -> None:
    """B. Kind: new. implements/variant: both or neither, key-shaped, only on tasks."""
    Path("s.yaml").write_text(step_text("odd", role, variant, kind=kind, outputs=()))
    error = call(capsys, "step-definition", "validate", "s.yaml", code=1)
    assert error["code"] == "invalid_step"
    assert "unknown fields" not in json.dumps(error)  # the fields exist; the combination is bad


def test_b_a_valid_role_step_file_validates(capsys: pytest.CaptureFixture[str]) -> None:
    """B. Kind: new. implements + variant on a task step is a known, valid pair."""
    Path("s.yaml").write_text(step_text("implement-py", ROLE, "python"))
    call(capsys, "step-definition", "validate", "s.yaml")


def test_b_the_same_variant_under_another_id_in_one_layer_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """B. Kind: new. Contract: same role+variant in a layer is one step id only."""
    two_variants()
    Path("dup.yaml").write_text(step_text("implement-py-2", ROLE, "python"))
    error = call(
        capsys, "step-definition", "create", "implement-py-2", "--from", "dup.yaml", "--yes", code=1
    )
    assert error["code"] == "invalid_step"
    assert "unknown fields" not in json.dumps(error)
    assert "python" in json.dumps(error)


def test_b_steps_without_a_role_are_unaffected(capsys: pytest.CaptureFixture[str]) -> None:
    """F. Kind: guard. Plain steps create and show without role fields problems."""
    Path("p.yaml").write_text(step_text("plain"))
    assert call(capsys, "step-definition", "create", "plain", "--from", "p.yaml", "--yes")[
        "outcome"
    ]


# ----------------------------------------------------------------------------- C / AC2 / AC4


def test_c_validate_fails_when_a_candidate_variant_is_missing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """C. Kind: new. AC2, AC4: values [python, typescript] but only python exists."""
    put_step(step_text("implement-py", ROLE, "python"), "implement-py")
    put_workflow(
        "wf",
        PARAM_NODE,
        "params:\n  code: {type: str, default: python, values: [python, typescript]}\n",
    )
    error = call(capsys, "workflow", "validate", "wf@1", code=1)
    assert error["code"] == "invalid_workflow"
    assert ROLE in json.dumps(error)
    assert "typescript" in json.dumps(error)


def test_c_validate_passes_when_every_candidate_exists(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """C. Kind: new. AC2: every variant the param allows resolves."""
    two_variants()
    put_workflow(
        "wf",
        PARAM_NODE,
        "params:\n  code: {type: str, default: python, values: [python, typescript]}\n",
    )
    entry = call(capsys, "workflow", "validate", "wf@1")
    assert entry["needs_human"] == []


def test_c_plan_create_with_an_unknown_variant_names_role_and_variant(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """C. Kind: new. AC4."""
    put_step(step_text("implement-py", ROLE, "python"), "implement-py")
    put_workflow("wf", PARAM_NODE, CODE_PARAM)
    error = create(capsys, "p", "wf@1", "--param", "code=rust", code=1)
    assert ROLE in json.dumps(error)
    assert "rust" in json.dumps(error)
    call(capsys, "task", "show", "p", code=1)


def test_c_param_outside_declared_values_is_an_invalid_parameter(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """C. Kind: new. --param is checked against `values`."""
    two_variants()
    put_workflow(
        "wf",
        PARAM_NODE,
        "params:\n  code: {type: str, default: python, values: [python, typescript]}\n",
    )
    error = create(capsys, "p", "wf@1", "--param", "code=rust", code=1)
    assert error["code"] == "invalid_parameter"


@pytest.mark.parametrize(
    ("node", "params", "needle"),
    [
        (f"{{uses: 'role:{ROLE}'}}", CODE_PARAM, "variant"),
        (f"{{uses: 'role:{ROLE}', variant: params.nope}}", CODE_PARAM, "nope"),
        (
            f"{{uses: 'role:{ROLE}', variant: params.flag}}",
            "params:\n  flag: {type: bool, default: 'true'}\n",
            "flag",
        ),
        ("{uses: seed@1, variant: python}", CODE_PARAM, "variant"),
        (
            PARAM_NODE,
            "params:\n  code: {type: str, default: java, values: [python, typescript]}\n",
            "java",
        ),
        (
            PARAM_NODE,
            "params:\n  code: {type: str, default: python}\n  extra: {type: bool, default: 'true', values: [python]}\n",
            "values",
        ),
    ],
)
def test_c_malformed_role_nodes_and_params_are_refused(
    capsys: pytest.CaptureFixture[str], node: str, params: str, needle: str
) -> None:
    """C. Kind: new. Node/param rules from the contract."""
    two_variants()
    put_workflow("wf", node, params)
    error = call(capsys, "workflow", "validate", "wf@1", code=1)
    assert error["code"] in {"invalid_workflow", "invalid_parameter"}
    assert needle in json.dumps(error)


# ----------------------------------------------------------------------------- D / layers


def test_d_the_project_layer_beats_the_user_layer(capsys: pytest.CaptureFixture[str]) -> None:
    """D. Kind: new. Earliest layer wins; no ambiguity error."""
    put_step(
        step_text("implement-ts-user", ROLE, "typescript", prompt="User one."),
        "x",
        layer="user",
        name="implement-ts-user",
    )
    put_step(step_text("implement-ts", ROLE, "typescript", prompt="Project one."), "implement-ts")
    put_workflow("wf", f"{{uses: 'role:{ROLE}', variant: typescript}}")
    create(capsys, "p", "wf@1")
    assert pinned(capsys, "p") == "implement-ts@1"


def test_d_two_matches_in_one_layer_are_ambiguous_and_named(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """D. Kind: new. Files written directly to bypass the create-time check."""
    put_step(step_text("implement-ts-a", ROLE, "typescript"), "x", name="implement-ts-a")
    put_step(step_text("implement-ts-b", ROLE, "typescript"), "x", name="implement-ts-b")
    put_workflow("wf", f"{{uses: 'role:{ROLE}', variant: typescript}}")
    error = create(capsys, "p", "wf@1", code=1)
    text = json.dumps(error)
    assert "implement-ts-a" in text
    assert "implement-ts-b" in text


# ----------------------------------------------------------------------------- E / AC5 / AC6


def test_e_a_literal_variant_validates_without_params_and_pins(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """E. Kind: new. AC2, AC3."""
    two_variants()
    put_workflow("wf", f"{{uses: 'role:{ROLE}', variant: typescript}}")
    assert call(capsys, "workflow", "validate", "wf@1")["needs_human"] == []
    create(capsys, "p", "wf@1")
    assert pinned(capsys, "p") == "implement-ts@1"


def test_e_creating_the_same_plan_twice_is_unchanged(capsys: pytest.CaptureFixture[str]) -> None:
    """E. Kind: new. AC5."""
    two_variants()
    put_workflow("wf", PARAM_NODE, CODE_PARAM)
    first = create(capsys, "p", "wf@1", "--param", "code=python")
    assert first["outcome"] != "unchanged"
    assert create(capsys, "p", "wf@1", "--param", "code=python")["outcome"] == "unchanged"


def test_e_workflow_show_and_mermaid_name_role_and_variant(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """E. Kind: new. AC6."""
    two_variants()
    put_workflow("wf", f"{{uses: 'role:{ROLE}', variant: typescript}}")
    shown = call(capsys, "workflow", "show", "wf@1")
    assert shown["workflow"]["nodes"]["impl"]["variant"] == "typescript"
    diagram = show_text(capsys, "workflow", "show", "wf@1", "--mermaid")
    assert ROLE in diagram
    assert "typescript" in diagram
    create(capsys, "p", "wf@1")
    plan_diagram = show_text(capsys, "task", "show", "p", "--mermaid")
    assert ROLE in plan_diagram
    assert "typescript" in plan_diagram


def test_e_task_definition_carries_role_and_variant(capsys: pytest.CaptureFixture[str]) -> None:
    """E. Kind: new. DefinitionDto.role/variant hold the resolved strings; persisted."""
    two_variants()
    put_workflow("wf", PARAM_NODE, CODE_PARAM)
    create(capsys, "p", "wf@1", "--param", "code=typescript")
    definition = call(capsys, "task", "show", "p")["steps"]["impl"]["spec"]
    assert definition["role"] == ROLE
    assert definition["variant"] == "typescript"


def test_e_export_includes_every_candidate_variant(capsys: pytest.CaptureFixture[str]) -> None:
    """E. Kind: new. Contract: export bundles each candidate variant step."""
    two_variants()
    put_workflow(
        "wf",
        PARAM_NODE,
        "params:\n  code: {type: str, default: python, values: [python, typescript]}\n",
    )
    out = tmp_export(capsys)
    assert "implement-py" in out
    assert "implement-ts" in out


def tmp_export(capsys: pytest.CaptureFixture[str]) -> str:
    assert run(["workflow", "export", "wf@1", "--output", "bundle.yaml", "--yes"]) == 0
    capsys.readouterr()
    return Path("bundle.yaml").read_text() if Path("bundle.yaml").exists() else ""


# ----------------------------------------------------------------------------- F guards


def test_f_old_plans_show_without_failures(capsys: pytest.CaptureFixture[str]) -> None:
    """F. Kind: guard. A plain plan's JSON has no role/variant keys set and no failures."""
    put_step(step_text("plain"), "plain")
    put_workflow("plainwf", "{uses: plain@1}")
    create(capsys, "pp", "plainwf@1")
    task = call(capsys, "task", "show", "pp")["steps"]["impl"]
    assert task["spec"].get("role") in (None, "")
    assert task["spec"].get("variant") in (None, "")
    assert task["attempts"] == []


def test_f_workflow_params_without_values_still_validate(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F. Kind: guard. Existing params keep working with no `values`."""
    put_step(step_text("plain"), "plain")
    put_workflow("plainwf", "{uses: plain@1}", "params:\n  mode: {type: str, default: fast}\n")
    assert call(capsys, "workflow", "validate", "plainwf@1")["needs_human"] == []
