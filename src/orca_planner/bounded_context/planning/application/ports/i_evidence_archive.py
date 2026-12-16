from typing import Protocol


class IEvidenceArchive(Protocol):
    def keep(
        self, task_id: str, step: str, assignment: str, outputs: dict[str, str]
    ) -> dict[str, str]:
        """Copy every output that names a local file or directory into the task's evidence.

        Returns the outputs with those references replaced by the archived copies; other
        references (URLs, branch names, text) are returned unchanged. The same input always
        gives the same result, so retried completions stay idempotent.

        Refuses, before copying anything, an output that names an existing path inside the
        plan store (`OutputInPlanStore`) or a directory that contains the store (`StoreError`).
        When it refuses, nothing is copied.

        Raises:
            OutputInPlanStore: If an existing output is inside the plan store.
            StoreError: If a directory output contains the store or the copy fails.
        """
        ...

    def count(self, task_id: str) -> int:
        """Regular files in the task's evidence; 0 when there are none. Changes nothing."""
        ...

    def discard(self, task_id: str) -> int:
        """Remove the task's evidence and return how many files it held. Idempotent."""
        ...
