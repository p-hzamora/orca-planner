"""`docs/rename-map.md`: one row per old and new name (AC8, AC13).

Rows are Markdown table lines. A pair is documented when a row has a cell equal to the old
name and a later cell equal to the new name (backticks ignored; for paths a cell may end
with the name, as in `<store>/plans/<id>/plan.json`).
"""

import importlib
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
MAP = ROOT / "docs" / "rename-map.md"

COMMANDS = [
    ("program compile", "plan compile"), ("program show", "plan show"),
    ("program create", "plan create"), ("program bind", "plan bind"),
    ("program add", "task create --plan PLAN_ID"), ("plan list", "task list"),
    ("plan events", "task events"), ("plan delete", "task delete"), ("plan seal", "task seal"),
    ("task put", "step put"), ("task split", "step split"), ("task brief", "step brief"),
    ("task claim", "step claim"), ("task complete", "step complete"),
    ("task fail", "step fail"), ("task retry", "step retry"),
    ("step create", "step-definition create"), ("step edit", "step-definition edit"),
    ("step delete", "step-definition delete"), ("step prune", "step-definition prune"),
    ("step latest", "step-definition latest"), ("step show", "step-definition show"),
    ("step list", "step-definition list"), ("step validate", "step-definition validate"),
]  # fmt: skip
FLAGS = [
    ("orca start --program", "orca start PLAN_ID"),
    ("instructions --program", "instructions PLAN_ID"),
]
JSON_KEYS = [
    ("tasks", "steps"), ("plans", "tasks"), ("definition", "spec"), ("step", "step_definition"),
    ("task", "step"), ("plan_id", "task_id"), ("program_id", "plan_id"), ("producer", "from_task"),
    ("consumer", "to_task"), ("output", "outputs"), ("subject", "plan_id"),
]  # fmt: skip
STORE_PATHS = [
    ("programs/<id>/program.json", "plans/<id>/plan.json"),
    ("plans/<id>/plan.json", "tasks/<id>/task.json"),
    ("plans/<id>/events.jsonl", "tasks/<id>/events.jsonl"),
    ("plans/<plan>/evidence/<task>/<assignment>/", "tasks/<task>/evidence/<step>/<assignment>/"),
    ("program-<id>.json", "plan-<id>.json"),
]  # fmt: skip
WORKSPACES = [("program-<id>", "plan-<id>")]
FILE_KEYS = [("diagram:", "links:")]
ERROR_CODES = [
    ("plan_exists", "task_exists"), ("unknown_plan", "unknown_task"),
    ("program_exists", "plan_exists"), ("unknown_program", "unknown_plan"),
    ("invalid_program", "invalid_plan"), ("invalid_plan", "invalid_record"),
    ("program_sealed", "plan_sealed"), ("program_bound", "plan_bound"),
    ("plan_unfinished", "task_unfinished"), ("plan_in_program", "task_in_plan"),
    ("incomplete_step", "incomplete_step_definition"),
]  # fmt: skip
SAME_NAME = [
    "plan show", "plan create", "plan list", "plan delete", "instructions PLAN_ID", "step brief",
]  # fmt: skip


def rows() -> list[list[str]]:
    """Table rows of the map as lists of cells, backticks removed."""
    assert MAP.is_file(), "docs/rename-map.md does not exist"
    table = [ln for ln in MAP.read_text().splitlines() if ln.lstrip().startswith("|")]
    return [[c.strip().replace("`", "") for c in ln.strip().strip("|").split("|")] for ln in table]


def _matches(cell: str, token: str) -> bool:
    return cell == token or ("/" in token and cell.endswith(token))


def documented(old: str, new: str) -> bool:
    for cells in rows():
        firsts = [i for i, c in enumerate(cells) if _matches(c, old)]
        if any(_matches(c, new) for i in firsts[:1] for c in cells[i + 1 :]):
            return True
    return False


def test_the_map_exists_and_has_a_table() -> None:
    """Kind: new. AC8. The file exists with a header row and separator."""
    assert len(rows()) > 10


@pytest.mark.parametrize("pair", COMMANDS, ids=[o for o, _ in COMMANDS])
def test_every_old_command_has_its_replacement_row(pair: tuple[str, str]) -> None:
    """Kind: new. AC8. command: one row per old command."""
    assert documented(*pair)


@pytest.mark.parametrize("pair", FLAGS, ids=[o for o, _ in FLAGS])
def test_dropped_flags_have_a_row(pair: tuple[str, str]) -> None:
    """Kind: new. AC8. flag: `--program` is documented with its replacement."""
    assert documented(*pair)


@pytest.mark.parametrize("pair", JSON_KEYS, ids=[f"{o}->{n}" for o, n in JSON_KEYS])
def test_every_renamed_json_key_has_a_row(pair: tuple[str, str]) -> None:
    """Kind: new. AC8. JSON key rows from contract 1.G."""
    assert documented(*pair)


@pytest.mark.parametrize("pair", STORE_PATHS, ids=[o for o, _ in STORE_PATHS])
def test_every_store_path_has_a_row(pair: tuple[str, str]) -> None:
    """Kind: new. AC8, AC10. Store path rows from contract 1.H."""
    assert documented(*pair)


@pytest.mark.parametrize("pair", WORKSPACES + FILE_KEYS, ids=["workspace-name", "diagram-key"])
def test_workspace_name_and_plan_file_key_have_rows(pair: tuple[str, str]) -> None:
    """Kind: new. AC8. workspace name `program-<id>` and file key `diagram:` -> `links:`."""
    assert documented(*pair)


@pytest.mark.parametrize("pair", ERROR_CODES, ids=[f"{o}->{n}" for o, n in ERROR_CODES])
def test_every_error_code_has_a_row(pair: tuple[str, str]) -> None:
    """Kind: new. AC8 (contract 6). Reused codes are listed as old/new rows."""
    assert documented(*pair)


@pytest.mark.parametrize("name", SAME_NAME)
def test_same_name_new_meaning_rows_exist(name: str) -> None:
    """Kind: new. Contract 2.7. Undetectable old names are listed as "same name, new meaning"."""
    lowered = [" | ".join(cells).lower() for cells in rows()]
    assert any("same name, new meaning" in row and name.lower() in row for row in lowered)


def test_every_legacy_name_table_entry_is_in_the_map() -> None:
    """Kind: new. AC8, AC9. The rename map and `legacy_names.LEGACY_COMMANDS` agree."""
    module = importlib.import_module("orca_planner.interfaces.cli.legacy_names")
    for (group, command), new in module.LEGACY_COMMANDS.items():
        old = f"{group} {command}" if command else group
        assert any(_matches(c, old) for cells in rows() for c in cells), old
        assert any(new in " ".join(cells) for cells in rows()), new
