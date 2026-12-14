"""Domain contracts of the image import (contract@2, sections 2.3 and 2.8).

Imports sit inside the tests (through `_load`), so each test fails on its own with a clear
"behaviour missing" reason until the feature exists. Docstrings carry `Kind: new` plus the
design id (T-n, AC-x).
"""

import dataclasses
import importlib
import re
from types import ModuleType
from typing import Any

import pytest

DOMAIN = "orca_planner.bounded_context.workflow.domain"
ERRORS = "orca_planner.exceptions.workflow_errors"

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 16
GIF87 = b"GIF87a" + b"\x00" * 16
GIF89 = b"GIF89a" + b"\x00" * 16
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>'
SVG_PROLOGUE = (
    b"\xef\xbb\xbf"
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b"<!-- exported -->\n"
    b'<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">\n'
    b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
)


def _load(path: str) -> ModuleType:
    try:
        return importlib.import_module(path)
    except ModuleNotFoundError as error:
        pytest.fail(f"behaviour missing: {path} not implemented ({error})")


def image_module() -> ModuleType:
    return _load(f"{DOMAIN}.entities.diagram_image")


def extracted_module() -> ModuleType:
    return _load(f"{DOMAIN}.entities.extracted_diagram")


def service_module() -> ModuleType:
    return _load(f"{DOMAIN}.services.image_import")


def errors_module() -> ModuleType:
    return _load(ERRORS)


# --- T-8: DiagramImage detection ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "fmt", "media_type"),
    [
        (PNG, "png", "image/png"),
        (JPEG, "jpeg", "image/jpeg"),
        (WEBP, "webp", "image/webp"),
        (GIF87, "gif", "image/gif"),
        (GIF89, "gif", "image/gif"),
        (SVG, "svg", "image/svg+xml"),
        (SVG_PROLOGUE, "svg", "image/svg+xml"),
    ],
    ids=["png", "jpeg", "webp", "gif87a", "gif89a", "svg", "svg-with-prologue"],
)
def test_detect_reads_the_format_from_the_content(data: bytes, fmt: str, media_type: str) -> None:
    """Kind: new. T-8, AC-C4: PNG, JPEG, WEBP, GIF and SVG are recognised by magic bytes."""
    module = image_module()

    image = module.DiagramImage.detect("diagram", data)

    assert image.format == module.ImageFormat(fmt)
    assert image.media_type == media_type
    assert (image.name, image.data) == ("diagram", data)


@pytest.mark.parametrize(
    ("name", "data", "fmt"),
    [("chart.png", SVG, "svg"), ("chart.svg", PNG, "png"), ("chart.txt", JPEG, "jpeg")],
    ids=["svg-named-png", "png-named-svg", "jpeg-named-txt"],
)
def test_detect_ignores_the_file_extension(name: str, data: bytes, fmt: str) -> None:
    """Kind: new. T-8, FR-C3: the extension is never consulted."""
    module = image_module()

    assert module.DiagramImage.detect(name, data).format == module.ImageFormat(fmt)


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"", "empty"),
        (b"hello", "unrecognised"),
        (b"%PDF-1.7\n", "unrecognised"),
        (b"RIFF\x24\x00\x00\x00WAVEfmt ", "unrecognised"),
        (b"<html><body><svg></svg></body></html>", "unrecognised"),
        (b"GIF90a" + b"\x00" * 8, "unrecognised"),
        (b"\x89PNG", "unrecognised"),
    ],
    ids=["empty", "text", "pdf", "wav", "html-with-svg-inside", "gif-bad-version", "png-truncated"],
)
def test_detect_refuses_unsupported_content(data: bytes, reason: str) -> None:
    """Kind: new. T-8, AC-C4: other content raises UnsupportedImageFormat with a reason."""
    module = image_module()
    errors = errors_module()

    with pytest.raises(errors.UnsupportedImageFormat) as refused:
        module.DiagramImage.detect("notes.png", data)

    assert refused.value.metadata["reason"] == reason
    assert refused.value.metadata["name"] == "notes.png"
    assert set(refused.value.metadata["supported"]) == {"png", "jpeg", "webp", "gif", "svg"}


def test_diagram_image_is_a_value_object() -> None:
    """Kind: new. T-8, contract 2.3: equal by value and immutable."""
    module = image_module()
    first = module.DiagramImage.detect("a.png", PNG)

    assert first == module.DiagramImage.detect("a.png", PNG)
    assert first != module.DiagramImage.detect("b.png", PNG)
    with pytest.raises(dataclasses.FrozenInstanceError):
        first.name = "other"  # type: ignore[misc]


# --- T-10 helpers -------------------------------------------------------------------------------


def diagram(
    nodes: list[tuple[str, str, str]], edges: list[tuple[str, str, str | None]] | None = None
) -> Any:
    module = extracted_module()
    return module.ExtractedDiagram(
        nodes=tuple(module.ExtractedNode(i, label, module.ShapeKind(s)) for i, label, s in nodes),
        edges=tuple(module.ExtractedEdge(s, t, label) for s, t, label in edges or []),
    )


def draft(extracted: Any, workflow_id: str = "wf", source: str = "flow.png", **options: Any) -> Any:
    return service_module().draft_workflow(extracted, workflow_id, source, **options)


def codes(result: Any) -> list[str]:
    return [str(w.code) for w in result.warnings]


def diagram_lines(result: Any) -> list[str]:
    return [line.strip() for line in result.workflow.diagram.splitlines()]


def test_extracted_diagram_is_empty_when_only_terminals_remain() -> None:
    """Kind: new. T-10, contract 2.3: is_empty ignores terminal nodes."""
    assert diagram([]).is_empty
    assert diagram([("s", "Start", "terminal"), ("e", "End", "terminal")]).is_empty
    assert not diagram([("s", "Start", "terminal"), ("a", "Build", "task")]).is_empty


# --- T-10: the draft factory ----------------------------------------------------------------------


def test_draft_drops_terminals_and_their_edges_silently() -> None:
    """Kind: new. T-10, R1, AC-C6: terminals vanish without a warning."""
    extracted = diagram(
        [("s", "Start", "terminal"), ("a", "Build", "task"), ("b", "Ship", "task"),
         ("e", "End", "terminal")],
        [("s", "a", None), ("a", "b", None), ("b", "e", None)],
    )  # fmt: skip

    result = draft(extracted)

    assert result.workflow.diagram == "flowchart TD\n  build[Build]\n  ship[Ship]\n  build --> ship"
    assert [s.id for s in result.steps] == ["wf-build", "wf-ship"]
    assert result.warnings == ()


def test_draft_with_nothing_but_terminals_is_no_workflow_found() -> None:
    """Kind: new. T-10, contract 2.3: nothing left after dropping terminals raises."""
    errors = errors_module()
    extracted = diagram([("s", "Start", "terminal"), ("e", "End", "terminal")], [("s", "e", None)])

    with pytest.raises(errors.NoWorkflowFound):
        draft(extracted)


def test_draft_turns_an_unknown_shape_into_a_task_with_a_warning() -> None:
    """Kind: new. T-10, R2, AC-C10."""
    result = draft(diagram([("a", "Build", "task"), ("h", "Gate", "unknown")], [("a", "h", None)]))

    assert "  gate[Gate]" in result.workflow.diagram
    assert [(str(w.code), w.node) for w in result.warnings] == [("unknown_shape", "gate")]
    gate = next(s for s in result.steps if s.id == "wf-gate")
    assert str(gate.kind) == "task"


def test_draft_labels_an_unlabelled_decision_branch() -> None:
    """Kind: new. T-10, R4, AC-C6: a missing branch label becomes branch-N."""
    extracted = diagram(
        [("a", "Tests pass?", "decision"), ("b", "Ship", "task"), ("c", "Fix", "task")],
        [("a", "b", "yes"), ("a", "c", None)],
    )

    result = draft(extracted)

    assert re.search(r"^tests-pass -->\|branch-\d+\| fix$", "\n".join(diagram_lines(result)), re.M)
    assert "tests-pass -->|yes| ship" in diagram_lines(result)
    assert [(str(w.code), w.node) for w in result.warnings] == [("unlabelled_branch", "tests-pass")]


def test_draft_renames_a_branch_label_reused_for_another_target() -> None:
    """Kind: new. T-10, R4: the second 'yes' becomes 'yes-2' with a warning."""
    extracted = diagram(
        [("a", "Tests pass?", "decision"), ("b", "Ship", "task"), ("c", "Fix", "task")],
        [("a", "b", "yes"), ("a", "c", "yes")],
    )

    result = draft(extracted)

    assert "tests-pass -->|yes| ship" in diagram_lines(result)
    assert "tests-pass -->|yes-2| fix" in diagram_lines(result)
    assert codes(result) == ["duplicate_branch_label"]


def test_draft_drops_a_label_on_a_task_edge() -> None:
    """Kind: new. T-10, R3."""
    result = draft(diagram([("a", "Build", "task"), ("b", "Ship", "task")], [("a", "b", "maybe")]))

    assert "build --> ship" in diagram_lines(result)
    assert codes(result) == ["branch_label_dropped"]


def test_draft_keeps_approval_labels_and_drops_others() -> None:
    """Kind: new. T-10, R5: only approved or rejected may label an approval's edge."""
    extracted = diagram(
        [("a", "Sign off", "approval"), ("b", "Ship", "task"), ("c", "Fix", "task")],
        [("a", "b", "approved"), ("a", "c", "nope")],
    )

    result = draft(extracted)

    assert "sign-off((Sign off))" in diagram_lines(result)
    assert "sign-off -->|approved| ship" in diagram_lines(result)
    assert "sign-off --> fix" in diagram_lines(result)
    assert codes(result) == ["branch_label_dropped"]


def test_draft_demotes_a_decision_with_fewer_than_two_branches() -> None:
    """Kind: new. T-10, R6."""
    extracted = diagram(
        [("a", "Tests pass?", "decision"), ("b", "Ship", "task")], [("a", "b", "yes")]
    )

    result = draft(extracted)

    assert "tests-pass[Tests pass?]" in diagram_lines(result)
    assert codes(result) == ["decision_demoted"]
    assert str(next(s for s in result.steps if s.id == "wf-tests-pass").kind) == "task"


@pytest.mark.parametrize(
    "edge",
    [("a", "ghost", None), ("a", "a", None), ("a", "b", None), ("b", "a", None)],
    ids=["dangling", "self", "duplicate", "closes-cycle"],
)
def test_draft_drops_edges_that_would_make_the_workflow_invalid(
    edge: tuple[str, str, str | None],
) -> None:
    """Kind: new. T-10, R7: dangling, self, duplicate and cycle-closing edges are dropped."""
    extracted = diagram([("a", "Build", "task"), ("b", "Ship", "task")], [("a", "b", None), edge])

    result = draft(extracted)

    assert diagram_lines(result).count("build --> ship") == 1
    assert "ship --> build" not in diagram_lines(result)
    assert codes(result) == ["edge_dropped"]


def test_draft_falls_back_to_the_key_for_a_missing_label() -> None:
    """Kind: new. T-10, R8: an empty label is reported and replaced by the key.

    The key `n1` is sluggable, so it is kept; `node-N` is only for keys that cannot be slugged.
    """
    result = draft(diagram([("n1", "", "task"), ("n2", "Ship", "task")], [("n1", "n2", None)]))

    assert "label_missing" in codes(result)
    assert "n1[n1]" in diagram_lines(result)


def test_draft_reports_a_label_changed_by_cleaning() -> None:
    """Kind: new. T-10, R8: brackets are removed from labels and reported."""
    result = draft(
        diagram([("a", "Check [fast]  run", "task"), ("b", "Ship", "task")], [("a", "b", None)])
    )

    assert "check-fast-run[Check fast run]" in diagram_lines(result)
    assert "label_adjusted" in codes(result)


def test_draft_builds_steps_and_workflow_as_the_contract_says() -> None:
    """Kind: new. T-10, R9, R10, AC-C7, AC-C8: draft status, placeholder steps, canonical text."""
    extracted = diagram(
        [("1", "Build", "task"), ("2", "Tests pass?", "decision"), ("3", "Ship", "task"),
         ("4", "Fix", "task")],
        [("1", "2", None), ("2", "3", "yes"), ("2", "4", "no")],
    )  # fmt: skip

    result = draft(extracted, "release", "release.png")

    assert result.workflow.diagram == (
        "flowchart TD\n  build[Build]\n  tests-pass{Tests pass?}\n  ship[Ship]\n  fix[Fix]\n"
        "  build --> tests-pass\n  tests-pass -->|yes| ship\n  tests-pass -->|no| fix"
    )
    assert (result.workflow.id, result.workflow.version, str(result.workflow.status)) == (
        "release",
        1,
        "draft",
    )
    assert result.workflow.description == "Imported from release.png"
    assert [s.id for s in result.steps] == [
        "release-build",
        "release-tests-pass",
        "release-ship",
        "release-fix",
    ]
    assert [str(s.kind) for s in result.steps] == ["task", "decision", "task", "task"]
    assert [s.description for s in result.steps] == ["Build", "Tests pass?", "Ship", "Fix"]
    assert all(s.version == 1 and s.prompt == "" and not s.done_when for s in result.steps)
    assert all(not s.inputs and not s.outputs for s in result.steps)
    assert result.warnings == ()


@pytest.mark.parametrize(
    ("keep_ids", "key"),
    [(True, "qa-check"), (False, "run-qa")],
    ids=["keep-ids", "slug-from-label"],
)
def test_draft_keeps_valid_ids_only_when_asked(keep_ids: bool, key: str) -> None:
    """Kind: new. T-10, contract 2.3: keep_ids=True is for --diagram input."""
    extracted = diagram(
        [("qa-check", "Run QA", "task"), ("b", "Ship", "task")], [("qa-check", "b", None)]
    )

    result = draft(extracted, keep_ids=keep_ids)

    assert f"{key}[Run QA]" in diagram_lines(result)


def test_draft_slugs_keys_and_dedupes_repeated_labels() -> None:
    """Kind: new. T-10: two 'Build' nodes get build and build-2; keys stay lowercase and unique."""
    extracted = diagram(
        [("a", "Build", "task"), ("b", "Build", "task"), ("c", "Run Tests!", "task")],
        [("a", "b", None), ("b", "c", None)],
    )

    result = draft(extracted)

    assert [s.id for s in result.steps] == ["wf-build", "wf-build-2", "wf-run-tests"]


def test_draft_rejects_an_invalid_workflow_id() -> None:
    """Kind: new. Contract 2.3: a bad workflow id raises InvalidWorkflow."""
    extracted = diagram([("a", "Build", "task")])

    with pytest.raises(Exception) as refused:
        draft(extracted, "Bad_Id!")

    assert type(refused.value).__name__ == "InvalidWorkflow"


# --- helpers of the service ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Tests pass?", "tests-pass"),
        ("my_step", "my-step"),
    ],
    ids=["punctuation", "underscore"],
)
def test_slug_key_makes_a_lowercase_hyphenated_key(text: str, expected: str) -> None:
    """Kind: new. T-10, contract 2.3: [a-z][a-z0-9-]*, no underscore."""
    key = service_module().slug_key(text, ())

    assert key == expected


@pytest.mark.parametrize(
    ("taken", "expected"),
    [(set(), "build"), ({"build"}, "build-2"), ({"build", "build-2"}, "build-3")],
)
def test_slug_key_is_unique_among_taken_keys(taken: set[str], expected: str) -> None:
    """Kind: new. T-10: duplicates get -2, -3, ..."""
    assert service_module().slug_key("Build", taken) == expected


def test_slug_key_falls_back_to_a_node_key_when_nothing_is_left() -> None:
    """Kind: new. T-10: an unsluggable label becomes node-N."""
    assert re.fullmatch(r"node-\d+", service_module().slug_key("???", ()))


@pytest.mark.parametrize(
    ("text", "fallback", "expected"),
    [
        ("  Tests   pass? ", "x", "Tests pass?"),
        ("a[b]{c}(d)|e", "x", "abcde"),
        ("Fix (fast)", "x", "Fix fast"),
        ("   ", "fallback", "fallback"),
        ("[]{}", "fallback", "fallback"),
    ],
    ids=["whitespace", "brackets", "parentheses", "blank", "only-brackets"],
)
def test_clean_label_collapses_whitespace_and_removes_diagram_characters(
    text: str, fallback: str, expected: str
) -> None:
    """Kind: new. Contract 2.3: the character set matches the GUI's cleanLabel."""
    assert service_module().clean_label(text, fallback) == expected


def test_placeholder_step_id_joins_workflow_and_key_within_the_limit() -> None:
    """Kind: new. Contract 2.3: <workflow>-<key>, at most 64 characters, unique."""
    service = service_module()
    long_id = "w" * 60

    assert service.placeholder_step_id("release", "build", ()) == "release-build"
    long_step = service.placeholder_step_id(long_id, "build", ())
    assert len(long_step) <= 64 and re.fullmatch(r"[a-z][a-z0-9-]*", long_step)
    other = service.placeholder_step_id("release", "build", {"release-build"})
    assert other != "release-build"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Linear Flow.svg", "linear-flow"),
        ("123.svg", "imported-123"),
        ("", "imported"),
        ("my_flow v2.PNG", "my-flow-v2"),
        ("  --Release!!.svg", "release"),
        ("flow", "flow"),
    ],
    ids=["spaces", "digit-start", "empty", "underscore-and-case", "trim", "no-extension"],
)
def test_workflow_id_from_name(name: str, expected: str) -> None:
    """Kind: new. AC-C9, T-12: the default id is a slug of the file stem."""
    assert service_module().workflow_id_from_name(name) == expected


def test_workflow_id_from_name_is_at_most_64_characters() -> None:
    """Kind: new. Contract 2.3."""
    result = service_module().workflow_id_from_name("a" * 100 + ".svg")

    assert len(result) <= 64
    assert re.fullmatch(r"[a-z][a-z0-9-]*", result)


# --- T-11: Step.gaps ----------------------------------------------------------------------------


def placeholder(kind: str = "task") -> Any:
    kinds = {"task": "task", "decision": "decision"}
    nodes = [("a", "Build", kinds[kind]), ("b", "Other", "task"), ("c", "More", "task")]
    edges = [("a", "b", "yes"), ("a", "c", "no")] if kind == "decision" else [("a", "b", None)]
    result = draft(diagram(nodes, edges))
    return next(s for s in result.steps if s.id == "wf-build")


def test_a_placeholder_task_step_has_both_gaps() -> None:
    """Kind: new. T-11, AC-C8: empty prompt and no done_when."""
    step = placeholder()

    assert step.gaps() == ("prompt", "done_when")
    assert step.incomplete is True


def test_a_complete_task_step_has_no_gaps() -> None:
    """Kind: new. T-11."""
    step = dataclasses.replace(placeholder(), prompt="Build it.", done_when=("it builds",))

    assert step.gaps() == ()
    assert step.incomplete is False


def test_a_task_step_with_a_prompt_but_no_check_misses_only_done_when() -> None:
    """Kind: new. T-11, contract 2.3 (interpretation: each moved rule is its own gap)."""
    step = dataclasses.replace(placeholder(), prompt="Build it.")

    assert step.gaps() == ("done_when",)


def test_a_placeholder_decision_step_misses_only_its_prompt() -> None:
    """Kind: new. T-11, contract 2.3: decision steps need no done_when."""
    step = placeholder("decision")

    assert str(step.kind) == "decision"
    assert step.gaps() == ("prompt",)


def test_an_incomplete_step_no_longer_reports_the_moved_problems() -> None:
    """Kind: new. T-11, contract 2.3: problems() drops 'prompt is required' and 'done_when'."""
    problems = placeholder().problems()

    assert not any("prompt is required" in p or "done_when" in p for p in problems)
