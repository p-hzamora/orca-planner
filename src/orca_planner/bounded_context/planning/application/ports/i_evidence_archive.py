from typing import Protocol


class IEvidenceArchive(Protocol):
    def keep(
        self, plan_id: str, task: str, assignment: str, outputs: dict[str, str]
    ) -> dict[str, str]:
        """Copy every output that names a local file or directory into the plan's evidence.

        Returns the outputs with those references replaced by the archived copies; other
        references (URLs, branch names, text) are returned unchanged. The same input always
        gives the same result, so retried completions stay idempotent.
        """
        ...
