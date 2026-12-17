from types import SimpleNamespace

import pytest

from orca_planner.interfaces.cli.commands.plan_commands import describe


@pytest.mark.parametrize(("count", "text"), [(1, "1 task,"), (2, "2 tasks,")])
def test_describe_pluralises_task_count(count: int, text: str) -> None:
    plan = SimpleNamespace(
        id="p",
        outcome="x",
        hitl=False,
        open=True,
        done=False,
        order=["t"] * count,
        links=[],
        ready=[],
        tasks={},
    )
    assert text in describe(plan).splitlines()[1]
