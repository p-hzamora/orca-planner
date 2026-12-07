"""Agent guides shipped in `skill_guides/`: `<guide>.md` plus `<guide>/references/<name>.md`."""

from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path

GUIDES_FOLDER = "skill_guides"
# Source checkout (editable install): <root>/src/orca_planner/interfaces/cli/skill_guides.py
SOURCE_ROOT = Path(__file__).resolve().parents[4] / GUIDES_FOLDER
SUFFIX = ".md"
REFERENCES = "references"


def _root() -> Traversable | Path:
    packaged = files("orca_planner").joinpath(GUIDES_FOLDER)  # hatch force-include in the wheel
    return packaged if packaged.is_dir() else SOURCE_ROOT


def _markdown(folder: Traversable | Path) -> dict[str, str]:
    if not folder.is_dir():
        return {}
    return {
        item.name.removesuffix(SUFFIX): item.read_text(encoding="utf-8")
        for item in folder.iterdir()
        if item.is_file() and item.name.endswith(SUFFIX)
    }


def guides() -> dict[str, str]:
    """Guide name to Markdown."""
    return _markdown(_root())


def references(guide: str) -> dict[str, str]:
    """Reference name to Markdown for one guide."""
    return _markdown(_root().joinpath(guide, REFERENCES))


def title(content: str) -> str:
    """Text of the first Markdown heading, or "" when there is none."""
    return next((ln.lstrip("# ").strip() for ln in content.splitlines() if ln.startswith("#")), "")
