# Rename specification: plan > task > step (design contract)

Status: approved (Q-001 to Q-004 carry defaults). Sealed: changes only by reopening the `contract` step.
Covers R0 to R8 and AC1 to AC14 of the specification (§3, §6) and its §8 binding resolutions.
Dependencies: `specification.md`, `CONTEXT.md`, `docs/adr/0001-plan-task-step-naming.md`, `decomposition.md`.
Nothing here is implemented. Old names appear only in old → new tables.

Legend. Contexts: **P** = `src/orca_planner/bounded_context/planning`, **W** = `.../workflow`, **K** = `shared/` and `exceptions/`, **I** = `interfaces/cli` (`C`). Layers: dom, app, inf, int.

**R0. Substitution rule.** Every old → new mapping is a simultaneous substitution keyed by names read from the base tree (`main` @ 5d3a867). Never apply a second mapping to a result (old `plan` becomes `task`; the new `plan` that appears is not renamed again).

**Path ownership rule.** A path reused with a new meaning belongs to whoever owns the new content. The successor of the old content is created at its new path by its own owner, copied from the base commit. No worker deletes a path another worker creates.

## 1. Symbol table

### 1.A Domain (P, dom), directory `P/domain/entities/` unless stated

| Old module and symbol | New module and symbol | Notes |
| --- | --- | --- |
| (new) | `identifiers.py`: `ENTITY_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")`, `require_text(value, label)` | Single ID grammar for plan, task and plan-file task keys. Step IDs keep their grammar. |
| `task.py` `OptionalTool` | `step.py` `OptionalTool` | unchanged |
| `task.py` `Binding` | `step.py` `Binding` | field `task` → `step` |
| `task.py` `TaskDefinition` | `step.py` `StepSpec` | avoids clash with "step definition" (workflow template) |
| `task.py` `Evidence`, `Dispatch`, `Attempt` | `step.py` same names | wording only |
| `task.py` `Task` | `step.py` `Step` | |
| `plan.py` `PLAN_ID` | `task.py` `TASK_ID = ENTITY_ID` | |
| `plan.py` `require_text`, `WorkflowPin` | `identifiers.py` `require_text`; `task.py` `WorkflowPin` | |
| `plan.py` `Plan` | `task.py` `Task` | field `tasks` → `steps`; `put(spec: StepSpec)`; `hitl`, `imports`, `exports` kept |
| `program.py` `PROGRAM_ID` | `plan.py` `PLAN_ID = ENTITY_ID` | |
| `program.py` `Link` (producer, consumer, output) | `link.py` `Link` (new shape, 2.1) | |
| `program.py` `ProgramIssue` | `plan.py` `PlanIssue` | fields `message`, `task` (old `plan`), `node`, `output`; `as_error()` keeps shape |
| `program.py` `Program` | `plan.py` `Plan` | fields `id`, `hitl`, `tasks: tuple[str, ...]`, `links: tuple[Link, ...]`, `open: bool` |
| `Program.check(plans, links)` | `Plan.check(tasks, links, *, require_tasks=True)` | |
| `Program.create(id, *, hitl, plans, links)` | `Plan.create(plan_id, *, hitl, tasks, links)` | raises `InvalidPlan` |
| `Program.empty(id, *, hitl)` | `Plan.empty(plan_id, *, hitl)` | open plan, no tasks |
| `Program.with_plan(plan_id, links)` | `Plan.with_task(task_id, links)` | links point into `task_id` from tasks already in the plan |
| `Program.check_outputs(plans)` | `plan_readiness.check_link_outputs(plan, tasks) -> list[PlanIssue]` | moved out of the aggregate; `plan.py` imports neither `task` nor `plan_readiness` |
| `Program.order()`, `imports_of(plan)`, `links_into(plan)`, `same_as(other)` | `Plan.order()`, `imports_of(task_id)`, `links_into(task_id)`, `same_as(other)` | new `Plan.links_from(task_id)` |
| `gate.py` `Gate` | `gate.py` `Gate` | field `step` (workflow step ref) → `step_definition` |
| `event.py` `PlanEvent` | `event.py` `TaskEvent` | |
| `conclusion.py`, `commit_reference.py`, `worker_*.py` | same | wording only |
| `services/program_readiness.py` | `services/plan_readiness.py` | signatures 2.3 |
| `TaskRef(plan, task)` | `StepRef(task, step)` | `str()` is `"TASK:STEP"` |
| `ImportedInput(name, source: TaskRef, reference)` | `ImportedInput(name, source: StepRef, reference)` | |
| `cross_blockers`, `cross_blockers_of` | same names, new parameters | |
| `program_ready` | `plan_ready` | |
| `imported_inputs` | `imported_inputs` | parameters change only |
| `services/transitions.py` `transitions(before: Plan \| None, after: Plan, cause)` | `transitions(before: Task \| None, after: Task, cause) -> list[TaskEvent]` | event kind `task_added` → `step_added`; other kinds unchanged |
| `services/coordinator_prompt.py` | same module | signature 2.8 |
| `repositories/i_plan_repository.py` `IPlanRepository` | `repositories/i_task_repository.py` `ITaskRepository` | `find` → `find_task(task_id)`, `save` → `save_task(task)`, `log(task_id, events: list[TaskEvent])`, `delete` → `delete_task(task_id)` |
| `repositories/i_program_repository.py` `IProgramRepository` | `repositories/i_plan_repository.py` `IPlanRepository` | `find_plan(plan_id)`, `save_plan(plan)`, `plan_of(task_id) -> str \| None` (ID only) |
| `repositories/i_planning_repository.py` `IPlanningRepository` | same module | composes `ITaskRepository` and `IPlanRepository` |

Ownership of shared facts:

| Fact | Owner | Rule |
| --- | --- | --- |
| `hitl` | Plan holds the policy; Task keeps a copy | `CreateTask` and `CreatePlanWithTask` copy `plan.hitl` into the Task at creation. Nothing writes either afterwards. Task never reads Plan. |
| `Task.imports` | Task | set once at creation to `plan.imports_of(task_id)` (outputs of every link into the task, both modes) |
| `Task.exports`, `Binding` checks (`_check_bindings`, `_missing_inputs`) | Task | run at `seal`; imported names count as available inputs |
| Link structure, cycles, duplicates | Plan | `Plan.check` at compile and `with_task` |
| Link output exists, exactly one unconditional producer, consumer takes it | `plan_readiness.check_link_outputs` | at `plan compile` and `task create`; nothing checked for `after-task` links with no outputs |
| Minimum one task | Plan | required at compile and `with_task`; `Plan.empty` exempt (`require_tasks=False`) |

### 1.B Application (P, app)

| Old | New | Notes |
| --- | --- | --- |
| `dtos/task_dto.py` | `dtos/step_dto.py` | `OptionalToolDto`, `BindingDto` (field `task` → `step`), `WorkerPreferenceDto`, `EvidenceDto`, `DispatchDto`, `AttemptDto` keep names. `DefinitionDto` → `StepSpecDto`. `TaskDto` → `StepDto`. |
| `dtos/plan_dto.py` | `dtos/task_dto.py` | `GateDto` (`step` → `step_definition`), `PlanDto` → `TaskDto` (field `tasks` → `steps`, `from_plan` → `from_task`), `PlanSummaryDto` → `TaskSummaryDto`, `PlanListDto` → `TaskListDto` (field `plans` → `tasks`) |
| `dtos/program_dto.py` | `dtos/plan_dto.py` | `LinkDto` (new shape), `PlanSpecDto` → `TaskSpecDto`, `ProgramSpecDto` → `PlanSpecDto(id, hitl, tasks, links)`, `ImportedInputsDto` (`sources` hold `"TASK:STEP"`), `ProgramDto` → `PlanDto`, new `PlanDiagramDto(mermaid: str)` |
| (none) | `dtos/plan_dto.py` mappers | `to_link_dto(link: Link) -> LinkDto`, `LinkDto.to_link() -> Link` |
| `dtos/deleted_plan_dto.py` | `dtos/deleted_task_dto.py` | `DeletedTaskDto`; `plan_id` → `task_id` |
| `dtos/instructions_dto.py` | same module | instruction `StepDto` → `ActionDto`; `InstructionsDto` deleted; `ProgramInstructionsDto` → `PlanInstructionsDto` |
| `dtos/brief_dto.py` | same | `BriefDto` fields `plan_id` → `task_id`, `task` → `step`; `DecisionBriefDto` `plan_id` → `task_id` |
| `dtos/event_dto.py`, `harness_dto.py`, `orca_defaults_dto.py` | same | wording and field renames |
| `dtos/workspace_receipt_dto.py` | same | `SubjectKind` deleted; `kind` dropped; `subject` → `plan_id`; field order is JSON key order |
| `ports/i_program_parser.py` `IProgramParser` | `ports/i_plan_parser.py` `IPlanParser` | `parse(text: str, base: Path) -> PlanSpecDto`; `base` is the folder relative request paths resolve against; outbound capability the handler calls |
| `ports/read_repositories/i_plan_read_repository.py` `IPlanReadRepository` | `.../i_task_read_repository.py` `ITaskReadRepository` | `show(task_id) -> TaskDto`, `summaries() -> tuple[TaskSummaryDto, ...]`, `brief(task_id, step_id)`, `decision_brief(task_id, node)`, `events(task_id)` |
| `ports/read_repositories/i_program_read_repository.py` `IProgramReadRepository` | `.../i_plan_read_repository.py` `IPlanReadRepository` | `plan(plan_id) -> PlanDto`, `imports(task_id, step_id) -> ImportedInputsDto`; package `__init__.py` re-exports both |
| `ports/i_evidence_archive.py` | same | `plan_id` → `task_id` |
| `ports/i_workspace_receipts.py` `IWorkspaceReceipts` | same | `exclusive(plan_id)`, `find(plan_id)`, `programs()` → `plans()`, `save(receipt)`; `kind` argument dropped |
| `ports/i_workflows.py` | same | `pin`, `holds`, `release` take `task_id`; `RunDto.plan_id` → `task_id`; `IncompleteStepDto` → `IncompleteStepDefinitionDto`; `GateSpecDto.step` → `step_definition` |
| `ports/i_memory.py`, `i_orca_workers.py`, `i_harness_parser.py`, `i_installed_capabilities.py`, `transactions/i_planning_unit_of_work.py` | same | wording and parameter renames |
| `handlers/commands/add_program_plan_handler.py` `AddProgramPlan(program_id, plan_id, request, workflow, params, takes)` | `create_task_handler.py` `CreateTask(plan_id, task_id, request, workflow, params, takes)`, `CreateTaskHandler` | `takes: tuple[tuple[str, str], ...]` = (producing task, output); returns `PlanDto` |
| `create_plan_handler.py` `CreatePlan`, `CreatePlanHandler` | `create_plan_with_task_handler.py` `CreatePlanWithTask(id, request, hitl, workflow, params)`, `CreatePlanWithTaskHandler` | returns `PlanDto` |
| `create_program_handler.py` `CreateProgram(id, hitl)` | `create_plan_handler.py` `CreatePlan(id, hitl)`, `CreatePlanHandler` | returns `PlanDto` |
| `compile_program_handler.py` | `compile_plan_handler.py` `CompilePlan(text, base)`, `CompilePlanHandler(uow, catalog, parser: IPlanParser)` | returns `PlanDto` |
| `bind_program_handler.py` | `bind_plan_handler.py` `BindPlan(plan_id, workspace, store, project, backend)`, `BindPlanHandler` | returns `WorkspaceReceiptDto` |
| `delete_plan_handler.py` `DeletePlan` | `delete_task_handler.py` `DeleteTask(id, force, apply)`, `DeleteTaskHandler` | returns `DeletedTaskDto` |
| `member_plan.py` | `member_task.py` | function and parameter renames |
| `workflow_handler.py` `WorkflowHandler.handle(plan_id, command)` | same class, `handle(task_id, command)` | commands: `PutTask` → `PutStep(spec)`, `SplitTask` → `SplitStep(step_id, children, reason)`, `SealPlan` → `SealTask`, `ClaimTask` → `ClaimStep(step_id, assignment, worker, allow_missing)`, `CompleteTask` → `CompleteStep`, `FailTask` → `FailStep`, `RetryTask` → `RetryStep`, `ReserveDispatch`, `AttachDispatch` (field `key` → `step_id`; `remote_task` is an Orca term and stays), `CompileHarness`, `ResolveDecision` unchanged |
| `orca_dispatch_handler.py` | same module | `StartDispatch(task_id, step_id, assignment, run, repo, model, base, effort, placement, allow_missing)`, `Reconcile(task_id, step_id, assignment)` |
| `orca_start_handler.py` | same module | `StartWorkspace(plan_id, store, project, backend)`, `OrcaStartHandler` |
| `queries/show_plan_handler.py` `ShowPlan` | `show_task_handler.py` `ShowTask(id, expand)`, `ShowTaskHandler` | returns `TaskDto` |
| `queries/show_program_handler.py` | `show_plan_handler.py` `ShowPlan(plan_id)`, `ShowPlanHandler(repository: IPlanReadRepository, diagram: PlanDiagramGenerator)` | returns `PlanDto` with `mermaid` filled |
| `queries/list_plans_handler.py` | `list_tasks_handler.py` `ListTasks`, `ListTasksHandler` | returns `TaskListDto` |
| `queries/plan_events_handler.py` | `task_events_handler.py` `TaskEvents(id)`, `TaskEventsHandler` | |
| `queries/task_brief_handler.py` `TaskBrief(plan_id, task_id)` | `step_brief_handler.py` `StepBrief(task_id, step_id)`, `StepBriefHandler(repository, renderer, memory, plans: IPlanReadRepository \| None)` | |
| `queries/decision_brief_handler.py` | same | `DecisionBrief(task_id, node)` |
| `queries/program_instructions_handler.py` | `plan_instructions_handler.py` `PlanInstructions(plan_id)`, `PlanInstructionsHandler` | |
| `queries/instructions_handler.py` | `queries/task_instructions.py` | only module-level helpers stay (shared by `PlanInstructionsHandler`); the per-task `Instructions` handler pair and `Handlers.instructions` are deleted |
| `projections/plan_drawing.py` `draw_plan(PlanDto)` | `projections/task_drawing.py` `draw_task(TaskDto)` | |
| (none) | `projections/plan_diagram.py` `PlanDiagramGenerator` | 2.4 |

### 1.C Infrastructure (P, inf)

| Old | New | Notes |
| --- | --- | --- |
| `inbound/program_parser.py` `ProgramParser` | `inbound/plan_parser.py` `PlanParserAdapter` | implements `IPlanParser` |
| `persistence/file_adapter.py` `FilePlanRepository(plans, programs)` | `FilePlanningRepositoryAdapter(tasks: Path, plans: Path)` | implements `IPlanningRepository`. `document` → `task_document`, `program_document` → `plan_document`, `find`/`save`/`delete` → `find_task`/`save_task`/`delete_task`, `find_program`/`save_program`/`program_of` → `find_plan`/`save_plan`/`plan_of`, `pending_programs` → `pending_plans`, `_commit_plans` → `_commit_tasks` |
| `file_adapter.py` `FilePlanningAdapter(root)` | same name | `self.plans = root/"plans"` → `self.tasks = root/"tasks"`; `self.programs = root/"programs"` → `self.plans = root/"plans"`; read methods follow `ITaskReadRepository`, `IPlanReadRepository` |
| `persistence/sqlite_adapter.py` `PlanRepositoryAdapter` | `SqlitePlanningRepositoryAdapter` | `SQLitePlanningAdapter` unchanged |
| `persistence/evidence_archive.py` `EvidenceArchive` | same | attribute `plans` → `tasks` (`root/"tasks"`) |
| `persistence/workspace_receipts_adapter.py` | same | receipt file `plan-<id>.json` |
| `outbound/orca/workers_adapter.py`, `outbound/memory/*`, `outbound/workflow/workflow_adapter.py` | same | `plan_id` → `task_id`, wording |

Pre-existing classes without the `Adapter` suffix (`EvidenceArchive`, `WorkflowCatalog`, `FileMemory`, `HarnessParser`) stay; out of scope.

### 1.D Interface (I, int)

| Old module and symbol | New module and symbol |
| --- | --- |
| `commands/step_commands.py` `step_app` | `commands/step_definition_commands.py` `step_definition_app` |
| `commands/task_commands.py` `task_app` | `commands/step_commands.py` `step_app` |
| `commands/plan_commands.py` `plan_app` | `commands/task_commands.py` `task_app` |
| `commands/program_commands.py` `program_app` | `commands/plan_commands.py` `plan_app` |
| `commands/orca_commands.py`, `instructions_commands.py`, `diagram_commands.py` | same modules |
| (none) | `legacy_names.py` |
| `responses/plan_response.py` `PlanResponse`, `PlanListResponse` | `responses/task_response.py` `TaskResponse`, `TaskListResponse` |
| `responses/program_response.py` `ProgramResponse`, `ProgramPlanResponse`, `ProgramTaskResponse`, `LinkResponse` | `responses/plan_response.py` `PlanResponse`, `PlanTaskResponse`, `PlanStepResponse`, `LinkResponse` (new shape; function `to_link_response(dto)`) |
| `responses/deleted_plan_response.py` | `responses/deleted_task_response.py` |
| `responses/step_response.py` (`StepEntryResponse`) | `responses/step_definition_response.py` (`StepDefinitionEntryResponse`) |
| `responses/brief_response.py`, `event_response.py`, `instructions_response.py`, `workspace_response.py` | same modules, fields per 1.G |
| `bootstrap.py` `Handlers` fields | `create` → `create_plan_with_task`, `show` → `show_task`, `list_plans` → `list_tasks`, `brief` → `step_brief`, `events` → `task_events`, `compile_program` → `compile_plan`, `show_program` → `show_plan`, `program_instructions` → `plan_instructions`, `delete_plan` → `delete_task`, `create_program` → `create_plan`, `add_program_plan` → `create_task`, `bind_program` → `bind_plan`. `instructions` deleted. `decision_brief`, `workflow`, `dispatch`, `harness`, `start` unchanged. |

### 1.E Workflow context (W)

Wording changes plus one stored-key change: the pin and run records name their holder; that reference was a `plan_id` and becomes `task_id`. Covers `IWorkflowStore` `pin`/`holds`/`release` parameters, `Run.plan_id`, the run record file key, and usage listing strings `plan:<id>` → `task:<id>`. `diagram` is not renamed anywhere in W.

### 1.F Names that never change

`steps/ID@V.yaml`, workflow YAML `diagram`, `workflow`, global options, Orca `--run`, `PLAN_STORE`/`--store` help wording, `InvalidDiagram` / `invalid_diagram`.

### 1.G JSON keys and file formats (simultaneous, R0)

| Old key | New key | Where |
| --- | --- | --- |
| `tasks` | `steps` | task view; inner level of plan view |
| `plans` (old program view) | `tasks` | plan view |
| `definition` | `spec` | step view and brief |
| `step` (workflow step ref, on spec and gate) | `step_definition` | spec, gate, `GateSpecDto` |
| `task` (step ref inside binding or brief) | `step` | `Binding`, `BriefResponse` |
| `plan_id` | `task_id` | brief, decision brief, event log, deleted response, run record, memory conclusion |
| `program_id` | `plan_id` | plan instructions, errors |
| `producer`, `consumer`, `output` (link) | `from_task`, `to_task`, `outputs`, plus `mode`, `metadata` | `LinkDto`, `LinkResponse`, persisted Plan |
| `ready`, `blocked`, `blockers`, `sources` (values `plan:task`) | same keys, values `TASK:STEP` | plan view, imports |
| `steps` (instructions list) | `actions` | instructions responses |
| `subject`, `kind` (receipt) | `plan_id`; `kind` removed | receipt |
| `mermaid` | `mermaid` | task view (the task's own graph) and plan view (generated link diagram) |
| `diagram:` (plan file top level) | rejected; use `links:` | plan file |

Plan file keys: `version`, `id`, `hitl`, `tasks` (key = task ID; value has `request`, `workflow`, `params`), `links` (each: `from`, `to`, `outputs`, `mode`, `metadata`). Link keys are `from`/`to` in the plan file and `from_task`/`to_task` in domain, DTOs, stored JSON and CLI JSON (`from` is a Python keyword and `emit` does not serialize by alias).

### 1.H Store paths (task IDs globally unique, D-001)

| What | Old | New |
| --- | --- | --- |
| Plan document | `<store>/programs/<id>/program.json` | `<store>/plans/<id>/plan.json` |
| Task document | `<store>/plans/<id>/plan.json` | `<store>/tasks/<id>/task.json` |
| Task event log | `<store>/plans/<id>/events.jsonl` | `<store>/tasks/<id>/events.jsonl` |
| Evidence | `<store>/plans/<plan>/evidence/<task>/<assignment>/` | `<store>/tasks/<task>/evidence/<step>/<assignment>/` |
| Assignment | entry in the task's `attempts` | same (no separate path) |
| Coordinator receipt | `program-<id>.json`, `plan-<id>.json` | `plan-<id>.json` only |
| Workspace name | `program-<id>` (and `plan-<id>`) | `plan-<id>` |
| SQLite tables | `plans`, `programs`, `program_plans`, `events` | `tasks`, `plans`, `plan_tasks` (`task_id` UNIQUE), `events` |
| SQLite columns | `plan_id`, `program_id` | `task_id`, `plan_id` |

## 2. New pieces

### 2.1 Link value object, `P/domain/entities/link.py` (dom, P)

```python
type JsonValue = str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]


class LinkMode(StrEnum):
    AFTER_OUTPUT = "after-output"
    AFTER_TASK = "after-task"


DEFAULT_LINK_MODE: Final = LinkMode.AFTER_OUTPUT


@dataclass(frozen=True, slots=True, kw_only=True)
class Link:
    from_task: str
    to_task: str
    outputs: tuple[str, ...] = ()
    mode: LinkMode = DEFAULT_LINK_MODE
    metadata: Mapping[str, JsonValue] = field(default_factory=dict, hash=False)
```

Metadata is carried, never interpreted. Enforced by `Plan.check`: both endpoints are task IDs of the plan; no self-link; no cycle; at most one link per `(from_task, to_task)` (duplicate rejected); `after-output` requires non-empty `outputs`; `after-task` allows empty `outputs`; every output name non-blank (parser also checks `[A-Za-z0-9_.-]+`).

### 2.2 `after-task` readiness (dom, P)

Mode is read from the `Link` held by the Plan; service functions take no separate mode argument.
`after-output`: today's rule: only steps importing a listed output wait, for the one step that produces it.
`after-task`: gates every pending leaf step of the consumer task until the producer task is finished. Finished = sealed, and every step and gate completed or skipped. Listed outputs add no extra wait; they import once the producer is finished.

| # | Situation | Result |
| --- | --- | --- |
| 1 | Producer has an open decision or approval gate | not finished; blockers include the gate as `TASK:NODE` |
| 2 | Producer step split, children unfinished | not finished; blockers list unfinished leaf children |
| 3 | Skipped branch in producer | counts as done |
| 4 | Producer not sealed | not finished; blockers list pending steps, or empty with sealed false; consumer stays blocked |
| 5 | Producer has a failed step | not finished; the failed step is a blocker |
| 6 | Link lists outputs and producer finished | consumer steps ready; imports resolve to archived outputs |
| 7 | A `after-task` B, B `after-output` C | C's importing step waits for B's producing step, which waits for A; C blocked until A finished. Graph G carries edges from every consumer node to every producer node |

Blocker order: in-task first, then cross-task in link order, within one link in producer `order()`.

### 2.3 `plan_readiness` (dom, P, `P/domain/services/plan_readiness.py`)

Pure module-level functions, no I/O.

```python
@dataclass(frozen=True, slots=True)
class StepRef:
    task: str
    step: str

    def __str__(self) -> str: ...  # "TASK:STEP"
    @classmethod
    def parse(cls, text: str) -> "StepRef": ...  # ValueError on malformed ref


@dataclass(frozen=True, slots=True)
class ImportedInput:
    name: str
    source: StepRef
    reference: str


def check_link_outputs(plan: Plan, tasks: Mapping[str, Task]) -> list[PlanIssue]: ...
def cross_blockers(plan: Plan, tasks: Mapping[str, Task]) -> dict[str, tuple[str, ...]]: ...
def cross_blockers_of(
    plan: Plan, tasks: Mapping[str, Task], task_id: str, step_id: str
) -> tuple[str, ...]: ...
def plan_ready(
    plan: Plan, tasks: Mapping[str, Task]
) -> tuple[str, ...]: ...  # "TASK:STEP" in plan order
def imported_inputs(
    plan: Plan, tasks: Mapping[str, Task], task_id: str, step_id: str
) -> dict[str, ImportedInput]: ...
```

`imported_inputs` raises `WorkflowGate` with `{"waiting_for": [...], "plan": plan.id}` when a producer is not done (`after-task`: producer task not finished). `Task.finished` already exists; no `roots()` added.

### 2.4 `PlanDiagramGenerator` (app, P, `P/application/projections/plan_diagram.py`)

```python
class PlanDiagramGenerator:
    def generate(self, plan: PlanDto) -> PlanDiagramDto: ...  # stateless, no I/O
```

Nodes `DrawNode(id=task_id, kind="task", text=(task_id,))` in plan order. Edges `DrawEdge(from_task, to_task, label)` in link order: `after-output` label = outputs joined `", "`; `after-task` no outputs: `"after task"`; `after-task` with outputs: `"after task: " + ", ".join(outputs)`. Direction constant as `draw_task`. Calls `shared.mermaid_draw.render(drawing, frozenset())`. Imports only application DTOs and `shared.mermaid_draw`. No tasks → `mermaid == ""`. Nothing stored; `ShowPlanHandler` copies the result into `PlanDto.mermaid`.

### 2.5 `IPlanParser`, `PlanParserAdapter`, `LinkDto`, `PlanSpecDto`

`IPlanParser.parse(text: str, base: Path) -> PlanSpecDto` (outbound capability port, `P/application/ports/i_plan_parser.py`) raises `InvalidPlanFile` listing every problem. `PlanParserAdapter` builds `PlanSpecDto` and `LinkDto`. Allowed top-level keys: `version`, `id`, `hitl`, `tasks`, `links`. A `diagram` key gives: `'diagram' is no longer a plan key: declare each relation under 'links:' with from, to, outputs, mode and metadata`. Task keys use `ENTITY_ID`. Parser has no Mermaid dependency.

```python
@dataclass(frozen=True)
class LinkDto:
    from_task: str
    to_task: str
    outputs: tuple[str, ...] = ()
    mode: str = "after-output"
    metadata: dict[str, Any] = field(default_factory=dict)
    line: int | None = None
```

Parser checks: only allowed link keys, `from`/`to` strings; `outputs` list of valid names, required for `after-output`; `mode` one of two, default `after-output`; `metadata` a map; repeated `(from, to)` rejected. Domain structure checks repeat in `Plan.create` (`InvalidPlan`).

### 2.6 `plan show` payload (app + int)

`PlanResponse` keys in order: `id`, `outcome`, `hitl`, `open`, `order`, `links` (`from_task`, `to_task`, `outputs`, `mode`, `metadata`), `done`, `ready` (`"TASK:STEP"` list), `blocked` (`"TASK:STEP"` → blockers), `tasks` (task ID → `next_step`, `workflow`, `finished`, `ready`, `steps` of `status` and `blockers`), `mermaid`. `plan show PLAN_ID --mermaid` prints only the `mermaid` text.

### 2.7 Legacy names (int, `C/legacy_names.py`)

```python
class RenamedName(InvalidUsage):
    __error_code__ = "renamed_name"

    def __init__(self, old: str, new: str) -> None:
        ...
        # message: f"'orca-planner {old}' was renamed to 'orca-planner {new}'."
        # metadata: {"old": old, "new": new}
        # next_steps: (f"Run 'orca-planner {new} --help'.",)


LEGACY_COMMANDS: Final[
    Mapping[tuple[str, str | None], str]
]  # (group, command | None) -> replacement
LEGACY_OPTIONS: Final[
    Mapping[tuple[str, str], str]
]  # (group, command) -> replacement for the dropped program option


def check_legacy(argv: Sequence[str]) -> None: ...  # raises RenamedName
```

`check_legacy` skips value-taking global options (`--store`, `--env-file`, `--backend`, `--project`), reads the first two positional tokens and option names. `app.run()` calls it inside the existing `try` before Typer dispatch; exit code 2 comes from the `InterfaceException` category.

| Old | Replacement |
| --- | --- |
| `program compile`, `program show`, `program create`, `program bind` | `plan compile`, `plan show`, `plan create`, `plan bind` |
| `program add` | `task create --plan PLAN_ID` |
| `program` any other command | `plan --help` |
| `plan list`, `plan events`, `plan delete`, `plan seal` | `task list`, `task events`, `task delete`, `task seal` |
| `task put`, `split`, `brief`, `claim`, `complete`, `fail`, `retry` | `step put`, `step split`, `step brief`, `step claim`, `step complete`, `step fail`, `step retry` |
| `step create`, `edit`, `delete`, `prune`, `latest`, `show`, `list`, `validate` | `step-definition` + same command |
| `step brief` with exactly one positional | `step-definition brief` (by arity) |
| `orca start --program`, `instructions --program` | `orca start PLAN_ID`, `instructions PLAN_ID` |

Undetectable (same name, new meaning): `plan show`, `plan create`, `instructions PLAN_ID`, `step brief` with two positionals. The rename map lists them as "same name, new meaning".

### 2.8 `coordinator_prompt@2` (dom, P)

```python
TEMPLATE_VERSION: Final = "coordinator_prompt@2"
PREAMBLE_MARKER: Final = f"=== ORCA-PLANNER COORDINATOR ({TEMPLATE_VERSION}) ==="
type PromptBackend = Literal["file", "sqlite"]


def render_coordinator_prompt(
    plan_id: str, store: str, project: str, backend: PromptBackend
) -> str: ...
```

`PromptSubject` deleted. Fields `{plan_id} {store} {project} {backend} {globals}`. The template (frozen; `tests/snapshots/**` byte-compare it; ends with one newline):

```
=== ORCA-PLANNER COORDINATOR (coordinator_prompt@2) ===
You are the coordinator of plan {plan_id}. Run it to the end yourself: no human is in the loop, and you do not hand the work back to the session that started you.

Plan store: {store}
Project root: {project}
Storage backend: {backend}

This workspace has no plan store of its own. Run every orca-planner command with these global options right after "orca-planner": {globals}. Never run orca-planner without them.

Every task of this plan is yours: the instructions list the ready steps of every task, each naming its task. Drive all of them from here and never start another coordinator for one of its tasks.

Orca Run:
- If you have no Orca Run for plan {plan_id} yet, create one with: orca orchestration run-create --objective "plan {plan_id}" --environment local --json
  The Run is bound to you. Its ID is the RUN_ID used below.
- If you already created one (after a restart or a context reset), resume it with: orca orchestration run-use --id RUN_ID --environment local --json
  Never create a second Run.

Loop. Repeat these steps in order until the only action left is "done":
1. Instructions: run: orca-planner {globals} instructions {plan_id} --json
   Read every action it returns.
2. Dispatch: dispatch ready steps. For each dispatch action, run the orca-planner orca dispatch command it shows: put {globals} after "orca-planner", replace <run-id> with your RUN_ID, and add "--placement child" before "--yes". Workers then open inside this workspace.
3. End turn: when no ready step is left to dispatch, end your turn. Orca wakes you with worker_done when a worker reports.
4. On worker_done: build evidence.json from the worker's report (outputs keyed by output name, evidence keyed by criterion), then record the result with: orca-planner {globals} step complete TASK STEP ASSIGNMENT evidence.json --yes
   or, when the worker failed: orca-planner {globals} step fail TASK STEP ASSIGNMENT "REASON" --yes
   Then repeat from step 1.

Decisions and approvals: pass them on evidence. Nobody is waiting to be asked. When a task needs a decision or an approval, check the recorded evidence against its criteria and resolve it yourself with: orca-planner {globals} decision resolve TASK NODE BRANCH --reason "WHY" --yes
These rules replace any line of the instructions protocol that says to ask the user.

Worker questions: answer every question a worker asks (ask) from the plan, the step brief and the evidence already recorded.
Escalate to the human only what you cannot resolve from the plan: say what you tried and what you need.

Delivery: merge the finished work directly into main. Do not open a merge request or a pull request.
```

Receipts record `template: "coordinator_prompt@2"`; a bound receipt keeps `template: "bound"`.

### 2.9 `orca start` (app + int)

```python
class StartWorkspace(FrozenObject):
    plan_id: str
    store: str  # absolute
    project: str  # absolute
    backend: Backend
```

`orca start PLAN_ID [--yes] [--json]`; always starts a plan; no `--program`. Orca's own `--run` stays on `orca dispatch`. Behaviour: (1) plan must exist (`UnknownPlan`); (2) take the receipt lock for `plan_id`; (3) return a stored receipt unchanged without calling Orca; (4) otherwise resolve the coordinator (`MissingCoordinatorModel`, `MissingCoordinatorRepo`), open workspace `plan-<id>`, then save the receipt, in that order; a failed start leaves nothing behind. The old per-task workspace gates are gone.

## 3. Resolved CLI tree

Global options unchanged. Help panel texts reworded.

| Group | Command | Arguments and flags | Old equivalent |
| --- | --- | --- | --- |
| `plan` | `compile` | `FILE [--yes] [--json]` | `program compile` |
| `plan` | `show` | `PLAN_ID [--mermaid] [--json]` | `program show` (adds `--mermaid`) |
| `plan` | `create` | `PLAN_ID [REQUEST_FILE] --hitl/--no-hitl [--workflow W] [--param NAME=VALUE]... [--yes] [--json]` | `program create` (no file); one-task `plan create` (with file) |
| `plan` | `bind` | `PLAN_ID --workspace W [--yes] [--json]` | `program bind` |
| `task` | `create` | `TASK_ID REQUEST_FILE --plan PLAN_ID [--workflow W] [--param NAME=VALUE]... [--takes FROM_TASK:OUTPUT]... [--yes] [--json]` | `program add`; old `plan create` |
| `task` | `show` | `TASK_ID [--expand PATH]... [--mermaid] [--json]` | `plan show` |
| `task` | `list` | `[--json]` | `plan list` |
| `task` | `events` | `TASK_ID [--json]` | `plan events` |
| `task` | `delete` | `TASK_ID [--force] [--yes] [--json]` | `plan delete` |
| `task` | `seal` | `TASK_ID [--yes] [--json]` | `plan seal` |
| `step` | `put` | `TASK_ID FILE [--yes] [--json]` | `task put` |
| `step` | `split` | `TASK_ID STEP_ID FILE --reason R [--yes] [--json]` | `task split` |
| `step` | `brief` | `TASK_ID STEP_ID [--json]` | `task brief` |
| `step` | `claim` | `TASK_ID STEP_ID ASSIGNMENT --worker W [--allow-missing] [--yes] [--json]` | `task claim` |
| `step` | `complete` | `TASK_ID STEP_ID ASSIGNMENT [FILE] [--output NAME=VALUE]... [--check N=NOTE]... [--gui N=NOTE]... [--yes] [--json]` | `task complete` |
| `step` | `fail` | `TASK_ID STEP_ID ASSIGNMENT REASON [--yes] [--json]` | `task fail` |
| `step` | `retry` | `TASK_ID STEP_ID ASSIGNMENT [--yes] [--json]` | `task retry` |
| `step-definition` | `create`, `edit`, `delete`, `prune`, `latest`, `show`, `list`, `validate`, `brief` | unchanged | old `step` group |
| `decision` | `resolve` | `TASK_ID NODE BRANCH [--reason R] [--yes] [--json]` | `PLAN_ID` → `TASK_ID` |
| `decision` | `brief` | `TASK_ID NODE [--json]` | same |
| `diagram` | `validate`, `compile` | `compile TASK_ID FILE` | `PLAN_ID` → `TASK_ID` |
| `orca` | `dispatch` | `TASK_ID STEP_ID ASSIGNMENT --run RUN [--repo --model --effort --base --placement --allow-missing --yes --json]` | `--run` kept |
| `orca` | `start` | `PLAN_ID [--yes] [--json]` | `--program` dropped |
| `orca` | `reconcile` | `TASK_ID STEP_ID ASSIGNMENT [--yes] [--json]` | |
| (root) | `instructions` | `PLAN_ID [--json]` | `--program` dropped |
| `workflow`, `import`, `skills` | unchanged | | |

**Where worker-unit verbs live (D-005).** `step` = worker verbs; the old `step` authoring group moves to `step-definition` (keeping both under `step` clashes on `brief` and gives `step show` two meanings; the glossary separates step and step definition). `seal` is under `task` because it freezes the step graph of a Task aggregate; this is the one place the contract differs from the spec's list of step verbs.

**Reference syntax (Q-001).** `TASK:STEP` is the only emitted form (`ready`, `blocked`, `blockers`, `sources`, `waiting_for`). `PLAN:TASK` is reserved: no command accepts it, nothing emits it (task IDs are unique store-wide). `--takes FROM_TASK:OUTPUT` is a different form (task and output name) creating an `after-output` link. No `--after` flag; `after-task` links come only from the plan file.

**`plan create` rules.** Without `REQUEST_FILE`: empty open plan (`CreatePlan`); `--workflow` or `--param` without a file is `InvalidUsage`. With `REQUEST_FILE`: one-task shortcut (`CreatePlanWithTask`), task ID = plan ID, plan stays open, both saved in one unit of work; ID must satisfy `ENTITY_ID`, validated before any write. Repeating the same call returns `unchanged`; a different `--hitl` gives `PlanExists`.

## 4. Repository and adapter rules, import-linter changes

- Write repository of each aggregate root lives in `P/domain/repositories/`: `ITaskRepository` (root Task), `IPlanRepository` (root Plan); `IPlanningRepository` composes them for the unit of work. Read repositories in `P/application/ports/read_repositories/`: `ITaskReadRepository`, `IPlanReadRepository`.
- Handlers are inbound actions and return DTOs. CLI commands call handlers from `bootstrap.Handlers` only.
- New or renamed infrastructure classes end in `Adapter`: `FilePlanningRepositoryAdapter`, `SqlitePlanningRepositoryAdapter`, `PlanParserAdapter`.
- New converters are `to_<destination>`: `to_link_dto`, `LinkDto.to_link`, `to_link_response`. Existing factories keep names (`from_task`, `from_plan`, `from_dto`).

`pyproject.toml` contract edits (made by `join`):

| Old contract | New |
| --- | --- |
| "The plan aggregate does not know programs" | Renamed "The task aggregate does not know plans". Source `...domain.entities.task`. Forbidden `...entities.plan`, `...entities.link`, `...services.plan_readiness`. |
| (none) | "The plan aggregate does not know tasks". Source `...domain.entities.plan`. Forbidden `...entities.task`, `...entities.step`, `...services.plan_readiness`. |
| (none) | "The step entity is a leaf". Source `...domain.entities.step`. Forbidden `...entities.task`, `...entities.plan`, `...entities.link`, `...services.plan_readiness`. |
| "Domain and application do not import the diagram parser" | same name; forbidden becomes `...planning.infrastructure.inbound`, `yaml`, `orca_planner.shared.mermaid` |
| (none) | "The plan diagram generator has narrow imports". Source `...application.projections.plan_diagram`. Forbidden `...planning.domain`, `...planning.infrastructure`, `orca_planner.shared.mermaid`, `yaml`. |
| (none) | "Only the CLI app uses the legacy name table". Source `...interfaces.cli.commands`, `...interfaces.cli.responses`, `...interfaces.cli.bootstrap`. Forbidden `...interfaces.cli.legacy_names`. |
| all other existing contracts | unchanged |

## 5. Final write sets (only where they differ from the decomposition)

Deleted paths marked "delete".

| Task | Final write set |
| --- | --- |
| `contract` | `docs/design/rename-cli/contract.md`, `CONTEXT.md`, `docs/adr/0001-plan-task-step-naming.md` (unchanged text) |
| `d-aggregates` | `P/domain/entities/{identifiers,step,task,plan,gate,event,conclusion}.py`; delete `program.py`; `P/domain/repositories/{i_task_repository,i_plan_repository,i_planning_repository}.py`; delete `i_program_repository.py`; `P/domain/services/transitions.py` |
| `d-links` | `P/domain/entities/link.py`, `P/domain/services/plan_readiness.py`; delete `program_readiness.py` |
| `d-prompt` | as decomposition |
| `s-shared` | `src/orca_planner/exceptions/**`, `src/orca_planner/shared/**`, `src/orca_planner/utils.py` |
| `w-sweep` | `W/**` (incl. the stored-key change 1.E) |
| `a-dtos-ports` | `P/application/dtos/{step_dto,task_dto,plan_dto,deleted_task_dto,instructions_dto,brief_dto,event_dto,harness_dto,orca_defaults_dto,workspace_receipt_dto}.py`; delete `program_dto.py`, `deleted_plan_dto.py`; `P/application/ports/**` incl. `i_plan_parser.py` (delete `i_program_parser.py`), `read_repositories/{__init__,i_task_read_repository,i_plan_read_repository}.py` |
| `a-plan-handlers` | `P/application/handlers/commands/{create_task,create_plan,create_plan_with_task,compile_plan,bind_plan,delete_task}_handler.py`, `member_task.py`; delete old `add_program_plan_handler.py`, `bind_program_handler.py`, `compile_program_handler.py`, `create_program_handler.py`, `delete_plan_handler.py`, `member_plan.py` |
| `a-step-handlers` | `P/application/handlers/commands/{workflow_handler,keep_conclusion,orca_dispatch_handler,orca_start_handler}.py` |
| `a-queries` | `P/application/handlers/queries/{decision_brief,step_brief,show_task,show_plan,list_tasks,task_events,plan_instructions,parse_harness}_handler.py`, `task_instructions.py`; delete `instructions_handler.py`, `program_instructions_handler.py`, `show_program_handler.py`, `list_plans_handler.py`, `plan_events_handler.py`, `task_brief_handler.py` |
| `a-diagram` | `P/application/projections/{task_drawing,plan_diagram}.py`; delete `plan_drawing.py` |
| `i-persistence` | `P/infrastructure/outbound/persistence/**`, `P/infrastructure/outbound/memory/**` |
| `i-parser` | `P/infrastructure/inbound/{plan_parser,harness_parser}.py`; delete `program_parser.py` |
| `i-orca` | unchanged paths |
| `c-core` | `C/{app,bootstrap,options,errors,output,exit_codes,skill_guides,npx_skills,evidence,__init__}.py`, `src/orca_planner/__main__.py` (calls `check_legacy` in `run()`) |
| `c-legacy` | `C/legacy_names.py` (defines `RenamedName`; `errors.py` untouched) |
| `c-cmd-plan` | `C/commands/plan_commands.py` and `C/commands/task_commands.py` (new content, each copied from `program_commands.py` and `plan_commands.py` at base), `C/responses/{plan,task,deleted_task}_response.py`; delete `program_commands.py`, `program_response.py`, `deleted_plan_response.py` |
| `c-cmd-step` | `C/commands/step_commands.py` (rewritten in place from old `task_commands.py`), `C/responses/{brief,event}_response.py` |
| `c-cmd-orca` | as decomposition |
| `c-cmd-misc` | `C/commands/{workflow,diagram,import,skills,step_definition}_commands.py` (`step_definition_commands.py` successor of old `step_commands.py`, created from base), `C/responses/{diagram,envelopes,guide,image_import,step_definition,workflow}_response.py`; delete `C/responses/step_response.py` |
| `t-*` | decomposition lists with renames: `test_plans.py` → `test_tasks.py`, `test_plan_delete.py` → `test_task_delete.py`, `test_plan_compact.py` → `test_task_compact.py`, `test_program_open.py` → `test_plan_open.py`, `test_orca_start_program.py` → `test_orca_start_plan.py`; step-definition CLI tests in `test_step_definitions.py`. New: `test_links.py`, `test_plan_readiness.py`, `test_plan_diagram.py`, `test_plan_parser.py`, `test_legacy_names.py`, `test_task_create.py`, `test_rename_map.py`, `test_no_program_word.py`. |
| `docs-*` | as decomposition |
| `join` | adds the `pyproject.toml` edits of section 4 |
| `rename-map` | `docs/rename-map.md` |

`t-app-infra`: `DeleteTask` tests seed a task with no plan directly through the repository (no CLI route creates one).

## 6. Error model

Classes in `src/orca_planner/exceptions/planning_errors.py` unless stated. Messages follow the old wording with the R0 token map. Metadata keys are part of the JSON error payload.

| Old class, code | New class, code | Category | Notes |
| --- | --- | --- | --- |
| `PlanExists`, `plan_exists` | `TaskExists`, `task_exists` | Application | next: inspect with `task show TASK_ID` or choose a new ID |
| `UnknownPlan`, `unknown_plan` (404) | `UnknownTask`, `unknown_task` (404) | Application | next: check task ID and --store, or `task create` |
| `ProgramExists`, `program_exists` | `PlanExists`, `plan_exists` | Application | next: `plan show PLAN_ID` or new ID |
| `UnknownProgram`, `unknown_program` (404) | `UnknownPlan`, `unknown_plan` (404) | Application | next: check plan ID and --store, or `plan create PLAN_ID --hitl\|--no-hitl --yes` / `plan compile FILE --yes` |
| `InvalidProgram`, `invalid_program` | `InvalidPlan`, `invalid_plan` | Domain | raised by `Plan.check`/`Plan.create`; message `f"{n} plan error(s): ..."`; metadata `{"errors": [{"task","node","output","line","message"}]}` (item key `plan` → `task`) |
| (none) | `InvalidPlanFile`, `invalid_plan_file` | Application | raised by `PlanParserAdapter` for malformed/unreadable file incl. `diagram:` rejection; same item shape and `of(errors)`; next: fix listed tasks and links, rerun; nothing changed |
| `InvalidPlan`, `invalid_plan` (stored record unreadable) | `InvalidRecord`, `invalid_record` | Infrastructure | "Cannot read the saved task 'x'." / "...plan 'x'."; next: recover from backup |
| `ProgramSealed`, `program_sealed` | `PlanSealed`, `plan_sealed` | Application | tasks only added to a plan made with `plan create` |
| `ProgramBound`, `program_bound` | `PlanBound`, `plan_bound` | Application | next: read with `orca start PLAN_ID --yes` |
| `WorkspaceBound`, `workspace_bound` | same | Application | "A workspace coordinates one plan..." |
| `PlanUnfinished`, `plan_unfinished` | `TaskUnfinished`, `task_unfinished` | Domain | metadata `{"task_id","next_step"}` |
| `PlanInProgram`, `plan_in_program` | `TaskInPlan`, `task_in_plan` | Application | metadata `{"task_id","plan_id"}`; refusal order kept: unknown, in-plan (never forced), unfinished unless `--force`, dry run |
| `IncompleteStep`, `incomplete_step` | `IncompleteStepDefinition`, `incomplete_step_definition` | Application | next uses `step-definition edit STEP_ID`, `task create` |
| `MissingOrcaRepo`, `MissingWorkerModel`, `MissingRequirements` | same codes | Domain | argument and metadata key `task_id` → `step_id` |
| `MissingCoordinatorModel`, `MissingCoordinatorRepo` | same | Domain | signature `(plan_id)`; metadata `{"plan_id"}` (old `{"subject","kind"}`) |
| `DispatchConflict` | same | Domain | next names `task show TASK_ID --json` |
| `OutputInPlanStore`, `output_in_plan_store` | same | Infrastructure | "run step complete again" |
| `EmptyDocument`, `InvalidIdentifier` | same | Domain | labels "Program ID" → "Plan ID", "Plan ID" → "Task ID" |
| `WorkflowGate`, `workflow_gate` | same | Domain | metadata `program` → `plan`; refs `TASK:STEP` |
| `StoreError`, `OrcaUnavailable`, `InvalidConclusion`, `MemoryUnavailable`, `UnknownWorkerModel`, `InvalidPlacement`, `InvalidDiagram` | same | unchanged | wording only |
| (none) | `RenamedName`, `renamed_name` | Interface | in `C/legacy_names.py`; exit 2 from `isinstance(error, InterfaceException)` in `exit_code_for` |

Code reuse: `plan_exists`, `unknown_plan`, `plan_sealed`, `plan_bound`, `invalid_plan` now mean something different (the chain rename; old stores and consumers are test data). The rename map lists every error code as an old/new row with a note on the changed meaning. Exit codes unchanged: `InterfaceException` → 2, other planner errors → 1.

## 7. Rules, flows, failure behaviour

Invariants: no name has two meanings at any stage (R0); dependencies point inward, domain imports no framework or I/O; task aggregate does not know plans, plan aggregate does not know tasks, step entity is a leaf; handlers never expose entities; expected failures are typed errors rooted in the project base; a link is the only record of a relation and the diagram is generated, never stored; `Task.hitl` copied once from the plan; task IDs unique store-wide, a task belongs to at most one plan; no migration, legacy reader or working alias.

Flows: (1) `plan compile FILE`: parser builds `PlanSpecDto`, `Plan.create` validates, each task compiled via the workflow catalog, `check_link_outputs`, all tasks and the plan saved in one unit of work. (2) `plan create ID --hitl` then `task create T REQUEST --plan ID [--takes A:out]`. (3) `plan create ID request.md --hitl --workflow W`: one task named ID in open plan ID. (4) `orca start PLAN_ID`: first call opens `plan-<id>` and saves the receipt; second returns the identical receipt without calling Orca. (5) old name: `check_legacy` raises `RenamedName`, exit 2.

| Condition | Behaviour | Result |
| --- | --- | --- |
| Plan file has `diagram:` | `InvalidPlanFile`, nothing saved | message names `links:` |
| Link repeats `(from, to)` | `InvalidPlanFile` | names pair and line |
| `after-output` link without outputs | `InvalidPlanFile` or `InvalidPlan` | names the link |
| Link output has no producing step, or two | `InvalidPlan` | issue with `task` and `output` |
| `task create` into a compiled plan | `PlanSealed` | exit 1 |
| `task create` with unknown plan | `UnknownPlan` (404) | exit 1 |
| Crash after task written, before plan | retry with same ID and request adopts the orphan; other retry gives `TaskExists` | no orphan survives a repeat |
| `plan create` ID fails `ENTITY_ID` | `InvalidIdentifier` before any write | exit 1 |
| `task delete` of any task in a plan | `TaskInPlan` (Q-003); `--force` does not apply | exit 1 |
| `orca start` with the dropped program option | `RenamedName` | exit 2 |
| `step brief ID@1` (old definition form) | `RenamedName` naming `step-definition brief` | exit 2 |
| Start receipt exists but unreadable | `StoreError` | exit 1 |

## 8. Acceptance mapping

AC1: ordering rule plus frozen signatures; red tests from §1 to §3. AC2: §6 and the Q-004 allowlist. AC3: §3; help dump test rejects the old word outside the allowlist. AC4: compile flow; one folder per node under `tasks/` (1.H). AC5, AC6: 2.2 and 2.3; default mode `after-output`. AC7: 2.9. AC8: §5 `rename-map` row plus 1.G. AC9: 2.7. AC10: 1.H. AC11: 2.1, 2.4, 2.5, 2.6. AC12: 2.8. AC13, AC14: docs and file-set rules (§5).

## 9. Decisions, assumptions, open questions

| Type | ID | Detail |
| --- | --- | --- |
| decision | D-001 | Flat store `tasks/<id>` and `plans/<id>`. Rejected nested `tasks/<plan>/<id>` (forces a plan argument on every task command and makes `PLAN:TASK` necessary). |
| decision | D-002 | Plan and Task are two aggregates; one adapter class per backend implements both ports. Rejected `Task.plan_id` back-reference and merging Task into Plan. Creating a task writes both in one unit of work as a named exception: SQLite one transaction; file adapter writes tasks first, plans last, a repeat adopts an orphan. `plan_tasks.task_id` UNIQUE. |
| decision | D-003 | Names follow R0. `TaskDefinition` → `StepSpec`, key `definition` → `spec`, workflow-step ref key `step` → `step_definition`. |
| decision | D-004 | New `InvalidPlan` (structure), old corrupt-record error → `InvalidRecord`, parser raises `InvalidPlanFile`. Chain-renamed codes keep the chain's meaning. |
| decision | D-005 | `step` = worker verbs, `step-definition` = template authoring; `seal` under `task`. |
| decision | D-006 | `plan create` has two forms; `task create` inherits `hitl`; no `--after`. |
| decision | D-007 | `Link` frozen dataclass with `LinkMode` StrEnum in the same module (planning context convention; no new abstractions). JSON keys `from_task`/`to_task`; plan file `from`/`to`. |
| decision | D-008 | `after-task` gates every pending leaf step of the consumer until the producer is finished; §2.2 table binding. |
| decision | D-009 | Diagram generator is an application projection using `shared.mermaid_draw`, stores nothing, fills `PlanDto.mermaid`. |
| decision | D-010 | `IPlanParser` outbound capability port; `PlanParserAdapter` raises `InvalidPlanFile`; one ID grammar. |
| decision | D-011 | Cross-task refs `TASK:STEP`; `PLAN:TASK` reserved (Q-001). |
| decision | D-012 | `orca start` always starts a plan; receipts drop `kind`; gates removed; template `@2`. |
| decision | D-013 | `legacy_names.py` in the interface layer, called only from `app.run()`; `RenamedName` derives from `InvalidUsage`. |
| decision | D-014 | `Plan.check_outputs` moves to `plan_readiness.check_link_outputs`. |
| decision | D-015 | Instruction-protocol `StepDto` → `ActionDto`; per-task instruction handler deleted. |
| decision | D-016 | Workflow context changes one stored key (`plan_id` → `task_id`). |
| assumption | A-001 | `Task.finished` exists and is the producer-done test. |
| open | Q-001 | Cross-task ref syntax: default `TASK:STEP` only, `PLAN:TASK` reserved (narrows spec §8 Q3; coordinator to confirm). |
| open | Q-002 | `after-task` gates every step of the consumer (default). |
| open | Q-003 | `task delete` is always refused for tasks in a plan (rule carried literally); cascading `plan delete` is a follow-up. |
| open | Q-004 | Grep allowlist for "program": the ADR, `CONTEXT.md`, `docs/rename-map.md`, the README old/new table, `docs/design/rename-cli/contract.md`, `src/orca_planner/interfaces/cli/legacy_names.py`, `tests/test_legacy_names.py`; `tests/test_no_program_word.py` pins the list (and is itself allowlisted). Spec AC2 allowed only the ADR and old-name error messages; R7, R8 and the glossary force the rest. |

Delivery impact: integration points `bootstrap.py` (owner `c-core`), `pyproject.toml` (owner `join`), the two store adapters, CLI group wiring in `app.py`. No migration. Risks: cross-task mypy and import errors until `join` (record as amendments). Tests: unit (domain, readiness, parser, generator), integration (stores, handlers), CLI contract (help dump, old names, rename map), snapshot (`coordinator_prompt@2`).

## 10. Design review (ddd-reviewer, design-review mode, round 1)

Findings as raised, with resolution. Status: resolved = incorporated or answered with reason; none left open as critical or high. No second round run.

| ID | Sev | Finding | Resolution | Status |
| --- | --- | --- | --- | --- |
| F-1 | high | Creating a task saves Task and Plan in one UoW (two aggregates); file adapter has no atomicity (orphan `task.json` after crash) | Accepted: named exception D-002; SQLite one transaction; file adapter tasks first, plans last; retry adopts orphan | resolved |
| F-2 | high | `hitl` has two writers; imports/exports/bindings ownership unstated; "≥1 task" contradicts empty open plan | Accepted: `hitl` copied once at creation; ownership table in 1.A; `Plan.check(require_tasks=...)` | resolved |
| F-3 | high | Plan ID regex differs from task key regex; one-task shortcut may fail late | Accepted: single `ENTITY_ID` grammar | resolved |
| F-4 | high | `after-task` readiness underspecified (open gate, split producer, skipped branch, roots, listed outputs, transitive) | Accepted: seven-case table 2.2, mode read from Link on Plan, transitive via `requires` closure | resolved |
| F-5 | high | `IPlanParser` placement vs inbound adapter; `base` untyped; parse failure typed as domain error | Accepted: capability port, `base: Path`, `InvalidPlanFile` (application) for files, `InvalidPlan` (domain) for structure | resolved |
| F-6 | med | Codes reused with new meaning; metadata key renames; `RenamedName` exit code hard-coded | Partly accepted: code table, metadata renames, exit code derived from category. Partly rejected: chain-renamed codes keep chain meaning (spec R1 and ADR require one simultaneous rename; old stores are test data). New concepts get new codes (`invalid_record`, `invalid_plan_file`) | resolved (partly rejected with reason) |
| F-7 | med | Diagram generator in application imports `shared.mermaid_draw`; `PlanDto.mermaid` is presentation; prompt signature takes store path and backend | Rejected: projections package and `PlanDto.mermaid` already exist; spec R4 fixes the generator as an application service using the shared renderer; added import contract "plan diagram generator has narrow imports"; prompt signature stays plain strings per spec R6 and existing `PromptBackend` | resolved (rejected with reason) |
| F-8 | med | `plan_of` on write repository; composed port spans two aggregates; adapter naming; membership uniqueness | Accepted in part: `Sql...`/`File...PlanningRepositoryAdapter` names; `plan_tasks.task_id` UNIQUE. `plan_of` stays on write port returning an ID only (needed inside the same transaction by delete and create handlers); one class per backend implements both ports (D-002) | resolved |
| F-9 | med | `LinkMode` should be `LinkModeEnum` in its own file; `Link` should be a ValueObject; `plan_readiness` needs `_service` suffix | Rejected as stated, deviation recorded (D-007): planning context uses `entities/` only, frozen dataclasses and Literal; spec §4 forbids new abstractions; `Link.metadata` typed `JsonValue` | resolved (deviation recorded) |
| F-10 | med | Missing import contracts (plan↛task; diagram parser module list; `legacy_names` importers) | (a) accepted: `check_outputs` moved out, contracts added; (b) module list fixed in §4, generator contract added; `shared.mermaid` rename rejected as churn touching the workflow context; (c) accepted: legacy-names contract | resolved |

Open findings: none. Open design questions: Q-001 to Q-004 above, each with a default.
