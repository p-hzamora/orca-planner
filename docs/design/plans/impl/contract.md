# Contract amendment: plans-impl

Status: sealed for task `plans-impl` (written by the python-suite:ddd-architect agent).

The sealed contract is `docs/design/plans/contract.md` plus this amendment; where they differ, this amendment wins. Section numbers (§) refer to the base contract. Paths are relative to `src/orca_planner/`.

## A. Whole-plan links removed (Q3)

| Base item | Amendment |
| --- | --- |
| `Link.output: str \| None`, `Link.whole_task` (§1.2) | `Link.output: str`, required, no default. `whole_task` is deleted. Docstring: "Task `consumer` takes `output` of task `producer`." |
| `Plan.check` invariant 4 | A link's output is nonblank. Message: `"link output must not be blank"`, `task=consumer`. |
| `StepRef` "*" (§2) | `step` is never "*". `StepRef.parse` splits on the first ":" and raises `ValueError` if either side is empty. |
| §2.1 group 2 (whole-plan links) | Deleted. Blockers are now two groups, in this order: (1) imports, (2) cross-plan write conflicts. `plan_ready` and `cross_blockers*` never emit a `task:*` ref. |
| §2.2 edge (c) of G | Deleted. G has edges (a) in-plan requires and (b) import edges only. |
| §2.2 "No cycles" | Reads: imports point to an earlier task in `plan.order()`, and conflict waits point to an earlier `key`. Nothing else. |
| §5.3 unlabeled edge | Unlabeled `a --> b` is a syntax error (see C.2). The bullet "labeled and unlabeled edge between the same pair" is deleted. |
| §6 `blocked` example | Unchanged. No `task:*` key or value can occur. |
| D-008 | Deleted. |

## B. Settlements recorded

| ID | Decision |
| --- | --- |
| D-007 (Q2) | Accepted as written. `task show`, `instructions TASK` and `step brief` stay plan-local, and `claim` is authoritative. `PLAN_PROTOCOL` carries the extra rule (see C.7). P7 docs must say: drive a plan with `instructions --plan` and `plan show`. |
| D-009 (R2) | Accepted. A failed step also blocks write-ordered successors in other tasks, exactly as `Task._write_conflicts` does in a task. Spec item 7 is read that way. Nothing special is coded. |
| D-016 (new) | `compile` raises on structural issues before compiling any task (see C.3). Reason: `check_outputs` and `imports_of` need a `Plan` instance, and `Plan.create` refuses an invalid one. |
| D-017 (new) | `ImportedInputsDto` lives in `dtos/plan_dto.py`, not `brief_dto.py`. Reason: P3's port imports it, so it must exist before P5. |
| D-018 (new) | P4 runs right after P1 (order in section F). Reason: `PlanDto.from_plan` calls the readiness service. |

## C. Pinned details

### C.1 Error codes and exit codes

| Class (file `exceptions/planning_errors.py`) | Base | `error.code` | Exit | Notes |
| --- | --- | --- | --- | --- |
| `InvalidPlan` | `DomainException` | `invalid_plan` | 1 | `metadata = {"errors": [...]}` |
| `PlanExists` | `ApplicationException` | `plan_exists` | 1 | Message: `"Plan 'x' already exists with different inputs."` |
| `UnknownPlan` | `ApplicationException`, `__http_error__ = 404` | `unknown_plan` | 1 | Message: `"Plan 'x' does not exist."` or `"No plans at <store>."` |
| `WorkflowGate` (reused) | `DomainException` | `workflow_gate` | 1 | Claim, dispatch and brief refusals |
| `InvalidUsage` (reused) | `InterfaceException` | `invalid_usage` | **2** | `interfaces/cli/errors.py` |
| `UnreadableDocument`, `ConfirmationRequired` (reused) | `InterfaceException` | `unreadable_document`, `confirmation_required` | 2 | |
| `InvalidTask`, `StoreError` (reused) | `InfrastructureException` | `invalid_task`, `store_error` | 1 | |

`exit_code_for` returns 2 for any `InterfaceException` and 1 for everything else.

`next_steps` text for `InvalidPlan`, `PlanExists` and `UnknownPlan` is as in §7.

**`InvalidPlan.of(errors)`** (a classmethod):
- Each error is a dict with the five keys `task`, `node`, `output`, `line`, `message`. All keys are always present, with `None` when not applicable.
- The message is `f"{n} plan error(s): " + "; ".join(parts)`.
- Each part is `prefix + message + suffix`.
  - `prefix` is `""` when `task` is None, `f"{task}: "` when `node` is None, and `f"{task}:{node}: "` otherwise.
  - `suffix` is `f" (line {line})"` when `line` is set.
- `metadata = {"errors": errors}` (JSON-safe).

### C.2 Parser (`infrastructure/inbound/plan_parser.py`, `PlanParser.parse(text, base)`)

It collects every syntax error, then raises one `InvalidPlan.of(...)`. It reads each task's request file as `base / request` (absolute paths work).

| Condition | `task` | `node` | `output` | `line` | `message` |
| --- | --- | --- | --- | --- | --- |
| Unlabeled edge (new) | producer node ID | None | None | edge line | `"edges name the outputs they hand over"` |
| Empty output piece (`x,,y`, trailing comma) | producer | None | None | edge line | `"empty output name"` |
| Piece outside `[A-Za-z0-9_.-]+` | producer | None | the piece | edge line | `"invalid output name"` |
| Non-`[label]` node shape | node ID | None | None | node line | `"task nodes use [label]"` |
| Node ID not matching `NODE_ID` | node ID | None | None | node line | `"id must match [a-z][a-z0-9_-]*"` |
| Request file unreadable | task ID | None | None | task entry line | `"cannot read request file <path>"` |
| Any other `Report` error (`unsupported statement`, `has an empty branch label`, header, ...) | `report.node` | None | None | `report.line` | the report message |

Rules for the unlabeled-edge error:
- A single full text is `"1 plan error(s): api: edges name the outputs they hand over (line 7)"` (shown for task `api`, line 7).
- One error is emitted per unlabeled edge in `graph.edges` (a chain `a --> b --> c` gives two).
- Skip the edge when an existing `Report` error has the same line, `node == source` and message `"has an empty branch label"`. An empty `||` label is already reported and must not be reported twice.

Other parser rules:
- A duplicate `(producer, consumer, output)` triple collapses to one `LinkDto`.
- Each `LinkDto` carries its edge line. `TaskSpecDto.line` is the line of the task's entry under `tasks:`, or None when unknown.
- The parser does not call `check_branches` or `check_cycles` (as in §5.1).
- Free-text messages for all other problems (bad `version`, `hitl`, unknown key, missing `tasks` entry) are not pinned, and tests must not assert on them.

### C.3 `CompilePlanHandler.handle` flow (replaces §3.1 step definitions 1 to 6)

1. `spec = parser.parse(...)`.
2. `issues = Plan.check(task_ids, links)`. If any, raise `InvalidPlan` now, with those issues only. **Nothing else is compiled** (D-016). Then `plan = Plan.create(...)`.
3. For each task in file order:
   - `compiled = catalog.compile(ref, params)`.
   - `Task.create(id, request, hitl=spec.hitl, workflow=WorkflowPin(ref=compiled.ref, params=dict(compiled.params)))`.
   - `task.compile([StepDefinition(**d.model_dump()) ...], {k: Gate(**g.model_dump()) ...}, imports=plan.imports_of(id))`, exactly as `CreateTaskHandler` converts.
   - A `PlannerError` becomes an issue with `task=<id>` and `message=error.message`.
   - A `WorkflowGate` whose metadata has `decisions` becomes one issue per decision, with `task` and `node` set. Message: `"decision 'x' is open and the plan has no human in the loop"`.
4. `plan.check_outputs(tasks)` is collected. Messages are as in §1.2, with one change: the unused-link issue also sets `output=x`, so a line can be found.
5. Any issue raises one `InvalidPlan`. Each issue's `line` comes from the spec:
   - If `output` is set, the first `LinkDto` where `output` matches and `task` is its producer or consumer.
   - Otherwise `TaskSpecDto.line` of `task`.
   - Otherwise None.
6. The transaction (`uow.write(create=True)`) is as in §3.1 step definition 6. The `unchanged` comparison uses `Plan.same_as` plus `(request, hitl, workflow, imports)` per task.
   - Collision issue messages, exactly: `"task 'x' already belongs to plan 'y'"` and `"task 'x' already exists with different inputs"`.
   - Adopted tasks are not saved and not logged again. Only missing tasks get `save` and `log(task.id, transitions(None, task))`.
   - `save_plan(plan)` always runs last.
   - `catalog.pin` runs only for new tasks.

### C.4 Plan JSON (`result` inside the `{"ok": true, "result": ...}` envelope)

Responses live in `interfaces/cli/responses/plan_response.py`. They are built with `PlanResponse.from_dto(dto: PlanDto)`, not `model_validate`, because the response has a derived `finished` field.

**`plan compile` and `plan show`** (`PlanResponse`) have exactly these keys:

| Key | Type |
| --- | --- |
| `id` | str |
| `outcome` | `"saved"`, `"unchanged"` (compile only) or `"current"` (show only) |
| `hitl` | bool |
| `order` | list[str] |
| `links` | list of `{"producer", "consumer", "output"}`; no `line`, `output` always a str |
| `done` | bool |
| `ready` | list[str] of `"task:step"` |
| `blocked` | dict `"task:step"` to list[str] |
| `tasks` | dict task ID to `{"next_step", "workflow", "finished", "ready", "steps"}`, keys in plan order |

- `finished` is `next_step == "review"`.
- `tasks[p].ready` holds bare step IDs.
- `tasks[p].steps` is a dict step ID to `{"status", "blockers"}`, with `blockers` qualified `task:node`.
- `ready` lists tasks in `plan.order()`, steps in `Task.ready` order, and excludes cross-blocked steps.
- `blocked` has one key per pending leaf step (`status == "pending"`, no children, not skipped) whose total blockers are non-empty. The order is in-plan blockers first, then cross-plan, deduplicated.
- On `compile`, `blocked` and `ready` are computed from the just-saved tasks.

**`instructions --plan`** (`PlanInstructionsResponse`) has exactly:
- `plan_id`
- `protocol`
- `step definitions`: each `{"task", "kind", "node", "title", "commands", "options", "blocked_by"}`
- `blocked`: each `{"task", "node", "waiting_for"}`

The terminal step definition is `{"task": null, "kind": "done", "node": null, "title": "Plan complete", "commands": ["orca-planner plan show <id> --json"], "options": {}, "blocked_by": []}`.

**Additive changes:**
- `StepResponse.task` and `BlockedResponse.task` are `str | None = None`, so single-plan output gains `"task": null`.
- `BriefResponse.imports: dict[str, str] = {}`.

`TaskResponse` and `TaskDto` are unchanged, so `task show` shows no imports. Text output:
- `plan show` and `plan compile` start with `Plan {id} ({outcome})`.
- Text output of `instructions --plan` starts with `# Coordinator instructions for plan {id}`.

### C.5 `instructions` argument handling

`instructions_commands.instructions` becomes `(ctx, task_id: Annotated[str | None, typer.Argument()] = None, plan: Annotated[str | None, typer.Option("--plan", help="Plan ID.")] = None, machine: JsonOption = False)`.
- The first line of the body is `if (task_id is None) == (plan is None): raise InvalidUsage("Give exactly one of TASK_ID or --plan PLAN_ID.")`. It runs **before** `ctx.obj.build()`, so no store is touched.
- Result: error code `invalid_usage`, exit **2** (`InvalidUsage` is an `InterfaceException`), for both and neither.
- `app.py` needs only `app.add_typer(plan_app, name="plan", help="Compile and inspect plans of linked tasks.")`. The `instructions` registration stays.

### C.6 Wiring (`interfaces/cli/bootstrap.py`)

New `Handlers` fields, added at the end: `compile_plan: CompilePlanHandler`, `show_plan: ShowPlanHandler`, `plan_instructions: PlanInstructionsHandler`.
- `CompilePlanHandler(adapter, catalog, PlanParser())`.
- `ShowPlanHandler(adapter)`.
- `PlanInstructionsHandler(adapter)`.
- `StepBriefHandler(adapter, LibraryBriefRenderer(), memory, plans=adapter)`. The same `briefs` instance is passed to `OrcaDispatchHandler`.
- `adapter` is the existing `FilePlanningAdapter` or `SQLitePlanningAdapter`. It implements `IPlanningUnitOfWork`, `ITaskReadRepository` and `IPlanReadRepository`.
- `plan_commands.py` uses `document` from `task_commands`. It imports no planning `domain` or `infrastructure` module (import-linter "CLI commands only use the composition root").

### C.7 Brief, protocol and claim details

- `PLAN_PROTOCOL` is `tuple(rule.replace("instructions TASK", "instructions --plan PLAN") for rule in PROTOCOL)` plus one extra rule: "Each step definition names its `task`, and every command already carries that task's ID. `task show`, `instructions TASK` and `step brief` are plan-local and may list a step that `claim` refuses; trust this response and `orca-planner plan show PLAN`."
- The same rule text covers D-007.
- `imported_inputs` and `claim` refusals use one message format: `f"Step {key!r} is waiting on {list(blockers)} in plan {plan_id!r}."` with metadata `{"waiting_for": [...], "plan": plan_id}`. A brief fails this way only for import blockers (group 1).
- Brief ordering: the brief is read first (the in-plan gate), then `plans.imports(...)` runs. A producer that has not completed gives `workflow_gate`.

### C.8 `Task` additions (to §1.1)

- `imports` is a dataclass field `tuple[str, ...] = ()`. `TypeAdapter(Task)` reads old documents (missing key gives `()`).
- `compile` stores `self.imports = tuple(sorted(set(imports)))` before the existing `put` loop. The "already sealed, same harness" branch compares imports too. The default `imports=()` keeps `CompileHarness.apply` (`workflow_handler.py`) and `CreateTaskHandler` calling it with two arguments unchanged.
- `conditional(key)` is true when `key in self.skipped`, or when any `g in self.ancestors(key)` is a gate with `kind == "decision"` and `resolution is None`. A resolved decision does not make a node conditional.
- `delivery(key)` calls `self.step(key)` first, so an unknown key raises `WorkflowGate`. It then returns `self._delivered(key)`.
- `importers` walks `definition.split_from` up through `self.steps` for the inheritance rule. "No in-plan ancestor produces it" uses `ancestors(leaf)`, which already includes the parent's requires.

### C.9 Storage

**File backend** (`persistence/file_adapter.py`)
- The constructor becomes `FileTaskRepository(tasks: Path, plans: Path)`. `FilePlanningAdapter.plans = root / "plans"`. Both `write` and `_read` pass both paths.
- `_commit_tasks` also stages `plans/<id>/plan.json` with the same temp-file protocol. It renames tasks first, then plans, and the events append stays last.
- `plan.json` is `TypeAdapter(Plan).dump_json(indent=2)`.
- A plan ID that does not match `PLAN_ID` has no path, so it is not found and never escapes the root.
- Plan reads never take the lock.
- A missing `plans/<id>/plan.json`, a missing `plans` directory or a missing store root all raise `UnknownPlan`. They never raise `UnknownTask` or `StoreError`.

**SQLite backend** (`persistence/sqlite_adapter.py`)
- `SQLitePlanningAdapter.write` creates `plans (id TEXT PRIMARY KEY, document TEXT NOT NULL)` and `plan_tasks (task_id TEXT PRIMARY KEY, plan_id TEXT NOT NULL)` with `IF NOT EXISTS` on every write, next to `events`.
- `save_plan` upserts `plans`, then runs plain `INSERT INTO plan_tasks`. A duplicate task surfaces as `StoreError` (the existing `_connect` wrapper turns `sqlite3.Error` into it). It is unreachable after the handler's `plan_of` check.
- A read of a plan with a missing database file raises `UnknownPlan`. The existing `_connect("ro")` raises `UnknownTask` for a missing file, so plan read paths catch it and re-raise `UnknownPlan`.
- A `sqlite3.OperationalError` on a missing table means "no plans" (`UnknownPlan` for `plan(id)`).
- `IPlanReadRepository.imports(task_id, step_id)` raises `UnknownTask` for an unknown task. For a task outside any plan it returns empty `inputs` and `sources`.

### C.10 T9 recovery path (how a test simulates the crash)

Both backends must reproduce "tasks exist, plan record missing".
- **File.**
  - Delete the directory `<store>/plans/svc/` (for example `shutil.rmtree`).
  - Leave `<store>/tasks/*` and their `events.jsonl` untouched.
  - The store root is the `--store` value, default `.orca-planner`.
- **SQLite.** Open the database file with `sqlite3` and run `DELETE FROM plans WHERE id = 'svc'` and `DELETE FROM plan_tasks WHERE plan_id = 'svc'`. Leave `tasks` and `events` rows untouched.
- **Optional variant (partial task write).** Additionally remove one task, `<store>/tasks/frontend/` for the file backend, or `DELETE FROM tasks WHERE id='frontend'` and `DELETE FROM events WHERE task_id='frontend'` for SQLite.
- **Expected result.**
  - `plan compile` gives `outcome == "saved"`.
  - `plan show svc` lists the tasks.
  - `api:contract` stays `completed`, with its attempts and evidence untouched.
  - The adopted tasks' event logs do not grow.
  - The variant recreates only the missing task.

## D. Corrections: base says X, real code has Y, contract now says Z

| # | Base says | Real code has | Contract now says |
| --- | --- | --- | --- |
| 1 | `Task.order()` and `ancestors()` "public form of `_order`, `_ancestors`" | `domain/entities/task.py`: `_order() -> list[str]`, `_ancestors(key) -> set[str]`, used internally | Keep the privates and add public wrappers: `order() -> list[str]` delegating to `_order`, `ancestors(key) -> frozenset[str]` delegating to `_ancestors`. |
| 2 | `Task.delivery(key)` is a new concept | `_delivered(key)` exists | `delivery` is a public wrapper over `_delivered` (C.8). |
| 3 | `tasks[a].finished`, `status(p)` as methods | `finished` and `ready` and `skipped` are properties, `status(key)` is a method returning `"pending"`, `"claimed"`, `"failed"`, `"completed"`, `"skipped"` or `"split"` | Use them as such. A split producer is `"completed"` only once its children's outputs are merged. |
| 4 | `Task.compile(defs, gates, imports)` with "defs, gates" | `compile(definitions: list[StepDefinition], gates: dict[str, Gate])` | The handler converts `DefinitionDto` to `StepDefinition` and `GateSpecDto` to `Gate` (C.3). |
| 5 | `…/inbound/plan_parser.py` and `…/application/ports/i_plan_parser.py` | Real paths: `bounded_context/planning/infrastructure/inbound/plan_parser.py`; `bounded_context/planning/application/ports/i_plan_parser.py` (next to `i_harness_parser.py`) | Use these. `PlanParser` follows the `HarnessParser` pattern. |
| 6 | `…/outbound/persistence/*` | `outbound/persistence/file_adapter.py` and `sqlite_adapter.py` (plus `evidence_archive.py`, untouched) | P3 writes only those two adapters. |
| 7 | P1 and P6 add "+ `i_planning_unit_of_work.py`, `read_repositories/__init__.py`, `bootstrap.py`, `app.py`, `brief_dto.py`, `instructions_dto.py`" as new | All of these exist already | They are modifications. Truly new files are `plan.py`, `i_plan_repository.py`, `i_planning_repository.py`, `plan_readiness.py`, `i_plan_parser.py`, `plan_dto.py`, `compile_plan_handler.py`, `show_plan_handler.py`, `plan_instructions_handler.py`, `i_plan_read_repository.py`, `plan_parser.py`, `plan_commands.py`, `plan_response.py`. |
| 8 | `IPlanningUnitOfWork.write()` yields `ITaskRepository` | `write(self, *, create: bool = False) -> AbstractAsyncContextManager[ITaskRepository]` | Only the yielded type changes, to `IPlanningRepository`. `ITaskRepository` (`find`, `save`, `log`) is unchanged. |
| 9 | `TaskDto` has `finished` (§6.2 example) | `TaskDto` (frozen dataclass, `domain` import ok) has `next_step`, `outcome`, `ready`, no `finished` | The response derives `finished` (C.4). `TaskDto` is not changed. |
| 10 | `TaskDto` adjusted by "`from_task` then adjusted" | `TaskDto` is a frozen `@dataclass`; `StepDto` and `DefinitionDto` are pydantic `FrozenObject` (`extra="forbid"`) | Adjust with `dataclasses.replace(task_dto, steps=..., ready=...)` and `StepDto.model_copy(update={"blockers": ...})`. |
| 11 | `StepDto(kind="done", task=None, ...)` | `StepDto.kind` is a `Literal` (`StepKind`); `build()` creates step definitions with `StepDto.model_validate({...})` | Add `task: str \| None = None` to `StepDto` and `BlockedDto`. Set it with `model_copy(update={"task": p})`. `build(task, *, done=True)` is keyword-only for `done`. |
| 12 | `IPlanReadRepository` imports `ImportedInputsDto` from `brief_dto.py` | `brief_dto.py` is written by P5, after P3 | The DTO lives in `plan_dto.py` (D-017). |
| 13 | P2 before P4 | `PlanDto.from_plan` needs `plan_readiness` | P4 runs after P1 and before P2 (D-018). |
| 14 | `InvalidPlan` raised after collecting everything incl. structural issues | `Plan.create` refuses an invalid plan, so no instance exists for `check_outputs` or `imports_of` | C.3, D-016. |
| 15 | `InvalidPlan` message `'N plan error(s): <task>: <message>; ...'` | `shared/mermaid.Report.raise_if_any` uses `"N diagram error(s): node: message (line L)"` | Format in C.1. |
| 16 | `InvalidUsage` raised for both or neither; test T10 says exit 1 | `exit_code_for`: `InterfaceException` gives exit 2 | Exit **2**. Base `test-designs.md` T10 is wrong on this point (see section G). |
| 17 | `ExitCode` "exit 1" for the plan errors | Correct | No change. |
| 18 | `CompilePlan(text, base)` is a plain dataclass and `ShowPlan` is a `FrozenObject` | `CreateTask` is a frozen dataclass; queries (`ShowTask`, `TaskInstructions`) are `FrozenObject` | Keep as in §3.1: the command is a frozen dataclass, the queries are `FrozenObject`. |
| 19 | `StepBriefHandler` gets `plans: IPlanReadRepository \| None = None` | `StepBriefHandler(repository, renderer, memory=None)`, a plain dataclass | Add `plans` as a fourth field with default None, after `memory`. |
| 20 | `FileTaskRepository` / `SQLite` internals | `FileTaskRepository(tasks)` with `pending` and `events`; SQLite `TaskRepositoryAdapter(db)` | Both gain `find_plan`, `save_plan`, `plan_of` (C.9). |

## E. Pinned signatures that stay as in the base

These are sealed in the base and unchanged unless listed above:
- `Plan`, `PlanIssue` and their methods (§1.2), except the `Link` change.
- `cross_blockers`, `cross_blockers_of`, `plan_ready`, `imported_inputs` and `ImportedInput` (§2).
- `CompilePlanHandler`, `ShowPlanHandler`, `PlanInstructionsHandler` (§3.1).
- `IPlanRepository`, `IPlanningRepository`, `IPlanReadRepository` (§4).
- `WorkflowHandler` cross-check (§4.3). `repository` there is already the combined `IPlanningRepository`, so no new constructor argument is needed.
- `IPlanParser` and the file format (§5), except the unlabeled-edge rule.

## F. Final write sets per P-step, and order

The order inside `impl` is **P1, P4, P2, P3, P5, P6**. P7 is the `docs` step.

| Step definition | Writes (all under `src/orca_planner/` unless noted) |
| --- | --- |
| P1 | `bounded_context/planning/domain/entities/plan.py` (new), `…/domain/entities/task.py`, `…/domain/repositories/i_plan_repository.py` (new), `…/domain/repositories/i_planning_repository.py` (new), `…/application/ports/transactions/i_planning_unit_of_work.py`, `exceptions/planning_errors.py`, `/pyproject.toml` (one import-linter contract: the task aggregate does not know plans) |
| P4 | `…/domain/services/plan_readiness.py` (new), `…/application/handlers/commands/workflow_handler.py` |
| P2 | `…/application/ports/i_plan_parser.py` (new), `…/infrastructure/inbound/plan_parser.py` (new), `…/application/dtos/plan_dto.py` (new; holds `LinkDto`, `TaskSpecDto`, `PlanSpecDto`, `PlanDto`, `ImportedInputsDto`), `…/application/handlers/commands/compile_plan_handler.py` (new) |
| P3 | `…/infrastructure/outbound/persistence/file_adapter.py`, `…/infrastructure/outbound/persistence/sqlite_adapter.py`, `…/application/ports/read_repositories/i_plan_read_repository.py` (new), `…/application/ports/read_repositories/__init__.py` |
| P5 | `…/application/handlers/queries/step_brief_handler.py`, `…/application/dtos/brief_dto.py` (`BriefDto.imports: dict[str, str] = {}`) |
| P6 | `…/application/handlers/queries/show_plan_handler.py` (new), `…/queries/plan_instructions_handler.py` (new), `…/queries/instructions_handler.py`, `…/application/dtos/instructions_dto.py`, `interfaces/cli/commands/plan_commands.py` (new), `interfaces/cli/commands/instructions_commands.py`, `interfaces/cli/responses/plan_response.py` (new), `interfaces/cli/responses/instructions_response.py`, `interfaces/cli/responses/brief_response.py`, `interfaces/cli/bootstrap.py`, `interfaces/cli/app.py` |
| tests (task step) | `tests/test_plans.py` only |

Not written by anyone: `shared/mermaid.py`, `shared/paths.py`, the library context, step definition or workflow schemas, `dtos/task_dto.py`, `dtos/step_dto.py`.

## G. Deltas the test writer must apply to `impl/test-designs.md`

- **T10:** `instructions` with both a task ID and `--plan` (and with neither) exits **2** with `invalid_usage`, not 1.
- **T8:** assert `error.metadata.errors[i].task == "api"`, `line` is an int, and the message contains `"edges name the outputs they hand over"`.
- **T9:** use the recovery path in C.10.
- **T1:** the error is raised from `Plan.check` at step definition 2 (D-016). The `errors` list names a, b and c, and no plan-level issues appear alongside it.
- **T2:** `output == "nope"`, `task == "api"`, message `"producer@1 declares no output 'nope'"`. T2's file must have no cycle.
- **T4:** the claim refusal message is `"Step 'only' is waiting on ['left:only'] in plan 'x'."` Match on `left:only`.
- **Key names used in assertions:** `result.ready`, `result.blocked`, `result.tasks[p].steps[t].status` and `.blockers`, `result.step definitions[*].task`, `result.blocked[*].task`, `result.inputs`, `result.imports`.

## H. Architecture checks (rules cited; contract is the evidence)

| Decision | Rule relied on | Evidence |
| --- | --- | --- |
| Q3 and D-016 (no whole-plan links, structural errors first) | `ddd-hexagonal-python`, aggregate invariants and error model | `Link.output: str`; no `"*"` or `task:*` in the code or in `cross_blockers`; unlabeled edge raises `invalid_plan` in `PlanParser` |
| D-007 and D-009 | `ddd-hexagonal-python`, read-model versus write authority | `TaskDto` and `TaskInstructionsHandler` unchanged; `workflow_handler.py` is the only blocker check on claim |
| D-017 and D-018 (DTO location, P4 order) | Layer rules | `plan_dto.py` imports nothing from `brief_dto.py`; P4 files exist before P2's code compiles |
| `InvalidPlan` is a `DomainException`, `UnknownPlan` an `ApplicationException` | Error model | `exceptions/planning_errors.py`; `exit_code_for` gives 1 |
| Parser in infrastructure with `yaml` and `shared.mermaid` | Import-linter "Domain and application do not import the diagram parser" | `grep` shows `yaml` and `mermaid` only in `inbound/plan_parser.py` |
| Task aggregate does not know plans | New import-linter contract in `pyproject.toml` | `lint-imports` passes; `task.py` imports neither `plan` nor `plan_readiness` |
| CLI commands use only application handlers and DTOs | Import-linter "CLI commands only use the composition root" | `plan_commands.py` imports no planning `domain` or `infrastructure` module |

Judgment calls (not found in the skill references): D-016, D-017, D-018, the hardcoded messages in C.2 and C.3, and the plan-local `finished` derivation. These are conventions this amendment sets.

No `ddd-reviewer` challenge round ran: this amendment adds no new aggregate or port, and my tool set has no delegation tool. Skill `Review Checklist` items on layering, error model, composition root and interface contract were checked against the real code. Items for new bounded contexts, events and FastAPI do not apply (no new context, no event, CLI only).
