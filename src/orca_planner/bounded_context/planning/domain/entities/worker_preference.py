"""Who a task would like to run it: a model id and an effort level. A suggestion only."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkerPreference:
    """A declared worker suggestion.

    `agent` is a read-only legacy field kept so plans stored before this change
    load and save without loss (FR-13). It never selects a model; no new code sets it
    except the lossless input mapping (see D-N2).
    """

    model: str | None = None
    effort: str | None = None
    agent: str | None = None


def with_default(
    declared: WorkerPreference | None, default: WorkerPreference | None
) -> WorkerPreference | None:
    """The declared worker, or the project default when it names no model.

    A declared effort without a model keeps its effort and takes the default model.
    A legacy `agent` on the declaration is carried into the result, so the
    `MissingWorkerModel` message can still name it.
    """
    if default is None or (declared is not None and declared.model is not None):
        return declared
    effort = declared.effort if declared is not None and declared.effort else default.effort
    return WorkerPreference(
        model=default.model, effort=effort, agent=declared.agent if declared else None
    )
