"""How a task built from a workflow version ended: the evidence for promoting it."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, kw_only=True)
class RunRecord:
    task_id: str
    # Every step finished or was skipped on a branch that was not chosen.
    finished: bool
    # A step running a `verify` step definition completed, which needs evidence that every check passed.
    verified: bool
    failed_attempts: int = 0

    @property
    def passed(self) -> bool:
        return self.finished and self.verified
