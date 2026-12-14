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
    config(
        '[orca]\nplacement = "top-level"\nrepo = "id:r1"\nbase = "main"\n'
        'agent = "claude"\neffort = "medium"\n'
    )
    single()
    make_plan(capsys)
    assert dispatch_command(capsys) == (
        "orca-planner orca dispatch p t t-1 --run <run-id> --repo id:r1 --base main "
        "--agent claude --effort medium --yes"
    )


def test_a_declared_worker_wins_over_the_project_agent(
    capsys: pytest.CaptureFixture[str],
) -> None:
    config('[orca]\nplacement = "top-level"\nagent = "claude"\neffort = "medium"\n')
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
    config(
        '[orca]\nplacement = "top-level"\nrepo = "path:/repo"\nbase = "main"\n'
        'agent = "claude"\neffort = "low"\n'
    )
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
    dispatch_bare(capsys, "--placement", "top-level", "--repo", "path:/other", "--agent", "codex")
    (start,) = orca.starts
    assert orca.option(start, "--repo") == "path:/other"
    assert orca.option(start, "--agent") == "codex"
    assert orca.option(start, "--effort") is None  # the project effort belongs to its agent


def test_dispatch_without_any_repo_is_a_usage_error(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811  (fixture)
) -> None:
    """R1.8: only a top-level placement needs a repo; the default child placement needs none."""
    single(step_worker="{agent: claude}")
    make_plan(capsys)
    error = dispatch_bare(capsys, "--placement", "top-level", code=2)
    assert error["code"] == "invalid_usage"  # type: ignore[index]
    assert error["metadata"]["domain_code"] == "missing_orca_repo"  # type: ignore[index]
    assert orca.starts == []
    assert call(capsys, "plan", "show", "p")["tasks"]["t"]["status"] == "pending"
    dispatch_bare(capsys)
    (start,) = orca.starts
    assert orca.option(start, "--worktree") == "new-child"
    assert orca.option(start, "--repo") is None
    assert orca.option(start, "--agent") == "claude"


@pytest.mark.parametrize(
    "text", ['[orca]\nrepo = ""\n', "[orca]\nrepo = 3\n", '[orca]\nrun = "r"\n']
)
def test_invalid_orca_settings_are_refused(capsys: pytest.CaptureFixture[str], text: str) -> None:
    single()
    make_plan(capsys)
    config(text)
    assert call(capsys, "instructions", "p", code=2)["code"] == "invalid_settings"


# ------------------------------------------------------------------ plan-workspace additions


def test_instructions_omit_repo_for_child_placement(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. TC9, R1.8. The default placement is child: no `--repo` in the command."""
    config('[orca]\nagent = "claude"\n')
    single()
    make_plan(capsys)
    assert dispatch_command(capsys) == (
        "orca-planner orca dispatch p t t-1 --run <run-id> --agent claude --yes"
    )


def test_instructions_keep_repo_and_base_for_top_level_placement(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. R1.8. Only a top-level placement shows `--repo`; the base follows it."""
    config(
        '[orca]\nplacement = "top-level"\nrepo = "id:r1"\nbase = "main"\n'
        'agent = "claude"\neffort = "medium"\n'
    )
    single()
    make_plan(capsys)
    assert dispatch_command(capsys) == (
        "orca-planner orca dispatch p t t-1 --run <run-id> --repo id:r1 --base main "
        "--agent claude --effort medium --yes"
    )


def test_instructions_omit_repo_and_base_for_current_placement(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. R1.8. A current worktree takes neither a repo nor a base."""
    config('[orca]\nplacement = "current"\nrepo = "id:r1"\nbase = "main"\nagent = "claude"\n')
    single()
    make_plan(capsys)
    assert dispatch_command(capsys) == (
        "orca-planner orca dispatch p t t-1 --run <run-id> --agent claude --yes"
    )


def test_instructions_keep_base_for_child_placement(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. R1.8. A child worktree takes a base but no repo."""
    config('[orca]\nrepo = "id:r1"\nbase = "main"\nagent = "claude"\n')
    single()
    make_plan(capsys)
    assert dispatch_command(capsys) == (
        "orca-planner orca dispatch p t t-1 --run <run-id> --base main --agent claude --yes"
    )


def test_coordinator_keys_are_valid_and_never_reach_the_worker_choice(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811  (fixture)
) -> None:
    """Kind: new. AC10. `coordinator_*` keys load, and dispatch still uses `agent`."""
    config(
        '[orca]\nagent = "claude"\ncoordinator_agent = "codex"\n'
        'coordinator_effort = "high"\ncoordinator_model = "opus"\n'
    )
    single()
    make_plan(capsys)
    assert dispatch_command(capsys).endswith("--agent claude --yes")
    dispatch_bare(capsys)
    (start,) = orca.starts
    assert orca.option(start, "--agent") == "claude"
    assert orca.option(start, "--effort") is None
    assert orca.option(start, "--worktree") == "new-child"


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        pytest.param({"agent": "claude"}, ("claude", None, None), id="agent-only"),
        pytest.param(
            {"agent": "claude", "effort": "low"}, ("claude", None, None), id="effort-needs-model"
        ),
        pytest.param(
            {"agent": "claude", "effort": "low", "coordinator_model": "opus"},
            ("claude", "low", "opus"),
            id="inherited-effort-with-model",
        ),
        pytest.param(
            {"agent": "claude", "effort": "low", "coordinator_agent": "codex",
             "coordinator_effort": "high", "coordinator_model": "opus"},
            ("codex", "high", "opus"),
            id="all-overridden",
        ),
        pytest.param({"coordinator_agent": "codex"}, ("codex", None, None), id="agent-from-coordinator"),
        pytest.param({}, (None, None, None), id="nothing"),
    ],
)  # fmt: skip
def test_coordinator_resolution_rules(
    values: dict[str, str], expected: tuple[str | None, str | None, str | None]
) -> None:
    """Kind: new. AC10, contract 3.1. The coordinator choice falls back to `agent` and `effort`."""
    from _pending import pending

    dto = pending(
        "orca_planner.bounded_context.planning.application.dtos.orca_defaults_dto",
        "OrcaDefaultsDto",
    )
    coordinator = dto(**values).coordinator
    assert (coordinator.agent, coordinator.effort, coordinator.model) == expected
