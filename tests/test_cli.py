import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest


def planner(root: Path, *args: str, code: int = 0) -> dict[str, Any]:
    if args[0] in {"create", "specify", "cover"}:
        args = (*args, "--yes")
    process = subprocess.run(
        [sys.executable, "-m", "orca_planner", "--json", "plan", *args],
        cwd=root,
        text=True,
        capture_output=True,
        check=False,
    )
    assert process.returncode == code, (process.stdout, process.stderr)
    reply = json.loads(process.stdout)
    assert reply["ok"] is (code == 0)
    return reply["result" if code == 0 else "error"]


@pytest.fixture
def docs(tmp_path: Path) -> Path:
    for name in ("request", "spec", "design"):
        (tmp_path / name).write_text(f"# {name}\n\nDocument body.\n")
    return tmp_path


def test_resume_with_requested_cases(docs: Path) -> None:
    created = planner(
        docs,
        "create",
        "csv",
        "request",
        "--request-test",
        "duplicates",
        "--request-test",
        "empty file",
    )
    assert created["next_step"] == "specification"
    assert planner(docs, "cover", "csv", "1", "design", code=1)["code"] == "spec_required"
    specified = planner(docs, "specify", "csv", "spec")
    assert specified["next_step"] == "test_design"
    assert planner(docs, "cover", "csv", "3", "design", code=1)["code"] == "unknown_case"
    planner(docs, "cover", "csv", "1", "design")
    resumed = planner(docs, "show", "csv")
    assert resumed["pending_cases"] == [2]
    assert resumed["request"] == (docs / "request").read_text()
    assert resumed["specification"] == (docs / "spec").read_text()
    assert resumed["cases"][0]["design"] == (docs / "design").read_text()
    assert resumed["cases"][1]["request"] == "empty file"
    assert planner(docs, "cover", "csv", "2", "design")["next_step"] == "decomposition"


def test_skip_optional_step_and_protect_saved_work(docs: Path) -> None:
    planner(docs, "create", "csv", "request")
    assert planner(docs, "create", "csv", "spec", code=1)["code"] == "plan_exists"
    (docs / "blank").write_text(" \n")
    assert planner(docs, "specify", "csv", "blank", code=1)["code"] == "empty_document"
    first = planner(docs, "specify", "csv", "spec")
    assert first["next_step"] == "decomposition"
    assert planner(docs, "specify", "csv", "spec") == {**first, "outcome": "unchanged"}
    assert planner(docs, "specify", "csv", "design", code=1)["code"] == "spec_exists"
    assert planner(docs, "show", "csv") == {**first, "outcome": "current"}


def test_missing_plan_is_read_only(docs: Path) -> None:
    assert planner(docs, "show", "missing", code=1)["code"] == "unknown_plan"
    assert not (docs / ".orca-planner").exists()


def test_two_writers_preserve_both_designs(docs: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    planner(
        docs, "create", "csv", "request", "--request-test", "empty", "--request-test", "duplicate"
    )
    planner(docs, "specify", "csv", "spec")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(planner, docs, "cover", "csv", str(n), "design") for n in (1, 2)]
        for result in results:
            result.result()
    assert planner(docs, "show", "csv")["next_step"] == "decomposition"
    assert planner(docs, "cover", "csv", "1", "spec", code=1)["code"] == "design_exists"
