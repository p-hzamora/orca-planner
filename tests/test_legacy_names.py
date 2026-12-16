"""Old command names fail with a typed error naming the replacement (D8, AC9, contract 2.7).

Old names appear here on purpose: this file is on the `program` grep allowlist (Q-004).
"""

import importlib
import json
from pathlib import Path

import pytest
from rename_support import bare as bare  # noqa: F401  (fixture)

from orca_planner.interfaces.cli.app import run

MODULE = "orca_planner.interfaces.cli.legacy_names"

# (old argv, replacement named in the message)
OLD_COMMANDS: list[tuple[list[str], str]] = [
    (["program", "compile", "f.yaml"], "plan compile"),
    (["program", "show", "svc"], "plan show"),
    (["program", "create", "svc", "--no-hitl"], "plan create"),
    (["program", "bind", "svc", "--workspace", "w"], "plan bind"),
    (["program", "add", "svc", "api", "r.md"], "task create"),
    (["program", "delete", "svc"], "plan --help"),
    (["plan", "list"], "task list"),
    (["plan", "events", "csv"], "task events"),
    (["plan", "delete", "csv"], "task delete"),
    (["plan", "seal", "csv"], "task seal"),
    (["task", "put", "csv", "f.json"], "step put"),
    (["task", "split", "csv", "k", "f.json", "--reason", "r"], "step split"),
    (["task", "brief", "csv", "k"], "step brief"),
    (["task", "claim", "csv", "k", "a-1", "--worker", "w"], "step claim"),
    (["task", "complete", "csv", "k", "a-1"], "step complete"),
    (["task", "fail", "csv", "k", "a-1", "why"], "step fail"),
    (["task", "retry", "csv", "k", "a-1"], "step retry"),
    (["step", "create", "x", "--from", "f.yaml"], "step-definition create"),
    (["step", "edit", "x@1"], "step-definition edit"),
    (["step", "delete", "x@1"], "step-definition delete"),
    (["step", "prune", "x"], "step-definition prune"),
    (["step", "latest", "x"], "step-definition latest"),
    (["step", "show", "x@1"], "step-definition show"),
    (["step", "list"], "step-definition list"),
    (["step", "validate", "x@1"], "step-definition validate"),
    (["step", "brief", "x@1"], "step-definition brief"),
    (["orca", "start", "--program", "svc"], "orca start PLAN_ID"),
    (["instructions", "--program", "svc"], "instructions PLAN_ID"),
]

UNCHANGED: list[list[str]] = [
    ["plan", "compile", "f.yaml"],
    ["plan", "show", "svc"],
    ["plan", "create", "svc"],
    ["plan", "bind", "svc", "--workspace", "w"],
    ["task", "create", "t", "r.md", "--plan", "p"],
    ["task", "show", "t"],
    ["step", "claim", "t", "s", "a-1", "--worker", "w"],
    ["step", "brief", "t", "s"],
    ["step-definition", "list"],
    ["orca", "start", "svc"],
    ["instructions", "svc"],
]

OLD_IDS = [" ".join(argv[:2]) for argv, _ in OLD_COMMANDS]


@pytest.mark.parametrize(("argv", "replacement"), OLD_COMMANDS, ids=OLD_IDS)
def test_old_name_exits_2_with_renamed_name_and_writes_nothing(
    bare: Path, capsys: pytest.CaptureFixture[str], argv: list[str], replacement: str
) -> None:
    """Kind: new. D8, AC9. Exit 2, code `renamed_name`, message names the replacement."""
    status = run([*argv, "--json"])
    error = json.loads(capsys.readouterr().out)["error"]
    assert status == 2
    assert error["code"] == "renamed_name"
    assert replacement in error["message"] or replacement in " ".join(error["next_steps"])
    assert set(error["metadata"]) == {"old", "new"}
    assert not Path(".orca-planner").exists()


def test_message_has_the_frozen_wording(bare: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. Contract 2.7. Message, metadata and next step of `RenamedName`."""
    assert run(["task", "claim", "csv", "k", "a-1", "--json"]) == 2
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["message"] == "'orca-planner task claim' was renamed to 'orca-planner step claim'."
    assert error["metadata"] == {"old": "task claim", "new": "step claim"}
    assert error["next_steps"] == ["Run 'orca-planner step claim --help'."]


def test_global_options_with_values_do_not_hide_the_old_name(
    bare: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Kind: new. Contract 2.7. `check_legacy` skips `--store X` and friends."""
    argv = ["--store", "s.db", "--backend", "sqlite", "program", "show", "svc", "--json"]
    assert run(argv) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "renamed_name"


@pytest.mark.parametrize("argv", UNCHANGED, ids=lambda v: " ".join(v))
def test_check_legacy_ignores_current_names(argv: list[str]) -> None:
    """Kind: new. Contract 2.7. Current commands never raise, even those whose meaning changed."""
    importlib.import_module(MODULE).check_legacy(argv)


@pytest.mark.parametrize(("argv", "replacement"), OLD_COMMANDS, ids=OLD_IDS)
def test_check_legacy_raises_renamed_name_with_old_and_new(
    argv: list[str], replacement: str
) -> None:
    """Kind: new. Contract 2.7. The pure function raises `RenamedName` carrying old and new."""
    module = importlib.import_module(MODULE)
    with pytest.raises(module.RenamedName) as caught:
        module.check_legacy(argv)
    assert caught.value.__error_code__ == "renamed_name"
    assert replacement.split(" --help")[0].split(" PLAN_ID")[0] in caught.value.metadata["new"]


def test_the_tables_cover_every_documented_old_command() -> None:
    """Kind: new. Contract 2.7. `LEGACY_COMMANDS` holds one entry per old command and option."""
    module = importlib.import_module(MODULE)
    groups = {group for group, _ in module.LEGACY_COMMANDS}
    assert {"program", "plan", "task", "step"} <= groups
    assert ("orca", "start") in module.LEGACY_OPTIONS
