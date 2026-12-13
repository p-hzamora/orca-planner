import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from orca_planner.interfaces.cli.app import run
from orca_planner.interfaces.cli.bootstrap import CliState


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    monkeypatch.delenv("ORCA_PLANNER_ENV_FILE", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


def test_retries_and_confirmation(capsys: pytest.CaptureFixture[str]) -> None:
    Path("request").write_text("Import CSV")
    args = ["plan", "create", "csv", "request", "--no-hitl", "--json"]
    assert run(args) == 2
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["code"] == "confirmation_required"
    assert error["next_steps"]
    assert not Path(".orca-planner").exists()
    for outcome in ("saved", "unchanged"):
        assert run([*args, "--yes"]) == 0
        assert json.loads(capsys.readouterr().out)["result"]["outcome"] == outcome
    assert run(["plan", "show", "csv"]) == 0
    assert capsys.readouterr().out.startswith("Plan csv")


@pytest.mark.parametrize("args", [["--help"], ["--version"], ["plan", "show", "--help"]])
def test_eager_options_skip_configuration(args: list[str]) -> None:
    assert run(["--env-file", "missing.env", *args]) == 0
    assert not Path(".orca-planner").exists()


def test_usage_and_text_error_streams(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(["--env-file", "missing", "plan", "show", "--json"]) == 2
    output = capsys.readouterr()
    assert json.loads(output.out)["error"]["code"] == "invalid_usage"
    assert output.err == ""
    assert run(["plan", "show", "absent"]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "next:" in output.err


def test_settings_file_selects_the_store(capsys: pytest.CaptureFixture[str]) -> None:
    Path("test.env").write_text("ORCA_PLANNER_STORE=chosen.db\n")
    Path("request").write_text("Import CSV")
    args = ["--env-file", "test.env", "plan", "create", "csv", "request", "--hitl", "--yes"]
    args.append("--json")
    assert run(args) == 0
    capsys.readouterr()
    assert Path("chosen.db").exists()
    assert not Path(".orca-planner").exists()
    assert run(["--store", "chosen.db", "plan", "show", "csv", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["next_step"] == "decomposition"


def test_plan_delete_is_listed_with_its_options(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. The command and its options are part of the CLI surface."""
    assert run(["plan", "--help"]) == 0
    assert "delete" in capsys.readouterr().out
    assert run(["plan", "delete", "--help"]) == 0
    help_text = capsys.readouterr().out
    for option in ("--force", "--yes", "-y", "--json"):
        assert option in help_text


def test_interrupted(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupted(self: CliState) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(CliState, "build", interrupted)
    assert run(["plan", "show", "csv"]) == 130


def test_guide_lookup(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(["skills", "get", "orca-planner", "--json"]) == 0
    assert "--workflow" in json.loads(capsys.readouterr().out)["result"]["content"]
    assert run(["skills", "get", "missing", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["metadata"] == {
        "available": ["orca-planner"]
    }


def test_guide_references(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(["skills", "list", "--json"]) == 0
    (guide,) = json.loads(capsys.readouterr().out)["result"]["guides"]
    names = [ref["name"] for ref in guide["references"]]
    assert {"plans", "tasks", "instructions", "programs", "store"} <= set(names)

    # Every reference the guide's table names exists, and each one is served.
    assert run(["skills", "get", "orca-planner", "--json"]) == 0
    content = json.loads(capsys.readouterr().out)["result"]["content"]
    for name in names:
        assert f"| `{name}` |" in content
        assert run(["skills", "get", "orca-planner", "--reference", name, "--json"]) == 0
        result = json.loads(capsys.readouterr().out)["result"]
        assert result["reference"] == name and result["content"].startswith("# ")

    assert run(["skills", "get", "orca-planner", "--reference", "nope", "--json"]) == 2
    assert "tasks" in json.loads(capsys.readouterr().out)["error"]["metadata"]["available"]


@pytest.mark.parametrize("args", [["plan", "seal", "csv"], ["task", "put", "csv", "task.json"]])
def test_unconfirmed_writes_skip_bootstrap(
    args: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(["--env-file", "missing.env", *args, "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "confirmation_required"
    assert not Path(".orca-planner").exists()


def test_unexpected_error_is_logged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(self: CliState) -> None:
        raise RuntimeError("internal detail")

    monkeypatch.setattr(CliState, "build", fail)
    assert run(["plan", "show", "csv", "--json"]) == 1
    output = capsys.readouterr()
    assert json.loads(output.out)["error"]["code"] == "CMN-500"
    assert "internal detail" not in output.out
    assert "internal detail" in Path("state/orca-planner/errors.log").read_text()


def test_skill_stub_install_status_uninstall(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "orca-planner"
    commands: list[list[str]] = []

    def npx(command: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        args = command[3:]
        commands.append(args)
        listed: list[dict[str, str]] = []
        if args[0] == "add":
            shutil.copytree(Path(args[1]) / "orca-planner", folder, dirs_exist_ok=True)
        elif args[0] == "remove":
            shutil.rmtree(folder)
        elif folder.exists():
            listed = [{"name": "orca-planner", "path": str(folder)}]
        return subprocess.CompletedProcess(command, 0, json.dumps(listed), "")

    monkeypatch.setattr(shutil, "which", lambda _: "npx")
    monkeypatch.setattr(subprocess, "run", npx)

    def skills(*args: str, code: int = 0) -> Any:
        assert run(["skills", *args, "--json"]) == code
        return json.loads(capsys.readouterr().out)

    def status(*args: str) -> str:
        (stub,) = skills(*args)["result"]["skills"]
        return str(stub["status"])

    assert status("status") == "missing"
    assert skills("install", code=2)["error"]["code"] == "confirmation_required"
    assert status("install", "--yes") == "current"
    (folder / "SKILL.md").write_text("old")
    assert status("status") == "stale"
    assert status("uninstall", "--yes") == "missing"
    assert status("uninstall", "--yes") == "missing"
    assert [c[0] for c in commands].count("remove") == 1

    monkeypatch.setattr(shutil, "which", lambda _: None)
    assert skills("status", code=2)["error"]["code"] == "npx_missing"
