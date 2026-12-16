"""`plan_readiness` references: `StepRef` is `TASK:STEP` and nothing else (contract 2.3, Q-001).

The readiness rules themselves are exercised through the CLI in `test_plan_compile_links.py`,
because building `Task` aggregates by hand would pin constructors outside the contract.
"""

import importlib
from typing import Any

import pytest

MODULE = "orca_planner.bounded_context.planning.domain.services.plan_readiness"


def _api() -> Any:
    return importlib.import_module(MODULE)


def test_step_ref_renders_task_colon_step() -> None:
    """Kind: new. Q-001, D-011. `str(StepRef)` is the only emitted form."""
    api = _api()
    ref = api.StepRef(task="api", step="contract")
    assert str(ref) == "api:contract"
    assert (ref.task, ref.step) == ("api", "contract")


def test_step_ref_parse_roundtrips() -> None:
    """Kind: new. Contract 2.3. `parse` is the inverse of `str`."""
    api = _api()
    assert api.StepRef.parse("api:contract") == api.StepRef(task="api", step="contract")
    assert str(api.StepRef.parse("t1:build.check")) == "t1:build.check"


GAP = pytest.mark.xfail(
    strict=True,
    raises=pytest.fail.Exception,
    reason="source gap: StepRef.parse splits at the first colon and does not check the ID grammar",
)


@pytest.mark.parametrize(
    "text",
    ["", "api", ":step", "task:", pytest.param("a:b:c", marks=GAP), pytest.param(" : ", marks=GAP)],
)
def test_step_ref_parse_rejects_malformed_references(text: str) -> None:
    """Kind: new. Contract 2.3. A malformed reference is a `ValueError`."""
    api = _api()
    with pytest.raises(ValueError):
        api.StepRef.parse(text)


def test_readiness_functions_have_the_frozen_names() -> None:
    """Kind: new. AC1 (frozen signatures). The five functions of contract 2.3 exist."""
    api = _api()
    for name in (
        "check_link_outputs",
        "cross_blockers",
        "cross_blockers_of",
        "plan_ready",
        "imported_inputs",
    ):
        assert callable(getattr(api, name)), name
    assert not hasattr(api, "program_ready")
