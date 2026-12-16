"""A user-store step used by a workflow in another repo's project store counts as used there."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from orca_planner.interfaces.cli.app import run

PROBE = """id: probe
kind: task
description: Report what was found.
outputs: [report]
prompt: Report it.
done_when: [reported]
"""

CHECKS = """id: {id}
description: {description}
diagram: |
  flowchart TD
    run[Run]
nodes:
  run: {{uses: probe@1}}
"""


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("EDITOR", "false")
    monkeypatch.setenv("VISUAL", "false")
    for repo in ("a", "b"):
        (tmp_path / repo).mkdir()


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def write(name: str, text: str) -> str:
    Path(name).write_text(text)
    return name


def project_a_uses_probe(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> str:
    """Repo A: user step probe@1, project workflow checks@1 using it. Returns A's label path."""
    monkeypatch.chdir(tmp_path / "a")
    call(
        capsys,
        "step-definition",
        "create",
        "probe",
        "--from",
        write("probe.yaml", PROBE),
        "--user",
        "--yes",
    )
    text = CHECKS.format(id="checks", description="Run the probe.")
    call(capsys, "workflow", "create", "checks", "--from", write("checks.yaml", text), "--yes")
    return str((tmp_path / "a" / ".orca-planner").resolve())


def test_another_repos_workflow_protects_a_user_step(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    origin = project_a_uses_probe(capsys, tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path / "b")
    label = f"workflow:checks@1 ({origin})"
    assert call(capsys, "step-definition", "show", "probe@1")["pinned_by"] == [label]

    original = tmp_path / "home/steps/probe@1.yaml"
    before = original.read_text()
    edited = write("edited.yaml", PROBE.replace("Report it.", "Report it fully."))
    entry = call(capsys, "step-definition", "edit", "probe", "--from", edited, "--user", "--yes")
    assert (entry["outcome"], entry["step"]["version"]) == ("versioned", 2)
    assert original.read_text() == before

    error = call(capsys, "step-definition", "delete", "probe@1", "--user", "--yes", code=1)
    assert error["code"] == "in_use"
    assert error["metadata"]["pinned_by"] == {"probe@1": [label]}


def test_the_step_is_free_once_the_other_repo_stops_using_it(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_a_uses_probe(capsys, tmp_path, monkeypatch)
    call(capsys, "workflow", "delete", "checks", "--yes")
    monkeypatch.chdir(tmp_path / "b")
    assert call(capsys, "step-definition", "show", "probe@1")["pinned_by"] == []
    edited = write("edited.yaml", PROBE.replace("Report it.", "Report it fully."))
    entry = call(capsys, "step-definition", "edit", "probe", "--from", edited, "--user", "--yes")
    assert (entry["outcome"], entry["step"]["version"]) == ("saved", 1)
    assert call(capsys, "step-definition", "delete", "probe", "--user", "--yes")["versions"] == [1]


def test_a_removed_repo_is_ignored(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_a_uses_probe(capsys, tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path / "b")
    shutil.rmtree(tmp_path / "a")
    assert call(capsys, "step-definition", "show", "probe@1")["pinned_by"] == []
    assert call(capsys, "step-definition", "delete", "probe", "--user", "--yes")["versions"] == [1]


def test_a_project_registers_once(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    origin = project_a_uses_probe(capsys, tmp_path, monkeypatch)
    more = CHECKS.format(id="more", description="Run it again.")
    call(capsys, "workflow", "create", "more", "--from", write("more.yaml", more), "--yes")
    changed = CHECKS.format(id="checks", description="Run the probe twice.")
    call(capsys, "workflow", "edit", "checks", "--from", write("checks.yaml", changed), "--yes")
    (entry,) = (tmp_path / "home/projects").iterdir()
    assert entry.read_text().strip() == origin


def test_the_current_project_and_user_store_are_not_labelled(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_a_uses_probe(capsys, tmp_path, monkeypatch)
    shared = CHECKS.format(id="shared", description="Shared checks.")
    call(
        capsys,
        "workflow",
        "create",
        "shared",
        "--from",
        write("shared.yaml", shared),
        "--user",
        "--yes",
    )
    assert call(capsys, "step-definition", "show", "probe@1")["pinned_by"] == [
        "workflow:checks@1",
        "workflow:shared@1",
    ]


def test_saving_to_the_user_store_does_not_register(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path / "a")
    call(
        capsys,
        "step-definition",
        "create",
        "probe",
        "--from",
        write("probe.yaml", PROBE),
        "--user",
        "--yes",
    )
    shared = CHECKS.format(id="shared", description="Shared checks.")
    call(
        capsys,
        "workflow",
        "create",
        "shared",
        "--from",
        write("shared.yaml", shared),
        "--user",
        "--yes",
    )
    assert not (tmp_path / "home/projects").exists()


def test_latest_reports_whether_a_version_is_the_newest(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_a_uses_probe(capsys, tmp_path, monkeypatch)
    edited = write("edited.yaml", PROBE.replace("Report it.", "Report it fully."))
    call(capsys, "step-definition", "edit", "probe", "--from", edited, "--user", "--yes")
    old = call(capsys, "step-definition", "latest", "probe@1")
    assert (old["is_latest"], old["latest"], old["label"]) == (False, 2, "probe@1")
    new = call(capsys, "step-definition", "latest", "probe@2")
    assert (new["is_latest"], new["label"]) == (True, "probe@latest")
    assert call(capsys, "step-definition", "latest", "probe")["label"] == "probe@latest"
    assert call(capsys, "step-definition", "latest", "probe@9", code=1)["code"] == "unknown_step"


def test_prune_removes_old_versions_nothing_uses(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_a_uses_probe(capsys, tmp_path, monkeypatch)
    edited = write("edited.yaml", PROBE.replace("Report it.", "Report it fully."))
    call(capsys, "step-definition", "edit", "probe", "--from", edited, "--user", "--yes")

    kept = call(capsys, "step-definition", "prune", "probe", "--user", "--yes")
    assert kept["removed"] == []
    assert list(kept["kept"]) == ["probe@1"]

    call(capsys, "workflow", "delete", "checks", "--yes")
    pruned = call(capsys, "step-definition", "prune", "--user", "--yes")
    assert "probe@1" in pruned["removed"]
    assert call(capsys, "step-definition", "show", "probe")["versions"] == [2]
