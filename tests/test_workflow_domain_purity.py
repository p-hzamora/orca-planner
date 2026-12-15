"""The workflow context keeps I/O out of its domain and application layers (AST checks). D11.

Contract@2 section 8: domain must not import tempfile/subprocess/asyncio/shutil/os; application
must not import tempfile/subprocess/shutil; no literal Orca argv in the context.
"""

import ast
import re
from pathlib import Path

import pytest

CONTEXT = Path(__file__).parents[1] / "src/orca_planner/bounded_context/workflow"
SHARED = "orca_planner.shared.orca"
DOMAIN_FORBIDDEN = {"tempfile", "subprocess", "asyncio", "shutil", "os"}
APPLICATION_FORBIDDEN = {"tempfile", "subprocess", "shutil"}
ARGV_TOKENS = {"orca", "--worktree", "--agent", "--model", "worker-start", "--task-title"}


def imported(path: Path) -> set[str]:
    """Top-level module names imported by a file."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def sources(layer: str) -> list[Path]:
    return sorted((CONTEXT / layer).rglob("*.py"))


@pytest.mark.parametrize(
    ("layer", "forbidden"),
    [("domain", DOMAIN_FORBIDDEN), ("application", APPLICATION_FORBIDDEN)],
)
def test_d11_existing_layers_stay_free_of_io_imports(layer: str, forbidden: set[str]) -> None:
    """[guard] D11: no file of the layer imports a forbidden I/O module."""
    offenders = {p.name: imported(p) & forbidden for p in sources(layer) if imported(p) & forbidden}

    assert offenders == {}


@pytest.mark.parametrize(
    ("relative", "forbidden"),
    [
        ("domain/services/reader_selection.py", DOMAIN_FORBIDDEN),
        ("domain/value_objects/read_handle.py", DOMAIN_FORBIDDEN),
        ("domain/value_objects/reader_placement.py", DOMAIN_FORBIDDEN),
        ("application/handlers/image_read_handlers.py", APPLICATION_FORBIDDEN),
        ("application/ports/i_reader_workers.py", APPLICATION_FORBIDDEN),
    ],
)
def test_d11_reader_modules_exist_and_are_free_of_io_imports(
    relative: str, forbidden: set[str]
) -> None:
    """[new] D11: the reader modules of the contract exist and import no forbidden I/O module."""
    path = CONTEXT / relative

    assert path.is_file(), f"behaviour missing: {relative} not implemented"
    assert imported(path) & forbidden == set()


def test_d11_no_literal_orca_argv_in_the_workflow_context() -> None:
    """[guard] D11, AC8: the context holds no Orca argv token; it lives once in shared/orca."""
    hits = [
        f"{path.name}: {node.value}"
        for path in sorted(CONTEXT.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value in ARGV_TOKENS
    ]

    assert hits == []


def test_d11_reader_adapter_uses_the_shared_orca_kernel() -> None:
    """[new] D11, AC8: OrcaReaderWorkerAdapter reaches Orca only through shared.orca."""
    adapters = [
        p
        for p in sources("infrastructure")
        if re.search(r"^class OrcaReaderWorkerAdapter\b", p.read_text(), re.M)
    ]

    assert adapters, "behaviour missing: OrcaReaderWorkerAdapter not implemented"
    source = adapters[0].read_text()
    assert SHARED in source
    assert "subprocess" not in imported(adapters[0])
