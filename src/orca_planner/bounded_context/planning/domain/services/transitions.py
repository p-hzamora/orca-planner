"""Derive the transition log from what changed in a plan, so no use case can forget one."""

from orca_planner.bounded_context.planning.domain.entities.event import PlanEvent
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.entities.task import Task


def transitions(before: Plan | None, after: Plan, cause: str | None = None) -> list[PlanEvent]:
    """Everything that changed between two states of one plan, in a stable order.

    `cause` names the node the command addressed; a gate resolved on any other node was
    settled by the plan itself (a workflow rule or evidence), not by a person.
    """
    events: list[PlanEvent] = []
    if before is None:
        detail = {"hitl": str(after.hitl).lower()}
        if after.workflow is not None:
            detail["workflow"] = after.workflow.ref
            detail.update({f"param.{k}": v for k, v in after.workflow.params.items()})
        events.append(PlanEvent(kind="created", detail=detail))
    old_tasks = before.tasks if before else {}
    for key, task in after.tasks.items():
        if key not in old_tasks and task.definition.split_from is None:
            events.append(PlanEvent(kind="task_added", node=key))
    if after.sealed and not (before and before.sealed):
        events.append(PlanEvent(kind="sealed", detail={"tasks": str(len(after.tasks))}))
    old_skipped = before.skipped if before else frozenset()
    for key, task in after.tasks.items():
        old = old_tasks.get(key)
        if task.children and not (old and old.children):
            events.append(
                PlanEvent(
                    kind="split",
                    node=key,
                    detail={
                        "children": ", ".join(task.children),
                        "reason": task.split_reason or "",
                    },
                )
            )
        events += _attempt_events(key, old, task)
        if key in after.skipped and key not in old_skipped:
            events.append(PlanEvent(kind="skipped", node=key))
    old_gates = before.gates if before else {}
    for key, gate in after.gates.items():
        previous = old_gates.get(key)
        if previous is not None and gate.rounds > previous.rounds and gate.looped:
            detail = {
                "branch": gate.looped,
                "to": ", ".join(gate.loops.get(gate.looped, ())),
                "round": f"{gate.rounds} of {gate.max_loops}",
                "by": "agent" if gate.decider == "agent" else "person",
            }
            if gate.reason:
                detail["reason"] = gate.reason
            events.append(PlanEvent(kind="looped", node=key, detail=detail))
            continue
        if gate.resolution is not None and (previous is None or previous.resolution is None):
            if key != cause:
                by = "rule" if gate.kind == "decision" else "evidence"
            else:
                by = "agent" if gate.decider == "agent" else "person"
            detail = {"resolution": gate.resolution, "by": by}
            if gate.reason:
                detail["reason"] = gate.reason
            events.append(
                PlanEvent(
                    kind="approved" if gate.kind == "approval" else "decided",
                    node=key,
                    detail=detail,
                )
            )
    return events


def _attempt_events(key: str, before: Task | None, task: Task) -> list[PlanEvent]:
    old = before.attempts if before else []
    events: list[PlanEvent] = []
    for i, attempt in enumerate(task.attempts):
        prior = old[i] if i < len(old) else None
        ids = {"assignment": attempt.assignment}
        if prior is None:
            events.append(
                PlanEvent(kind="claimed", node=key, detail=ids | {"worker": attempt.worker})
            )
        if (
            attempt.dispatch
            and attempt.dispatch.dispatch_id
            and not (prior and prior.dispatch and prior.dispatch.dispatch_id)
        ):
            events.append(
                PlanEvent(
                    kind="dispatched",
                    node=key,
                    detail=ids
                    | {
                        "dispatch": attempt.dispatch.dispatch_id,
                        "workspace": attempt.dispatch.workspace or "",
                    },
                )
            )
        if attempt.evidence and not (prior and prior.evidence):
            events.append(PlanEvent(kind="completed", node=key, detail=ids))
        if attempt.failure and not (prior and prior.failure):
            events.append(
                PlanEvent(kind="failed", node=key, detail=ids | {"reason": attempt.failure})
            )
    if before is not None and task.generation > before.generation:
        # A failed attempt is retried; anything else runs again because a branch looped.
        failed = before.current is not None and before.current.failure is not None
        events.append(
            PlanEvent(
                kind="retried" if failed else "reopened",
                node=key,
                detail={"generation": str(task.generation)},
            )
        )
    return events
