"""Planning's view of the workflow store: compile workflows, render briefs."""

from orca_planner.bounded_context.planning.application.dtos.brief_dto import (
    BriefDto,
    DecisionBriefDto,
)
from orca_planner.bounded_context.planning.application.dtos.step_dto import (
    BindingDto,
    OptionalToolDto,
    StepSpecDto,
    WorkerPreferenceDto,
)
from orca_planner.bounded_context.planning.application.ports.i_installed_capabilities import (
    MissingDto,
)
from orca_planner.bounded_context.planning.application.ports.i_workflows import (
    CompiledWorkflowDto,
    GateSpecDto,
    IncompleteStepDefinitionDto,
    ReleasedDto,
    RunDto,
)
from orca_planner.bounded_context.planning.domain.entities.commit_reference import (
    CommitReference,
)
from orca_planner.bounded_context.workflow.application.dtos.workflow_dto import RecordsDto
from orca_planner.bounded_context.workflow.application.handlers.step_handlers import StepService
from orca_planner.bounded_context.workflow.application.handlers.workflow_handlers import (
    WorkflowService,
)
from orca_planner.bounded_context.workflow.domain.entities.run import RunRecord
from orca_planner.bounded_context.workflow.domain.entities.step import (
    OptionalTool,
    Requirements,
    Step,
    StepRef,
    Worker,
)
from orca_planner.bounded_context.workflow.domain.entities.workflow import Workflow
from orca_planner.bounded_context.workflow.domain.services import composition
from orca_planner.bounded_context.workflow.domain.services.brief import (
    BriefContext,
    DecisionContext,
    render_brief,
    render_decision_brief,
    resolve_params,
)
from orca_planner.bounded_context.workflow.domain.services.composition import Binding
from orca_planner.bounded_context.workflow.domain.services.worker import effective_worker
from orca_planner.exceptions.planning_errors import StoreError
from orca_planner.exceptions.workflow_errors import (
    InvalidParameter,
    InvalidWorkflow,
    UnknownStep,
    UnknownWorkflow,
)

_OPEN_INPUT = "that no earlier node produces"


def _commit_note(branch: str, commit: str) -> str:
    """The note a brief adds after a `branch@sha` value, with its leading space."""
    return f" (commit {commit} on branch {branch})"


def _annotated(value: str) -> str:
    """The stripped value plus its commit note when it is `branch@sha`; else the value unchanged."""
    reference = CommitReference.parse(value)
    if reference is None:
        return value
    return f"{value.strip()}{_commit_note(reference.branch, reference.commit)}"


def to_binding_dto(binding: Binding) -> BindingDto:
    return BindingDto(step=binding.task, output=binding.output)


def to_worker_preference_dto(worker: Worker | None) -> WorkerPreferenceDto | None:
    """The only place a workflow Worker becomes planning's own preference."""
    return None if worker is None else WorkerPreferenceDto(model=worker.model, effort=worker.effort)


def to_released_dto(records: RecordsDto) -> ReleasedDto:
    return ReleasedDto(pins=records.pins, runs=records.runs)


class WorkflowCatalog:
    def __init__(self, workflows: WorkflowService) -> None:
        self.workflows = workflows

    def compile(self, ref: str, params: dict[str, str]) -> CompiledWorkflowDto:
        parsed = StepRef.parse(ref)
        workflow, _ = self.workflows.resolve(parsed.id, parsed.version)
        roles = self.workflows.steps.role_lookup()
        composed = composition.compose(workflow, self._flows, self._steps, roles=roles)
        # The union of node-local problems and composition problems, in this order (AM-3).
        problems = list(
            dict.fromkeys(
                [*workflow.problems(self._steps, self._flows, roles=roles), *composed.problems]
            )
        )
        # An input no earlier node produces may come from another task of the plan. The
        # task refuses it at seal time when nothing supplies it.
        if problems and any(_OPEN_INPUT not in message for _, message in problems):
            errors = [{"node": node, "line": None, "message": m} for node, m in problems]
            text = "; ".join(f"{node + ': ' if node else ''}{m}" for node, m in problems)
            raise InvalidWorkflow(
                f"Workflow {workflow.id!r} is invalid: {text}", {"errors": errors}
            )
        if unknown := sorted(set(params) - set(workflow.params)):
            raise InvalidParameter(
                f"Workflow {workflow.id!r} has no parameters {unknown}.",
                {"known": sorted(workflow.params)},
            )
        values = {k: p.default for k, p in workflow.params.items()} | params
        if missing := sorted(k for k, v in values.items() if v is None):
            raise InvalidParameter(f"Workflow {workflow.id!r} needs values for {missing}.")
        resolved = {k: v for k, v in values.items() if v is not None}
        for name, value in resolved.items():
            if workflow.params[name].type == "bool" and value not in ("true", "false"):
                raise InvalidParameter(f"Parameter {name!r} must be true or false.")
            if (allowed := workflow.params[name].values) and value not in allowed:
                raise InvalidParameter(
                    f"Parameter {name!r} must be one of {list(allowed)}, not {value!r}.",
                    {"allowed": list(allowed)},
                )
        expansion = composition.expand(composed.tree, resolved, roles=roles)
        steps: list[StepSpecDto] = []
        gates: dict[str, GateSpecDto] = {}
        for flat in expansion.nodes:
            node = flat.node
            step = flat.step
            if step is None:  # pragma: no cover - compose refused unresolved steps
                assert isinstance(node.uses, StepRef)
                step, _ = self.workflows.steps.resolve(node.uses)
            if node.kind == "task":
                steps.append(
                    StepSpecDto(
                        id=flat.id,
                        objective=step.description,
                        instructions=step.prompt,
                        inputs=step.inputs,
                        constraints=(),
                        outputs=step.outputs,
                        criteria=step.done_when,
                        requires=flat.requires,
                        step_definition=str(step.ref),
                        params=resolve_params(step, node.with_),
                        writes=step.writes,
                        reads_forbidden=step.reads_forbidden,
                        skills=step.requires.skills,
                        agents=step.requires.agents,
                        tools=step.requires.tools,
                        optional=tuple(
                            OptionalToolDto(
                                kind=t.kind, name=t.name, use=t.use, otherwise=t.otherwise
                            )
                            for t in step.optional
                        ),
                        profile=step.profile,
                        worker=to_worker_preference_dto(effective_worker(node, step)),
                        role=step.implements if node.late_bound else None,
                        variant=step.variant if node.late_bound else None,
                        bindings=(
                            None
                            if flat.bindings is None
                            else {n: to_binding_dto(b) for n, b in flat.bindings.items()}
                        ),
                    )
                )
            else:
                gates[flat.id] = GateSpecDto(
                    kind="decision" if node.kind == "decision" else "approval",
                    requires=flat.requires,
                    branches=dict(flat.branches),
                    loops=dict(flat.loops),
                    when=dict(node.when),
                    max_loops=node.max_loops or 3,
                    label=node.label,
                    resolution=node.resolve.choose(flat.params) if node.resolve else None,
                    decider="rule" if node.resolve else node.decider or "person",
                    step_definition=str(step.ref),
                    objective=step.description,
                    instructions=step.prompt,
                    worker=(
                        to_worker_preference_dto(effective_worker(node, step))
                        if node.kind == "decision" and not node.resolve and node.decider == "agent"
                        else None
                    ),
                )
        incomplete = tuple(
            IncompleteStepDefinitionDto(
                node=flat.id, step_definition=str(flat.step.ref), missing=flat.step.gaps()
            )
            for flat in expansion.nodes
            if flat.step is not None and flat.step.incomplete
        )
        return CompiledWorkflowDto(
            ref=f"{workflow.id}@{workflow.version}",
            params=resolved,
            steps=tuple(steps),
            gates=gates,
            instances=dict(expansion.instances),
            incomplete_steps=incomplete,
            exports=(
                None
                if expansion.exports is None
                else {
                    name: tuple(to_binding_dto(b) for b in bindings)
                    for name, bindings in expansion.exports.items()
                }
            ),
        )

    def _steps(self, ref: StepRef) -> Step | None:
        try:
            return self.workflows.steps.resolve(ref)[0]
        except UnknownStep:
            return None

    def _flows(self, ref: StepRef) -> Workflow | None:
        try:
            return self.workflows.resolve(ref.id, ref.version)[0]
        except UnknownWorkflow:
            return None

    def pin(self, ref: str, task_id: str) -> None:
        self.workflows.pin(ref, task_id)

    def record_run(self, ref: str, run: RunDto) -> None:
        self.workflows.record_run(ref, RunRecord(**run.model_dump()))

    def holds(self, ref: str, task_id: str) -> ReleasedDto:
        try:
            return to_released_dto(self.workflows.holds(ref, task_id))
        except OSError as error:
            raise StoreError(
                f"Cannot read the records of task {task_id!r} for workflow {ref!r}: {error}"
            ) from error

    def release(self, ref: str, task_id: str) -> ReleasedDto:
        try:
            return to_released_dto(self.workflows.release(ref, task_id))
        except OSError as error:
            raise StoreError(
                f"Cannot release the records of task {task_id!r} for workflow {ref!r}: {error}"
            ) from error


class InstalledCapabilitiesAdapter:
    """Same probe and name matching as `step show`."""

    def __init__(self, steps: StepService) -> None:
        self.steps = steps

    def missing(self, skills: tuple[str, ...], agents: tuple[str, ...]) -> MissingDto:
        report = self.steps.missing(skills, agents)
        return MissingDto(skills=report.missing_skills, agents=report.missing_agents)


class WorkflowBriefRenderer:
    """Every brief uses the workflow context's fixed layout; harness steps get it too."""

    def render(self, brief: BriefDto) -> str:
        spec = brief.step
        step_id, _, version = (spec.step_definition or f"{spec.id}@1").partition("@")
        step = Step(
            id=step_id,
            version=int(version or 1),
            kind="task",
            description=spec.objective,
            prompt=spec.instructions,
            # Harness inputs are prose; only step inputs name artifacts to look up.
            inputs=spec.inputs if spec.step_definition else (),
            outputs=spec.outputs,
            writes=spec.writes,
            reads_forbidden=spec.reads_forbidden,
            requires=Requirements(skills=spec.skills, agents=spec.agents, tools=spec.tools),
            optional=tuple(
                OptionalTool(kind=t.kind, name=t.name, use=t.use, otherwise=t.otherwise)
                for t in spec.optional
            ),
            done_when=spec.criteria,
            profile=spec.profile,
        )
        constraints = list(spec.constraints)
        if not spec.step_definition:
            constraints += [f"Input: {item}" for item in spec.inputs]
        constraints += [f"GUI check: {check}" for check in spec.gui_checks]
        for dep, outputs in brief.upstream_outputs.items():
            commits = brief.upstream_commits.get(dep, {})
            for name, v in outputs.items():
                commit = commits.get(name)
                constraints.append(
                    f"Upstream {dep} produced {name}: {v}"
                    if commit is None
                    else f"Upstream {dep} produced {name}: "
                    f"{v.strip()}{_commit_note(commit.branch, commit.commit)}"
                )
        context = BriefContext(
            title=(
                f"{spec.id} ({spec.step_definition}, in {brief.instance})"
                if spec.step_definition and brief.instance
                else f"{spec.id} ({spec.step_definition})"
                if spec.step_definition
                else spec.id
            ),
            request=brief.request,
            inputs={k: _annotated(v) for k, v in brief.inputs.items()},
            params=spec.params,
            constraints=tuple(constraints),
            prior_conclusions="\n\n---\n\n".join(n.strip() for n in brief.prior_conclusions),
        )
        return render_brief(step, context, check_params=False)

    def render_decision(self, brief: DecisionBriefDto) -> str:
        pid, node = brief.task_id, brief.node
        reason = ' --reason "<why, citing the evidence>"'
        return render_decision_brief(
            DecisionContext(
                title=(
                    f"{node} ({brief.step_definition}, in {brief.instance})"
                    if brief.step_definition and brief.instance
                    else f"{node} ({brief.step_definition})"
                    if brief.step_definition
                    else node
                ),
                description=brief.objective or brief.label,
                instructions=brief.instructions,
                branches=brief.branches,
                loops=brief.loops,
                when=brief.when,
                rounds=brief.rounds,
                max_loops=brief.max_loops,
                request=brief.request,
                inputs=tuple(
                    f"{dep} produced {name}: {value}"
                    for dep, outputs in brief.upstream_outputs.items()
                    for name, value in outputs.items()
                ),
                record=(
                    "Record the branch you chose and why:\n\n"
                    f"    orca-planner decision resolve {pid} {node} <branch>{reason} --yes"
                ),
            )
        )
