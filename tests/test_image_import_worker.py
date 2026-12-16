"""Import an image through an Orca worker reader (`orca-planner import`): CLI black-box tests.

Designs D1-D10 of `image-import-worker` (contract@2). The Orca worker is replaced by a fake
`IReaderWorkers` installed through `bootstrap.build_reader_workers` (fixture
`stub_reader_workers`), or, for the argv tests, by a logging fake `orca` executable (`orca_env`).

Every docstring starts with `[new]` (fails until the feature exists) or `[guard]` (passes today
and must keep passing). Modules of the feature are imported inside the tests, so a missing one
fails only that test.
"""

import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import CANNED_MERMAID, Cli, FakeReaderWorkers, OrcaEnv

FIXTURES = Path(__file__).parent / "fixtures" / "images"
SNAPSHOTS = Path(__file__).parent / "snapshots"
DEFAULT_MODEL = "claude-sonnet-5-5"


def config(text: str) -> None:
    """Write the project config in the current directory."""
    path = Path(".orca-planner/config.toml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def listings(cli: Cli) -> tuple[Any, Any]:
    """Workflow and step listings; equal listings mean nothing was written."""
    return cli.ok("workflow", "list"), cli.ok("step-definition", "list")


@pytest.fixture(autouse=True)
def clean_reader_dirs() -> Iterator[None]:
    """The real adapter leaves `orca-planner-read-*` temp dirs when a read is not awaited."""
    root = Path(tempfile.gettempdir())
    before = set(root.glob("orca-planner-read-*"))
    yield
    for leftover in set(root.glob("orca-planner-read-*")) - before:
        shutil.rmtree(leftover, ignore_errors=True)


@pytest.fixture
def diagram_calls(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Spy on `ImageImportService.import_diagram`: records each command, still runs it."""
    from orca_planner.bounded_context.workflow.application.handlers import (
        image_import_handlers as handlers,
    )

    calls: list[Any] = []
    original = handlers.ImageImportService.import_diagram

    def spy(self: Any, cmd: Any) -> Any:
        calls.append(cmd)
        return original(self, cmd)

    monkeypatch.setattr(handlers.ImageImportService, "import_diagram", spy)
    return calls


# --- D1: worker reader, no key, in Orca ---------------------------------------------------------


def test_d1_worker_reads_the_image_without_a_key_inside_orca(
    cli: Cli,
    orca_env: OrcaEnv,
    no_key: None,
    stub_reader_workers: FakeReaderWorkers,
    png_image: Path,
) -> None:
    """[new] D1, AC1: one worker, default model, the worker's diagram is printed, nothing saved."""
    before = listings(cli)

    result = cli.ok("import", "--path", str(png_image), "--id", "flow", "--dry-run")

    assert len(stub_reader_workers.starts) == 1
    assert stub_reader_workers.model_of() == DEFAULT_MODEL
    nodes = {n["label"]: n["kind"] for n in result["nodes"]}
    assert nodes == {"Start": "task", "Ok?": "decision", "Done": "task", "Fix": "task"}
    assert (result["dry_run"], result["reader"]) == (True, f"worker:{DEFAULT_MODEL}")
    assert listings(cli) == before


def test_d1_text_output_shows_the_diagram_the_worker_read(
    cli: Cli,
    orca_env: OrcaEnv,
    no_key: None,
    stub_reader_workers: FakeReaderWorkers,
    png_image: Path,
) -> None:
    """[new] AC1: stdout (text mode) contains the diagram returned by the worker."""
    out = cli.text("import", "--path", str(png_image), "--id", "flow", "--dry-run")

    assert "Ok?" in out
    assert len(stub_reader_workers.starts) == 1


# --- D2: brief reaches the worker, outside any repo ---------------------------------------------


def test_d2_real_adapter_hands_a_brief_with_temp_paths_to_the_worker(
    cli: Cli, orca_env: OrcaEnv, no_key: None, png_image: Path, tmp_path: Path
) -> None:
    """[new] D2, AC6: the spec given to `worker-start` names temp paths and the --diagram hand-off."""
    cli.ok("import", "--path", str(png_image), "--id", "wf-x", "--dry-run", "--no-wait")

    [start] = orca_env.starts
    brief = start["stdin"]
    assert "orca-planner-read-" in brief  # image and Mermaid live in the adapter's temp dir
    assert str(tmp_path) not in brief  # not in the project folder, so not in any repo
    assert "orca-planner import --diagram" in brief
    assert "--id wf-x" in brief
    assert "--dry-run" in brief


# --- D3: argv, placement default and override ---------------------------------------------------


@pytest.mark.parametrize(
    ("flags", "settings", "selector"),
    [
        pytest.param([], "", "current", id="default-current"),
        pytest.param([], '[orca]\nplacement = "child"\n', "new-child", id="config-child"),
        pytest.param(["--placement", "child"], "", "new-child", id="flag-child"),
        pytest.param(
            ["--placement", "top-level"],
            '[orca]\nrepo = "/work/repo"\n',
            "new-top-level",
            id="flag-top-level",
        ),
        pytest.param(
            ["--placement", "current"],
            '[orca]\nplacement = "child"\n',
            "current",
            id="flag-beats-config",
        ),
    ],
)
def test_d3_worker_start_argv_carries_the_placement_selector(
    flags: list[str],
    settings: str,
    selector: str,
    cli: Cli,
    orca_env: OrcaEnv,
    no_key: None,
    png_image: Path,
) -> None:
    """[new] D3, AC3: exactly one worker-start whose --worktree is the placement's selector."""
    config(settings)

    cli.ok("import", "--path", str(png_image), "--dry-run", "--no-wait", *flags)

    [start] = orca_env.starts
    argv: list[str] = start["argv"]
    assert argv[argv.index("--worktree") + 1] == selector
    assert argv[argv.index("--model") + 1] == DEFAULT_MODEL
    if selector == "new-top-level":
        assert argv[argv.index("--repo") + 1] == "/work/repo"


def test_d3_top_level_without_a_repo_is_a_usage_error(
    cli: Cli, orca_env: OrcaEnv, no_key: None, png_image: Path
) -> None:
    """[new] D3: --placement top-level needs `[orca] repo`; no worker is started."""
    error = cli.fail(
        "import", "--path", str(png_image), "--dry-run", "--placement", "top-level", code=2
    )

    assert error["code"] == "invalid_usage"
    assert "repo" in error["message"]
    assert orca_env.starts == []


# --- D4: model precedence -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("flags", "settings", "expected"),
    [
        pytest.param(
            ["--model", "gpt-6-luna"], '[orca]\nmodel = "claude-opus-5"\n', "gpt-6-luna", id="flag"
        ),
        pytest.param([], '[orca]\nmodel = "claude-opus-5"\n', "claude-opus-5", id="config"),
        pytest.param([], "", DEFAULT_MODEL, id="default"),
    ],
)
def test_d4_model_precedence_flag_then_config_then_default(
    flags: list[str],
    settings: str,
    expected: str,
    cli: Cli,
    orca_env: OrcaEnv,
    no_key: None,
    stub_reader_workers: FakeReaderWorkers,
    png_image: Path,
) -> None:
    """[new] D4, AC5: the worker model is the flag, else `[orca] model`, else claude-sonnet-5-5."""
    config(settings)

    result = cli.ok("import", "--path", str(png_image), "--dry-run", *flags)

    assert stub_reader_workers.model_of() == expected
    assert result["reader"] == f"worker:{expected}"


# --- D5: --diagram hand-off ---------------------------------------------------------------------


def test_d5_dry_run_hands_the_workers_mermaid_to_import_diagram(
    cli: Cli,
    orca_env: OrcaEnv,
    no_key: None,
    stub_reader_workers: FakeReaderWorkers,
    diagram_calls: list[Any],
    png_image: Path,
) -> None:
    """[new] D5, AC7: the existing import_diagram runs once with the worker's text, dry run."""
    result = cli.ok("import", "--path", str(png_image), "--id", "wf-x", "--dry-run")

    assert len(diagram_calls) == 1
    assert diagram_calls[0].reader == f"worker:{DEFAULT_MODEL}"
    assert diagram_calls[0].dry_run is True
    assert result["workflow"] == "wf-x"
    assert result["mermaid"].count("-->") == 3
    request = stub_reader_workers.starts[0]
    assert (request.job.workflow_id, request.job.dry_run) == ("wf-x", True)


def test_d5_without_dry_run_the_parent_saves_the_workflow(
    cli: Cli,
    orca_env: OrcaEnv,
    no_key: None,
    stub_reader_workers: FakeReaderWorkers,
    diagram_calls: list[Any],
    png_image: Path,
) -> None:
    """[new] D5, O3: the worker only validates; the parent process saves the workflow."""
    result = cli.ok("import", "--path", str(png_image), "--id", "wf-x", "--yes")

    assert len(diagram_calls) == 1
    assert diagram_calls[0].dry_run is False
    assert result["dry_run"] is False
    shown = cli.ok("workflow", "show", "wf-x")["workflow"]
    assert shown["status"] == "draft"
    assert {n["label"] for n in shown["nodes"].values()} == {"Start", "Ok?", "Done", "Fix"}
    assert stub_reader_workers.starts[0].job.dry_run is False


# --- D6: reader cleanup in every outcome --------------------------------------------------------


@pytest.mark.parametrize("placement", ["child", "top-level", "current"])
@pytest.mark.parametrize("outcome", ["success", "failure", "timeout"])
def test_d6_the_read_is_released_once_and_the_error_code_is_kept(
    placement: str,
    outcome: str,
    cli: Cli,
    orca_env: OrcaEnv,
    no_key: None,
    stub_reader_workers: FakeReaderWorkers,
    png_image: Path,
) -> None:
    """[new] D6, AC3: release runs once per read in each outcome; failures keep their code."""
    config('[orca]\nrepo = "/work/repo"\n')
    stub_reader_workers.mode = {"success": "done", "failure": "failed", "timeout": "running"}[
        outcome
    ]
    args = ["import", "--path", str(png_image), "--id", "wf", "--dry-run", "--placement", placement]

    if outcome == "success":
        cli.ok(*args)
    elif outcome == "failure":
        error = cli.fail(*args)
        assert error["code"] == "vision_worker_failed"
        assert error["metadata"]["reason"] == "worker_reported"
    else:
        error = cli.fail(*args, "--timeout", "1")
        assert error["code"] == "vision_worker_timeout"

    assert stub_reader_workers.placement_of() == placement
    assert stub_reader_workers.releases == stub_reader_workers.handles
    assert len(stub_reader_workers.releases) == 1


# --- D7: outside Orca, no key -------------------------------------------------------------------


def test_d7_outside_orca_without_a_key_is_vision_unavailable_with_both_options(
    cli: Cli, no_orca: None, no_key: None, stub_reader_workers: FakeReaderWorkers, png_image: Path
) -> None:
    """[new] D7, AC2: vision_unavailable whose next steps name the worker and the API reader."""
    error = cli.fail("import", "--path", str(png_image), "--dry-run")

    assert error["code"] == "vision_unavailable"
    assert error["metadata"]["reason"] == "no_reader"
    steps = error["next_steps"]
    assert any("Orca" in s for s in steps)
    assert any(
        'reader = "api"' in s and "[vision]" in s and "ANTHROPIC_API_KEY" in s for s in steps
    )
    assert stub_reader_workers.starts == []


def test_d7_a_key_alone_does_not_select_the_api_reader(
    cli: Cli,
    no_orca: None,
    stub_reader_workers: FakeReaderWorkers,
    png_image: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[new] D7: outside Orca, a key without `[vision] reader = "api"` is still no reader."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")

    error = cli.fail("import", "--path", str(png_image), "--dry-run")

    assert error["code"] == "vision_unavailable"
    assert error["metadata"]["reason"] == "no_reader"
    assert stub_reader_workers.starts == []


# --- D8: API reader stays available -------------------------------------------------------------


def _stub_vision(monkeypatch: pytest.MonkeyPatch) -> Any:
    from test_image_import import ONE_DECISION, StubVision

    from orca_planner.interfaces.cli import bootstrap

    vision = StubVision(spec=ONE_DECISION)
    monkeypatch.setattr(bootstrap, "build_vision_reader", lambda *a, **k: vision, raising=False)
    return vision


def test_d8_api_reader_setting_beats_the_worker_inside_orca(
    cli: Cli,
    orca_env: OrcaEnv,
    stub_reader_workers: FakeReaderWorkers,
    png_image: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[new] D8, AC4: `[vision] reader = "api"` plus a key selects the API adapter, not the worker."""
    vision = _stub_vision(monkeypatch)
    monkeypatch.setenv("ORCA_PLANNER_VISION_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    config('[vision]\nreader = "api"\n')

    result = cli.ok("import", "--path", str(png_image), "--id", "release", "--dry-run")

    assert result["reader"].startswith("vision:")
    assert len(vision.calls) == 1
    assert stub_reader_workers.starts == []
    assert orca_env.starts == []


# --- D9: timeout, --no-wait, --result -----------------------------------------------------------


def test_d9_blocking_import_times_out_with_next_steps_and_releases(
    cli: Cli,
    orca_env: OrcaEnv,
    no_key: None,
    stub_reader_workers: FakeReaderWorkers,
    png_image: Path,
) -> None:
    """[new] D9a: --timeout 1 on a worker that never finishes -> vision_worker_timeout, released."""
    stub_reader_workers.mode = "running"

    error = cli.fail("import", "--path", str(png_image), "--dry-run", "--timeout", "1")

    assert error["code"] == "vision_worker_timeout"
    assert "within 1 seconds" in error["message"]
    assert any("--no-wait" in s for s in error["next_steps"])
    assert stub_reader_workers.releases == stub_reader_workers.handles != []


def test_d9_no_wait_returns_a_handle_and_result_reports_each_state(
    cli: Cli,
    orca_env: OrcaEnv,
    no_key: None,
    stub_reader_workers: FakeReaderWorkers,
    diagram_calls: list[Any],
    png_image: Path,
) -> None:
    """[new] D9b/c: --no-wait prints a handle; --result is running, then done with the diagram."""
    stub_reader_workers.mode = "running"

    started = cli.ok("import", "--path", str(png_image), "--id", "wf", "--dry-run", "--no-wait")

    handle = started["handle"]
    assert handle and handle.startswith("rd-")
    assert (started["status"], started["diagram"], started["error"]) == ("running", None, None)
    assert len(stub_reader_workers.starts) == 1
    assert diagram_calls == []

    running = cli.ok("import", "--result", handle)
    assert (running["handle"], running["status"], running["diagram"]) == (handle, "running", None)

    stub_reader_workers.mode = "done"
    done = cli.ok("import", "--result", handle)
    assert done["status"] == "done"
    assert {n["label"] for n in done["diagram"]["nodes"]} == {"Start", "Ok?", "Done", "Fix"}
    assert len(diagram_calls) == 1


def test_d9_result_of_a_failed_job_is_an_error_envelope(
    cli: Cli,
    orca_env: OrcaEnv,
    no_key: None,
    stub_reader_workers: FakeReaderWorkers,
    png_image: Path,
) -> None:
    """[new] D9c, D-011: a failed job is ok:false, exit 1, vision_worker_failed with the handle."""
    stub_reader_workers.mode = "failed"
    handle = cli.ok("import", "--path", str(png_image), "--dry-run", "--no-wait")["handle"]

    error = cli.fail("import", "--result", handle)

    assert error["code"] == "vision_worker_failed"
    assert error["metadata"] == {"reason": "worker_reported", "handle": handle, "status": "failed"}
    assert error["next_steps"]
    assert stub_reader_workers.releases == [handle]


def test_d9_unknown_and_invalid_handles_are_typed_errors(
    cli: Cli, orca_env: OrcaEnv, no_key: None, stub_reader_workers: FakeReaderWorkers
) -> None:
    """[new] D9c: an unknown handle is vision_worker_failed/unknown_handle; a malformed one is invalid."""
    unknown = cli.fail("import", "--result", "rd-ab12cd34")
    assert unknown["code"] == "vision_worker_failed"
    assert unknown["metadata"]["reason"] == "unknown_handle"
    assert unknown["metadata"]["status"] == "failed"

    invalid = cli.fail("import", "--result", "../not a handle")
    assert invalid["code"] == "invalid_read_handle"
    assert invalid["next_steps"]


def test_d9_no_wait_without_a_worker_need_is_done_with_the_diagram(
    cli: Cli, orca_env: OrcaEnv, no_key: None, stub_reader_workers: FakeReaderWorkers
) -> None:
    """[new] D9b: a parseable SVG needs no worker: handle null, status done, diagram present."""
    shutil.copy(FIXTURES / "linear.svg", "linear.svg")

    result = cli.ok("import", "--path", "linear.svg", "--id", "linear", "--dry-run", "--no-wait")

    assert (result["handle"], result["status"]) == (None, "done")
    assert [n["key"] for n in result["diagram"]["nodes"]] == ["a", "b", "c"]
    assert stub_reader_workers.starts == []


@pytest.mark.parametrize(
    "extra",
    [
        pytest.param(["--path", "one-decision.png"], id="result-with-path"),
        pytest.param(["--diagram", "flow.mmd"], id="result-with-diagram"),
        pytest.param(["--no-wait"], id="result-with-no-wait"),
        pytest.param(["--model", "gpt-6-luna"], id="result-with-model"),
        pytest.param(["--placement", "child"], id="result-with-placement"),
        pytest.param(["--yes"], id="result-with-yes"),
    ],
)
def test_d9_result_is_exclusive_with_the_other_options(
    extra: list[str],
    cli: Cli,
    orca_env: OrcaEnv,
    no_key: None,
    stub_reader_workers: FakeReaderWorkers,
    png_image: Path,
) -> None:
    """[new] D9c, contract 7: --result with any other option is a usage error (exit 2)."""
    stub_reader_workers.mode = "running"
    handle = cli.ok("import", "--path", str(png_image), "--dry-run", "--no-wait")["handle"]
    assert cli.ok("import", "--result", handle)["status"] == "running"

    cli.fail("import", "--result", handle, *extra, code=2)


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["--no-wait", "--timeout", "5"], id="timeout-with-no-wait"),
        pytest.param(["--timeout", "0"], id="timeout-below-minimum"),
    ],
)
def test_d9_timeout_options_are_validated(
    args: list[str],
    cli: Cli,
    orca_env: OrcaEnv,
    no_key: None,
    stub_reader_workers: FakeReaderWorkers,
    png_image: Path,
) -> None:
    """[new] D9a, contract 7: --timeout needs >= 1 and cannot be combined with --no-wait."""
    assert cli.ok("import", "--path", str(png_image), "--dry-run", "--timeout", "30")["dry_run"]

    cli.fail("import", "--path", str(png_image), "--dry-run", *args, code=2)


# --- D10: guards --------------------------------------------------------------------------------


def test_d10_svg_with_shapes_is_read_without_a_model_even_inside_orca(
    cli: Cli, orca_env: OrcaEnv, no_key: None, stub_reader_workers: FakeReaderWorkers
) -> None:
    """[guard] D10: a parseable SVG starts no worker and says reader svg."""
    shutil.copy(FIXTURES / "linear.svg", "linear.svg")

    result = cli.ok("import", "--path", "linear.svg", "--id", "linear", "--dry-run")

    assert result["reader"] == "svg"
    assert stub_reader_workers.starts == []
    assert orca_env.starts == []


def test_d10_import_diagram_output_is_byte_identical_to_the_snapshot(
    cli: Cli, no_key: None
) -> None:
    """[guard] D10: `import --diagram` on the linear.svg diagram prints the same bytes as before."""
    shutil.copy(FIXTURES / "linear.svg", "linear.svg")
    mermaid = cli.ok("import", "--path", "linear.svg", "--id", "linear", "--dry-run")["mermaid"]
    Path("linear.mmd").write_text(mermaid + "\n")

    out = cli.text("import", "--diagram", "linear.mmd", "--id", "linear", "--dry-run", "--json")

    assert out == (SNAPSHOTS / "import_diagram_linear.json").read_text()


def test_d10_canned_mermaid_is_importable_as_a_diagram(cli: Cli, no_key: None) -> None:
    """[guard] The canned worker output is valid input for the existing --diagram import."""
    Path("canned.mmd").write_text(CANNED_MERMAID + "\n")

    result = cli.ok("import", "--diagram", "canned.mmd", "--id", "canned", "--dry-run")

    assert {n["label"]: n["kind"] for n in result["nodes"]} == {
        "Start": "task",
        "Ok?": "decision",
        "Done": "task",
        "Fix": "task",
    }
