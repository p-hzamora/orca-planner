"""Use cases for the workflow library: decision diagrams whose nodes pin step versions."""

from dataclasses import dataclass

from orca_planner.bounded_context.library.application.dtos.workflow_dto import (
    EdgeDto,
    WorkflowDto,
    WorkflowEntryDto,
    WorkflowNodeDto,
    WorkflowParamDto,
)
from orca_planner.bounded_context.library.application.handlers.step_handlers import StepLibrary
from orca_planner.bounded_context.library.application.ports.i_workflow_store import (
    IWorkflowCodec,
    IWorkflowStore,
    IWorkflowUsage,
)
from orca_planner.bounded_context.library.domain.entities.step import Step, StepRef, next_version
from orca_planner.bounded_context.library.domain.entities.workflow import Workflow
from orca_planner.exceptions.library_errors import (
    InvalidWorkflow,
    UnknownStep,
    UnknownWorkflow,
    WorkflowExists,
)

_SHAPES = {"task": ('["', '"]'), "decision": ('{"', '"}'), "approval": ('(("', '"))')}


def render_mermaid(workflow: Workflow) -> str:
    """The diagram with every node labelled by the step version it runs."""
    header = workflow.diagram.strip().splitlines()[0].split()
    direction = header[1] if len(header) > 1 else "TD"
    lines = [f"flowchart {direction}"]
    for key, node in workflow.nodes.items():
        left, right = _SHAPES[node.kind]
        label = (node.label or key).replace('"', "'")
        lines.append(f"  {key}{left}{label}<br/>{node.uses}{right}")
    for edge in workflow.edges:
        arrow = f"-->|{edge.label}|" if edge.label else "-->"
        lines.append(f"  {edge.source} {arrow} {edge.target}")
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class CreateWorkflow:
    text: str
    layer: str = "project"
    workflow_id: str | None = None


@dataclass(frozen=True)
class EditWorkflow:
    workflow_id: str
    text: str
    layer: str = "project"


@dataclass
class WorkflowLibrary:
    store: IWorkflowStore
    codec: IWorkflowCodec
    steps: StepLibrary
    usage: IWorkflowUsage

    def _lookup(self, ref: StepRef) -> Step | None:
        try:
            return self.steps.resolve(ref)[0]
        except UnknownStep:
            return None

    def check(self, workflow: Workflow) -> None:
        if problems := workflow.problems(self._lookup):
            errors = [{"node": node, "line": None, "message": m} for node, m in problems]
            text = "; ".join(f"{node + ': ' if node else ''}{m}" for node, m in problems)
            raise InvalidWorkflow(
                f"Workflow {workflow.id!r} is invalid: {text}", {"errors": errors}
            )

    def resolve(self, workflow_id: str, version: int | None = None) -> tuple[Workflow, str]:
        found = self.store.versions(workflow_id)
        if version is not None:
            found = [(layer, v) for layer, v in found if v == version]
        if not found:
            name = workflow_id if version is None else f"{workflow_id}@{version}"
            raise UnknownWorkflow(f"No workflow {name!r} in the library.")
        order = {layer: i for i, layer in enumerate(self.store.layers())}
        layer, number = max(found, key=lambda item: (item[1], -order[item[0]]))
        return self.store.load(workflow_id, number, layer), layer

    def entry(self, workflow: Workflow, layer: str, outcome: str) -> WorkflowEntryDto:
        skills: dict[str, None] = {}
        agents: dict[str, None] = {}
        warnings: dict[str, None] = {}
        for node in workflow.nodes.values():
            step = self._lookup(node.uses)
            if step is None:
                continue
            report = self.steps.capabilities(step)
            skills.update(dict.fromkeys(report.missing_skills))
            agents.update(dict.fromkeys(report.missing_agents))
            if report.note:
                warnings[report.note] = None
        warnings.update(dict.fromkeys(workflow.unnecessary_edges(self._lookup)))
        dto = WorkflowDto(
            id=workflow.id,
            version=workflow.version,
            status=workflow.status,
            description=workflow.description,
            params={k: WorkflowParamDto.model_validate(p) for k, p in workflow.params.items()},
            diagram=workflow.diagram,
            nodes={
                k: WorkflowNodeDto(
                    kind=n.kind,
                    label=n.label,
                    uses=str(n.uses),
                    with_params=dict(n.with_),
                    resolve=None if n.resolve is None else str(n.resolve),
                )
                for k, n in workflow.nodes.items()
            },
            edges=tuple(
                EdgeDto(source=e.source, target=e.target, label=e.label) for e in workflow.edges
            ),
        )
        return WorkflowEntryDto.model_validate(
            {
                "workflow": dto,
                "layer": layer,
                "versions": tuple(sorted({v for _, v in self.store.versions(workflow.id)})),
                "pinned_by": self.usage.pinned_by(workflow.id, workflow.version),
                "needs_human": workflow.unresolved_decisions(),
                "missing_skills": tuple(skills),
                "missing_agents": tuple(agents),
                "warnings": tuple(warnings),
                "mermaid": render_mermaid(workflow),
                "outcome": outcome,
            }
        )

    def _writable(self, layer: str) -> None:
        if not self.store.writable(layer):
            raise InvalidWorkflow(f"The {layer} library is read-only.")

    def create(self, command: CreateWorkflow) -> WorkflowEntryDto:
        self._writable(command.layer)
        workflow = self.codec.decode(command.text)
        if command.workflow_id is not None and command.workflow_id != workflow.id:
            raise InvalidWorkflow(
                f"The document defines {workflow.id!r}, not {command.workflow_id!r}."
            )
        workflow = workflow.with_version(1, "draft")
        self.check(workflow)
        if existing := self.store.versions(workflow.id):
            current, layer = self.resolve(workflow.id)
            if existing == [(command.layer, 1)] and current.same_content(workflow):
                return self.entry(current, layer, "unchanged")
            raise WorkflowExists(
                f"Workflow {workflow.id!r} already exists in the {layer} library.",
                {"layer": layer, "version": current.version},
            )
        self.store.save(workflow, command.layer)
        return self.entry(workflow, command.layer, "created")

    def edit(self, command: EditWorkflow) -> WorkflowEntryDto:
        self._writable(command.layer)
        current, layer = self.resolve(command.workflow_id)
        workflow = self.codec.decode(command.text)
        if workflow.id != command.workflow_id:
            raise InvalidWorkflow(
                f"The document defines {workflow.id!r}, not {command.workflow_id!r}."
            )
        if current.same_content(workflow):
            return self.entry(current, layer, "unchanged")
        # A promoted or pinned version is frozen: changes always become the next draft.
        editable = (
            layer == command.layer
            and current.status == "draft"
            and not self.usage.pinned_by(current.id, current.version)
        )
        version = next_version(current.version, editable)
        workflow = workflow.with_version(version, "draft")
        self.check(workflow)
        self.store.save(workflow, command.layer)
        outcome = "saved" if version == current.version else "versioned"
        return self.entry(workflow, command.layer, outcome)

    def pin(self, ref: str, plan_id: str) -> None:
        parsed = StepRef.parse(ref)
        if parsed.version is None:
            raise InvalidWorkflow(f"Pin an exact version, not {ref!r}.")
        self.usage.pin(parsed.id, parsed.version, plan_id)

    def show(self, ref: str) -> WorkflowEntryDto:
        parsed = StepRef.parse(ref)  # workflow refs share the ID@VERSION syntax
        workflow, layer = self.resolve(parsed.id, parsed.version)
        return self.entry(workflow, layer, "current")

    def document(self, workflow_id: str) -> str:
        return self.codec.encode(self.resolve(workflow_id)[0])

    def list(self) -> tuple[WorkflowEntryDto, ...]:
        return tuple(self.show(i) for i in sorted(self.store.ids()))

    def validate(self, text: str) -> WorkflowEntryDto:
        workflow = self.codec.decode(text)
        self.check(workflow)
        return self.entry(workflow, "", "valid")
