"""Docs, skills and examples use the new vocabulary (AC3, AC12, AC13).

Heuristic, not a review: it finds old command spellings that survive outside the rename map
and the README "old name, new name" section. `docs/design/**` is history and is skipped.
"""

import re
from pathlib import Path

import pytest
from test_no_program_word import readme_old_name_section, tracked

ROOT = Path(__file__).parents[1]
OLD_COMMAND = re.compile(
    r"\b(task (put|split|claim|complete|fail|retry|brief)|plan (list|events|delete|seal)"
    r"|step (create|edit|delete|prune|latest|validate))\b"
)
ROOTS = ("README.md", "PLAN.md", "docs/", "skill_guides/", "skills/", "examples/")
SKIPPED = ("docs/design/", "docs/rename-map.md", "docs/adr/")


def scanned() -> list[str]:
    return [
        name
        for name in tracked()
        if name.startswith(ROOTS)
        and not name.startswith(SKIPPED)
        and name.endswith((".md", ".sh", ".yaml", ".yml"))
    ]


def test_no_document_uses_an_old_command_name() -> None:
    """Kind: new. AC3. `task claim`, `plan seal`, `step create`... survive nowhere outside the map."""
    found: list[str] = []
    for name in scanned():
        lines = (ROOT / name).read_text().splitlines()
        exempt = readme_old_name_section(lines) if name == "README.md" else set()
        found += [
            f"{name}:{n + 1}: {m.group(0)}"
            for n, line in enumerate(lines)
            if n not in exempt
            if (m := OLD_COMMAND.search(line))
        ]
    assert found == []


def test_readme_has_a_short_old_name_new_name_note() -> None:
    """Kind: new. AC13. The note maps the three levels and the main commands."""
    text = (ROOT / "README.md").read_text()
    lines = text.splitlines()
    section = "\n".join(lines[i] for i in sorted(readme_old_name_section(lines)))
    assert re.search(r"old name", section, re.IGNORECASE)
    assert re.search(r"new name", section, re.IGNORECASE)
    for old, new in (("program", "plan"), ("plan", "task"), ("task", "step")):
        assert re.search(rf"`{old}`.*`{new}`", section), (old, new)
    assert "docs/rename-map.md" in section


def test_orca_guide_carries_the_v2_preamble_marker() -> None:
    """Kind: new. AC12. The Orca skill guide quotes `coordinator_prompt@2`, not `@1`."""
    guide = (ROOT / "skill_guides/orca-planner/references/orca.md").read_text()
    assert "=== ORCA-PLANNER COORDINATOR (coordinator_prompt@2) ===" in guide
    assert "coordinator_prompt@1" not in guide


@pytest.mark.parametrize("name", ["skill_guides/orca-planner/references/plans.md",
                                  "skill_guides/orca-planner/references/tasks.md"])  # fmt: skip
def test_reference_guides_describe_the_new_levels(name: str) -> None:
    """Kind: new. AC3. `plans.md` explains plans (with links); `tasks.md` explains tasks."""
    text = (ROOT / name).read_text().lower()
    if name.endswith("plans.md"):
        assert "links:" in text and "after-task" in text
    else:
        assert "step claim" in text


def test_no_reference_guide_is_named_after_programs() -> None:
    """Kind: new. AC2. `references/programs.md` is gone (its content lives in `plans.md`)."""
    assert not (ROOT / "skill_guides/orca-planner/references/programs.md").exists()
