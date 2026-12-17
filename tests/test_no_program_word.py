"""No tracked file uses the old top-level name outside a pinned allowlist (AC2, D11, Q-004).

The allowlist is exact: adding a file means editing this test, which is itself on it.
The README may use the word only inside its "old name, new name" section.
"""

import re
import subprocess
from pathlib import Path

import pytest

from orca_planner.interfaces.cli.app import run

ROOT = Path(__file__).parents[1]
WORD = re.compile(r"\bprograms?\b", re.IGNORECASE)
ALLOWED = {
    "docs/adr/0001-plan-task-step-naming.md",
    "CONTEXT.md",
    "docs/rename-map.md",
    "docs/design/rename-cli/contract.md",
    "src/orca_planner/interfaces/cli/legacy_names.py",
    "tests/test_legacy_names.py",
    "tests/test_no_program_word.py",
    "uv.lock",
    # `program` is the VS Code launch key, not the old name.
    ".vscode/launch.json",
    # Tests that assert the old name is gone (a removed option, key, table or word) must name it.
    "tests/test_coordinator_prompt_v2.py",
    "tests/test_docs_vocabulary.py",
    "tests/test_orca_start.py",
    "tests/test_orca_start_plan.py",
    "tests/test_plan_commands_help.py",
    "tests/test_task_edit_help.py",
    "tests/test_plan_compile_links.py",
    "tests/test_plan_readiness.py",
    "tests/test_rename_map.py",
    "tests/test_store_layout.py",
}
SKIPPED_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".lock"}

GROUPS = ["plan", "task", "step", "step-definition", "decision", "diagram", "orca", "workflow",
          "import", "skills"]  # fmt: skip
COMMANDS = {
    "plan": ["compile", "show", "create", "bind"],
    "task": ["create", "show", "list", "events", "delete", "seal"],
    "step": ["put", "split", "brief", "claim", "complete", "fail", "retry"],
    "step-definition": [
        "create",
        "edit",
        "delete",
        "prune",
        "latest",
        "show",
        "list",
        "validate",
        "brief",
    ],  # fmt: skip
    "decision": ["resolve", "brief"],
    "diagram": ["validate", "compile"],
    "orca": ["dispatch", "start", "reconcile"],
}


def tracked() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    return [line for line in out.splitlines() if (ROOT / line).is_file()]


def readme_old_name_section(lines: list[str]) -> set[int]:
    """Indexes of README lines inside the section whose heading mentions "old name"."""
    inside: set[int] = set()
    level = 0
    active = False
    for index, line in enumerate(lines):
        heading = re.match(r"(#+)\s", line)
        if heading:
            if active and len(heading.group(1)) <= level:
                active = False
            if not active and re.search(r"old name", line, re.IGNORECASE):
                active, level = True, len(heading.group(1))
        if active:
            inside.add(index)
    return inside


def offenders() -> list[str]:
    found: list[str] = []
    for name in tracked():
        path = ROOT / name
        if name in ALLOWED or path.suffix in SKIPPED_SUFFIXES or "tests/fixtures/" in name:
            continue
        try:
            lines = path.read_text().splitlines()
        except UnicodeDecodeError:
            continue
        exempt = readme_old_name_section(lines) if name == "README.md" else set()
        found += [
            f"{name}:{n + 1}"
            for n, line in enumerate(lines)
            if n not in exempt and WORD.search(line)
        ]
    return found


def test_no_tracked_file_mentions_program_outside_the_allowlist() -> None:
    """Kind: new. AC2, D11. Offending `path:line` list is empty."""
    assert offenders() == []


def test_no_tracked_path_is_named_after_program() -> None:
    """Kind: new. AC2, D11. File and folder names carry no `program` either."""
    bad = [
        n
        for n in tracked()
        if n not in ALLOWED and WORD.search(n.replace("_", " ").replace("-", " ").replace("/", " "))
    ]
    assert bad == []


def test_the_allowlist_files_exist() -> None:
    """Kind: new. Q-004. The pinned allowlist names real files, so it cannot drift silently."""
    missing = [n for n in sorted(ALLOWED - {"uv.lock"}) if not (ROOT / n).is_file()]
    assert missing == []


def test_readme_has_an_old_name_section() -> None:
    """Kind: new. AC13. The README keeps the old-name table that the grep exempts."""
    lines = (ROOT / "README.md").read_text().splitlines()
    assert readme_old_name_section(lines)


def help_pages() -> list[list[str]]:
    return [["--help"], *([g, "--help"] for g in GROUPS),
            *([g, c, "--help"] for g, cs in COMMANDS.items() for c in cs)]  # fmt: skip


def test_help_text_never_says_program(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. AC2, AC3, D11. Every help page of the new tree exists and has no `program`."""
    bad: list[str] = []
    for argv in help_pages():
        status = run(argv)
        captured = capsys.readouterr()
        if status != 0 or WORD.search(captured.out + captured.err):
            bad.append(" ".join(argv))
    assert bad == []
