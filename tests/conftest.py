import pytest


@pytest.fixture(autouse=True, params=["file", "sqlite"])
def backend(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """Run every test against each storage backend; subprocesses inherit the choice."""
    monkeypatch.setenv("ORCA_PLANNER_BACKEND", request.param)
    return str(request.param)
