"""Import a workflow from an image (`orca-planner import`): CLI black-box tests.

Written test-first against the design contract `workflow-import-image` (contract@2). The vision
provider and the SVG rasteriser are replaced by stubs injected through the composition root
(`bootstrap.build_vision_reader` / `bootstrap.build_rasterizer`); no network is ever reached.

Every docstring carries `Kind: new` (fails until the feature exists) or `Kind: guard` (passes
today and must keep passing) plus the design id (RC-n, T-n, AC-x).

Imports of not-yet-existing modules are lazy (`_load`), so a missing feature fails the test with
a clear reason instead of breaking collection.
"""

import importlib
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

import pytest

from orca_planner.interfaces.cli import bootstrap
from orca_planner.interfaces.cli.app import run

ROOT = Path(__file__).parents[1]
FIXTURES = Path(__file__).parent / "fixtures" / "images"
SNAPSHOTS = Path(__file__).parent / "snapshots"
DOMAIN = "orca_planner.bounded_context.workflow.domain"
PRIVACY = "Image never leaves the machine except to the configured model provider."
MAX_IMAGE_BYTES = 5 * 1024 * 1024


def _load(path: str) -> ModuleType:
    """Import a module of the feature; a missing one is a test failure, not an error."""
    try:
        return importlib.import_module(path)
    except ModuleNotFoundError as error:
        pytest.fail(f"behaviour missing: {path} not implemented ({error})")


class DiagramSpec(NamedTuple):
    """Plain data for an extracted diagram, turned into domain objects only inside `read()`."""

    nodes: tuple[tuple[str, str, str], ...] = ()  # (id, label, shape)
    edges: tuple[tuple[str, str, str | None], ...] = ()  # (source, target, label)


ONE_DECISION = DiagramSpec(
    nodes=(
        ("n1", "Build", "task"),
        ("n2", "Tests pass?", "decision"),
        ("n3", "Ship", "task"),
        ("n4", "Fix", "task"),
    ),
    edges=(("n1", "n2", None), ("n2", "n3", "yes"), ("n2", "n4", "no")),
)


@dataclass
class StubVision:
    """Stands in for the model provider; records every image it is given."""

    spec: DiagramSpec = field(default_factory=DiagramSpec)
    calls: list[Any] = field(default_factory=list)

    def read(self, image: Any) -> Any:
        self.calls.append(image)
        module = _load(f"{DOMAIN}.entities.extracted_diagram")
        return module.ExtractedDiagram(
            nodes=tuple(
                module.ExtractedNode(i, label, module.ShapeKind(shape))
                for i, label, shape in self.spec.nodes
            ),
            edges=tuple(module.ExtractedEdge(s, t, label) for s, t, label in self.spec.edges),
        )

    def provider_label(self) -> str:
        return "stub"


@dataclass
class StubRasterizer:
    """Stands in for cairosvg; returns a fixed PNG and records the SVG it was given."""

    calls: list[Any] = field(default_factory=list)

    def rasterize(self, svg: Any) -> Any:
        self.calls.append(svg)
        module = _load(f"{DOMAIN}.entities.diagram_image")
        return module.DiagramImage.detect(
            "raster.png", (FIXTURES / "one-decision.png").read_bytes()
        )


@dataclass
class Stubs:
    vision: StubVision
    rasterizer: StubRasterizer


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fresh stores and no way to reach a real provider."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    for name in (
        "ORCA_PLANNER_STORE",
        "ORCA_PLANNER_ENV_FILE",
        "ORCA_PLANNER_VISION_PROVIDER",
        "ORCA_PLANNER_VISION_MODEL",
        "ANTHROPIC_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EDITOR", "false")
    monkeypatch.setenv("VISUAL", "false")


@pytest.fixture
def stubs(monkeypatch: pytest.MonkeyPatch) -> Stubs:
    """Inject the stub vision reader and rasteriser through the composition root."""
    installed = Stubs(StubVision(), StubRasterizer())
    monkeypatch.setattr(
        bootstrap, "build_vision_reader", lambda *a, **k: installed.vision, raising=False
    )
    monkeypatch.setattr(
        bootstrap, "build_rasterizer", lambda *a, **k: installed.rasterizer, raising=False
    )
    _inject_into_service(monkeypatch, installed)
    return installed


def _inject_into_service(monkeypatch: pytest.MonkeyPatch, installed: Stubs) -> None:
    """Swap the vision reader and rasteriser at the service seam (contract: `ImageImportService`
    takes `vision_reader` and `rasterizer`), whichever way the composition root builds them."""
    handlers = importlib.import_module(
        "orca_planner.bounded_context.workflow.application.handlers.image_import_handlers"
    )
    original = handlers.ImageImportService.__init__

    signature = inspect.signature(original)

    def init(self: Any, *args: Any, **kwargs: Any) -> None:
        bound = signature.bind(self, *args, **kwargs)
        bound.arguments["vision_reader"] = installed.vision
        bound.arguments["rasterizer"] = installed.rasterizer
        if "reads" in signature.parameters:
            bound.arguments["reads"] = None
        original(*bound.args, **bound.kwargs)

    monkeypatch.setattr(handlers.ImageImportService, "__init__", init)


def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mark the vision provider as configured (the stub replaces the real adapter)."""
    monkeypatch.setenv("ORCA_PLANNER_VISION_PROVIDER", "anthropic")


def place(name: str, as_: str | None = None) -> str:
    """Copy a fixture image into the working folder and return its file name."""
    target = as_ or name
    shutil.copy(FIXTURES / name, target)
    return target


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> dict[str, Any]:
    """Run a command with --json, check the exit status and the envelope (AC-C3)."""
    from orca_planner.interfaces.cli.responses.envelopes import ErrorResponse, SuccessResponse

    status = run([*args, "--json"])
    out: dict[str, Any] = json.loads(capsys.readouterr().out)
    assert status == code, out
    (SuccessResponse if code == 0 else ErrorResponse).model_validate(out)
    assert out["ok"] is (code == 0)
    return out


def ok(capsys: pytest.CaptureFixture[str], *args: str) -> Any:
    return call(capsys, *args)["result"]


def fail(capsys: pytest.CaptureFixture[str], *args: str, code: int = 1) -> Any:
    return call(capsys, *args, code=code)["error"]


def listings(capsys: pytest.CaptureFixture[str]) -> tuple[Any, Any]:
    """Workflow and step listings of every layer; equal listings mean nothing was written."""
    return ok(capsys, "workflow", "list"), ok(capsys, "step-definition", "list")


def text_run(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> str:
    status = run(list(args))
    captured = capsys.readouterr()
    assert status == code, captured
    return captured.out + captured.err


# --- RC-1 .. RC-5: the requested cases --------------------------------------------------------


def test_import_linear_svg_saves_draft_workflow_with_steps_and_edges(
    capsys: pytest.CaptureFixture[str], stubs: Stubs
) -> None:
    """Kind: new. RC-1, AC-A1, AC-C5, AC-C7, AC-C8: a parseable SVG needs no model."""
    place("linear.svg")

    result = ok(capsys, "import", "--path", "linear.svg", "--id", "linear", "--yes")

    assert (result["workflow"], result["dry_run"], result["reader"]) == ("linear", False, "svg")
    assert result["nodes"] == [
        {"key": "a", "label": "A", "kind": "task"},
        {"key": "b", "label": "B", "kind": "task"},
        {"key": "c", "label": "C", "kind": "task"},
    ]
    assert result["edges"] == [
        {"source": "a", "target": "b", "label": None},
        {"source": "b", "target": "c", "label": None},
    ]
    assert result["warnings"] == []
    assert stubs.vision.calls == []
    assert stubs.rasterizer.calls == []

    shown = ok(capsys, "workflow", "show", "linear")
    assert (shown["workflow"]["status"], shown["layer"]) == ("draft", "user")
    assert [shown["workflow"]["nodes"][k]["uses"] for k in "abc"] == [
        "linear-a@1",
        "linear-b@1",
        "linear-c@1",
    ]
    validated = ok(capsys, "workflow", "validate", "linear")
    assert validated["incomplete_steps"] == [
        {"node": k, "step": f"linear-{k}@1", "missing": ["prompt", "done_when"]} for k in "abc"
    ]
    step = ok(capsys, "step-definition", "show", "linear-a@1")
    assert (step["step"]["prompt"], step["step"]["done_when"]) == ("", [])
    assert step["gaps"] == ["prompt", "done_when"]


def test_import_png_with_one_decision_keeps_branch_labels(
    capsys: pytest.CaptureFixture[str], stubs: Stubs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new. RC-2, AC-A1, AC-C5, AC-C6: a raster image goes through the vision reader once."""
    configured(monkeypatch)
    stubs.vision.spec = ONE_DECISION
    place("one-decision.png")

    result = ok(capsys, "import", "--path", "one-decision.png", "--id", "release", "--yes")

    assert {"key": "tests-pass", "label": "Tests pass?", "kind": "decision"} in result["nodes"]
    branches = sorted(
        (e["target"], e["label"]) for e in result["edges"] if e["source"] == "tests-pass"
    )
    assert branches == [("fix", "no"), ("ship", "yes")]
    assert result["reader"].startswith("vision:")
    assert len(stubs.vision.calls) == 1
    assert stubs.vision.calls[0].format == "png"

    shown = ok(capsys, "workflow", "show", "release")
    assert shown["workflow"]["nodes"]["tests-pass"]["kind"] == "decision"
    diagram = shown["workflow"]["diagram"]
    assert "tests-pass -->|yes| ship" in diagram
    assert "tests-pass -->|no| fix" in diagram
    ok(capsys, "workflow", "validate", "release")


@pytest.mark.parametrize("case", ["missing", "no-permission"])
def test_import_unreadable_file_fails_without_writing(
    case: str,
    capsys: pytest.CaptureFixture[str],
    stubs: Stubs,
    tmp_path: Path,
) -> None:
    """Kind: new. RC-3, AC-A2: an unreadable file is an interface error (exit 2, D-017)."""
    path = tmp_path / "nope.png"
    if case == "no-permission":
        if os.geteuid() == 0:
            pytest.skip("root can read any file")
        place("one-decision.png", str(path))
        path.chmod(0o000)
    before = listings(capsys)

    try:
        error = fail(capsys, "import", "--path", str(path), "--yes", code=2)
    finally:
        if path.exists():
            path.chmod(0o644)

    assert error["code"] == "unreadable_image"
    assert error["next_steps"]
    assert listings(capsys) == before
    assert stubs.vision.calls == []


@pytest.mark.parametrize(
    ("name", "content"),
    [("notes.txt", "hello"), ("fake.png", "hello")],
    ids=["txt-file", "text-disguised-as-png"],
)
def test_import_unsupported_format_lists_supported_formats(
    name: str, content: str, capsys: pytest.CaptureFixture[str], stubs: Stubs
) -> None:
    """Kind: new. RC-4, AC-A2, AC-C4: the format comes from the content, not the extension."""
    Path(name).write_text(content)
    before = listings(capsys)

    error = fail(capsys, "import", "--path", name, "--yes")

    assert error["code"] == "unsupported_image_format"
    steps = " ".join(error["next_steps"]).lower()
    assert all(fmt in steps for fmt in ("png", "jpeg", "webp", "gif", "svg"))
    assert listings(capsys) == before
    assert stubs.vision.calls == []


def test_import_image_without_workflow_fails_with_no_workflow_found(
    capsys: pytest.CaptureFixture[str], stubs: Stubs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new. RC-5, AC-A2: a shapeless SVG falls back to rasteriser then vision, once each."""
    configured(monkeypatch)
    place("blank.svg")
    before = listings(capsys)

    error = fail(capsys, "import", "--path", "blank.svg", "--yes")

    assert error["code"] == "no_workflow_found"
    assert error["next_steps"]
    assert any("--diagram" in step for step in error["next_steps"])
    assert len(stubs.vision.calls) == 1
    assert len(stubs.rasterizer.calls) == 1
    assert listings(capsys) == before


# --- T-6, T-7: usage and confirmation ---------------------------------------------------------


def test_import_help_lists_every_option(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. T-6, AC-C1: `import --help` documents the options."""
    out = text_run(capsys, "import", "--help")

    for option in ("--path", "--diagram", "--id", "--name", "--dry-run", "--yes", "--json"):
        assert option in out


def test_root_help_lists_the_import_command(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. T-6, AC-C1: `import` is a top-level command."""
    out = text_run(capsys, "--help")

    assert re.search(r"^\W*import\s", out, re.MULTILINE), out


@pytest.mark.parametrize(
    "args",
    [[], ["--path", "linear.svg", "--diagram", "flow.mmd"]],
    ids=["neither", "both"],
)
def test_import_needs_exactly_one_source(
    args: list[str], capsys: pytest.CaptureFixture[str], stubs: Stubs
) -> None:
    """Kind: new. T-6, AC-C1: neither or both of --path and --diagram is a usage error."""
    place("linear.svg")
    Path("flow.mmd").write_text("flowchart TD\n  a[A]\n")
    before = listings(capsys)

    error = fail(capsys, "import", *args, "--yes", code=2)

    assert error["code"] == "invalid_usage"
    assert "--path" in error["message"] and "--diagram" in error["message"]
    assert listings(capsys) == before
    assert stubs.vision.calls == []


def test_import_without_yes_asks_for_confirmation_and_writes_nothing(
    capsys: pytest.CaptureFixture[str], stubs: Stubs
) -> None:
    """Kind: new. T-7, AC-C2: saving needs --yes."""
    place("linear.svg")
    before = listings(capsys)

    error = fail(capsys, "import", "--path", "linear.svg", "--id", "linear", code=2)

    assert error["code"] == "confirmation_required"
    assert error["next_steps"]
    assert listings(capsys) == before


# --- T-9: SVG fallback and hostile SVG --------------------------------------------------------


def test_import_shapeless_svg_is_rasterised_then_read_by_vision(
    capsys: pytest.CaptureFixture[str], stubs: Stubs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new. T-9, AC-C5: valid SVG without shapes -> rasteriser, then vision, one call each."""
    configured(monkeypatch)
    stubs.vision.spec = DiagramSpec(
        nodes=(("n1", "Plan", "task"), ("n2", "Do", "task")), edges=(("n1", "n2", None),)
    )
    place("blank.svg")

    result = ok(capsys, "import", "--path", "blank.svg", "--id", "fallback", "--yes")

    assert len(stubs.rasterizer.calls) == 1
    assert stubs.rasterizer.calls[0].format == "svg"
    assert len(stubs.vision.calls) == 1
    assert stubs.vision.calls[0].format == "png"
    assert "svg_fallback" in [w["code"] for w in result["warnings"]]
    assert result["reader"].startswith("vision:")
    assert [n["key"] for n in result["nodes"]] == ["plan", "do"]


@pytest.mark.parametrize(
    ("fixture", "reason"),
    [("malformed.svg", "malformed_xml"), ("entity.svg", "entity_declaration")],
    ids=["malformed-xml", "entity-declaration"],
)
def test_import_hostile_svg_is_refused_without_fallback(
    fixture: str,
    reason: str,
    capsys: pytest.CaptureFixture[str],
    stubs: Stubs,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kind: new. T-9, contract 2.12: malformed XML or an entity never reaches the rasteriser."""
    configured(monkeypatch)
    place(fixture)
    before = listings(capsys)

    error = fail(capsys, "import", "--path", fixture, "--yes")

    assert error["code"] == "invalid_import_diagram"
    assert error["metadata"]["reason"] == reason
    assert stubs.rasterizer.calls == []
    assert stubs.vision.calls == []
    assert listings(capsys) == before


# --- T-12: workflow ids and step ids ----------------------------------------------------------


def test_import_uses_the_given_id(capsys: pytest.CaptureFixture[str], stubs: Stubs) -> None:
    """Kind: new. T-12, AC-C9: --id is used as given."""
    place("linear.svg")

    result = ok(capsys, "import", "--path", "linear.svg", "--id", "my-flow", "--yes")

    assert result["workflow"] == "my-flow"
    assert result["steps"] == ["my-flow-a@1", "my-flow-b@1", "my-flow-c@1"]
    assert ok(capsys, "workflow", "show", "my-flow")["workflow"]["id"] == "my-flow"


@pytest.mark.parametrize(
    ("file_name", "extra", "expected"),
    [
        ("Linear Flow.svg", [], "linear-flow"),
        ("123.svg", [], "imported-123"),
        ("tmp-copy.svg", ["--name", "Release Flow.svg"], "release-flow"),
    ],
    ids=["slug", "digit-start", "name-option"],
)
def test_import_derives_the_id_from_the_name(
    file_name: str,
    extra: list[str],
    expected: str,
    capsys: pytest.CaptureFixture[str],
    stubs: Stubs,
) -> None:
    """Kind: new. T-12, AC-C9: without --id the id is a slug of the file name (or --name)."""
    place("linear.svg", file_name)

    result = ok(capsys, "import", "--path", file_name, *extra, "--yes")

    assert result["workflow"] == expected


def test_import_with_a_taken_id_is_refused_and_writes_nothing(
    capsys: pytest.CaptureFixture[str], stubs: Stubs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new. T-12, AC-C9: a taken workflow id gives workflow_exists."""
    configured(monkeypatch)
    place("linear.svg")
    ok(capsys, "import", "--path", "linear.svg", "--id", "taken", "--yes")
    stubs.vision.spec = ONE_DECISION
    place("one-decision.png")
    before = listings(capsys)

    error = fail(capsys, "import", "--path", "one-decision.png", "--id", "taken", "--yes")

    assert error["code"] == "workflow_exists"
    assert error["next_steps"]
    assert listings(capsys) == before


def test_import_reuses_identical_placeholder_steps_on_retry(
    capsys: pytest.CaptureFixture[str], stubs: Stubs
) -> None:
    """Kind: new. T-12, D-005: identical placeholder steps are reused, so a retry succeeds."""
    place("linear.svg")
    first = ok(capsys, "import", "--path", "linear.svg", "--id", "retry", "--yes")
    ok(capsys, "workflow", "delete", "retry", "--user", "--yes")

    second = ok(capsys, "import", "--path", "linear.svg", "--id", "retry", "--yes")

    assert second["steps"] == first["steps"] == ["retry-a@1", "retry-b@1", "retry-c@1"]


def test_import_with_a_different_step_in_the_way_is_refused_and_writes_nothing(
    capsys: pytest.CaptureFixture[str], stubs: Stubs
) -> None:
    """Kind: new. T-12, contract 2.7: a placeholder id taken by different content is step_exists."""
    Path("other.yaml").write_text(
        "id: linear-a\nkind: task\ndescription: Something else.\n"
        "prompt: Do the other thing.\ndone_when: [it is done]\n"
    )
    ok(capsys, "step-definition", "create", "linear-a", "--from", "other.yaml", "--user", "--yes")
    place("linear.svg")
    before = listings(capsys)

    error = fail(capsys, "import", "--path", "linear.svg", "--id", "linear", "--yes")

    assert error["code"] == "step_exists"
    assert error["next_steps"]
    assert listings(capsys) == before


# --- T-13: unknown shapes ---------------------------------------------------------------------


def test_import_unknown_shape_becomes_a_task_with_a_warning(
    capsys: pytest.CaptureFixture[str], stubs: Stubs
) -> None:
    """Kind: new. T-13, AC-C10: a hexagon is kept as a task and reported."""
    place("hexagon.svg")

    result = ok(capsys, "import", "--path", "hexagon.svg", "--id", "hex", "--yes")

    assert {"key": "gate", "label": "Gate", "kind": "task"} in result["nodes"]
    warnings = [(w["code"], w["node"]) for w in result["warnings"]]
    assert ("unknown_shape", "gate") in warnings


# --- T-14: dry run ----------------------------------------------------------------------------


def test_dry_run_returns_the_diagram_and_writes_nothing(
    capsys: pytest.CaptureFixture[str], stubs: Stubs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new. T-14, AC-C11: --dry-run prints the extraction and leaves the stores alone."""
    configured(monkeypatch)
    stubs.vision.spec = ONE_DECISION
    place("one-decision.png")
    before = listings(capsys)

    result = ok(capsys, "import", "--path", "one-decision.png", "--id", "release", "--dry-run")

    assert (result["workflow"], result["dry_run"], result["steps"]) == ("release", True, [])
    assert result["mermaid"] == (SNAPSHOTS / "image_import_dry_run.mmd").read_text()
    assert [n["key"] for n in result["nodes"]] == ["build", "tests-pass", "ship", "fix"]
    assert {"source": "tests-pass", "target": "ship", "label": "yes"} in result["edges"]
    assert result["warnings"] == []
    assert len(stubs.vision.calls) == 1  # a dry run also reaches the provider (contract 2.11)
    assert listings(capsys) == before


def test_dry_run_on_a_taken_id_warns_instead_of_failing(
    capsys: pytest.CaptureFixture[str], stubs: Stubs
) -> None:
    """Kind: new. T-14, contract 2.12: a taken id is only a warning on a dry run."""
    place("linear.svg")
    ok(capsys, "import", "--path", "linear.svg", "--id", "linear", "--yes")

    result = ok(capsys, "import", "--path", "linear.svg", "--id", "linear", "--dry-run")

    assert "workflow_id_taken" in [w["code"] for w in result["warnings"]]


def test_dry_run_text_mode_prints_the_mermaid_block(
    capsys: pytest.CaptureFixture[str], stubs: Stubs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new. T-14, AC-C11: the text output shows the canonical diagram and the node list."""
    configured(monkeypatch)
    stubs.vision.spec = ONE_DECISION
    place("one-decision.png")

    out = text_run(capsys, "import", "--path", "one-decision.png", "--id", "release", "--dry-run")

    assert (SNAPSHOTS / "image_import_dry_run.mmd").read_text() in out
    assert "dry run: nothing was saved" in out
    assert "Nodes:" in out
    assert "Edges:" in out


# --- --diagram: the edited preview --------------------------------------------------------------


def test_import_diagram_saves_the_edited_preview_without_any_reader(
    capsys: pytest.CaptureFixture[str], stubs: Stubs
) -> None:
    """Kind: new. Contract 2.4/2.9: --diagram round-trips the canonical text, zero provider calls."""
    mermaid = (SNAPSHOTS / "image_import_dry_run.mmd").read_text()
    Path("preview.mmd").write_text(mermaid + "\n")

    result = ok(
        capsys,
        "import", "--diagram", "preview.mmd", "--id", "release", "--name", "release.png", "--yes",
    )  # fmt: skip

    assert (result["reader"], result["dry_run"]) == ("diagram", False)
    assert result["steps"] == [
        "release-build@1",
        "release-tests-pass@1",
        "release-ship@1",
        "release-fix@1",
    ]
    assert stubs.vision.calls == []
    assert stubs.rasterizer.calls == []
    saved = ok(capsys, "workflow", "show", "release")["workflow"]
    assert saved["diagram"].strip() == mermaid
    assert saved["description"] == "Imported from release.png"


def test_import_diagram_with_an_unsupported_node_is_refused(
    capsys: pytest.CaptureFixture[str], stubs: Stubs
) -> None:
    """Kind: new. Contract 2.5: a [[...]] node is an invalid import diagram."""
    Path("bad.mmd").write_text("flowchart TD\n  a[[Sub flow]]\n")
    before = listings(capsys)

    error = fail(capsys, "import", "--diagram", "bad.mmd", "--id", "bad", "--yes")

    assert error["code"] == "invalid_import_diagram"
    assert listings(capsys) == before


# --- limits, providers and settings -------------------------------------------------------------


def test_import_of_an_image_over_the_size_limit_is_refused_before_any_work(
    capsys: pytest.CaptureFixture[str], stubs: Stubs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new. Contract 2.12: more than 5 MiB gives image_too_large (exit 2)."""
    configured(monkeypatch)
    png = (FIXTURES / "one-decision.png").read_bytes()
    Path("huge.png").write_bytes(png + b"\0" * (MAX_IMAGE_BYTES + 1 - len(png)))

    error = fail(capsys, "import", "--path", "huge.png", "--yes", code=2)

    assert error["code"] == "image_too_large"
    assert error["metadata"]["max_bytes"] == MAX_IMAGE_BYTES
    assert stubs.vision.calls == []


def test_import_png_without_a_provider_fails_with_vision_unavailable(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. Contract 2.12: no stub, no provider configured -> vision_unavailable."""
    place("one-decision.png")
    before = listings(capsys)

    error = fail(capsys, "import", "--path", "one-decision.png", "--yes")

    assert error["code"] == "vision_unavailable"
    assert error["metadata"]["reason"] == "no_reader"  # image-import-worker contract 3
    assert error["next_steps"]
    assert listings(capsys) == before


def test_import_png_with_a_provider_but_no_key_fails_without_network(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new. Contract 2.5 (reworded by image-import-worker): outside Orca and without
    `[vision] reader = "api"`, a provider env alone is vision_unavailable (no_reader), never a request."""
    configured(monkeypatch)
    place("one-decision.png")

    error = fail(capsys, "import", "--path", "one-decision.png", "--yes")

    assert error["code"] == "vision_unavailable"
    assert (
        error["metadata"]["reason"] == "no_reader"
    )  # a provider setting alone never selects the API reader


def test_import_with_an_unknown_provider_is_an_invalid_setting(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new. Contract 2.6: an unknown ORCA_PLANNER_VISION_PROVIDER is invalid_settings (2)."""
    monkeypatch.setenv("ORCA_PLANNER_VISION_PROVIDER", "no-such-provider")
    place("one-decision.png")

    error = fail(capsys, "import", "--path", "one-decision.png", "--yes", code=2)

    assert error["code"] == "invalid_settings"


# --- T-11 (CLI half): incomplete steps warn instead of failing --------------------------------


@pytest.mark.parametrize(
    ("step", "gaps"),
    [
        ("prompt: ''\n", ["prompt", "done_when"]),
        ("prompt: Do it.\n", ["done_when"]),
    ],
    ids=["no-prompt-no-done-when", "no-done-when"],
)
def test_step_validate_of_an_incomplete_step_reports_gaps_not_an_error(
    step: str, gaps: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """Kind: new. T-11, AC-C8, FR-C14: gaps are warnings; the step still validates."""
    Path("draft.yaml").write_text(f"id: draft\nkind: task\ndescription: A draft.\n{step}")

    result = ok(capsys, "step-definition", "validate", "draft.yaml")

    assert result["gaps"] == gaps
    created = ok(capsys, "step-definition", "create", "draft", "--from", "draft.yaml", "--yes")
    assert created["gaps"] == gaps
    assert ok(capsys, "step-definition", "show", "draft")["gaps"] == gaps


def test_step_validate_text_mode_prints_a_warning_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. T-11, contract 2.8: text mode shows a `Warning:` line for an incomplete step."""
    Path("draft.yaml").write_text("id: draft\nkind: task\ndescription: A draft.\nprompt: ''\n")

    out = text_run(capsys, "step-definition", "validate", "draft.yaml")

    assert "Warning:" in out


# --- T-16: plan create refuses incomplete steps -------------------------------------------------


def test_plan_create_refuses_a_workflow_with_incomplete_steps(
    capsys: pytest.CaptureFixture[str], stubs: Stubs
) -> None:
    """Kind: new. T-16, AC-X1, FR-C15: placeholder steps block `plan create`, nothing persisted."""
    place("linear.svg")
    ok(capsys, "import", "--path", "linear.svg", "--id", "linear", "--yes")
    Path("request.md").write_text("Do the linear thing.")

    error = fail(
        capsys, "plan", "create", "p", "request.md", "--workflow", "linear", "--no-hitl", "--yes"
    )

    assert error["code"] == "incomplete_step_definition"
    assert error["metadata"]["workflow"] == "linear"
    assert error["metadata"]["nodes"] == ["a", "b", "c"]
    assert error["metadata"]["steps"] == ["linear-a@1", "linear-b@1", "linear-c@1"]
    assert error["next_steps"]
    assert fail(capsys, "task", "show", "p")["code"] == "unknown_task"


# --- T-15: privacy statement --------------------------------------------------------------------


@pytest.mark.parametrize(
    "document", ["README.md", "docs/cheatsheet.md", "skills/orca-planner/SKILL.md"]
)
def test_documents_state_where_the_image_goes(document: str) -> None:
    """Kind: new. T-15, AC-C12, FR-C13: the privacy sentence is in README, cheatsheet and skill."""
    text = " ".join((ROOT / document).read_text().split())

    assert PRIVACY in text


# --- RC-11 (CLI half): import-linter ------------------------------------------------------------

EXISTING_CONTRACTS = (
    "Planning dependencies point inward",
    "Planning is independent of CLI frameworks",
    "CLI commands only use the composition root to obtain adapters",
    "Domain and application do not import the diagram parser",
    "Workflow dependencies point inward",
    "Workflow core is independent of frameworks, YAML and planning",
    "The task aggregate does not know plans",
    "The plan aggregate does not know tasks",
    "The step entity is a leaf",
    "The plan diagram generator has narrow imports",
    "Only the CLI app uses the legacy name table",
    "Drawing primitives are independent of yaml and the diagram parser",
    "Planning domain and application do not import the workflow context",
    "Only the planning workflow adapter imports workflow domain services",
)
NEW_CONTRACT = "Workflow domain and application do not import the diagram parser"


@pytest.fixture(scope="module")
def lint_imports() -> subprocess.CompletedProcess[str]:
    binary = Path(sys.executable).parent / "lint-imports"
    return subprocess.run([str(binary)], cwd=ROOT, capture_output=True, text=True, check=False)


def test_import_linter_keeps_the_new_diagram_parser_contract(
    lint_imports: subprocess.CompletedProcess[str],
) -> None:
    """Kind: new. RC-11, AC-A8, contract 2.14: the new contract exists and is KEPT."""
    kept = [line for line in lint_imports.stdout.splitlines() if line.startswith(NEW_CONTRACT)]

    assert kept, lint_imports.stdout
    assert kept[0].endswith("KEPT"), kept


def test_import_linter_keeps_every_existing_contract(
    lint_imports: subprocess.CompletedProcess[str],
) -> None:
    """Kind: guard. RC-11, NFR-2: no existing contract is broken or removed."""
    assert lint_imports.returncode == 0, lint_imports.stdout
    for name in EXISTING_CONTRACTS:
        line = next((s for s in lint_imports.stdout.splitlines() if s.startswith(name)), "")
        assert "KEPT" in line, name
    assert " 0 broken" in lint_imports.stdout


# --- guards: the bundle import and the existing step rules stay as they are ---------------------

BUILD = """id: build
kind: task
description: Build it.
outputs: [result]
prompt: Build the thing.
done_when: [it builds]
"""

FLOW = """id: flow
description: One step.
diagram: |
  flowchart TD
    a[Build]
nodes:
  a: {uses: build@1}
"""


def test_workflow_import_keeps_its_bundle_signature(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: guard. RC-10, NFR-4, DEC-1: `workflow import FILE` gains no image options."""
    out = text_run(capsys, "workflow", "import", "--help")

    assert "file" in out.lower()
    assert "--user" in out
    for option in ("--path", "--diagram", "--dry-run", "--id", "--name"):
        assert option not in out


def test_workflow_import_rejects_the_image_option(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: guard. RC-10, DEC-1: `workflow import --path` stays a usage error."""
    place("linear.svg")

    error = fail(capsys, "workflow", "import", "--path", "linear.svg", "--yes", code=2)

    assert error["code"] == "invalid_usage"


def test_workflow_import_of_a_missing_bundle_keeps_its_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: guard. RC-10, NFR-4: an unreadable bundle is still unreadable_document (exit 2)."""
    error = fail(capsys, "workflow", "import", "nope.bundle", "--yes", code=2)

    assert error["code"] == "unreadable_document"


def test_workflow_import_still_moves_a_bundle_between_projects(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: guard. RC-10, NFR-4: export, then bundle import, behaves as before."""
    Path("build.yaml").write_text(BUILD)
    Path("flow.yaml").write_text(FLOW)
    ok(capsys, "step-definition", "create", "build", "--from", "build.yaml", "--user", "--yes")
    ok(capsys, "workflow", "create", "flow", "--from", "flow.yaml", "--user", "--yes")
    exported = ok(capsys, "workflow", "export", "flow", "--output", "flow.bundle", "--yes")
    assert exported["workflows"] == ["flow@1"]
    bundle = Path("flow.bundle").read_text()

    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.chdir(other)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(other / "home"))
    Path("in.bundle").write_text(bundle)

    imported = ok(capsys, "workflow", "import", "in.bundle", "--yes")
    assert (imported["outcome"], imported["added"]) == ("imported", ["build@1", "flow@1"])
    assert ok(capsys, "workflow", "show", "flow@1")["workflow"]["id"] == "flow"
    assert ok(capsys, "workflow", "import", "in.bundle", "--yes")["outcome"] == "unchanged"


def test_step_with_placeholder_syntax_in_its_prompt_is_still_invalid(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: guard. Contract 2.3: only 'prompt required' and 'done_when' moved out of problems()."""
    Path("bad.yaml").write_text(
        "id: bad\nkind: task\ndescription: Bad.\nprompt: Run {{ tool }} now.\ndone_when: [it ran]\n"
    )

    error = fail(capsys, "step-definition", "validate", "bad.yaml")

    assert error["code"] == "invalid_step"
    assert any("prompt must be fixed text" in p for p in error["metadata"]["problems"])


def test_plan_create_still_accepts_a_workflow_whose_steps_are_complete(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: guard. T-16 control: the incomplete-step refusal never fires for complete steps."""
    Path("build.yaml").write_text(BUILD)
    Path("flow.yaml").write_text(FLOW)
    Path("request.md").write_text("Build the thing.")
    ok(capsys, "step-definition", "create", "build", "--from", "build.yaml", "--user", "--yes")
    ok(capsys, "workflow", "create", "flow", "--from", "flow.yaml", "--user", "--yes")

    created = ok(
        capsys, "plan", "create", "p", "request.md", "--workflow", "flow", "--no-hitl", "--yes"
    )

    assert created["tasks"]["p"]["workflow"] == "flow@1"
