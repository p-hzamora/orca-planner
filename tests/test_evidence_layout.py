"""Where EvidenceArchive.keep puts each output inside <plan>/evidence/<task>/<assignment>."""

import os
from pathlib import Path

import pytest
from _pending import pending

from orca_planner.bounded_context.planning.application.ports.i_evidence_archive import (
    IEvidenceArchive,
)
from orca_planner.bounded_context.planning.infrastructure.outbound.persistence.evidence_archive import (
    EvidenceArchive,
)
from orca_planner.exceptions.planning_errors import StoreError

PLAN, TASK, ASSIGNMENT = "p", "t", "a-1"
ERRORS = "orca_planner.exceptions.planning_errors"
ARCHIVES: dict[str, type[EvidenceArchive]] = {"evidence-archive": EvidenceArchive}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "store"


@pytest.fixture
def archive(root: Path) -> EvidenceArchive:
    return EvidenceArchive(root)


@pytest.fixture
def base(root: Path) -> Path:
    return root / "plans" / PLAN / "evidence" / TASK / ASSIGNMENT


def make_file(tmp_path: Path, folder: str, name: str, text: str) -> Path:
    path = tmp_path / "work" / folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def keep(archive: EvidenceArchive, outputs: dict[str, str]) -> dict[str, str]:
    return archive.keep(PLAN, TASK, ASSIGNMENT, outputs)


def test_a_file_output_is_archived_flat(
    archive: EvidenceArchive, base: Path, tmp_path: Path
) -> None:
    """kind: new"""
    source = make_file(tmp_path, "src/x", "route.ts", "export {}")
    result = keep(archive, {"implementation": str(source)})
    assert result == {"implementation": str(base / "route.ts")}
    assert (base / "route.ts").read_text() == "export {}"


def test_b_a_directory_output_keeps_its_output_folder(
    archive: EvidenceArchive, base: Path, tmp_path: Path
) -> None:
    """kind: guard"""
    source = make_file(tmp_path, "d", "f.txt", "hello").parent
    result = keep(archive, {"docs": str(source)})
    assert result == {"docs": str(base / "docs" / "d")}
    assert (base / "docs" / "d" / "f.txt").read_text() == "hello"


def test_c_same_basename_in_one_call_falls_back_for_the_later_output(
    archive: EvidenceArchive, base: Path, tmp_path: Path
) -> None:
    """kind: new"""
    one = make_file(tmp_path, "s1", "README.md", "first")
    two = make_file(tmp_path, "s2", "README.md", "second")
    result = keep(archive, {"one": str(one), "two": str(two)})
    assert result == {"one": str(base / "README.md"), "two": str(base / "two" / "README.md")}
    assert Path(result["one"]).read_text() == "first"
    assert Path(result["two"]).read_text() == "second"


def test_d_repeat_returns_same_paths_and_leaves_files(
    archive: EvidenceArchive, base: Path, tmp_path: Path
) -> None:
    """kind: new"""
    source = make_file(tmp_path, "s", "notes.md", "body")
    first = keep(archive, {"notes": str(source)})
    target = base / "notes.md"
    os.utime(target, ns=(10**9, 10**9))
    second = keep(archive, {"notes": str(source)})
    assert first == second == {"notes": str(target)}
    assert target.stat().st_mtime_ns == 10**9
    assert target.read_text() == "body"


def test_d_retry_with_deleted_source_returns_the_flat_copy(
    archive: EvidenceArchive, base: Path, tmp_path: Path
) -> None:
    """kind: new"""
    source = make_file(tmp_path, "s", "notes.md", "body")
    first = keep(archive, {"notes": str(source)})
    source.unlink()
    assert keep(archive, {"notes": str(source)}) == first == {"notes": str(base / "notes.md")}
    assert (base / "notes.md").read_text() == "body"


def test_d_retry_with_deleted_source_returns_the_fallback_copy(
    archive: EvidenceArchive, base: Path, tmp_path: Path
) -> None:
    """kind: new"""
    one = make_file(tmp_path, "s1", "README.md", "first")
    two = make_file(tmp_path, "s2", "README.md", "second")
    first = keep(archive, {"one": str(one), "two": str(two)})
    one.unlink()
    two.unlink()
    again = keep(archive, {"one": str(one), "two": str(two)})
    assert again == first
    assert again["one"] == str(base / "README.md")
    assert again["two"] == str(base / "two" / "README.md")


def test_d_retry_with_deleted_source_returns_the_old_layout_copy(
    archive: EvidenceArchive, base: Path, tmp_path: Path
) -> None:
    """kind: guard"""
    old = base / "request" / "request.md"
    old.parent.mkdir(parents=True)
    old.write_text("old")
    gone = tmp_path / "gone" / "request.md"
    assert keep(archive, {"request": str(gone)}) == {"request": str(old)}
    assert old.read_text() == "old"


def test_old_layout_copy_keeps_its_path_when_the_source_is_live(
    archive: EvidenceArchive, base: Path, tmp_path: Path
) -> None:
    """kind: guard. A repeat on a plan archived with the old layout stays at the old path."""
    old = base / "request" / "request.md"
    old.parent.mkdir(parents=True)
    old.write_text("old")
    source = make_file(tmp_path, "s", "request.md", "new")
    assert keep(archive, {"request": str(source)}) == {"request": str(old)}
    assert not (base / "request.md").exists()


def test_same_basename_across_two_calls_never_overwrites(
    archive: EvidenceArchive, base: Path, tmp_path: Path
) -> None:
    """kind: new"""
    s1 = make_file(tmp_path, "s1", "README.md", "first")
    s2 = make_file(tmp_path, "s2", "README.md", "second")
    first = keep(archive, {"one": str(s1)})
    second = keep(archive, {"two": str(s2)})
    assert first == {"one": str(base / "README.md")}
    assert second == {"two": str(base / "two" / "README.md")}
    assert Path(first["one"]).read_text() == "first"
    assert Path(second["two"]).read_text() == "second"


def test_reordered_repeat_keeps_every_path_and_content(
    archive: EvidenceArchive, base: Path, tmp_path: Path
) -> None:
    """kind: new"""
    s1 = make_file(tmp_path, "s1", "README.md", "first")
    s2 = make_file(tmp_path, "s2", "README.md", "second")
    first = keep(archive, {"one": str(s1), "two": str(s2)})
    assert first["one"] == str(base / "README.md")
    again = keep(archive, {"two": str(s2), "one": str(s1)})
    assert again == first
    assert Path(again["one"]).read_text() == "first"
    assert Path(again["two"]).read_text() == "second"


def test_a_file_named_like_an_output_is_not_taken_flat(
    archive: EvidenceArchive, base: Path, tmp_path: Path
) -> None:
    """kind: new. Output "request" holding request.md next to a file output named like it."""
    doc = make_file(tmp_path, "s1", "request", "plain")
    other = make_file(tmp_path, "s2", "request.md", "doc")
    result = keep(archive, {"request": str(doc), "spec": str(other)})
    assert result["spec"] == str(base / "request.md")
    assert result["request"] == str(base / "request" / "request")


def test_f_an_output_directory_holding_the_store_is_refused(
    archive: EvidenceArchive, root: Path, tmp_path: Path
) -> None:
    """kind: guard"""
    root.mkdir()
    with pytest.raises(StoreError, match="contains the plan store"):
        keep(archive, {"everything": str(tmp_path)})


def test_c_keep_refuses_an_output_in_the_store_before_copying(
    archive: EvidenceArchive, root: Path, base: Path, tmp_path: Path
) -> None:
    """kind: new. The in-store output is refused before the valid one listed first is copied."""
    refused = pending(ERRORS, "OutputInPlanStore")
    inside = base / "spec.md"
    inside.parent.mkdir(parents=True)
    inside.write_text("in the store")
    good = make_file(tmp_path, "s", "notes.md", "x")
    with pytest.raises(refused) as caught:
        keep(archive, {"good": str(good), "spec": str(inside)})
    assert caught.value.metadata == {
        "output": "spec",
        "path": str(inside.resolve()),
        "store": str((root / "plans").resolve()),
    }
    assert not (base / "notes.md").exists()


@pytest.mark.parametrize("implementation", ARCHIVES.values(), ids=ARCHIVES.keys())
def test_c_every_archive_refuses_an_in_store_output_and_copies_nothing(
    implementation: type[IEvidenceArchive], root: Path, base: Path, tmp_path: Path
) -> None:
    """kind: new. Port rule (contract D-001): an in-store output raises OutputInPlanStore."""
    refused = pending(ERRORS, "OutputInPlanStore")
    archive = implementation(root)  # type: ignore[call-arg]
    inside = base / "spec.md"
    inside.parent.mkdir(parents=True)
    inside.write_text("in the store")
    good = make_file(tmp_path, "s", "notes.md", "x")
    before = sorted(p.relative_to(root) for p in root.rglob("*"))
    with pytest.raises(refused) as caught:
        archive.keep(PLAN, TASK, ASSIGNMENT, {"good": str(good), "spec": str(inside)})
    assert caught.value.metadata["output"] == "spec"
    assert sorted(p.relative_to(root) for p in root.rglob("*")) == before
