"""Planning's view of the workflow store: compile workflows, render briefs."""

from orca_planner.bounded_context.planning.application.dtos.brief_dto import (
    BriefDto,
    DecisionBriefDto,
)
from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    BindingDto,
    DefinitionDto,
    OptionalToolDto,
    WorkerPreferenceDto,
)
from orca_planner.bounded_context.planning.application.ports.i_installed_capabilities import (
    MissingDto,
)
from orca_planner.bounded_context.planning.application.ports.i_workflows import (
    CompiledWorkflowDto,
    GateSpecDto,
    IncompleteStepDto,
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
    return BindingDto(task=binding.task, output=binding.output)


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
        # An input no earlier node produces may come from another plan of a program. The
        # plan refuses it at seal time when nothing supplies it.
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
        tasks: list[DefinitionDto] = []
        gates: dict[str, GateSpecDto] = {}
        for flat in expansion.nodes:
            node = flat.node
            step = flat.step
            if step is None:  # pragma: no cover - compose refused unresolved steps
                assert isinstance(node.uses, StepRef)
                step, _ = self.workflows.steps.resolve(node.uses)
            if node.kind == "task":
                tasks.append(
                    DefinitionDto(
                        id=flat.id,
                        objective=step.description,
                        instructions=step.prompt,
                        inputs=step.inputs,
                        constraints=(),
                        outputs=step.outputs,
                        criteria=step.done_when,
                        requires=flat.requires,
                        step=str(step.ref),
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
                    step=str(step.ref),
                    objective=step.description,
                    instructions=step.prompt,
                    worker=(
                        to_worker_preference_dto(effective_worker(node, step))
                        if node.kind == "decision" and not node.resolve and node.decider == "agent"
                        else None
                    ),
                )
        incomplete = tuple(
            IncompleteStepDto(node=flat.id, step=str(flat.step.ref), missing=flat.step.gaps())
            for flat in expansion.nodes
            if flat.step is not None and flat.step.incomplete
        )
        return CompiledWorkflowDto(
            ref=f"{workflow.id}@{workflow.version}",
            params=resolved,
            tasks=tuple(tasks),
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

    def pin(self, ref: str, plan_id: str) -> None:
        self.workflows.pin(ref, plan_id)

    def record_run(self, ref: str, run: RunDto) -> None:
        self.workflows.record_run(ref, RunRecord(**run.model_dump()))

    def holds(self, ref: str, plan_id: str) -> ReleasedDto:
        try:
            return to_released_dto(self.workflows.holds(ref, plan_id))
        except OSError as error:
            raise StoreError(
                f"Cannot read the records of plan {plan_id!r} for workflow {ref!r}: {error}"
            ) from error

    def release(self, ref: str, plan_id: str) -> ReleasedDto:
        try:
            return to_released_dto(self.workflows.release(ref, plan_id))
        except OSError as error:
            raise StoreError(
                f"Cannot release the records of plan {plan_id!r} for workflow {ref!r}: {error}"
            ) from error


class InstalledCapabilitiesAdapter:
    """Same probe and name matching as `step show`."""

    def __init__(self, steps: StepService) -> None:
        self.steps = steps

    def missing(self, skills: tuple[str, ...], agents: tuple[str, ...]) -> MissingDto:
        report = self.steps.missing(skills, agents)
        return MissingDto(skills=report.missing_skills, agents=report.missing_agents)


class WorkflowBriefRenderer:
    """Every brief uses the workflow context's fixed layout; harness tasks get it too."""

    def render(self, brief: BriefDto) -> str:
        task = brief.task
        step_id, _, version = (task.step or f"{task.id}@1").partition("@")
        step = Step(
            id=step_id,
            version=int(version or 1),
            kind="task",
            description=task.objective,
            prompt=task.instructions,
            # Harness inputs are prose; only step inputs name artifacts to look up.
            inputs=task.inputs if task.step else (),
            outputs=task.outputs,
            writes=task.writes,
            reads_forbidden=task.reads_forbidden,
            requires=Requirements(skills=task.skills, agents=task.agents, tools=task.tools),
            optional=tuple(
                OptionalTool(kind=t.kind, name=t.name, use=t.use, otherwise=t.otherwise)
                for t in task.optional
            ),
            done_when=task.criteria,
            profile=task.profile,
        )
        constraints = list(task.constraints)
        if not task.step:
            constraints += [f"Input: {item}" for item in task.inputs]
        constraints += [f"GUI check: {check}" for check in task.gui_checks]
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
                f"{task.id} ({task.step}, in {brief.instance})"
                if task.step and brief.instance
                else f"{task.id} ({task.step})"
                if task.step
                else task.id
            ),
            request=brief.request,
            inputs={k: _annotated(v) for k, v in brief.inputs.items()},
            params=task.params,
            constraints=tuple(constraints),
            prior_conclusions="\n\n---\n\n".join(n.strip() for n in brief.prior_conclusions),
        )
        return render_brief(step, context, check_params=False)

    def render_decision(self, brief: DecisionBriefDto) -> str:
        pid, node = brief.plan_id, brief.node
        reason = ' --reason "<why, citing the evidence>"'
        return render_decision_brief(
            DecisionContext(
                title=(
                    f"{node} ({brief.step}, in {brief.instance})"
                    if brief.step and brief.instance
                    else f"{node} ({brief.step})"
                    if brief.step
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
