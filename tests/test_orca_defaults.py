"""`[orca]` project defaults in `.orca-planner/config.toml` for dispatch and instructions.

Order of the worker choice: dispatch flag > workflow node > step > `[orca]`. The repo and base
come from the flag, else from `[orca]`.
"""

from pathlib import Path

import pytest
from test_worker import (  # noqa: F401  (fixtures)
    Orca,
    call,
    dispatch_command,
    isolate,
    make_plan,
    orca,
    single,
)


def config(text: str) -> None:
    path = Path(".orca-planner/config.toml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def dispatch_bare(capsys: pytest.CaptureFixture[str], *extra: str, code: int = 0) -> object:
    return call(
        capsys, "orca", "dispatch", "p", "t", "t-1", "--run", "r", *extra, "--yes", code=code
    )


def test_instructions_fill_repo_base_and_agent_from_the_project(
    capsys: pytest.CaptureFixture[str],
) -> None:
    config('[orca]\nrepo = "id:r1"\nbase = "main"\nagent = "claude"\neffort = "medium"\n')
    single()
    make_plan(capsys)
    assert dispatch_command(capsys) == (
        "orca-planner orca dispatch p t t-1 --run <run-id> --repo id:r1 --base main "
        "--agent claude --effort medium --yes"
    )


def test_a_declared_worker_wins_over_the_project_agent(
    capsys: pytest.CaptureFixture[str],
) -> None:
    config('[orca]\nagent = "claude"\neffort = "medium"\n')
    single(step_worker="{agent: codex}")
    make_plan(capsys)
    assert dispatch_command(capsys).endswith("--repo <repo> --agent codex --yes")


def test_a_declared_effort_alone_takes_the_project_agent(
    capsys: pytest.CaptureFixture[str],
) -> None:
    config('[orca]\nagent = "claude"\neffort = "medium"\n')
    single(step_worker="{effort: high}")
    make_plan(capsys)
    assert dispatch_command(capsys).endswith("--agent claude --effort high --yes")


def test_dispatch_uses_the_project_repo_base_and_agent(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811  (fixture)
) -> None:
    config('[orca]\nrepo = "path:/repo"\nbase = "main"\nagent = "claude"\neffort = "low"\n')
    single()
    make_plan(capsys)
    dispatch_bare(capsys)
    (start,) = orca.starts
    assert orca.option(start, "--repo") == "path:/repo"
    assert orca.option(start, "--base-branch") == "main"
    assert orca.option(start, "--agent") == "claude"
    assert orca.option(start, "--effort") == "low"


def test_dispatch_flags_win_over_the_project(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811  (fixture)
) -> None:
    config('[orca]\nrepo = "path:/repo"\nagent = "claude"\neffort = "low"\n')
    single()
    make_plan(capsys)
    dispatch_bare(capsys, "--repo", "path:/other", "--agent", "codex")
    (start,) = orca.starts
    assert orca.option(start, "--repo") == "path:/other"
    assert orca.option(start, "--agent") == "codex"
    assert orca.option(start, "--effort") is None  # the project effort belongs to its agent


def test_dispatch_without_any_repo_is_a_usage_error(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811  (fixture)
) -> None:
    single(step_worker="{agent: claude}")
    make_plan(capsys)
    error = dispatch_bare(capsys, code=2)
    assert error["code"] == "invalid_usage"  # type: ignore[index]
    assert error["metadata"]["domain_code"] == "missing_orca_repo"  # type: ignore[index]
    assert orca.starts == []
    assert call(capsys, "plan", "show", "p")["tasks"]["t"]["status"] == "pending"


@pytest.mark.parametrize(
    "text", ['[orca]\nrepo = ""\n', "[orca]\nrepo = 3\n", '[orca]\nrun = "r"\n']
)
def test_invalid_orca_settings_are_refused(capsys: pytest.CaptureFixture[str], text: str) -> None:
    single()
    make_plan(capsys)
    config(text)
    assert call(capsys, "instructions", "p", code=2)["code"] == "invalid_settings"
