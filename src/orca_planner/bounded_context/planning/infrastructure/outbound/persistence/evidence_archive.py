"""Step outputs copied next to the task, so they outlive the worktree that produced them."""

import filecmp
import re
import shutil
from pathlib import Path

from orca_planner.bounded_context.planning.domain.entities.task import TASK_ID
from orca_planner.exceptions.planning_errors import OutputInPlanStore, StoreError

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


def _segment(value: str) -> str:
    return _UNSAFE.sub("_", value).lstrip(".") or "_"


class EvidenceArchive:
    """Copies step outputs under `<root>/tasks/<task>/evidence/<step>/<assignment>/`.

    A file output lands directly in that folder as `<file name>`. It falls back to
    `<output>/<file name>` when the flat path is unavailable: the name is taken by another
    output of the call, equals an output name, is a directory, or holds different bytes.
    Directory outputs always land in `<output>/<directory name>`.

    Attributes:
        root: Resolved store root. No output may live anywhere under it.
        tasks: Resolved folder holding every task's data, including its evidence.
    """

    def __init__(self, root: Path) -> None:
        self.root: Path = root.resolve()
        self.tasks: Path = self.root / "tasks"

    @staticmethod
    def _flat_free(base: Path, basename: str, names: frozenset[str], taken: set[str]) -> bool:
        return basename not in taken and basename not in names and not (base / basename).is_dir()

    def _earlier(
        self, base: Path, name: str, basename: str, names: frozenset[str], taken: set[str]
    ) -> Path | None:
        """Copy made by a previous attempt whose source is gone, if any."""
        nested = base / _segment(name) / basename
        if nested.exists():
            return nested
        flat = base / basename
        if flat.is_file() and basename not in names and basename not in taken:
            taken.add(basename)
            return flat
        return None

    def _target(
        self, base: Path, name: str, source: Path, names: frozenset[str], taken: set[str]
    ) -> Path:
        basename = source.name
        nested = base / _segment(name) / basename
        if source.is_dir() or nested.is_file():
            return nested
        flat = base / basename
        if self._flat_free(base, basename, names, taken) and (
            not flat.exists() or filecmp.cmp(source, flat, shallow=False)
        ):
            taken.add(basename)
            return flat
        return nested

    @staticmethod
    def _candidate(reference: str) -> Path | None:
        """Path named by a reference that exists on disk, if any."""
        if not reference.strip() or "\n" in reference:
            return None
        path = Path(reference).expanduser()
        return path if path.exists() else None

    def _validate(self, outputs: dict[str, str]) -> None:
        """Refuse the first output inside the store or containing it; writes nothing."""
        for name, reference in outputs.items():
            candidate = self._candidate(reference)
            if candidate is None:
                continue
            resolved = candidate.resolve()
            if resolved.is_relative_to(self.root):
                raise OutputInPlanStore(name, str(resolved), str(self.root))
            if resolved.is_dir() and self.root.is_relative_to(resolved):
                raise StoreError(
                    f"Cannot archive output {name!r} from {resolved}: it contains the plan store, "
                    "so it would be copied into itself. Hand back a file or a directory "
                    "outside the store instead."
                )

    def keep(
        self, task_id: str, step: str, assignment: str, outputs: dict[str, str]
    ) -> dict[str, str]:
        """Copy each output that points to an existing path and return the kept references.

        Every output is validated before anything is copied: on a refusal nothing is copied.

        Args:
            task_id: Task that owns the evidence.
            step: Step that produced the outputs.
            assignment: Assignment that produced the outputs.
            outputs: Output name to reference (usually a path).

        Returns:
            Output name to the archived path, or the original reference when nothing was copied.

        Raises:
            OutputInPlanStore: If an existing output is inside the plan store.
            StoreError: If a directory output contains the store or the copy fails.
        """
        self._validate(outputs)
        base = self.tasks / _segment(task_id) / "evidence" / _segment(step) / _segment(assignment)
        names = frozenset(_segment(key) for key in outputs)
        taken: set[str] = set()
        kept: dict[str, str] = {}
        for name, reference in outputs.items():
            source = Path(reference).expanduser() if reference.strip() else None
            if source is None or "\n" in reference:
                kept[name] = reference
                continue
            if not source.exists():
                # A retry after the worktree was removed: reuse the copy made the first time.
                earlier = self._earlier(base, name, source.name, names, taken)
                kept[name] = str(earlier) if earlier is not None else reference
                continue
            source = source.resolve()
            try:
                target = self._target(base, name, source, names, taken)
                target.parent.mkdir(parents=True, exist_ok=True)
                if source.is_dir():
                    shutil.copytree(source, target, dirs_exist_ok=True)
                elif not (target.is_file() and filecmp.cmp(source, target, shallow=False)):
                    shutil.copy2(source, target)
            except OSError as error:
                raise StoreError(
                    f"Cannot archive output {name!r} from {source}: {error}"
                ) from error
            kept[name] = str(target)
        return kept

    def _evidence(self, task_id: str) -> Path | None:
        if not TASK_ID.fullmatch(task_id):
            return None
        folder = self.tasks / _segment(task_id) / "evidence"
        if not folder.is_relative_to(self.tasks) or not (folder.is_symlink() or folder.is_dir()):
            return None
        return folder

    @staticmethod
    def _files(folder: Path) -> int:
        # Symlinked directories are not followed.
        return sum(1 for path in folder.rglob("*") if path.is_file())

    def count(self, task_id: str) -> int:
        """Regular files in the task's evidence; 0 when there are none."""
        folder = self._evidence(task_id)
        if folder is None or folder.is_symlink():
            return 0
        return self._files(folder)

    def discard(self, task_id: str) -> int:
        """Remove the task's evidence and return how many files it held."""
        folder = self._evidence(task_id)
        if folder is None:
            return 0
        try:
            if folder.is_symlink():
                folder.unlink()
                return 0
            files = self._files(folder)
            shutil.rmtree(folder)
        except OSError as error:
            raise StoreError(f"Cannot remove the evidence of task {task_id!r}: {error}") from error
        try:
            folder.parent.rmdir()
        except OSError:
            pass  # still holds task.json (file backend); the repository finishes the removal
        return files
