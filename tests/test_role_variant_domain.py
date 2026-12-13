"""Role/variant domain contracts (T1). Imports sit inside tests so each fails on its own."""

from types import SimpleNamespace
from typing import Any

import pytest


def fake(step_id: str, inputs: list[str], outputs: list[str], variant: str = "python") -> Any:
    return SimpleNamespace(
        id=step_id,
        version=1,
        inputs=inputs,
        outputs=outputs,
        implements="write-code",
        variant=variant,
    )


def test_parse_uses_reads_a_step_and_a_workflow_reference() -> None:
    """Kind: guard. Existing kinds keep parsing."""
    from orca_planner.bounded_context.workflow.domain.entities.step import parse_uses

    assert parse_uses("lint@1")[0] == "step"
    assert parse_uses("workflow:inner@1")[0] == "workflow"


def test_parse_uses_reads_a_role_reference() -> None:
    """Kind: new."""
    from orca_planner.bounded_context.workflow.domain.entities.step import RoleRef, parse_uses

    kind, ref = parse_uses("role:write-code")
    assert kind == "role"
    assert ref == RoleRef("write-code")


@pytest.mark.parametrize("text", ["role:write-code@1", "role:Bad_Role", "role:", "role:-x"])
def test_role_ref_parse_refuses_versions_and_bad_keys(text: str) -> None:
    """Kind: new. A role is never pinned and must match [a-z][a-z0-9-]{0,63}."""
    from orca_planner.bounded_context.workflow.domain.entities.step import RoleRef, parse_uses

    with pytest.raises(Exception):  # noqa: B017, PT011 - concrete error class is the contract's
        parse_uses(text)
    with pytest.raises(Exception):  # noqa: B017, PT011
        RoleRef.parse(text.removeprefix("role:"))


def test_step_has_implements_and_variant_fields() -> None:
    """Kind: new. Both default to None."""
    import dataclasses

    from orca_planner.bounded_context.workflow.domain.entities.step import Step

    names = {f.name for f in dataclasses.fields(Step)}
    assert {"implements", "variant"} <= names


def test_workflow_param_and_node_gain_values_and_variant() -> None:
    """Kind: new."""
    import dataclasses

    from orca_planner.bounded_context.workflow.domain.entities.workflow import (
        WorkflowNode,
        WorkflowParam,
    )

    assert "values" in {f.name for f in dataclasses.fields(WorkflowParam)}
    assert "variant" in {f.name for f in dataclasses.fields(WorkflowNode)}


def test_select_variant_prefers_the_earliest_layer() -> None:
    """Kind: new. project > user > builtin."""
    from orca_planner.bounded_context.workflow.domain.entities.step import RoleRef
    from orca_planner.bounded_context.workflow.domain.services.roles import select_variant

    user, project = fake("a-user", [], []), fake("a-proj", [], [])
    chosen = select_variant(
        RoleRef("write-code"),
        "ts",
        [("user", user), ("project", project)],
        ["project", "user", "builtin"],
    )
    assert chosen is project


def test_select_variant_without_matches_is_unknown_and_names_role_and_variant() -> None:
    """Kind: new."""
    from orca_planner.bounded_context.workflow.domain.entities.step import RoleRef
    from orca_planner.bounded_context.workflow.domain.services.roles import RoleMiss, select_variant

    miss = select_variant(RoleRef("write-code"), "rust", [], ["project", "user", "builtin"])
    assert isinstance(miss, RoleMiss)
    assert miss.kind == "unknown"
    assert "write-code" in miss.reason()
    assert "rust" in miss.reason()


def test_select_variant_with_two_ids_in_the_winning_layer_is_ambiguous() -> None:
    """Kind: new."""
    from orca_planner.bounded_context.workflow.domain.entities.step import RoleRef
    from orca_planner.bounded_context.workflow.domain.services.roles import RoleMiss, select_variant

    matches = [("project", fake("one", [], [])), ("project", fake("two", [], []))]
    miss = select_variant(RoleRef("write-code"), "ts", matches, ["project", "user"])
    assert isinstance(miss, RoleMiss)
    assert miss.kind == "ambiguous"
    assert "one" in miss.reason()
    assert "two" in miss.reason()


def test_interface_problems_names_the_differing_output() -> None:
    """Kind: new. Inputs/outputs compared as sets."""
    from orca_planner.bounded_context.workflow.domain.services.roles import interface_problems

    sibling = fake("a", ["spec"], ["code"])
    assert interface_problems(fake("b", ["spec"], ["code"]), [sibling]) == []
    problems = interface_problems(fake("c", ["spec"], ["code", "bonus"]), [sibling])
    assert any("bonus" in p for p in problems)


def test_interface_problems_ignores_order() -> None:
    """Kind: new."""
    from orca_planner.bounded_context.workflow.domain.services.roles import interface_problems

    left = fake("a", ["x", "y"], ["p", "q"])
    right = fake("b", ["y", "x"], ["q", "p"])
    assert interface_problems(right, [left]) == []
