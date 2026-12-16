"""`Link` value object and the structure checks of the `Plan` aggregate (contract 2.1).

Pure domain tests. Symbols are imported inside each test so a missing module fails only that
test. Kind `new`: the module `domain.entities.link` does not exist before the rename.
"""

from typing import Any

import pytest

LINK_MODULE = "orca_planner.bounded_context.planning.domain.entities.link"
PLAN_MODULE = "orca_planner.bounded_context.planning.domain.entities.plan"


def _link_api() -> tuple[Any, Any]:
    import importlib

    module = importlib.import_module(LINK_MODULE)
    return module.Link, module.LinkMode


def _create_plan(tasks: tuple[str, ...], links: tuple[Any, ...]) -> Any:
    import importlib

    return importlib.import_module(PLAN_MODULE).Plan.create(
        "p", hitl=False, tasks=tasks, links=links
    )


def test_link_mode_values_and_default() -> None:
    """Kind: new. D5, AC11. Two modes with their CLI spellings; `after-output` is the default."""
    link_cls, mode = _link_api()
    assert [m.value for m in mode] == ["after-output", "after-task"]
    link = link_cls(from_task="a", to_task="b", outputs=("spec",))
    assert link.mode == mode.AFTER_OUTPUT
    assert link.metadata == {}


def test_link_is_frozen_and_keyword_only() -> None:
    """Kind: new. Contract 2.1. A link cannot be mutated or built positionally."""
    link_cls, _ = _link_api()
    link = link_cls(from_task="a", to_task="b", outputs=("spec",))
    with pytest.raises(AttributeError):
        link.to_task = "c"
    with pytest.raises(TypeError):
        link_cls("a", "b")


def test_link_equality_ignores_metadata() -> None:
    """Kind: new. Contract 2.1. Metadata is carried, never interpreted: it has `hash=False`."""
    link_cls, _ = _link_api()
    first = link_cls(from_task="a", to_task="b", outputs=("x",), metadata={"k": 1})
    second = link_cls(from_task="a", to_task="b", outputs=("x",), metadata={"k": 2})
    assert hash(first) == hash(second)


def test_plan_orders_tasks_by_their_links() -> None:
    """Kind: new. Contract 2.1. A valid plan keeps its links and orders producers first."""
    link_cls, _ = _link_api()
    links = (link_cls(from_task="a", to_task="b", outputs=("x",)),)
    plan = _create_plan(("b", "a"), links)
    assert plan.links == links
    assert plan.order().index("a") < plan.order().index("b")
    assert tuple(plan.links_from("a")) == links
    assert tuple(plan.links_into("b")) == links


@pytest.mark.parametrize(
    "case",
    ["self_link", "unknown_endpoint", "duplicate_pair", "after_output_without_outputs", "blank"],
)
def test_plan_create_refuses_malformed_links(case: str) -> None:
    """Kind: new. Contract 2.1. `Plan.create` raises `InvalidPlan` (code invalid_plan)."""
    link_cls, mode = _link_api()
    cases: dict[str, tuple[Any, ...]] = {
        "self_link": (link_cls(from_task="a", to_task="a", outputs=("x",)),),
        "unknown_endpoint": (link_cls(from_task="a", to_task="zzz", outputs=("x",)),),
        "duplicate_pair": (
            link_cls(from_task="a", to_task="b", outputs=("x",)),
            link_cls(from_task="a", to_task="b", outputs=("y",), mode=mode.AFTER_TASK),
        ),
        "after_output_without_outputs": (link_cls(from_task="a", to_task="b"),),
        "blank": (link_cls(from_task="a", to_task="b", outputs=(" ",)),),
    }
    with pytest.raises(Exception) as caught:
        _create_plan(("a", "b"), cases[case])
    assert caught.value.__error_code__ == "invalid_plan"  # type: ignore[attr-defined]


def test_plan_create_refuses_a_cycle() -> None:
    """Kind: new. Contract 2.1. A cycle names its tasks in `metadata.errors`."""
    link_cls, _ = _link_api()
    links = (
        link_cls(from_task="a", to_task="b", outputs=("x",)),
        link_cls(from_task="b", to_task="c", outputs=("x",)),
        link_cls(from_task="c", to_task="a", outputs=("x",)),
    )
    with pytest.raises(Exception) as caught:
        _create_plan(("a", "b", "c"), links)
    assert caught.value.__error_code__ == "invalid_plan"  # type: ignore[attr-defined]
    assert {e["task"] for e in caught.value.metadata["errors"]} == {"a", "b", "c"}  # type: ignore[attr-defined]


def test_after_task_link_may_have_no_outputs() -> None:
    """Kind: new. D5 (Q1). `after-task` with empty outputs is a valid link."""
    link_cls, mode = _link_api()
    link = link_cls(from_task="a", to_task="b", mode=mode.AFTER_TASK)
    plan = _create_plan(("a", "b"), (link,))
    assert plan.links[0].outputs == ()


def test_plan_without_tasks_is_refused_unless_it_is_the_open_empty_plan() -> None:
    """Kind: new. Contract 1.A. `Plan.create` needs a task; `Plan.empty` is an open plan."""
    import importlib

    plan_cls = importlib.import_module(PLAN_MODULE).Plan
    with pytest.raises(Exception) as caught:
        plan_cls.create("p", hitl=False, tasks=(), links=())
    assert caught.value.__error_code__ == "invalid_plan"  # type: ignore[attr-defined]
    empty = plan_cls.empty("p", hitl=True)
    assert empty.open is True
    assert empty.tasks == ()
