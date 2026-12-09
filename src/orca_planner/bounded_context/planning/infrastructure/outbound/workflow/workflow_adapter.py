"""Planning's view of the workflow store: compile workflows, render briefs."""

from orca_planner.bounded_context.planning.application.dtos.brief_dto import (
    BriefDto,
    DecisionBriefDto,
)
from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    DefinitionDto,
    OptionalToolDto,
)
from orca_planner.bounded_context.planning.application.ports.i_workflows import (
    CompiledWorkflowDto,
    GateSpecDto,
    RunDto,
)
from orca_planner.bounded_context.workflow.application.handlers.workflow_handlers import (
    WorkflowService,
)
from orca_planner.bounded_context.workflow.domain.entities.run import RunRecord
from orca_planner.bounded_context.workflow.domain.entities.step import (
    OptionalTool,
    Requirements,
    Step,
    StepRef,
)
from orca_planner.bounded_context.workflow.domain.services.brief import (
    BriefContext,
    DecisionContext,
    render_brief,
    render_decision_brief,
    resolve_params,
)
from orca_planner.exceptions.workflow_errors import InvalidParameter, InvalidWorkflow

_OPEN_INPUT = "that no earlier node produces"


class WorkflowCatalog:
    def __init__(self, workflows: WorkflowService) -> None:
        self.workflows = workflows

    def compile(self, ref: str, params: dict[str, str]) -> CompiledWorkflowDto:
        parsed = StepRef.parse(ref)
        workflow, _ = self.workflows.resolve(parsed.id, parsed.version)
        try:
            self.workflows.check(workflow)
        except InvalidWorkflow as error:
            # An input no earlier node produces may come from another plan of a program. The
            # plan refuses it at seal time when nothing supplies it.
            problems = error.metadata.get("errors", [])
            if not problems or any(_OPEN_INPUT not in p["message"] for p in problems):
                raise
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
        tasks: list[DefinitionDto] = []
        gates: dict[str, GateSpecDto] = {}
        for key, node in workflow.nodes.items():
            requires = workflow.predecessors(key)
            if node.kind == "task":
                step, _ = self.workflows.steps.resolve(node.uses)
                tasks.append(
                    DefinitionDto(
                        id=key,
                        objective=step.description,
                        instructions=step.prompt,
                        inputs=step.inputs,
                        constraints=(),
                        outputs=step.outputs,
                        criteria=step.done_when,
                        requires=requires,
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
                    )
                )
            else:
                step, _ = self.workflows.steps.resolve(node.uses)
                gates[key] = GateSpecDto(
                    kind="decision" if node.kind == "decision" else "approval",
                    requires=requires,
                    branches=workflow.branches(key),
                    loops=workflow.loop_branches(key),
                    when=dict(node.when),
                    max_loops=node.max_loops or 3,
                    label=node.label,
                    resolution=node.resolve.choose(resolved) if node.resolve else None,
                    decider="rule" if node.resolve else node.decider or "person",
                    step=str(step.ref),
                    objective=step.description,
                    instructions=step.prompt,
                )
        return CompiledWorkflowDto(
            ref=f"{workflow.id}@{workflow.version}",
            params=resolved,
            tasks=tuple(tasks),
            gates=gates,
        )

    def pin(self, ref: str, plan_id: str) -> None:
        self.workflows.pin(ref, plan_id)

    def record_run(self, ref: str, run: RunDto) -> None:
        self.workflows.record_run(ref, RunRecord(**run.model_dump()))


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
            constraints += [f"Upstream {dep} produced {name}: {v}" for name, v in outputs.items()]
        context = BriefContext(
            title=f"{task.id} ({task.step})" if task.step else task.id,
            request=brief.request,
            inputs=brief.inputs,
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
                title=f"{node} ({brief.step})" if brief.step else node,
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
