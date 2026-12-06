# Contract amendment: programs-impl

Status: sealed for plan `programs-impl` (written by the python-suite:ddd-architect agent).

The sealed contract is `docs/design/programs/contract.md` plus this amendment; where they differ, this amendment wins. Section numbers (§) refer to the base contract. Paths are relative to `src/orca_planner/`.

## A. Whole-plan links removed (Q3)

| Base item | Amendment |
| --- | --- |
| `Link.output: str \| None`, `Link.whole_plan` (§1.2) | `Link.output: str`, required, no default. `whole_plan` is deleted. Docstring: "Plan `consumer` takes `output` of plan `producer`." |
| `Program.check` invariant 4 | A link's output is nonblank. Message: `"link output must not be blank"`, `plan=consumer`. |
| `TaskRef` "*" (§2) | `task` is never "*". `TaskRef.parse` splits on the first ":" and raises `ValueError` if either side is empty. |
| §2.1 group 2 (whole-plan links) | Deleted. Blockers are now two groups, in this order: (1) imports, (2) cross-plan write conflicts. `program_ready` and `cross_blockers*` never emit a `plan:*` ref. |
| §2.2 edge (c) of G | Deleted. G has edges (a) in-plan requires and (b) import edges only. |
| §2.2 "No cycles" | Reads: imports point to an earlier plan in `program.order()`, and conflict waits point to an earlier `key`. Nothing else. |
| §5.3 unlabeled edge | Unlabeled `a --> b` is a syntax error (see C.2). The bullet "labeled and unlabeled edge between the same pair" is deleted. |
| §6 `blocked` example | Unchanged. No `plan:*` key or value can occur. |
| D-008 | Deleted. |

## B. Settlements recorded

| ID | Decision |
| --- | --- |
| D-007 (Q2) | Accepted as written. `plan show`, `instructions PLAN` and `task brief` stay plan-local, and `claim` is authoritative. `PROGRAM_PROTOCOL` carries the extra rule (see C.7). P7 docs must say: drive a program with `instructions --program` and `program show`. |
| D-009 (R2) | Accepted. A failed task also blocks write-ordered successors in other plans, exactly as `Plan._write_conflicts` does in a plan. Spec item 7 is read that way. Nothing special is coded. |
| D-016 (new) | `compile` raises on structural issues before compiling any plan (see C.3). Reason: `check_outputs` and `imports_of` need a `Program` instance, and `Program.create` refuses an invalid one. |
| D-017 (new) | `ImportedInputsDto` lives in `dtos/program_dto.py`, not `brief_dto.py`. Reason: P3's port imports it, so it must exist before P5. |
| D-018 (new) | P4 runs right after P1 (order in section F). Reason: `ProgramDto.from_program` calls the readiness service. |

## C. Pinned details

### C.1 Error codes and exit codes

| Class (file `exceptions/planning_errors.py`) | Base | `error.code` | Exit | Notes |
| --- | --- | --- | --- | --- |
| `InvalidProgram` | `DomainException` | `invalid_program` | 1 | `metadata = {"errors": [...]}` |
| `ProgramExists` | `ApplicationException` | `program_exists` | 1 | Message: `"Program 'x' already exists with different inputs."` |
| `UnknownProgram` | `ApplicationException`, `__http_error__ = 404` | `unknown_program` | 1 | Message: `"Program 'x' does not exist."` or `"No programs at <store>."` |
| `WorkflowGate` (reused) | `DomainException` | `workflow_gate` | 1 | Claim, dispatch and brief refusals |
| `InvalidUsage` (reused) | `InterfaceException` | `invalid_usage` | **2** | `interfaces/cli/errors.py` |
| `UnreadableDocument`, `ConfirmationRequired` (reused) | `InterfaceException` | `unreadable_document`, `confirmation_required` | 2 | |
| `InvalidPlan`, `StoreError` (reused) | `InfrastructureException` | `invalid_plan`, `store_error` | 1 | |

`exit_code_for` returns 2 for any `InterfaceException` and 1 for everything else.

`next_steps` text for `InvalidProgram`, `ProgramExists` and `UnknownProgram` is as in §7.

**`InvalidProgram.of(errors)`** (a classmethod):
- Each error is a dict with the five keys `plan`, `node`, `output`, `line`, `message`. All keys are always present, with `None` when not applicable.
- The message is `f"{n} program error(s): " + "; ".join(parts)`.
- Each part is `prefix + message + suffix`.
  - `prefix` is `""` when `plan` is None, `f"{plan}: "` when `node` is None, and `f"{plan}:{node}: "` otherwise.
  - `suffix` is `f" (line {line})"` when `line` is set.
- `metadata = {"errors": errors}` (JSON-safe).

### C.2 Parser (`infrastructure/inbound/program_parser.py`, `ProgramParser.parse(text, base)`)

It collects every syntax error, then raises one `InvalidProgram.of(...)`. It reads each plan's request file as `base / request` (absolute paths work).

| Condition | `plan` | `node` | `output` | `line` | `message` |
| --- | --- | --- | --- | --- | --- |
| Unlabeled edge (new) | producer node ID | None | None | edge line | `"edges name the outputs they hand over"` |
| Empty output piece (`x,,y`, trailing comma) | producer | None | None | edge line | `"empty output name"` |
| Piece outside `[A-Za-z0-9_.-]+` | producer | None | the piece | edge line | `"invalid output name"` |
| Non-`[label]` node shape | node ID | None | None | node line | `"plan nodes use [label]"` |
| Node ID not matching `NODE_ID` | node ID | None | None | node line | `"id must match [a-z][a-z0-9_-]*"` |
| Request file unreadable | plan ID | None | None | plan entry line | `"cannot read request file <path>"` |
| Any other `Report` error (`unsupported statement`, `has an empty branch label`, header, ...) | `report.node` | None | None | `report.line` | the report message |

Rules for the unlabeled-edge error:
- A single full text is `"1 program error(s): api: edges name the outputs they hand over (line 7)"` (shown for plan `api`, line 7).
- One error is emitted per unlabeled edge in `graph.edges` (a chain `a --> b --> c` gives two).
- Skip the edge when an existing `Report` error has the same line, `node == source` and message `"has an empty branch label"`. An empty `||` label is already reported and must not be reported twice.

Other parser rules:
- A duplicate `(producer, consumer, output)` triple collapses to one `LinkDto`.
- Each `LinkDto` carries its edge line. `PlanSpecDto.line` is the line of the plan's entry under `plans:`, or None when unknown.
- The parser does not call `check_branches` or `check_cycles` (as in §5.1).
- Free-text messages for all other problems (bad `version`, `hitl`, unknown key, missing `plans` entry) are not pinned, and tests must not assert on them.

### C.3 `CompileProgramHandler.handle` flow (replaces §3.1 steps 1 to 6)

1. `spec = parser.parse(...)`.
2. `issues = Program.check(plan_ids, links)`. If any, raise `InvalidProgram` now, with those issues only. **Nothing else is compiled** (D-016). Then `program = Program.create(...)`.
3. For each plan in file order:
   - `compiled = catalog.compile(ref, params)`.
   - `Plan.create(id, request, hitl=spec.hitl, workflow=WorkflowPin(ref=compiled.ref, params=dict(compiled.params)))`.
   - `plan.compile([TaskDefinition(**d.model_dump()) ...], {k: Gate(**g.model_dump()) ...}, imports=program.imports_of(id))`, exactly as `CreatePlanHandler` converts.
   - A `PlannerError` becomes an issue with `plan=<id>` and `message=error.message`.
   - A `WorkflowGate` whose metadata has `decisions` becomes one issue per decision, with `plan` and `node` set. Message: `"decision 'x' is open and the program has no human in the loop"`.
4. `program.check_outputs(plans)` is collected. Messages are as in §1.2, with one change: the unused-link issue also sets `output=x`, so a line can be found.
5. Any issue raises one `InvalidProgram`. Each issue's `line` comes from the spec:
   - If `output` is set, the first `LinkDto` where `output` matches and `plan` is its producer or consumer.
   - Otherwise `PlanSpecDto.line` of `plan`.
   - Otherwise None.
6. The transaction (`uow.write(create=True)`) is as in §3.1 step 6. The `unchanged` comparison uses `Program.same_as` plus `(request, hitl, workflow, imports)` per plan.
   - Collision issue messages, exactly: `"plan 'x' already belongs to program 'y'"` and `"plan 'x' already exists with different inputs"`.
   - Adopted plans are not saved and not logged again. Only missing plans get `save` and `log(plan.id, transitions(None, plan))`.
   - `save_program(program)` always runs last.
   - `catalog.pin` runs only for new plans.

### C.4 Program JSON (`result` inside the `{"ok": true, "result": ...}` envelope)

Responses live in `interfaces/cli/responses/program_response.py`. They are built with `ProgramResponse.from_dto(dto: ProgramDto)`, not `model_validate`, because the response has a derived `finished` field.

**`program compile` and `program show`** (`ProgramResponse`) have exactly these keys:

| Key | Type |
| --- | --- |
| `id` | str |
| `outcome` | `"saved"`, `"unchanged"` (compile only) or `"current"` (show only) |
| `hitl` | bool |
| `order` | list[str] |
| `links` | list of `{"producer", "consumer", "output"}`; no `line`, `output` always a str |
| `done` | bool |
| `ready` | list[str] of `"plan:task"` |
| `blocked` | dict `"plan:task"` to list[str] |
| `plans` | dict plan ID to `{"next_step", "workflow", "finished", "ready", "tasks"}`, keys in program order |

- `finished` is `next_step == "review"`.
- `plans[p].ready` holds bare task IDs.
- `plans[p].tasks` is a dict task ID to `{"status", "blockers"}`, with `blockers` qualified `plan:node`.
- `ready` lists plans in `program.order()`, tasks in `Plan.ready` order, and excludes cross-blocked tasks.
- `blocked` has one key per pending leaf task (`status == "pending"`, no children, not skipped) whose total blockers are non-empty. The order is in-plan blockers first, then cross-plan, deduplicated.
- On `compile`, `blocked` and `ready` are computed from the just-saved plans.

**`instructions --program`** (`ProgramInstructionsResponse`) has exactly:
- `program_id`
- `protocol`
- `steps`: each `{"plan", "kind", "node", "title", "commands", "options", "blocked_by"}`
- `blocked`: each `{"plan", "node", "waiting_for"}`

The terminal step is `{"plan": null, "kind": "done", "node": null, "title": "Program complete", "commands": ["orca-planner program show <id> --json"], "options": {}, "blocked_by": []}`.

**Additive changes:**
- `StepResponse.plan` and `BlockedResponse.plan` are `str | None = None`, so single-plan output gains `"plan": null`.
- `BriefResponse.imports: dict[str, str] = {}`.

`PlanResponse` and `PlanDto` are unchanged, so `plan show` shows no imports. Text output:
- `program show` and `program compile` start with `Program {id} ({outcome})`.
- Text output of `instructions --program` starts with `# Coordinator instructions for program {id}`.

### C.5 `instructions` argument handling

`instructions_commands.instructions` becomes `(ctx, plan_id: Annotated[str | None, typer.Argument()] = None, program: Annotated[str | None, typer.Option("--program", help="Program ID.")] = None, machine: JsonOption = False)`.
- The first line of the body is `if (plan_id is None) == (program is None): raise InvalidUsage("Give exactly one of PLAN_ID or --program PROGRAM_ID.")`. It runs **before** `ctx.obj.build()`, so no store is touched.
- Result: error code `invalid_usage`, exit **2** (`InvalidUsage` is an `InterfaceException`), for both and neither.
- `app.py` needs only `app.add_typer(program_app, name="program", help="Compile and inspect programs of linked plans.")`. The `instructions` registration stays.

### C.6 Wiring (`interfaces/cli/bootstrap.py`)

New `Handlers` fields, added at the end: `compile_program: CompileProgramHandler`, `show_program: ShowProgramHandler`, `program_instructions: ProgramInstructionsHandler`.
- `CompileProgramHandler(adapter, catalog, ProgramParser())`.
- `ShowProgramHandler(adapter)`.
- `ProgramInstructionsHandler(adapter)`.
- `TaskBriefHandler(adapter, LibraryBriefRenderer(), memory, programs=adapter)`. The same `briefs` instance is passed to `OrcaDispatchHandler`.
- `adapter` is the existing `FilePlanningAdapter` or `SQLitePlanningAdapter`. It implements `IPlanningUnitOfWork`, `IPlanReadRepository` and `IProgramReadRepository`.
- `program_commands.py` uses `document` from `plan_commands`. It imports no planning `domain` or `infrastructure` module (import-linter "CLI commands only use the composition root").

### C.7 Brief, protocol and claim details

- `PROGRAM_PROTOCOL` is `tuple(rule.replace("instructions PLAN", "instructions --program PROGRAM") for rule in PROTOCOL)` plus one extra rule: "Each step names its `plan`, and every command already carries that plan's ID. `plan show`, `instructions PLAN` and `task brief` are plan-local and may list a task that `claim` refuses; trust this response and `orca-planner program show PROGRAM`."
- The same rule text covers D-007.
- `imported_inputs` and `claim` refusals use one message format: `f"Task {key!r} is waiting on {list(blockers)} in program {program_id!r}."` with metadata `{"waiting_for": [...], "program": program_id}`. A brief fails this way only for import blockers (group 1).
- Brief ordering: the brief is read first (the in-plan gate), then `programs.imports(...)` runs. A producer that has not completed gives `workflow_gate`.

### C.8 `Plan` additions (to §1.1)

- `imports` is a dataclass field `tuple[str, ...] = ()`. `TypeAdapter(Plan)` reads old documents (missing key gives `()`).
- `compile` stores `self.imports = tuple(sorted(set(imports)))` before the existing `put` loop. The "already sealed, same harness" branch compares imports too. The default `imports=()` keeps `CompileHarness.apply` (`workflow_handler.py`) and `CreatePlanHandler` calling it with two arguments unchanged.
- `conditional(key)` is true when `key in self.skipped`, or when any `g in self.ancestors(key)` is a gate with `kind == "decision"` and `resolution is None`. A resolved decision does not make a node conditional.
- `delivery(key)` calls `self.task(key)` first, so an unknown key raises `WorkflowGate`. It then returns `self._delivered(key)`.
- `importers` walks `definition.split_from` up through `self.tasks` for the inheritance rule. "No in-plan ancestor produces it" uses `ancestors(leaf)`, which already includes the parent's requires.

### C.9 Storage

**File backend** (`persistence/file_adapter.py`)
- The constructor becomes `FilePlanRepository(plans: Path, programs: Path)`. `FilePlanningAdapter.programs = root / "programs"`. Both `write` and `_read` pass both paths.
- `_commit_plans` also stages `programs/<id>/program.json` with the same temp-file protocol. It renames plans first, then programs, and the events append stays last.
- `program.json` is `TypeAdapter(Program).dump_json(indent=2)`.
- A program ID that does not match `PROGRAM_ID` has no path, so it is not found and never escapes the root.
- Program reads never take the lock.
- A missing `programs/<id>/program.json`, a missing `programs` directory or a missing store root all raise `UnknownProgram`. They never raise `UnknownPlan` or `StoreError`.

**SQLite backend** (`persistence/sqlite_adapter.py`)
- `SQLitePlanningAdapter.write` creates `programs (id TEXT PRIMARY KEY, document TEXT NOT NULL)` and `program_plans (plan_id TEXT PRIMARY KEY, program_id TEXT NOT NULL)` with `IF NOT EXISTS` on every write, next to `events`.
- `save_program` upserts `programs`, then runs plain `INSERT INTO program_plans`. A duplicate plan surfaces as `StoreError` (the existing `_connect` wrapper turns `sqlite3.Error` into it). It is unreachable after the handler's `program_of` check.
- A read of a program with a missing database file raises `UnknownProgram`. The existing `_connect("ro")` raises `UnknownPlan` for a missing file, so program read paths catch it and re-raise `UnknownProgram`.
- A `sqlite3.OperationalError` on a missing table means "no programs" (`UnknownProgram` for `program(id)`).
- `IProgramReadRepository.imports(plan_id, task_id)` raises `UnknownPlan` for an unknown plan. For a plan outside any program it returns empty `inputs` and `sources`.

### C.10 T9 recovery path (how a test simulates the crash)

Both backends must reproduce "plans exist, program record missing".
- **File.**
  - Delete the directory `<store>/programs/svc/` (for example `shutil.rmtree`).
  - Leave `<store>/plans/*` and their `events.jsonl` untouched.
  - The store root is the `--store` value, default `.orca-planner`.
- **SQLite.** Open the database file with `sqlite3` and run `DELETE FROM programs WHERE id = 'svc'` and `DELETE FROM program_plans WHERE program_id = 'svc'`. Leave `plans` and `events` rows untouched.
- **Optional variant (partial plan write).** Additionally remove one plan, `<store>/plans/frontend/` for the file backend, or `DELETE FROM plans WHERE id='frontend'` and `DELETE FROM events WHERE plan_id='frontend'` for SQLite.
- **Expected result.**
  - `program compile` gives `outcome == "saved"`.
  - `program show svc` lists the plans.
  - `api:contract` stays `completed`, with its attempts and evidence untouched.
  - The adopted plans' event logs do not grow.
  - The variant recreates only the missing plan.

## D. Corrections: base says X, real code has Y, contract now says Z

| # | Base says | Real code has | Contract now says |
| --- | --- | --- | --- |
| 1 | `Plan.order()` and `ancestors()` "public form of `_order`, `_ancestors`" | `domain/entities/plan.py`: `_order() -> list[str]`, `_ancestors(key) -> set[str]`, used internally | Keep the privates and add public wrappers: `order() -> list[str]` delegating to `_order`, `ancestors(key) -> frozenset[str]` delegating to `_ancestors`. |
| 2 | `Plan.delivery(key)` is a new concept | `_delivered(key)` exists | `delivery` is a public wrapper over `_delivered` (C.8). |
| 3 | `plans[a].finished`, `status(p)` as methods | `finished` and `ready` and `skipped` are properties, `status(key)` is a method returning `"pending"`, `"claimed"`, `"failed"`, `"completed"`, `"skipped"` or `"split"` | Use them as such. A split producer is `"completed"` only once its children's outputs are merged. |
| 4 | `Plan.compile(defs, gates, imports)` with "defs, gates" | `compile(definitions: list[TaskDefinition], gates: dict[str, Gate])` | The handler converts `DefinitionDto` to `TaskDefinition` and `GateSpecDto` to `Gate` (C.3). |
| 5 | `…/inbound/program_parser.py` and `…/application/ports/i_program_parser.py` | Real paths: `bounded_context/planning/infrastructure/inbound/program_parser.py`; `bounded_context/planning/application/ports/i_program_parser.py` (next to `i_harness_parser.py`) | Use these. `ProgramParser` follows the `HarnessParser` pattern. |
| 6 | `…/outbound/persistence/*` | `outbound/persistence/file_adapter.py` and `sqlite_adapter.py` (plus `evidence_archive.py`, untouched) | P3 writes only those two adapters. |
| 7 | P1 and P6 add "+ `i_planning_unit_of_work.py`, `read_repositories/__init__.py`, `bootstrap.py`, `app.py`, `brief_dto.py`, `instructions_dto.py`" as new | All of these exist already | They are modifications. Truly new files are `program.py`, `i_program_repository.py`, `i_planning_repository.py`, `program_readiness.py`, `i_program_parser.py`, `program_dto.py`, `compile_program_handler.py`, `show_program_handler.py`, `program_instructions_handler.py`, `i_program_read_repository.py`, `program_parser.py`, `program_commands.py`, `program_response.py`. |
| 8 | `IPlanningUnitOfWork.write()` yields `IPlanRepository` | `write(self, *, create: bool = False) -> AbstractAsyncContextManager[IPlanRepository]` | Only the yielded type changes, to `IPlanningRepository`. `IPlanRepository` (`find`, `save`, `log`) is unchanged. |
| 9 | `PlanDto` has `finished` (§6.2 example) | `PlanDto` (frozen dataclass, `domain` import ok) has `next_step`, `outcome`, `ready`, no `finished` | The response derives `finished` (C.4). `PlanDto` is not changed. |
| 10 | `PlanDto` adjusted by "`from_plan` then adjusted" | `PlanDto` is a frozen `@dataclass`; `TaskDto` and `DefinitionDto` are pydantic `FrozenObject` (`extra="forbid"`) | Adjust with `dataclasses.replace(plan_dto, tasks=..., ready=...)` and `TaskDto.model_copy(update={"blockers": ...})`. |
| 11 | `StepDto(kind="done", plan=None, ...)` | `StepDto.kind` is a `Literal` (`StepKind`); `build()` creates steps with `StepDto.model_validate({...})` | Add `plan: str \| None = None` to `StepDto` and `BlockedDto`. Set it with `model_copy(update={"plan": p})`. `build(plan, *, done=True)` is keyword-only for `done`. |
| 12 | `IProgramReadRepository` imports `ImportedInputsDto` from `brief_dto.py` | `brief_dto.py` is written by P5, after P3 | The DTO lives in `program_dto.py` (D-017). |
| 13 | P2 before P4 | `ProgramDto.from_program` needs `program_readiness` | P4 runs after P1 and before P2 (D-018). |
| 14 | `InvalidProgram` raised after collecting everything incl. structural issues | `Program.create` refuses an invalid program, so no instance exists for `check_outputs` or `imports_of` | C.3, D-016. |
| 15 | `InvalidProgram` message `'N program error(s): <plan>: <message>; ...'` | `shared/mermaid.Report.raise_if_any` uses `"N diagram error(s): node: message (line L)"` | Format in C.1. |
| 16 | `InvalidUsage` raised for both or neither; test T10 says exit 1 | `exit_code_for`: `InterfaceException` gives exit 2 | Exit **2**. Base `test-designs.md` T10 is wrong on this point (see section G). |
| 17 | `ExitCode` "exit 1" for the program errors | Correct | No change. |
| 18 | `CompileProgram(text, base)` is a plain dataclass and `ShowProgram` is a `FrozenObject` | `CreatePlan` is a frozen dataclass; queries (`ShowPlan`, `PlanInstructions`) are `FrozenObject` | Keep as in §3.1: the command is a frozen dataclass, the queries are `FrozenObject`. |
| 19 | `TaskBriefHandler` gets `programs: IProgramReadRepository \| None = None` | `TaskBriefHandler(repository, renderer, memory=None)`, a plain dataclass | Add `programs` as a fourth field with default None, after `memory`. |
| 20 | `FilePlanRepository` / `SQLite` internals | `FilePlanRepository(plans)` with `pending` and `events`; SQLite `PlanRepositoryAdapter(db)` | Both gain `find_program`, `save_program`, `program_of` (C.9). |

## E. Pinned signatures that stay as in the base

These are sealed in the base and unchanged unless listed above:
- `Program`, `ProgramIssue` and their methods (§1.2), except the `Link` change.
- `cross_blockers`, `cross_blockers_of`, `program_ready`, `imported_inputs` and `ImportedInput` (§2).
- `CompileProgramHandler`, `ShowProgramHandler`, `ProgramInstructionsHandler` (§3.1).
- `IProgramRepository`, `IPlanningRepository`, `IProgramReadRepository` (§4).
- `WorkflowHandler` cross-check (§4.3). `repository` there is already the combined `IPlanningRepository`, so no new constructor argument is needed.
- `IProgramParser` and the file format (§5), except the unlabeled-edge rule.

## F. Final write sets per P-step, and order

The order inside `impl` is **P1, P4, P2, P3, P5, P6**. P7 is the `docs` task.

| Step | Writes (all under `src/orca_planner/` unless noted) |
| --- | --- |
| P1 | `bounded_context/planning/domain/entities/program.py` (new), `…/domain/entities/plan.py`, `…/domain/repositories/i_program_repository.py` (new), `…/domain/repositories/i_planning_repository.py` (new), `…/application/ports/transactions/i_planning_unit_of_work.py`, `exceptions/planning_errors.py`, `/pyproject.toml` (one import-linter contract: the plan aggregate does not know programs) |
| P4 | `…/domain/services/program_readiness.py` (new), `…/application/handlers/commands/workflow_handler.py` |
| P2 | `…/application/ports/i_program_parser.py` (new), `…/infrastructure/inbound/program_parser.py` (new), `…/application/dtos/program_dto.py` (new; holds `LinkDto`, `PlanSpecDto`, `ProgramSpecDto`, `ProgramDto`, `ImportedInputsDto`), `…/application/handlers/commands/compile_program_handler.py` (new) |
| P3 | `…/infrastructure/outbound/persistence/file_adapter.py`, `…/infrastructure/outbound/persistence/sqlite_adapter.py`, `…/application/ports/read_repositories/i_program_read_repository.py` (new), `…/application/ports/read_repositories/__init__.py` |
| P5 | `…/application/handlers/queries/task_brief_handler.py`, `…/application/dtos/brief_dto.py` (`BriefDto.imports: dict[str, str] = {}`) |
| P6 | `…/application/handlers/queries/show_program_handler.py` (new), `…/queries/program_instructions_handler.py` (new), `…/queries/instructions_handler.py`, `…/application/dtos/instructions_dto.py`, `interfaces/cli/commands/program_commands.py` (new), `interfaces/cli/commands/instructions_commands.py`, `interfaces/cli/responses/program_response.py` (new), `interfaces/cli/responses/instructions_response.py`, `interfaces/cli/responses/brief_response.py`, `interfaces/cli/bootstrap.py`, `interfaces/cli/app.py` |
| tests (plan task) | `tests/test_programs.py` only |

Not written by anyone: `shared/mermaid.py`, `shared/paths.py`, the library context, step or workflow schemas, `dtos/plan_dto.py`, `dtos/task_dto.py`.

## G. Deltas the test writer must apply to `impl/test-designs.md`

- **T10:** `instructions` with both a plan ID and `--program` (and with neither) exits **2** with `invalid_usage`, not 1.
- **T8:** assert `error.metadata.errors[i].plan == "api"`, `line` is an int, and the message contains `"edges name the outputs they hand over"`.
- **T9:** use the recovery path in C.10.
- **T1:** the error is raised from `Program.check` at step 2 (D-016). The `errors` list names a, b and c, and no plan-level issues appear alongside it.
- **T2:** `output == "nope"`, `plan == "api"`, message `"producer@1 declares no output 'nope'"`. T2's file must have no cycle.
- **T4:** the claim refusal message is `"Task 'only' is waiting on ['left:only'] in program 'x'."` Match on `left:only`.
- **Key names used in assertions:** `result.ready`, `result.blocked`, `result.plans[p].tasks[t].status` and `.blockers`, `result.steps[*].plan`, `result.blocked[*].plan`, `result.inputs`, `result.imports`.

## H. Architecture checks (rules cited; contract is the evidence)

| Decision | Rule relied on | Evidence |
| --- | --- | --- |
| Q3 and D-016 (no whole-plan links, structural errors first) | `ddd-hexagonal-python`, aggregate invariants and error model | `Link.output: str`; no `"*"` or `plan:*` in the code or in `cross_blockers`; unlabeled edge raises `invalid_program` in `ProgramParser` |
| D-007 and D-009 | `ddd-hexagonal-python`, read-model versus write authority | `PlanDto` and `PlanInstructionsHandler` unchanged; `workflow_handler.py` is the only blocker check on claim |
| D-017 and D-018 (DTO location, P4 order) | Layer rules | `program_dto.py` imports nothing from `brief_dto.py`; P4 files exist before P2's code compiles |
| `InvalidProgram` is a `DomainException`, `UnknownProgram` an `ApplicationException` | Error model | `exceptions/planning_errors.py`; `exit_code_for` gives 1 |
| Parser in infrastructure with `yaml` and `shared.mermaid` | Import-linter "Domain and application do not import the diagram parser" | `grep` shows `yaml` and `mermaid` only in `inbound/program_parser.py` |
| Plan aggregate does not know programs | New import-linter contract in `pyproject.toml` | `lint-imports` passes; `plan.py` imports neither `program` nor `program_readiness` |
| CLI commands use only application handlers and DTOs | Import-linter "CLI commands only use the composition root" | `program_commands.py` imports no planning `domain` or `infrastructure` module |

Judgment calls (not found in the skill references): D-016, D-017, D-018, the hardcoded messages in C.2 and C.3, and the plan-local `finished` derivation. These are conventions this amendment sets.

No `ddd-reviewer` challenge round ran: this amendment adds no new aggregate or port, and my tool set has no delegation tool. Skill `Review Checklist` items on layering, error model, composition root and interface contract were checked against the real code. Items for new bounded contexts, events and FastAPI do not apply (no new context, no event, CLI only).
