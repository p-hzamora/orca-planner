"""The reader brief (`ReaderBrief`, `build`): pure domain text for the Orca worker.

Design D2, contract@2 section 1. The brief has no dry_run parameter: the worker always validates
with --dry-run and the parent saves. The module location is not frozen by the contract, so it is
looked up among the domain locations that can hold it; a missing one fails each test.
"""

import importlib
import inspect
from collections.abc import Callable
from dataclasses import FrozenInstanceError
from types import ModuleType

import pytest

DOMAIN = "orca_planner.bounded_context.workflow.domain"
CANDIDATES = (f"{DOMAIN}.services.reader_brief", f"{DOMAIN}.value_objects.reader_brief")
FROZEN_PHRASES = (
    "open the image",
    "extract the nodes",
    "task, decision, approval or terminal",
    "extract the edges and the branch labels",
    "write the mermaid flowchart to",
    "orca-planner import --diagram",
    "--dry-run",
    "report back through worker_done",
)
PATHS = {
    "image_path": "/tmp/orca-planner-read-abc/image.png",
    "mermaid_path": "/tmp/orca-planner-read-abc/diagram.mmd",
    "done_path": "/tmp/orca-planner-read-abc/done.txt",
    "failed_path": "/tmp/orca-planner-read-abc/failed.txt",
}


def load_brief() -> ModuleType:
    for path in CANDIDATES:
        try:
            module = importlib.import_module(path)
        except ModuleNotFoundError:
            continue
        if hasattr(module, "build"):
            return module
    pytest.fail(f"behaviour missing: reader brief not implemented (tried {CANDIDATES})")


def build_text(workflow_id: str | None) -> str:
    return str(load_brief().build(workflow_id=workflow_id, **PATHS).text)


@pytest.mark.parametrize("phrase", FROZEN_PHRASES)
def test_d2_brief_contains_each_frozen_phrase(phrase: str) -> None:
    """[new] D2, AC6: every frozen instruction phrase is in the brief (case-insensitive)."""
    assert phrase in build_text("wf-x").casefold()


def test_d2_brief_names_all_four_paths() -> None:
    """[new] D2: image to open, Mermaid to write, done and failed marker files."""
    text = build_text("wf-x")

    for path in PATHS.values():
        assert path in text


def test_d2_brief_hands_off_with_diagram_and_the_workflow_id() -> None:
    """[new] D2, AC6: the hand-off command is `import --diagram <mermaid> --dry-run --id wf-x`."""
    text = build_text("wf-x")

    assert f"orca-planner import --diagram {PATHS['mermaid_path']}" in text
    assert "--id wf-x" in text
    assert "--dry-run" in text


def test_d2_brief_without_a_workflow_id_has_no_id_flag_but_still_dry_runs() -> None:
    """[new] D2: `--id` appears only when a workflow id is given; the worker never saves."""
    text = build_text(None)

    assert "--id" not in text
    assert "--dry-run" in text


def test_d2_brief_closes_with_the_worker_done_report() -> None:
    """[new] D2: the brief ends by telling the worker to report through worker_done."""
    assert build_text("wf-x").rstrip().casefold().endswith("report back through worker_done.")


def test_d2_brief_is_deterministic_and_immutable() -> None:
    """[new] D2: same inputs give an equal brief; the value object is frozen."""
    build: Callable[..., object] = load_brief().build
    first = build(workflow_id="wf-x", **PATHS)

    assert first == build(workflow_id="wf-x", **PATHS)
    with pytest.raises(FrozenInstanceError):
        first.text = "changed"  # type: ignore[attr-defined]


def test_d2_build_signature_has_no_dry_run_parameter() -> None:
    """[new] D2, D-005: build takes the four paths and the workflow id, nothing else."""
    parameters = list(inspect.signature(load_brief().build).parameters)

    assert parameters == ["image_path", "mermaid_path", "done_path", "failed_path", "workflow_id"]
