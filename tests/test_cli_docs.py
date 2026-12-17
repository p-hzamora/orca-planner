"""The new CLI surface is documented: `docs/cli-changes.md` and the guides (AC6, D1 to D3).

`docs/cli-changes.md` lists every new command, flag, JSON key, outcome and error code of
`plan_id`, `plan list`, `plan delete` and `task edit`, one table row each, and is linked from
`docs/rename-map.md`. README, cheatsheet, walkthrough, skills and skill guides mention the
commands. Rows of `docs/rename-map.md` are not counted: they already hold old-name rows.
"""

import re
from pathlib import Path

import pytest
from test_no_program_word import readme_old_name_section
from test_rename_map import documented

ROOT = Path(__file__).parents[1]
CHANGES = ROOT / "docs" / "cli-changes.md"
RENAME_MAP = ROOT / "docs" / "rename-map.md"

COMMANDS = ["plan list", "plan delete", "task edit"]
FLAGS = ["--force", "--yes", "--request", "--workflow", "--param"]
JSON_KEYS = ["plan_id", "open", "hitl", "task_count", "finished_count", "evidence_files", "outcome"]
OUTCOMES = ["unchanged"]
ERROR_CODES = [
    "plan_unfinished", "plan_finished", "plan_bound", "plan_step_active", "task_started",
    "plan_sealed", "confirmation_required", "unknown_plan", "invalid_plan", "task_in_plan",
]  # fmt: skip
NEW_NAMES = [*COMMANDS, *FLAGS, *JSON_KEYS, *OUTCOMES, *ERROR_CODES]

DOC_FILES = ["README.md", "docs/cheatsheet.md", "docs/walkthrough.md"]
DOC_TREES = ["skills", "skill_guides"]
MENTIONED = [*COMMANDS, "plan_id"]


def table_rows(path: Path) -> list[list[str]]:
    """Table rows as lists of cells, backticks removed."""
    assert path.is_file(), f"{path.relative_to(ROOT)} does not exist"
    lines = [ln for ln in path.read_text().splitlines() if ln.lstrip().startswith("|")]
    return [[c.strip().replace("`", "") for c in ln.strip().strip("|").split("|")] for ln in lines]


def current_text(document: str) -> str:
    """The document without the README "old name, new name" section, which names these
    commands only as the old names of `task list` and `task delete`."""
    lines = (ROOT / document).read_text().splitlines()
    exempt = readme_old_name_section(lines) if document == "README.md" else set()
    return "\n".join(line for n, line in enumerate(lines) if n not in exempt)


def names_in(cell: str, name: str) -> bool:
    """The cell is the name. Commands may carry arguments (`task edit TASK_ID`) and flags a
    value (`--workflow W[@V]`); every other name must be the whole cell."""
    if cell == name:
        return True
    if name in COMMANDS:
        return cell.startswith(f"{name} ")
    return name.startswith("--") and cell.split(" ")[0] == name


@pytest.mark.parametrize("name", NEW_NAMES)
def test_cli_changes_has_exactly_one_row_per_new_name(name: str) -> None:
    """Kind: new. D1. One row of `docs/cli-changes.md` has a cell that is the name."""
    rows = [cells for cells in table_rows(CHANGES) if any(names_in(c, name) for c in cells)]
    assert len(rows) == 1, f"{name}: {len(rows)} rows"


def test_rename_map_links_cli_changes() -> None:
    """Kind: new. D1. The rename map points readers at `docs/cli-changes.md`."""
    assert re.search(r"\]\((\./)?cli-changes\.md(#[^)]*)?\)", RENAME_MAP.read_text())


@pytest.mark.parametrize("name", MENTIONED)
@pytest.mark.parametrize("document", DOC_FILES)
def test_user_docs_mention_the_new_commands(document: str, name: str) -> None:
    """Kind: new. D2. README (outside its old-name section), cheatsheet and walkthrough name
    each command and `plan_id`."""
    assert name in current_text(document)


@pytest.mark.parametrize("name", MENTIONED)
@pytest.mark.parametrize("tree", DOC_TREES)
def test_skills_and_guides_mention_the_new_commands(tree: str, name: str) -> None:
    """Kind: new. D2. At least one file of `skills/` and of `skill_guides/` names each one."""
    texts = [p.read_text() for p in (ROOT / tree).rglob("*.md")]
    assert any(name in text for text in texts)


@pytest.mark.parametrize(
    ("old", "new"), [("plan list", "task list"), ("plan delete", "task delete")]
)
def test_old_name_rows_stay_in_the_rename_map(old: str, new: str) -> None:
    """Kind: guard. D3. `plan list` and `plan delete` keep their old-name rows: the commands
    were once something else, and the map still says what they became."""
    assert documented(old, new)
