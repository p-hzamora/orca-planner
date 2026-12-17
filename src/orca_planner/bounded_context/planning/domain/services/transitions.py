"""Derive the transition log from what changed in a task, so no use case can forget one."""

from orca_planner.bounded_context.planning.domain.entities.event import TaskEvent
from orca_planner.bounded_context.planning.domain.entities.step import Step
from orca_planner.bounded_context.planning.domain.entities.task import Task


def transitions(before: Task | None, after: Task, cause: str | None = None) -> list[TaskEvent]:
    """Everything that changed between two states of one task, in a stable order.

    `cause` names the node the command addressed; a gate resolved on any other node was
    settled by the task itself (a workflow rule or evidence), not by a person.
    """
    events: list[TaskEvent] = []
    if before is None:
        detail = {"hitl": str(after.hitl).lower()}
        if after.workflow is not None:
            detail["workflow"] = after.workflow.ref
            detail.update({f"param.{k}": v for k, v in after.workflow.params.items()})
        events.append(TaskEvent(kind="created", detail=detail))
    elif before.request != after.request or before.workflow != after.workflow:
        edited = {
            "workflow": after.workflow.ref if after.workflow else "",
            "request": "changed" if before.request != after.request else "kept",
        }
        if after.workflow is not None:
            edited.update({f"param.{k}": v for k, v in after.workflow.params.items()})
        events.append(TaskEvent(kind="edited", detail=edited))
    old_steps = before.steps if before else {}
    for key, step in after.steps.items():
        if key not in old_steps and step.spec.split_from is None:
            events.append(TaskEvent(kind="step_added", node=key))
    if after.sealed and not (before and before.sealed):
        events.append(TaskEvent(kind="sealed", detail={"steps": str(len(after.steps))}))
    old_skipped = before.skipped if before else frozenset()
    for key, step in after.steps.items():
        old = old_steps.get(key)
        if step.children and not (old and old.children):
            events.append(
                TaskEvent(
                    kind="split",
                    node=key,
                    detail={
                        "children": ", ".join(step.children),
                        "reason": step.split_reason or "",
                    },
                )
            )
        events += _attempt_events(key, old, step)
        if key in after.skipped and key not in old_skipped:
            events.append(TaskEvent(kind="skipped", node=key))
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
            events.append(TaskEvent(kind="looped", node=key, detail=detail))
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
                TaskEvent(
                    kind="approved" if gate.kind == "approval" else "decided",
                    node=key,
                    detail=detail,
                )
            )
    return events


def _attempt_events(key: str, before: Step | None, step: Step) -> list[TaskEvent]:
    old = before.attempts if before else []
    events: list[TaskEvent] = []
    for i, attempt in enumerate(step.attempts):
        prior = old[i] if i < len(old) else None
        ids = {"assignment": attempt.assignment}
        if prior is None:
            events.append(
                TaskEvent(kind="claimed", node=key, detail=ids | {"worker": attempt.worker})
            )
        if (
            attempt.dispatch
            and attempt.dispatch.dispatch_id
            and not (prior and prior.dispatch and prior.dispatch.dispatch_id)
        ):
            events.append(
                TaskEvent(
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
            events.append(TaskEvent(kind="completed", node=key, detail=ids))
        if attempt.failure and not (prior and prior.failure):
            events.append(
                TaskEvent(kind="failed", node=key, detail=ids | {"reason": attempt.failure})
            )
    if before is not None and step.generation > before.generation:
        # A failed attempt is retried; anything else runs again because a branch looped.
        failed = before.current is not None and before.current.failure is not None
        events.append(
            TaskEvent(
                kind="retried" if failed else "reopened",
                node=key,
                detail={"generation": str(step.generation)},
            )
        )
    return events
