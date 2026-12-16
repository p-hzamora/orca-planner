"""AC11: the operator docs and the skill guide describe `orca start` (and the placement setting)."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
GUIDE = ROOT / "skill_guides/orca-planner/references/orca.md"
MARKER = "=== ORCA-PLANNER COORDINATOR (coordinator_prompt@2) ==="


def flat(path: Path) -> str:
    return re.sub(r"\s+", " ", path.read_text())


def test_orca_guide_says_tackle_plan_means_orca_start_then_stop() -> None:
    """Kind: new. AC11. The guide tells an agent what "tackle plan X" means."""
    text = flat(GUIDE)
    assert "tackle plan" in text.lower()
    assert "orca-planner orca start" in text
    assert re.search(r"orca start.{0,200}\bstop\b", text, re.I)


def test_orca_guide_tells_a_coordinator_agent_to_follow_the_loop() -> None:
    """Kind: new. AC11. An agent whose prompt has the coordinator preamble follows the loop."""
    text = flat(GUIDE)
    assert MARKER in text
    assert re.search(r"coordinator preamble|coordinator prompt", text, re.I)
    assert "--placement top-level" in text  # the retry hint for pre-placement dispatches


def test_readme_and_cheatsheet_document_the_command_and_the_settings() -> None:
    """Kind: new. AC11. README.md and docs/cheatsheet.md name `orca start` and the new keys."""
    for path in (ROOT / "README.md", ROOT / "docs/cheatsheet.md"):
        text = path.read_text()
        assert "orca start" in text, path.name
        assert "placement" in text, path.name
        assert "coordinator_model" in text, path.name
