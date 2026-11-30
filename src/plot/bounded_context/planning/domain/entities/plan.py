from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter

from plot.bounded_context.planning.domain.entities.task import Task, TaskDefinition
from plot.exceptions.planning_errors import (
    DesignExists,
    EmptyDocument,
    SpecificationExists,
    SpecificationRequired,
    UnknownCase,
    WorkflowGate,
)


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

    @classmethod
    def create(cls, plan_id: str, request: str, cases: list[str]) -> Plan:
        require_text(plan_id, "Plan ID")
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

    def blockers(self, key: str) -> tuple[str, ...]:
        return tuple(
            dep
            for dep in self.tasks[key].definition.requires
            if dep not in self.tasks or self.tasks[dep].delivered is None
        )

    @property
    def ready(self) -> tuple[str, ...]:
        return tuple(key for key in self.tasks if self.sealed and not self.blockers(key))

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
        }
