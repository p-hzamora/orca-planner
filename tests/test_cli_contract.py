import json
import sqlite3
from pathlib import Path

import pytest

from plot.interfaces.cli.app import run
from plot.interfaces.cli.bootstrap import CliState


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PLOT_STORE", raising=False)
    monkeypatch.delenv("PLOT_ENV_FILE", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


def test_retries_and_confirmation(capsys: pytest.CaptureFixture[str]) -> None:
    Path("request").write_text("Import CSV")
    args = ["plan", "create", "csv", "request", "--json"]
    assert run(args) == 2
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["code"] == "confirmation_required"
    assert error["next_steps"]
    assert not Path(".plot.sqlite3").exists()
    for outcome in ("saved", "unchanged"):
        assert run([*args, "--yes"]) == 0
        assert json.loads(capsys.readouterr().out)["result"]["outcome"] == outcome
    assert run(["plan", "show", "csv"]) == 0
    assert capsys.readouterr().out.startswith("Plan csv")


@pytest.mark.parametrize("args", [["--help"], ["--version"], ["plan", "show", "--help"]])
def test_eager_options_skip_configuration(args: list[str]) -> None:
    assert run(["--env-file", "missing.env", *args]) == 0
    assert not Path(".plot.sqlite3").exists()


def test_usage_and_text_error_streams(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(["--env-file", "missing", "show", "--json"]) == 2
    output = capsys.readouterr()
    assert json.loads(output.out)["error"]["code"] == "invalid_usage"
    assert output.err == ""
    assert run(["show", "absent"]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "next:" in output.err


def test_old_database_and_settings(capsys: pytest.CaptureFixture[str]) -> None:
    Path("test.env").write_text("PLOT_STORE=legacy.db\n")
    with sqlite3.connect("legacy.db") as db:
        db.execute("CREATE TABLE plans (id TEXT PRIMARY KEY, document TEXT)")
        db.execute(
            "INSERT INTO plans VALUES (?,?)",
            (
                "csv",
                json.dumps(
                    {
                        "id": "csv",
                        "request": "Import CSV",
                        "specification": "Handle empty input",
                        "cases": [{"request": "empty file", "design": None}],
                    }
                ),
            ),
        )
    assert run(["--env-file", "test.env", "plan", "show", "csv", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["pending_cases"] == [1]
    Path("design").write_text("Check zero rows")
    assert run(["--store", "legacy.db", "cover", "csv", "1", "design", "--json", "--yes"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["next_step"] == "decomposition"


def test_interrupted(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupted(self: CliState) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(CliState, "build", interrupted)
    assert run(["show", "csv"]) == 130


def test_guide_lookup(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(["skills", "get", "plot", "--json"]) == 0
    assert "plot plan specify" in json.loads(capsys.readouterr().out)["result"]["content"]
    assert run(["skills", "get", "missing", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["metadata"] == {"available": ["plot"]}


@pytest.mark.parametrize("args", [["specify", "csv", "spec"], ["cover", "csv", "1", "design"]])
def test_unconfirmed_writes_skip_bootstrap(
    args: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(["--env-file", "missing.env", *args, "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "confirmation_required"
    assert not Path(".plot.sqlite3").exists()


def test_unexpected_error_is_logged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(self: CliState) -> None:
        raise RuntimeError("internal detail")

    monkeypatch.setattr(CliState, "build", fail)
    assert run(["show", "csv", "--json"]) == 1
    output = capsys.readouterr()
    assert json.loads(output.out)["error"]["code"] == "CMN-500"
    assert "internal detail" not in output.out
    assert "internal detail" in Path("state/plot/errors.log").read_text()
