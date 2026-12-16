import contextlib
import io
import json
import os
import shutil
import stat
import struct
import sys
import tempfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest


@pytest.fixture(autouse=True, params=["file", "sqlite"])
def backend(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """Run every test against each storage backend; subprocesses inherit the choice."""
    monkeypatch.setenv("ORCA_PLANNER_BACKEND", request.param)
    return str(request.param)


EXAMPLE = Path(__file__).parents[1] / "examples/feature-tdd"


_template: list[Path] = []


def install_feature_tdd() -> None:
    """Add the feature-tdd example to the user workflow store with the public commands, as
    `examples/feature-tdd/install.sh` does. The commands run once into a template folder;
    later calls copy it, which keeps the suite fast without changing what is installed."""
    if not _template:
        _template.append(_run_install(Path(tempfile.mkdtemp(prefix="feature-tdd-"))))
    shutil.copytree(_template[0], os.environ["ORCA_PLANNER_HOME"], dirs_exist_ok=True)


def _run_install(home: Path) -> Path:
    from orca_planner.interfaces.cli.app import run

    saved, cwd = os.environ.get("ORCA_PLANNER_HOME"), Path.cwd()
    os.environ["ORCA_PLANNER_HOME"] = str(home)
    os.chdir(home)
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            for file in sorted((EXAMPLE / "steps").glob("*.yaml")):
                code = run(
                    ["step-definition", "create", file.stem, "--from", str(file), "--user", "--yes"]
                )
                assert code == 0, out.getvalue()
            workflow = str(EXAMPLE / "feature-tdd.yaml")
            code = run(["workflow", "create", "feature-tdd", "--from", workflow, "--user", "--yes"])
            assert code == 0, out.getvalue()
    finally:
        os.chdir(cwd)
        if saved is None:
            os.environ.pop("ORCA_PLANNER_HOME", None)
        else:
            os.environ["ORCA_PLANNER_HOME"] = saved
    return home


# --- image-import-worker fixtures ----------------------------------------------------------------

CANNED_MERMAID = """flowchart TD
  start[Start]
  ok{Ok?}
  done[Done]
  fix[Fix]
  start --> ok
  ok -->|yes| done
  ok -->|no| fix"""

ORCA_ENV_VARS = ("ORCA_TERMINAL_HANDLE", "ORCA_DEV_REPO_ROOT", "ORCA_CLI_COMMAND")

FAKE_ORCA_LOGGER = """\
import json, os, sys

args = sys.argv[1:]
verb = args[1] if len(args) > 1 else ""
stdin = sys.stdin.read() if verb == "worker-start" else ""
with open(os.environ["FAKE_ORCA_LOG"], "a") as log:
    log.write(json.dumps({"argv": args, "stdin": stdin}) + "\\n")
if verb == "worker-start":
    result = {"taskId": "task_1", "dispatchId": "ctx_1", "workspace": "repo::/worktrees/reader"}
elif verb == "run-create":
    result = {"run": {"id": "run_1"}, "id": "run_1", "runId": "run_1"}
else:
    result = {}
print(json.dumps({"ok": True, "result": result}))
"""


def tiny_png() -> bytes:
    """A valid 1x1 PNG, built from scratch so the suite needs no image library."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\x00\xff\xff\xff")
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")
    )


@pytest.fixture(autouse=True)
def _never_reach_real_orca(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever Orca session runs the suite, no test may start a real Orca worker."""
    for name in ORCA_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def cli_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolated working folder and stores, outside Orca, with no way to reach a model provider."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    for name in (
        "ORCA_PLANNER_STORE",
        "ORCA_PLANNER_ENV_FILE",
        "ORCA_PLANNER_PROJECT",
        "ORCA_PLANNER_VISION_PROVIDER",
        "ORCA_PLANNER_VISION_MODEL",
        "ANTHROPIC_API_KEY",
        *ORCA_ENV_VARS,
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EDITOR", "false")
    monkeypatch.setenv("VISUAL", "false")
    return tmp_path


@pytest.fixture
def no_key(cli_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No Anthropic API key in the environment."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.fixture
def no_orca(cli_env: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Not inside Orca: no ORCA_* variables and no `orca` executable on PATH."""
    for name in ORCA_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))


@dataclass
class OrcaEnv:
    """A fake `orca` executable that logs every invocation (argv and stdin) and answers ok."""

    log: Path

    @property
    def calls(self) -> list[dict[str, Any]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    @property
    def starts(self) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["argv"][1:2] == ["worker-start"]]


@pytest.fixture
def orca_env(cli_env: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> OrcaEnv:
    """Inside an Orca workspace: ORCA_* set and a logging fake `orca` is the Orca CLI."""
    script = tmp_path / "fake-orca"
    script.write_text(f"#!{sys.executable}\n{FAKE_ORCA_LOGGER}")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    log = tmp_path / "fake-orca.log"
    monkeypatch.setenv("ORCA_CLI_COMMAND", str(script))
    monkeypatch.setenv("ORCA_TERMINAL_HANDLE", "term_test")
    monkeypatch.setenv("FAKE_ORCA_LOG", str(log))
    return OrcaEnv(log)


def _text(value: Any) -> str:
    """The plain string of an enum or value object."""
    return str(getattr(value, "value", value))


@dataclass
class FakeReaderWorkers:
    """A fake `IReaderWorkers`: records start and release, answers poll by `mode`.

    `mode` is "done" (canned Mermaid), "running" (never finishes) or "failed".
    """

    mermaid: str = CANNED_MERMAID
    mode: str = "done"
    failure: str = "The image could not be read."
    starts: list[Any] = field(default_factory=list)
    releases: list[str] = field(default_factory=list)
    jobs: dict[str, Any] = field(default_factory=dict)

    async def start(self, request: Any) -> Any:
        from orca_planner.bounded_context.workflow.domain.value_objects.read_handle import (
            ReadHandle,
        )

        handle = ReadHandle(f"rd-{len(self.starts) + 1:08d}")
        self.starts.append(request)
        self.jobs[handle.value] = request.job
        return handle

    async def poll(self, handle: Any) -> Any:
        from orca_planner.bounded_context.workflow.application.ports.i_reader_workers import (
            ReaderPoll,
        )
        from orca_planner.bounded_context.workflow.domain.value_objects.read_status import (
            ReadStatus,
        )

        job = self.jobs.get(handle.value)
        if job is None:
            return ReaderPoll(
                status=ReadStatus.FAILED,
                job=None,
                mermaid=None,
                failure="Unknown handle.",
                reason="unknown_handle",
            )
        if self.mode == "failed":
            return ReaderPoll(
                status=ReadStatus.FAILED,
                job=job,
                mermaid=None,
                failure=self.failure,
                reason="worker_reported",
            )
        if self.mode == "done":
            return ReaderPoll(
                status=ReadStatus.DONE, job=job, mermaid=self.mermaid, failure=None, reason=None
            )
        return ReaderPoll(
            status=ReadStatus.RUNNING, job=job, mermaid=None, failure=None, reason=None
        )

    async def release(self, handle: Any) -> None:
        self.releases.append(handle.value)

    @property
    def handles(self) -> list[str]:
        return list(self.jobs)

    def model_of(self, index: int = 0) -> str:
        return _text(self.starts[index].config.model)

    def placement_of(self, index: int = 0) -> str:
        return _text(self.starts[index].config.placement)


@pytest.fixture
def stub_reader_workers(cli_env: Path, monkeypatch: pytest.MonkeyPatch) -> FakeReaderWorkers:
    """Install a fake `IReaderWorkers` through the composition root (no Orca is run)."""
    from orca_planner.interfaces.cli import bootstrap

    fake = FakeReaderWorkers()
    monkeypatch.setattr(bootstrap, "build_reader_workers", lambda *a, **k: fake, raising=False)
    return fake


@pytest.fixture
def png_image(cli_env: Path) -> Path:
    """A tiny valid PNG in the working folder (the stub reader never looks at the pixels)."""
    path = cli_env / "one-decision.png"
    path.write_bytes(tiny_png())
    return path


class Cli:
    """Black-box helper: run a command with --json and check status and envelope."""

    def __init__(self, capsys: pytest.CaptureFixture[str]) -> None:
        self.capsys = capsys

    def call(self, *args: str, code: int = 0) -> dict[str, Any]:
        from orca_planner.interfaces.cli.app import run

        status = run([*args, "--json"])
        out: dict[str, Any] = json.loads(self.capsys.readouterr().out)
        assert status == code, out
        assert out["ok"] is (code == 0), out
        return out

    def ok(self, *args: str) -> Any:
        return self.call(*args)["result"]

    def fail(self, *args: str, code: int = 1) -> Any:
        return self.call(*args, code=code)["error"]

    def text(self, *args: str, code: int = 0) -> str:
        from orca_planner.interfaces.cli.app import run

        status = run(list(args))
        captured = self.capsys.readouterr()
        assert status == code, captured
        return captured.out + captured.err


@pytest.fixture
def cli(capsys: pytest.CaptureFixture[str]) -> Cli:
    return Cli(capsys)
