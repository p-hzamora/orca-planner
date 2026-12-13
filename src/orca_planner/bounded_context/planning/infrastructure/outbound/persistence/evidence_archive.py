"""Task outputs copied next to the plan, so they outlive the worktree that produced them."""

import re
import shutil
from pathlib import Path

from orca_planner.bounded_context.planning.domain.entities.plan import PLAN_ID
from orca_planner.exceptions.planning_errors import StoreError

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


def _segment(value: str) -> str:
    return _UNSAFE.sub("_", value).lstrip(".") or "_"


class EvidenceArchive:
    """`<root>/plans/<plan>/evidence/<task>/<assignment>/<output>/<file name>`."""

    def __init__(self, root: Path) -> None:
        self.plans = root.resolve() / "plans"

    def keep(
        self, plan_id: str, task: str, assignment: str, outputs: dict[str, str]
    ) -> dict[str, str]:
        base = self.plans / _segment(plan_id) / "evidence" / _segment(task) / _segment(assignment)
        kept: dict[str, str] = {}
        for name, reference in outputs.items():
            source = Path(reference).expanduser() if reference.strip() else None
            if source is None or "\n" in reference:
                kept[name] = reference
                continue
            if not source.exists():
                # A retry after the worktree was removed: reuse the copy made the first time.
                earlier = base / _segment(name) / source.name
                kept[name] = str(earlier) if earlier.exists() else reference
                continue
            source = source.resolve()
            if source.is_relative_to(self.plans):
                kept[name] = str(source)  # already archived
                continue
            if source.is_dir() and self.plans.is_relative_to(source):
                raise StoreError(
                    f"Cannot archive output {name!r} from {source}: it contains the plan store, "
                    "so it would be copied into itself. Hand back a file or a directory "
                    "outside the store instead."
                )
            target = base / _segment(name) / source.name
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                if source.is_dir():
                    shutil.copytree(source, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(source, target)
            except OSError as error:
                raise StoreError(
                    f"Cannot archive output {name!r} from {source}: {error}"
                ) from error
            kept[name] = str(target)
        return kept

    def _evidence(self, plan_id: str) -> Path | None:
        if not PLAN_ID.fullmatch(plan_id):
            return None
        folder = self.plans / _segment(plan_id) / "evidence"
        if not folder.is_relative_to(self.plans) or not (folder.is_symlink() or folder.is_dir()):
            return None
        return folder

    @staticmethod
    def _files(folder: Path) -> int:
        # Symlinked directories are not followed.
        return sum(1 for path in folder.rglob("*") if path.is_file())

    def count(self, plan_id: str) -> int:
        """Regular files in the plan's evidence; 0 when there are none."""
        folder = self._evidence(plan_id)
        if folder is None or folder.is_symlink():
            return 0
        return self._files(folder)

    def discard(self, plan_id: str) -> int:
        """Remove the plan's evidence and return how many files it held."""
        folder = self._evidence(plan_id)
        if folder is None:
            return 0
        try:
            if folder.is_symlink():
                folder.unlink()
                return 0
            files = self._files(folder)
            shutil.rmtree(folder)
        except OSError as error:
            raise StoreError(f"Cannot remove the evidence of plan {plan_id!r}: {error}") from error
        try:
            folder.parent.rmdir()
        except OSError:
            pass  # still holds plan.json (file backend); the repository finishes the removal
        return files
