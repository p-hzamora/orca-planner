"""`[orca]` project defaults in `.orca-planner/config.toml` for dispatch and instructions.

Order of the worker model choice: dispatch flag > workflow node > step > `[orca]`. The repo and
base come from the flag, else from `[orca]`.
"""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from test_worker import (  # noqa: F401  (fixtures)
    Orca,
    call,
    dispatch_command,
    isolate,
    make_plan,
    orca,
    single,
)

from orca_planner.bounded_context.planning.application.dtos.orca_defaults_dto import OrcaDefaultsDto


def config(text: str) -> None:
    path = Path(".orca-planner/config.toml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def dispatch_bare(capsys: pytest.CaptureFixture[str], *extra: str, code: int = 0) -> object:
    return call(
        capsys, "orca", "dispatch", "p", "t", "t-1", "--run", "r", *extra, "--yes", code=code
    )


def test_instructions_fill_repo_base_and_model_from_the_project(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. AC-03, FR-15. `[orca] model` fills `--model`; the command has no `--agent`."""
    config(
        '[orca]\nplacement = "top-level"\nrepo = "id:r1"\nbase = "main"\n'
        'model = "claude-sonnet-5-5"\neffort = "medium"\n'
    )
    single()
    make_plan(capsys)
    assert dispatch_command(capsys) == (
        "orca-planner orca dispatch p t t-1 --run <run-id> --repo id:r1 --base main "
        "--model claude-sonnet-5-5 --effort medium --yes"
    )


def test_a_declared_worker_wins_over_the_project_model(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. Row 3. A step's declared model replaces `[orca] model`; the project effort is
    not layered over a declared model (row 16, O-1)."""
    config('[orca]\nplacement = "top-level"\nmodel = "claude-sonnet-5-5"\neffort = "medium"\n')
    single(step_worker="{model: gpt-6-luna}")
    make_plan(capsys)
    assert dispatch_command(capsys).endswith("--repo <repo> --model gpt-6-luna --yes")


def test_a_declared_effort_alone_takes_the_project_model(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. Row 7. A worker that names only an effort takes the `[orca]` model."""
    config('[orca]\nmodel = "claude-sonnet-5-5"\neffort = "medium"\n')
    single(step_worker="{effort: high}")
    make_plan(capsys)
    assert dispatch_command(capsys).endswith("--model claude-sonnet-5-5 --effort high --yes")


def test_dispatch_uses_the_project_repo_base_and_model(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811  (fixture)
) -> None:
    """Kind: new. Row 4. `[orca]` fills repo, base, model and effort of a dispatch."""
    config(
        '[orca]\nplacement = "top-level"\nrepo = "path:/repo"\nbase = "main"\n'
        'model = "claude-sonnet-5-5"\neffort = "low"\n'
    )
    single()
    make_plan(capsys)
    dispatch_bare(capsys)
    (start,) = orca.starts
    assert orca.option(start, "--repo") == "path:/repo"
    assert orca.option(start, "--base-branch") == "main"
    assert orca.option(start, "--agent") == "claude"
    assert orca.option(start, "--model") == "claude-sonnet-5-5"
    assert orca.option(start, "--effort") == "low"


def test_project_model_is_the_lowest_level(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811  (fixture)
) -> None:
    """Kind: new. AC-15, I-2. With nothing declared, `[orca] model` and effort reach the worker."""
    config('[orca]\nmodel = "claude-haiku-5-5"\neffort = "medium"\n')
    single()
    make_plan(capsys)
    dispatch_bare(capsys)
    (start,) = orca.starts
    assert (
        orca.option(start, "--agent"),
        orca.option(start, "--model"),
        orca.option(start, "--effort"),
    ) == ("claude", "claude-haiku-5-5", "medium")


def test_dispatch_flags_win_over_the_project(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811  (fixture)
) -> None:
    """Kind: new. Row 6. Another `--model` wins over the project and drops the project effort."""
    config('[orca]\nrepo = "path:/repo"\nmodel = "claude-sonnet-5-5"\neffort = "low"\n')
    single()
    make_plan(capsys)
    dispatch_bare(
        capsys, "--placement", "top-level", "--repo", "path:/other", "--model", "gpt-6-luna"
    )
    (start,) = orca.starts
    assert orca.option(start, "--repo") == "path:/other"
    assert orca.option(start, "--agent") == "codex"
    assert orca.option(start, "--model") == "gpt-6-luna"
    assert orca.option(start, "--effort") is None  # the project effort belongs to its model


def test_dispatch_without_any_repo_is_a_usage_error(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811  (fixture)
) -> None:
    """Kind: new. R1.8: only a top-level placement needs a repo; the default child needs none."""
    single(step_worker="{model: claude-sonnet-5-5}")
    make_plan(capsys)
    error = dispatch_bare(capsys, "--placement", "top-level", code=2)
    assert error["code"] == "invalid_usage"  # type: ignore[index]
    assert error["metadata"]["domain_code"] == "missing_orca_repo"  # type: ignore[index]
    assert orca.starts == []
    assert call(capsys, "task", "show", "p")["steps"]["t"]["status"] == "pending"
    dispatch_bare(capsys)
    (start,) = orca.starts
    assert orca.option(start, "--worktree") == "new-child"
    assert orca.option(start, "--repo") is None
    assert orca.option(start, "--agent") == "claude"
    assert orca.option(start, "--model") == "claude-sonnet-5-5"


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
    config('[orca]\nmodel = "claude-sonnet-5-5"\n')
    single()
    make_plan(capsys)
    assert dispatch_command(capsys) == (
        "orca-planner orca dispatch p t t-1 --run <run-id> --model claude-sonnet-5-5 --yes"
    )


def test_instructions_keep_repo_and_base_for_top_level_placement(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. R1.8. Only a top-level placement shows `--repo`; the base follows it."""
    config(
        '[orca]\nplacement = "top-level"\nrepo = "id:r1"\nbase = "main"\n'
        'model = "claude-sonnet-5-5"\neffort = "medium"\n'
    )
    single()
    make_plan(capsys)
    assert dispatch_command(capsys) == (
        "orca-planner orca dispatch p t t-1 --run <run-id> --repo id:r1 --base main "
        "--model claude-sonnet-5-5 --effort medium --yes"
    )


def test_instructions_omit_repo_and_base_for_current_placement(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. R1.8. A current worktree takes neither a repo nor a base."""
    config(
        '[orca]\nplacement = "current"\nrepo = "id:r1"\nbase = "main"\n'
        'model = "claude-sonnet-5-5"\n'
    )
    single()
    make_plan(capsys)
    assert dispatch_command(capsys) == (
        "orca-planner orca dispatch p t t-1 --run <run-id> --model claude-sonnet-5-5 --yes"
    )


def test_instructions_keep_base_for_child_placement(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. R1.8. A child worktree takes a base but no repo."""
    config('[orca]\nrepo = "id:r1"\nbase = "main"\nmodel = "claude-sonnet-5-5"\n')
    single()
    make_plan(capsys)
    assert dispatch_command(capsys) == (
        "orca-planner orca dispatch p t t-1 --run <run-id> --base main "
        "--model claude-sonnet-5-5 --yes"
    )


def test_coordinator_keys_are_valid_and_never_reach_the_worker_choice(
    capsys: pytest.CaptureFixture[str],
    orca: Orca,  # noqa: F811  (fixture)
) -> None:
    """Kind: new. AC10, R-05. `coordinator_*` keys load, and dispatch still uses `model`."""
    config(
        '[orca]\nmodel = "claude-sonnet-5-5"\n'
        'coordinator_effort = "high"\ncoordinator_model = "gpt-6-luna"\n'
    )
    single()
    make_plan(capsys)
    assert dispatch_command(capsys).endswith("--model claude-sonnet-5-5 --yes")
    dispatch_bare(capsys)
    (start,) = orca.starts
    assert orca.option(start, "--agent") == "claude"
    assert orca.option(start, "--model") == "claude-sonnet-5-5"
    assert orca.option(start, "--effort") is None
    assert orca.option(start, "--worktree") == "new-child"


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        pytest.param(
            {"model": "claude-sonnet-5-5"}, ("claude", None, "claude-sonnet-5-5"), id="model-only"
        ),
        pytest.param(
            {"model": "claude-sonnet-5-5", "effort": "low"},
            ("claude", "low", "claude-sonnet-5-5"),
            id="inherited-effort",
        ),
        pytest.param(
            {"model": "claude-sonnet-5-5", "coordinator_effort": "high"},
            ("claude", "high", "claude-sonnet-5-5"),
            id="coordinator-effort-alone",
        ),
        pytest.param(
            {"model": "claude-sonnet-5-5", "effort": "low", "coordinator_model": "claude-opus-5-5",
             "coordinator_effort": "high"},
            ("claude", "high", "claude-opus-5-5"),
            id="all-overridden",
        ),
        pytest.param(
            {"coordinator_model": "gpt-6-luna"}, ("codex", None, "gpt-6-luna"),
            id="coordinator-model-only",
        ),
        pytest.param(
            {"model": "claude-sonnet-5-5", "coordinator_model": "gpt-6-luna"},
            ("codex", None, "gpt-6-luna"),
            id="coordinator-model-changes-the-agent",
        ),
    ],
)  # fmt: skip
def test_coordinator_resolution_rules(
    values: dict[str, str], expected: tuple[str | None, str | None, str | None]
) -> None:
    """Kind: new. AC-17, D-05. The coordinator model and effort fall back to `model` and
    `effort`; its agent is derived from the model."""
    coordinator = defaults(values).coordinator
    assert (coordinator.agent, coordinator.effort, coordinator.model) == expected


def test_coordinator_without_any_model_is_empty() -> None:
    """Kind: guard. Nothing set gives no agent, effort or model (the start then refuses)."""
    coordinator = OrcaDefaultsDto().coordinator
    assert (coordinator.agent, coordinator.effort, coordinator.model) == (None, None, None)


def test_coordinator_model_is_the_stripped_id() -> None:
    """Kind: new. Contract 4.1. The coordinator carries the stripped model id and its agent."""
    coordinator = defaults({"model": " claude-sonnet-5-5 "}).coordinator
    assert (coordinator.agent, coordinator.model) == ("claude", "claude-sonnet-5-5")


def defaults(values: dict[str, str]) -> OrcaDefaultsDto:
    """Build the defaults; a DTO that does not know a key is a failure of the feature."""
    try:
        return OrcaDefaultsDto(**values)
    except ValidationError as error:
        pytest.fail(f"OrcaDefaultsDto does not accept {sorted(values)}: {error}")


# ------------------------------------------------------------ dispatch-model-flag: settings


def settings_error(
    capsys: pytest.CaptureFixture[str], text: str, *, code: int = 2
) -> dict[str, Any]:
    """Save a plan, write `text` as the project config and read the error `instructions` gives."""
    single()
    make_plan(capsys)
    config(text)
    error: dict[str, Any] = call(capsys, "instructions", "p", code=code)
    return error


@pytest.mark.parametrize(
    "text",
    [
        pytest.param('[orca]\nagent = "claude"\n', id="agent-only"),
        pytest.param(
            '[orca]\nagent = "claude"\nmodel = "claude-sonnet-5-5"\n', id="agent-and-model"
        ),
        pytest.param("[orca]\nagent = 3\n", id="agent-not-text"),
        pytest.param('[orca]\nagent = ""\n', id="agent-blank"),
        pytest.param('[orca]\nrepo = ""\nagent = "claude"\n', id="agent-before-other-problems"),
    ],
)
def test_legacy_agent_key_is_invalid_settings(
    capsys: pytest.CaptureFixture[str], text: str
) -> None:
    """Kind: new. AC-04, FR-08. `[orca] agent` names its replacement, whatever its value."""
    error = settings_error(capsys, text)
    assert error["code"] == "invalid_settings"
    assert error["message"].startswith("[orca] agent in ")
    assert error["message"].endswith(
        " was replaced by model: orca-planner now takes a model id and derives the agent."
    )
    assert any("Rename agent to model" in step for step in error["next_steps"])
    assert any('model = "claude-sonnet-5-5"' in step for step in error["next_steps"])


@pytest.mark.parametrize(
    "text",
    [
        pytest.param('[orca]\nmodel = "claude-sonnet-5-5"\ncoordinator_agent = "codex"\n', id="text"),
        pytest.param("[orca]\ncoordinator_agent = 3\n", id="not-text"),
    ],
)  # fmt: skip
def test_legacy_coordinator_agent_key_is_invalid_settings(
    capsys: pytest.CaptureFixture[str], text: str
) -> None:
    """Kind: new. AC-05. `[orca] coordinator_agent` names `coordinator_model` as its successor."""
    error = settings_error(capsys, text)
    assert error["code"] == "invalid_settings"
    assert error["message"].startswith("[orca] coordinator_agent in ")
    assert error["message"].endswith(
        " was removed: the coordinator's agent is derived from coordinator_model."
    )
    assert any("Replace coordinator_agent with coordinator_model" in s for s in error["next_steps"])


def test_legacy_agent_is_reported_before_coordinator_agent(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. Contract 7.2. With both legacy keys, `agent` is named first."""
    error = settings_error(capsys, '[orca]\ncoordinator_agent = "codex"\nagent = "claude"\n')
    assert error["code"] == "invalid_settings"
    assert error["message"].startswith("[orca] agent in ")


@pytest.mark.parametrize("key", ["model", "coordinator_model"])
@pytest.mark.parametrize("value", ["foo-1", "opus"])
def test_unknown_project_model_is_invalid_settings(
    capsys: pytest.CaptureFixture[str], key: str, value: str
) -> None:
    """Kind: new. AC-20, FR-09. A model without a known prefix is refused where it is set."""
    error = settings_error(capsys, f'[orca]\n{key} = "{value}"\n')
    assert error["code"] == "invalid_settings"
    assert error.get("metadata", {}).get("domain_code") == "unknown_worker_model"
    assert error["message"].startswith(f"[orca] {key} in ")
    assert error["message"].endswith(f" is not a known model id (got {value!r}).")
    assert any("claude-" in step and "gpt-" in step for step in error["next_steps"])


@pytest.mark.parametrize(
    "text",
    [
        pytest.param('[orca]\nmodel = ""\n', id="model-blank"),
        pytest.param("[orca]\nmodel = 3\n", id="model-not-text"),
        pytest.param('[orca]\ncoordinator_model = ""\n', id="coordinator-blank"),
        pytest.param("[orca]\ncoordinator_model = 3\n", id="coordinator-not-text"),
    ],
)
def test_blank_or_non_text_model_settings_are_invalid(
    capsys: pytest.CaptureFixture[str], text: str
) -> None:
    """Kind: guard. A blank or non-text model setting is `invalid_settings` (exit 2). It holds
    today for `model` only because that key is unknown; the contract keeps the code."""
    assert settings_error(capsys, text)["code"] == "invalid_settings"


def test_renaming_the_legacy_agent_key_makes_the_project_load_again(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. AC-04. Renaming the key to `model` makes the same project load again."""
    single()
    make_plan(capsys)
    config('[orca]\nagent = "claude"\n')
    assert call(capsys, "instructions", "p", code=2)["code"] == "invalid_settings"
    config('[orca]\nmodel = "claude-sonnet-5-5"\n')
    assert call(capsys, "instructions", "p")["plan_id"] == "p"
