"""D12: the README, the import guide, the skill guide and `import --help` describe both readers."""

import re
from pathlib import Path

import pytest
from conftest import Cli

ROOT = Path(__file__).parents[1]
GUIDE_DIR = ROOT / "skill_guides/orca-planner"
PRIVACY = "Orca worker's Claude session"


def flat(*paths: Path) -> str:
    return re.sub(r"\s+", " ", " ".join(p.read_text() for p in paths))


def targets() -> dict[str, str]:
    return {
        "README.md": flat(ROOT / "README.md"),
        "docs/import-from-image.md": flat(ROOT / "docs/import-from-image.md"),
        "skill_guides": flat(*sorted(GUIDE_DIR.rglob("*.md"))),
    }


@pytest.mark.parametrize("name", ["README.md", "docs/import-from-image.md", "skill_guides"])
def test_d12_docs_describe_both_readers_and_the_privacy_note(name: str) -> None:
    """[new] D12, AC11: worker reader, API reader and the subscription privacy sentence."""
    text = targets()[name]

    assert "worker reader" in text.lower(), name
    assert "API reader" in text, name
    assert PRIVACY in text, name


def test_d12_import_guide_documents_the_reader_setting() -> None:
    """[new] D12: docs/import-from-image.md names the `[vision] reader` setting and the new flags."""
    text = targets()["docs/import-from-image.md"]

    assert "[vision] reader" in text
    for option in ("--no-wait", "--result", "--placement", "--timeout"):
        assert option in text


def test_d12_import_help_says_the_image_goes_to_the_orca_worker(cli: Cli, cli_env: Path) -> None:
    """[new] D12: `import --help` no longer says the image always goes to the vision provider."""
    out = re.sub(r"\s+", " ", cli.text("import", "--help"))

    assert "Orca worker" in out
    assert "subscription" in out
    for option in ("--model", "--placement", "--timeout", "--no-wait", "--result"):
        assert option in out
