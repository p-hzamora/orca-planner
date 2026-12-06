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
    DesignExists,
    EmptyDocument,
    InvalidIdentifier,
    SpecificationExists,
    SpecificationRequired,
    UnknownCase,
    WorkflowGate,
)

# Plan IDs name directories and branches, so they stay portable path segments. Lowercase
# only, so two IDs never collide on a case-insensitive filesystem.
PLAN_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


def require_text(value: str, label: str) -> None:
    if not value.strip():
        raise EmptyDocument(label)


@dataclass
class RequestedCase:
    request: str
    design: str | None = None


@dataclass
class Plan:
    id: str
    request: str
    specification: str | None = None
    cases: list[RequestedCase] = field(default_factory=list)

    tasks: dict[str, Task] = field(default_factory=dict)
    sealed: bool = False
    gates: dict[str, Gate] = field(default_factory=dict)

    @classmethod
    def create(cls, plan_id: str, request: str, cases: list[str]) -> Plan:
        require_text(plan_id, "Plan ID")
        if not PLAN_ID.fullmatch(plan_id):
            raise InvalidIdentifier("Plan ID", plan_id)
        require_text(request, "Request")
        for case in cases:
            require_text(case, "Requested test")
        return cls(id=plan_id, request=request, cases=[RequestedCase(request=c) for c in cases])

    @property
    def pending_cases(self) -> list[int]:
        return [i for i, case in enumerate(self.cases, 1) if case.design is None]

    @property
    def next_step(self) -> str:
        if self.specification is None:
            return "specification"
        if self.pending_cases:
            return "test_design"
        if self.sealed and all(self.status(k) in {"completed", "skipped"} for k in self.tasks):
            return "review"
        return "execution" if self.sealed else "decomposition"

    def specify(self, document: str) -> bool:
        require_text(document, "Specification")
        if self.specification == document:
            return False
        if self.specification is not None:
            raise SpecificationExists("This plan already has a different specification.")
        self.specification = document
        return True

    def cover(self, case_number: int, document: str) -> bool:
        if self.specification is None:
            raise SpecificationRequired("A specification is required before designing tests.")
        if not 1 <= case_number <= len(self.cases):
            raise UnknownCase(f"Requested case {case_number} does not exist.")
        require_text(document, "Test design")
        case = self.cases[case_number - 1]
        if case.design == document:
            return False
        if case.design is not None:
            raise DesignExists(f"Case {case_number} already has a different design.")
        case.design = document
        return True

    def put(self, definition: TaskDefinition) -> bool:
        if self.specification is None or self.pending_cases:
            raise WorkflowGate(
                f"Complete specification and requested cases {self.pending_cases} first."
            )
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
        self.sealed = True
        return True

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
        return tuple(
            dep
            for dep in requires
            if dep not in skipped
            and (
                self.gates[dep].resolution is None
                if dep in self.gates
                else dep not in self.tasks or self.tasks[dep].delivered is None
            )
        )

    def blockers(self, key: str) -> tuple[str, ...]:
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
        waiting = self._unfinished(self.gates[key].requires)
        if waiting:
            raise WorkflowGate(f"Node {key!r} is waiting on {list(waiting)}.")
        return self.gates[key].resolve(branch)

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
        if set(evidence.cases).difference(str(i) for i in range(1, len(self.cases) + 1)):
            raise WorkflowGate("Test evidence references an unknown requested case.")
        for section in (evidence.outputs, evidence.criteria, evidence.cases, evidence.gui):
            for value in section.values():
                require_text(value, "Evidence")
        attempt.evidence = evidence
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
