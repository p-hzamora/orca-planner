"""Who a task would like to run it: an Orca agent id and an effort level. A suggestion only."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkerPreference:
    agent: str | None = None
    effort: str | None = None


def with_default(
    declared: WorkerPreference | None, default: WorkerPreference | None
) -> WorkerPreference | None:
    """The declared worker, or the project default when it names no agent.

    A declared effort without an agent keeps its effort and takes the default agent.
    """
    if default is None or (declared is not None and declared.agent is not None):
        return declared
    effort = declared.effort if declared is not None and declared.effort else default.effort
    return WorkerPreference(agent=default.agent, effort=effort)
