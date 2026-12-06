import re
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter

from orca_planner.bounded_context.planning.domain.entities.gate import Gate
from orca_planner.bounded_context.planning.domain.entities.task import (
    Attempt,
    Dispatch,
    Evidence,
    Task,
    TaskDefinition,
)
from orca_planner.exceptions.planning_errors import (
    EmptyDocument,
    InvalidIdentifier,
    WorkflowGate,
)

# Plan IDs name directories and branches, so they stay portable path segments. Lowercase
# only, so two IDs never collide on a case-insensitive filesystem.
PLAN_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


def require_text(value: str, label: str) -> None:
    if not value.strip():
        raise EmptyDocument(label)


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkflowPin:
    """The workflow version a plan was built from, with the parameter values it used."""

    ref: str
    params: dict[str, str] = field(default_factory=dict)


@dataclass
class Plan:
    id: str
    request: str
    # Human in the loop: approvals wait for a person and decisions may stay open until run
    # time. Without it, approvals pass on evidence and every decision is settled up front.
    hitl: bool
    workflow: WorkflowPin | None = None

    tasks: dict[str, Task] = field(default_factory=dict)
    sealed: bool = False
    gates: dict[str, Gate] = field(default_factory=dict)

    @classmethod
    def create(
        cls, plan_id: str, request: str, *, hitl: bool, workflow: WorkflowPin | None = None
    ) -> Plan:
        require_text(plan_id, "Plan ID")
        if not PLAN_ID.fullmatch(plan_id):
            raise InvalidIdentifier("Plan ID", plan_id)
        require_text(request, "Request")
        return cls(id=plan_id, request=request, hitl=hitl, workflow=workflow)

    @property
    def next_step(self) -> str:
        if self.sealed and all(self.status(k) in {"completed", "skipped"} for k in self.tasks):
            return "review"
        return "execution" if self.sealed else "decomposition"

    def put(self, definition: TaskDefinition) -> bool:
        definition.validate()
        previous = self.tasks.get(definition.id)
        if previous and previous.definition == definition:
            return False
        if self.sealed:
            raise WorkflowGate("The task graph is sealed.")
        self.tasks[definition.id] = Task(definition=definition)
        return True

    def seal(self) -> bool:
        if self.sealed:
            return False
        if not self.tasks:
            raise WorkflowGate("Define at least one task before sealing.")
        graph = {key: task.definition.requires for key, task in self.tasks.items()}
        graph.update({key: gate.requires for key, gate in self.gates.items()})
        for key, deps in graph.items():
            missing = set(deps).difference(graph)
            if missing:
                raise WorkflowGate(f"Task {key} has missing prerequisites: {sorted(missing)}.")
        try:
            tuple(TopologicalSorter(graph).static_order())
        except CycleError as error:
            raise WorkflowGate(f"Dependency cycle: {error.args[1]}.") from error
        open_decisions = [
            k for k, g in self.gates.items() if g.kind == "decision" and g.resolution is None
        ]
        if open_decisions and not self.hitl:
            raise WorkflowGate(
                f"Decisions {open_decisions} need a person. Create the plan with --hitl, "
                "or give each a resolve rule in the workflow.",
                {"decisions": open_decisions},
            )
        self.sealed = True
        self.settle()
        return True

    def settle(self) -> bool:
        """Without a human in the loop, pass every approval whose prerequisites are done.

        Each prerequisite task only completes with evidence for every one of its done-when
        checks, so an approval passes exactly when the work before it is proven.
        """
        if self.hitl or not self.sealed:
            return False
        changed = False
        progress = True
        while progress:
            progress = False
            for key, gate in self.gates.items():
                if (
                    gate.kind == "approval"
                    and gate.resolution is None
                    and key not in self.skipped
                    and not self._unfinished(gate.requires)
                ):
                    gate.resolution = "approved"
                    changed = progress = True
        return changed

    @property
    def skipped(self) -> frozenset[str]:
        """Nodes whose every incoming edge sits on a branch that was not chosen."""
        graph = {key: task.definition.requires for key, task in self.tasks.items()}
        graph.update({key: gate.requires for key, gate in self.gates.items()})
        skipped: set[str] = set()
        try:
            order = tuple(TopologicalSorter(graph).static_order())
        except CycleError:
            return frozenset()  # an unsealed draft; seal() reports the cycle
        for key in order:
            deps = graph.get(key, ())
            if deps and all(
                dep in skipped or (dep in self.gates and self.gates[dep].drops(key)) for dep in deps
            ):
                skipped.add(key)
        return frozenset(skipped)

    def status(self, key: str) -> str:
        return "skipped" if key in self.skipped else self.tasks[key].status

    def _unfinished(self, requires: tuple[str, ...]) -> tuple[str, ...]:
        skipped = self.skipped
        return tuple(dep for dep in requires if dep not in skipped and not self._done(dep))

    def _done(self, key: str) -> bool:
        # A gate is passed only once it is resolved and everything before it is done: a
        # decision settled up front by a workflow rule must not let its branch jump ahead.
        if key in self.gates:
            gate = self.gates[key]
            return gate.resolution is not None and not self._unfinished(gate.requires)
        return key in self.tasks and self.tasks[key].delivered is not None

    def blockers(self, key: str) -> tuple[str, ...]:
        if key in self.skipped:
            return ()
        return self._unfinished(self.tasks[key].definition.requires)

    @property
    def ready(self) -> tuple[str, ...]:
        skipped = self.skipped
        return tuple(
            key
            for key in self.tasks
            if self.sealed
            and key not in skipped
            and self.tasks[key].status == "pending"
            and not self.blockers(key)
        )

    def brief_inputs(self, key: str) -> dict[str, dict[str, str]]:
        if not self.sealed:
            raise WorkflowGate("Seal the task graph before exporting a brief.")
        if key not in self.tasks:
            raise WorkflowGate(f"Unknown task {key!r}.")
        blocked = self.blockers(key)
        if blocked:
            raise WorkflowGate(f"Task {key!r} is waiting on {list(blocked)}.")
        return {
            dep: dict(self.tasks[dep].delivered or {})
            for dep in self.tasks[key].definition.requires
            if dep in self.tasks and self.tasks[dep].delivered is not None
        }

    def _requires(self, key: str) -> tuple[str, ...]:
        if key in self.tasks:
            return self.tasks[key].definition.requires
        return self.gates[key].requires if key in self.gates else ()

    def artifacts(self, key: str) -> dict[str, str]:
        """Each input a step task declares, from the nearest upstream task that produced it.

        `request` falls back to the plan's request when no upstream task produced one.
        """
        definition = self.task(key).definition
        if definition.step is None:
            return {}
        order: list[str] = []
        frontier = list(definition.requires)
        while frontier:  # breadth first: nearer ancestors win
            following: list[str] = []
            for node in frontier:
                if node not in order:
                    order.append(node)
                    following.extend(self._requires(node))
            frontier = following
        found: dict[str, str] = {}
        for name in definition.inputs:
            for node in order:
                delivered = self.tasks[node].delivered if node in self.tasks else None
                if delivered and name in delivered:
                    found[name] = delivered[name]
                    break
            else:
                if name == "request":
                    found[name] = self.request
        return found

    def compile(self, definitions: list[TaskDefinition], gates: dict[str, Gate]) -> bool:
        """Store a whole harness and seal it; the same harness again changes nothing."""
        if self.sealed:
            same = {d.id: d for d in definitions} == {
                k: t.definition for k, t in self.tasks.items()
            }
            if (
                same
                and self.gates.keys() == gates.keys()
                and all(self.gates[k].same_shape(g) for k, g in gates.items())
            ):
                return False
            raise WorkflowGate("The task graph is sealed with a different harness.")
        for definition in definitions:
            self.put(definition)
        self.gates = gates
        return self.seal()

    def resolve(self, key: str, branch: str) -> bool:
        if not self.sealed:
            raise WorkflowGate("Seal the task graph before resolving decisions.")
        if key not in self.gates:
            raise WorkflowGate(f"Unknown decision or approval {key!r}.")
        if key in self.skipped:
            raise WorkflowGate(f"Node {key!r} lies on a branch that was not chosen.")
        if self.gates[key].kind == "approval" and not self.hitl:
            raise WorkflowGate(
                f"Approval {key!r} passes on evidence in a plan without a human in the loop."
            )
        waiting = self._unfinished(self.gates[key].requires)
        if waiting:
            raise WorkflowGate(f"Node {key!r} is waiting on {list(waiting)}.")
        changed = self.gates[key].resolve(branch)
        self.settle()
        return changed

    def task(self, key: str) -> Task:
        if key not in self.tasks:
            raise WorkflowGate(f"Unknown task {key!r}.")
        return self.tasks[key]

    def claim(self, key: str, assignment: str, worker: str) -> bool:
        require_text(assignment, "Assignment")
        require_text(worker, "Worker")
        task = self.task(key)
        attempt = task.current
        if attempt and attempt.assignment == assignment and attempt.worker == worker:
            return False
        if key not in self.ready:
            raise WorkflowGate(f"Task {key!r} is not ready to claim.")
        if any(previous.assignment == assignment for previous in task.attempts):
            raise WorkflowGate("Use a new assignment ID for each attempt.")
        task.attempts.append(
            Attempt(assignment=assignment, worker=worker, generation=task.generation)
        )
        return True

    def complete(self, key: str, assignment: str, evidence: Evidence) -> bool:
        task = self.task(key)
        attempt = task.assigned(assignment)
        if attempt.evidence == evidence:
            return False
        if task.status != "claimed":
            raise WorkflowGate(f"Task {key!r} is already settled.")
        for label, supplied, required in (
            ("output", evidence.outputs, task.definition.outputs),
            ("criterion", evidence.criteria, task.definition.criteria),
            ("GUI check", evidence.gui, task.definition.gui_checks),
        ):
            if set(supplied) != set(required):
                raise WorkflowGate(f"Expected {label} evidence for {list(required)}.")
        for section in (evidence.outputs, evidence.criteria, evidence.gui):
            for value in section.values():
                require_text(value, "Evidence")
        attempt.evidence = evidence
        self.settle()
        return True

    def fail(self, key: str, assignment: str, reason: str) -> bool:
        require_text(reason, "Failure reason")
        task = self.task(key)
        attempt = task.assigned(assignment)
        if attempt.failure == reason:
            return False
        if task.status != "claimed":
            raise WorkflowGate("Only an active assignment can report a failure.")
        attempt.failure = reason
        return True

    def retry(self, key: str, assignment: str) -> bool:
        task = self.task(key)
        if (
            task.status == "pending"
            and task.attempts
            and task.attempts[-1].assignment == assignment
            and task.attempts[-1].failure
        ):
            return False
        task.assigned(assignment)
        if task.status != "failed":
            raise WorkflowGate("Only a failed attempt can be retried.")
        task.generation += 1
        return True

    def reserve_dispatch(self, key: str, assignment: str, intent: Dispatch) -> bool:
        fresh = self.claim(key, assignment, intent.agent)
        attempt = self.task(key).assigned(assignment)
        if fresh:
            attempt.dispatch = intent
            return True
        old = attempt.dispatch
        if not old or (old.run, old.repo, old.agent, old.base) != (
            intent.run,
            intent.repo,
            intent.agent,
            intent.base,
        ):
            raise WorkflowGate("Assignment already exists with different placement.")
        return False

    def attach_dispatch(
        self, key: str, assignment: str, remote_task: str, dispatch_id: str, workspace: str
    ) -> bool:
        placement = self.task(key).assigned(assignment).dispatch
        if placement is None:
            raise WorkflowGate("Assignment has no Orca dispatch intent.")
        ids = (remote_task, dispatch_id, workspace)
        previous = placement.remote_task, placement.dispatch_id, placement.workspace
        if ids == previous:
            return False
        if placement.dispatch_id:
            raise WorkflowGate(
                "Conflicting Orca receipt. Inspect the assignment before proceeding."
            )
        placement.remote_task, placement.dispatch_id, placement.workspace = ids
        return True
