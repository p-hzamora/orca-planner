# Contract: cli-followup (`plan_id` on tasks, `plan list`, `plan delete`, `task edit`)

Step `coding-step.contract` (contract@2). Bounded context for everything: `planning`. Nothing here is implemented.
`PL` = `src/orca_planner/bounded_context/planning`. Verdict from the architect: NEEDS DECISION on Q-001, Q-002, Q-003 (listed open below); everything else is frozen.
Binding inputs: specification O1-O4 (coordinator resolutions), decomposition, test designs.

## 0. Corrections to the decomposition and test designs (verified against the repo)

1. `interfaces/cli/legacy_names.py` `LEGACY_COMMANDS` maps `("plan","list")` and `("plan","delete")`; `app.run` calls `check_legacy` before Typer, so both new commands would exit 2 with `renamed_name`. Add `legacy_names.py`, `tests/test_legacy_names.py`, `tests/test_rename_map.py` to the write set (D-013).
2. `TaskDto.from_task` is also called in `workflow_handler.py` (lines ~219, ~240; funnel for `step`, `decision`, `orca dispatch`, `diagram`), `plan_dto.py:109`, `file_adapter.py:279,291`, `sqlite_adapter.py:202,221`. New task B4 owns `workflow_handler.py`.
3. `FilePlanningAdapter` and `SQLitePlanningAdapter` already implement `ITaskReadRepository.summaries`; `IPlanReadRepository.summaries()` would collide. Renamed `plan_summaries()` (D-008, Q-004).
4. `memory_adapters.py` holds knowledge-memory adapters, not repositories: dropped from I3. The only in-memory planning twin is `MemoryStore` in `tests/test_plan_with_task.py`. `WorkspaceReceiptsAdapter` is the only `IWorkspaceReceipts` implementer.
5. Handlers are wired in the `Handlers` dataclass built in `CliState.build()` (not `CliState` fields). F4 appends three fields to `Handlers`.
6. `errors.py` and `exit_codes.py` need no change (`exit_code_for`: 2 for `InterfaceException`, else 1).
7. `describe` and `_list_text` live in `commands/task_commands.py`; F3 owns it, F1 owns `responses/task_response.py` only.
8. Real usage-error code is `invalid_usage`, not `usage` (test T15e asserts `invalid_usage`).
9. JSON error envelope is `error{code,title,message,metadata,next_steps}`; tests read counts and `errors` from `error["metadata"][...]`.
10. `plan_bound` alone is reachable only for an empty bound plan (coordinator resolution); test designs T11a and T12 stage 4/5 are superseded by it.
11. `domain/services/transitions.py` must change (`edited` event); owned by P3. `TaskEvent.kind` is `str`, no type change.
12. Test design D1 must count rows of `docs/cli-changes.md` only: old-name rows already exist in `rename-map.md` for `plan_unfinished`, `plan_bound`, `unknown_plan`, `invalid_plan`, `task_in_plan`, `plan list`, `plan delete`, `--yes`, `--workflow`, `--param`, `plan_id`.
13. `rename-map.md` says every old name fails with `renamed_name`: DOC1 rewords it and adds `plan list`, `plan delete` to "Same name, new meaning". Old rows `plan list -> task list`, `plan delete -> task delete` stay (`test_rename_map.COMMANDS` requires them).
15. `tests/test_docs_vocabulary.py` `OLD_COMMAND` regex flags `plan list` and `plan delete` in every doc under `README.md`, `docs/`, `skill_guides/`, `skills/`, `examples/` (outside the map, adr, design). The new commands reuse those spellings, so TS6/DOC tasks must narrow the regex (drop `list|delete` from the `plan (...)` group, or exempt `docs/cli-changes.md` and the new command sections) in the same change. This contract file lives in `contracts/` (not `docs/`) so the test does not scan it.
14. Tests that save a plan-less `Task` (`tests/test_plan_compact.py:150`, `tests/test_task_storage.py`) fail if read via `show`/`list`: `plan_id` has no fallback; implementers give such fixtures a plan.

## 1. Final write set per task (`+` added, `-` removed, `~` changed vs the decomposition)

Paths under `PL/` unless they start with `tests/`, `docs/`, `skills/`, `skill_guides/`, `src/`, `pyproject.toml`.

Wave 0 (tests, red)
- TS0: `tests/plan_cli_support.py`.
- TS1: `tests/test_task_plan_id.py` (pin text label `plan: <id>`, Q-005).
- TS2: `tests/test_plan_list.py`.
- TS3: `tests/test_plan_delete.py` ~ `plan_bound` tested on empty bound plan only; error data from `error["metadata"]`.
- TS4: `tests/test_task_edit.py` ~ T15e asserts `invalid_usage`; T21 reads `error["metadata"]["errors"]`.
- TS5: `tests/test_refusals_change_nothing.py`.
- TS6: `tests/test_rename_map.py`, `tests/test_cli_docs.py` ~ add `plan list`, `plan delete` to `SAME_NAME`; D1 counts `cli-changes.md` rows only.
- TS7 (+ new): `tests/test_legacy_names.py`: remove `["plan","list"]` and `["plan","delete","csv"]` from `OLD_COMMANDS`, add both to `UNCHANGED`.

Wave 1
- P1: `src/orca_planner/exceptions/planning_errors.py`, `PL/domain/repositories/i_plan_repository.py`, `tests/test_plan_errors.py`, + `tests/test_plan_with_task.py` (`MemoryStore.delete_plan`).
- P2: `PL/application/dtos/task_dto.py`, `PL/application/dtos/plan_dto.py`, + new `PL/application/dtos/deleted_plan_dto.py`, `PL/application/dtos/edited_task_dto.py`, `PL/application/ports/read_repositories/i_plan_read_repository.py`, `PL/application/ports/i_workspace_receipts.py`, `tests/test_plan_dtos.py`.
- P3: `PL/domain/entities/task.py`, + `PL/domain/services/transitions.py`, `tests/test_task_edit_domain.py`.
- P4 (after P1): new `PL/domain/services/plan_deletion.py`, `tests/test_plan_deletion_domain.py`, + `pyproject.toml` (optional hardening, section 6).

Wave 2
- B1: `PL/application/handlers/queries/list_plans_handler.py`, `tests/test_list_plans_handler.py`.
- B2 (after P1, P2, P4): `PL/application/handlers/commands/delete_plan_handler.py`, `tests/test_delete_plan_handler.py`.
- B3 (after P1, P2, P3): `PL/application/handlers/commands/edit_task_handler.py`, `tests/test_edit_task_handler.py`; `member_task.py` reused read-only.
- B4 (+ new): `PL/application/handlers/commands/workflow_handler.py`, `tests/test_workflow_handler_plan_id.py`.
- I1: `PL/infrastructure/outbound/persistence/file_adapter.py`, `tests/test_file_adapter_plans.py`.
- I2: `PL/infrastructure/outbound/persistence/sqlite_adapter.py`, `tests/test_sqlite_adapter_plans.py`.
- I3 ~: `PL/infrastructure/outbound/persistence/workspace_receipts_adapter.py`, `tests/test_receipts_remove.py` (`memory_adapters.py` removed).

Wave 3
- F1 ~: `src/orca_planner/interfaces/cli/responses/task_response.py`, `tests/test_task_response_plan_id.py`.
- F2 ~: `interfaces/cli/commands/plan_commands.py`, `interfaces/cli/responses/plan_response.py`, new `interfaces/cli/responses/deleted_plan_response.py`, + `interfaces/cli/legacy_names.py`, `tests/test_plan_commands_help.py`.
- F3 ~: `interfaces/cli/commands/task_commands.py` (incl. `describe`, `_list_text`), new `interfaces/cli/responses/edited_task_response.py`, `tests/test_task_edit_help.py`.
- F4 ~: `interfaces/cli/bootstrap.py`, `tests/test_bootstrap_plan_handlers.py` (`errors.py` removed).

Wave 4: DOC1 `docs/rename-map.md`, new `docs/cli-changes.md` (+ rewording, finding 13); DOC2 `README.md`, `docs/cheatsheet.md`, `docs/walkthrough.md`; DOC3 `skills/`, `skill_guides/`.
Wave 5: INT `tests/snapshots/cli_surface.json` (compared by `tests/test_brief_definition.py::test_cli_surface_snapshot`) plus full gates.

## 2. Signatures (context `planning`)

Exceptions (`src/orca_planner/exceptions/planning_errors.py`): see section 4.

Domain
- `PL/domain/entities/task.py`:
  - `def started_reason(self) -> str | None`
  - `def ensure_unstarted(self) -> None` (raises `TaskStarted(self.id, reason)`)
  - `def rebuild(self, replacement: "Task") -> bool`
- `PL/domain/services/transitions.py`: `transitions(before, after, cause=None)` unchanged; additionally emits `TaskEvent(kind="edited", detail={"workflow": ref or "", "request": "changed"|"kept", "param.K": V, ...})` when `before is not None` and request or workflow differ.
- `PL/domain/services/plan_deletion.py`: `class PlanDeletion` with `@staticmethod def check(plan: Plan, tasks: Mapping[str, Task], *, workspace: str | None, force: bool) -> None`.
- `PL/domain/repositories/i_plan_repository.py`: `async def delete_plan(self, plan_id: str) -> None`.

Application
- `PL/application/dtos/task_dto.py`: `TaskDto` gains `plan_id: str` (second field); `TaskDto.from_task(cls, task: Task, outcome: Literal[...], warnings: tuple[str, ...] = (), *, plan_id: str) -> Self`; `TaskSummaryDto` gains `plan_id: str` (second field); `TaskSummaryDto.from_task(cls, task: Task, *, plan_id: str) -> Self`.
- `PL/application/dtos/plan_dto.py`: `class PlanSummaryDto(FrozenObject): plan_id: str; open: bool; hitl: bool; task_count: int; finished_count: int`; `class PlanListDto(FrozenObject): plans: tuple[PlanSummaryDto, ...]`; `PlanDto.from_plan` passes `plan_id=plan.id`.
- `PL/application/dtos/deleted_plan_dto.py`: `class DeletedPlanDto(FrozenObject): plan_id: str; tasks: int; links: int; evidence_files: int; pins: int; runs: int; receipt: bool; outcome: Literal["deleted","planned"]`.
- `PL/application/dtos/edited_task_dto.py`: `class EditedTaskDto(FrozenObject): id: str; plan_id: str; outcome: Literal["edited","unchanged"]; workflow: str | None`.
- `PL/application/ports/read_repositories/i_plan_read_repository.py`: `async def plan_summaries(self) -> tuple[PlanSummaryDto, ...]` (ordered by plan id; `()` when store absent).
- `PL/application/ports/i_workspace_receipts.py`: `def remove(self, plan_id: str) -> bool` (sync like siblings, idempotent, True if a receipt existed, caller holds `exclusive`, raises `StoreError` on `OSError`).
- `PL/application/handlers/queries/list_plans_handler.py`: `@dataclass(frozen=True) class ListPlans: pass`; `@dataclass class ListPlansHandler: repository: IPlanReadRepository` with `async def handle(self, query: ListPlans) -> PlanListDto`.
- `PL/application/handlers/commands/delete_plan_handler.py`: `class DeletePlan(FrozenObject): id: str; force: bool = False; apply: bool = False`; `@dataclass class DeletePlanHandler: uow: IPlanningUnitOfWork; catalog: IWorkflowCatalog; archive: IEvidenceArchive; receipts: IWorkspaceReceipts` with `async def handle(self, command: DeletePlan) -> DeletedPlanDto`.
- `PL/application/handlers/commands/edit_task_handler.py`: `class EditTask(FrozenObject): id: str; request: str | None = None; workflow: str | None = None; params: dict[str, str] = {}`; `@dataclass class EditTaskHandler: uow: IPlanningUnitOfWork; catalog: IWorkflowCatalog` with `async def handle(self, command: EditTask) -> EditedTaskDto`.

Infrastructure (`PL/infrastructure/outbound/persistence/`)
- `file_adapter.py`: `FilePlanningRepositoryAdapter.delete_plan(plan_id)` (new attribute `deleted_plans: set[str]`); `FilePlanningAdapter.plan_summaries()`; `show` and `summaries` fill `plan_id`.
- `sqlite_adapter.py`: `SqlitePlanningRepositoryAdapter.delete_plan(plan_id)`; `SQLitePlanningAdapter.plan_summaries()`; `show`, `summaries` fill `plan_id`.
- `workspace_receipts_adapter.py`: `WorkspaceReceiptsAdapter.remove(plan_id: str) -> bool`.

Interface (`src/orca_planner/interfaces/cli/`)
- `commands/plan_commands.py`: `list_plans(ctx, machine: JsonOption = False)` as `plan list`; `delete(ctx, plan_id: str, force: bool, yes: PreviewYesOption, machine: JsonOption)` as `plan delete`.
- `commands/task_commands.py`: `edit(ctx, task_id: str, request: Annotated[Path | None, Option("--request")] = None, workflow: Annotated[str | None, Option("--workflow")] = None, param: Annotated[list[str] | None, Option("--param")] = None, yes: YesOption = False, machine: JsonOption = False)`.
- `responses/plan_response.py`: `PlanSummaryResponse(Response)` (five fields), `PlanListResponse(Response): plans: tuple[PlanSummaryResponse, ...]`.
- `responses/deleted_plan_response.py`: `DeletedPlanResponse(Response)` (DTO fields, `outcome: Literal["deleted"]`).
- `responses/edited_task_response.py`: `EditedTaskResponse(Response)` (DTO fields).
- `responses/task_response.py`: `TaskResponse`, `TaskSummaryResponse` gain `plan_id: str` (second field).
- `bootstrap.py`: `Handlers` gains `list_plans: ListPlansHandler`, `delete_plan: DeletePlanHandler`, `edit_task: EditTaskHandler` (appended last); `build()` passes `ListPlansHandler(adapter)`, `DeletePlanHandler(adapter, catalog, archive, receipts)`, `EditTaskHandler(adapter, catalog)`.

Behaviour fixed by the signatures
- `Task.started_reason()`: precedence evidence, claim, decision. Evidence: any attempt with evidence -> `"evidence on step 'S'"`. Claim: any attempt in any step incl. failed -> `"claim on step 'S'"`. Decision: `"decision 'G' resolved"` for a gate with `resolution is not None and decider != "rule" and (kind == "decision" or self.hitl)`, or `rounds > 0`. Rule-decided gates and approvals auto-passed in a no-hitl task are not "started" (Q-006). Hand-put/split steps on a workflow-less task do not count (O4).
- `Task.ensure_unstarted()` raises `TaskStarted(self.id, reason)`.
- `Task.rebuild(replacement)`: re-runs `ensure_unstarted`; raises typed `WorkflowGate` when `replacement.id != self.id`, `replacement.hitl != self.hitl`, or `replacement.steps` non-empty and not sealed; returns `False` changing nothing when request, workflow pin and imports are equal; else copies request, workflow, steps, sealed, gates, imports, exports in place and returns `True`.
- `PlanDeletion.check` order: (1) `PlanStepActive` for first step with `Step.status == "claimed"` (task order, then step order), always, even with `force`; (2) unless `force` and only if `tasks` non-empty: `PlanFinished` if every task finished else `PlanUnfinished` (one rung); (3) unless `force`: `PlanBoundToWorkspace` if `workspace is not None`. `unknown_plan` is raised by the handler before `check`. Members missing after an interrupted delete are absent from `tasks`.

## 3. Data shapes, JSON keys, exit codes

Envelope: `{"ok": true, "result": ...}` or `{"ok": false, "error": {code, title, message, metadata, next_steps}}`.
- `task show --json`: existing keys plus `plan_id` (after `id`). Text: line `plan: <id>` directly after the `Task ID (outcome)` header (Q-005).
- `task list --json`: `{"tasks": [{"id","plan_id","request","hitl","workflow","next_step","sealed","statuses","ready","waiting"}]}`. Text appends `plan: <id>` per line.
- `plan list --json`: `{"plans": [{"plan_id","open","hitl","task_count","finished_count"}]}` ordered by `plan_id`; empty store `{"plans": []}`, exit 0, never `unknown_plan`. Text: one line per plan: id, `open` or `sealed`, hitl flag, `N task(s)` (correct plural), `M finished`; empty prints "No plans yet. ...".
- `plan delete` applied: `{"plan_id","tasks","links","evidence_files","pins","runs","receipt","outcome":"deleted"}`, exit 0; counts are integers meaning "removed by this call"; `receipt` bool.
- `plan delete` dry run: error `confirmation_required`, exit 2, `metadata = {plan_id, tasks, links, evidence_files, pins, runs, receipt}`; raised only after every refusal passed (O3).
- `task edit`: `{"id","plan_id","outcome":"edited"|"unchanged","workflow"}`, exit 0; `unchanged` leaves the store untouched.

Exit codes: 0 success and `unchanged`; 1 every domain/application refusal in section 4; 2 `confirmation_required`, `invalid_usage`, `unreadable_document`.

## 4. Error model

| Class | `__error_code__` | Layer / raised by | next_steps intent | Metadata |
| --- | --- | --- | --- | --- |
| `UnknownPlan` (existing) | `unknown_plan` | Application / `DeletePlanHandler`, `EditTaskHandler` (task with no plan), `WorkflowHandler` (task with no plan) | unchanged | unchanged |
| `UnknownTask` (existing) | `unknown_task` | Application / `EditTaskHandler`; missing store propagates as this | unchanged | unchanged |
| `PlanStepActive` (new) | `plan_step_active` | Domain / `PlanDeletion.check` | settle the step with `step complete` or `step fail`, retry; `--force` does not apply | `plan_id`, `task_id`, `step_id` |
| `PlanUnfinished` (new) | `plan_unfinished` | Domain / `PlanDeletion.check` | finish the tasks or repeat with `--force` | `plan_id`, `tasks` |
| `PlanFinished` (new) | `plan_finished` | Domain / `PlanDeletion.check` | finished plan is history; repeat with `--force` | `plan_id` |
| `PlanBoundToWorkspace` (new, DomainException) | `plan_bound` | Domain / `PlanDeletion.check` | plan has a coordinator workspace; repeat with `--force` (receipt removed) | `plan_id`, `workspace` |
| `TaskStarted` (new) | `task_started` | Domain / `Task.ensure_unstarted` | edit only before any claim, evidence or decision; use `plan delete PLAN_ID --force --yes` and recreate | `task_id`, `reason` |
| `PlanSealed` (existing, changed) | `plan_sealed` | Application / `EditTaskHandler` | edit the plan file, run `plan delete PLAN_ID --force --yes`, compile again. Message: "Plan 'P' was compiled from a file; task 'T' cannot be edited: edit the plan file and compile a new plan." | optional |
| `InvalidPlan` (existing) | `invalid_plan` | via `InvalidPlan.of`: lists every issue incl. `--param` with no workflow | unchanged ("nothing changed") | `errors` |
| `TaskInPlan` (existing, changed) | `task_in_plan` | Application / `DeleteTaskHandler` | names `orca-planner plan delete <plan_id>` in message and next_steps | unchanged |
| `ConfirmationRequired` (existing) | `confirmation_required` | Interface / `plan delete` dry run; `YesOption` for `task edit` | repeat with `--yes` | dry-run counts |
| `InvalidUsage` (existing) | `invalid_usage` | Interface / `task edit` with none of `--request`, `--workflow`, `--param` | unchanged | none |
| `InvalidRecord` (existing) | `invalid_record` | Infrastructure / adapter `show`/`summaries` for a task with no owning plan | unchanged | none |

Notes: `PlanSealed` gains an optional keyword-only `next_steps` override (the `InvalidSettings` pattern) and is annotated `next_steps: tuple[str, ...]`. `TaskInPlan` sets `self.next_steps` in `__init__`, signature unchanged. `PlanUnfinished`/`PlanFinished` reuse the rename-map code `plan_unfinished` with a new meaning; DOC1 documents it and keeps the old-name row. The adapters' `_plan_tasks` `InvalidRecord` message gains: "an interrupted `plan delete PLAN_ID --force --yes` is finished by repeating it".

## 5. Unit of work and ordering

`ListPlans`: read port only, no unit of work, writes nothing.

`DeletePlan`: one `uow.write()`. Missing store: handler translates `UnknownTask` to `UnknownPlan` (as `BindPlanHandler`).
1. `find_plan`; `None` -> `UnknownPlan`.
2. Load member tasks; a missing member is skipped.
3. `workspace = receipts.find(plan.id)`.
4. `PlanDeletion.check(plan, tasks, workspace=..., force=...)`: all refusals before any effect.
5. Dry run (`apply` False): return `DeletedPlanDto(outcome="planned")`, change nothing. Counts: tasks found, `len(plan.links)`, summed `archive.count`, summed `catalog.holds` pins and runs, receipt flag. No receipts lock.
6. Apply: `async with receipts.exclusive(plan.id)` inside the store write (never the reverse; `BindPlanHandler`/`OrcaStartHandler` release the store before locking receipts, so no deadlock). Re-run steps 3-4 under the lock, then: `catalog.release` per task and ref; `archive.discard` per task; `receipts.remove` if a receipt existed; `repository.delete_task` per member; `repository.delete_plan` last.
7. A crash before `delete_plan` leaves the plan; a repeat finishes (the `DeleteTaskHandler` rule).

Backends for `delete_plan`: file commit order is task folders, then `plan.json`, then `rmdir`; `find_plan` returns `None` for a deleted plan; `plan_of` ignores deleted plans. SQLite deletes the `plans` row and that plan's `plan_tasks` rows (`delete_task` leaves `plan_tasks` rows, so `delete_plan` must remove them). No schema change, no migration.

`EditTask`: one `uow.write()`; missing store lets `UnknownTask` propagate.
1. `find_task`; `None` -> `UnknownTask`.
2. `plan_of`; `None` -> `UnknownPlan`; then `find_plan`.
3. `plan.open` False -> `PlanSealed`.
4. `task.ensure_unstarted()` -> `TaskStarted`.
5. Resolve inputs: request defaults to current; workflow defaults to current pin ref. Params = current pin params overlaid with command params only when `--workflow` is absent; with `--workflow`, only command params apply (Q-007). `--param` with no workflow anywhere -> `InvalidPlan.of`.
6. `build_member(catalog, id, request, workflow, params, hitl=task.hitl, imports=plan.imports_of(id))`.
7. If `built.task` is not `None` and `task_inputs` matches the stored task: return `unchanged`, store untouched.
8. Else `check_link_outputs` over members with the replacement; any issue incl. `built.issues` -> `InvalidPlan.of`; nothing changed, old pin untouched.
9. `before = deepcopy(task)`, then `task.rebuild(built.task)`.
10. Pin `new_refs - old_refs` (`catalog.pin` idempotent).
11. `save_task`, then `log(transitions(before, task))`.
12. Release `old_refs - new_refs` last, inside the write; a failing release rolls the record back.
13. A `--param`-only edit never releases its own ref.
Residual risk (Q-002): a crash or commit failure after step 12 leaves the old version unpinned while the record is unchanged; repeating the same edit finishes it. `task edit` has no dry run (uses `YesOption`).

`WorkflowHandler` (B4): calls `repository.plan_of(task_id)` inside its existing write; task with no plan -> `UnknownPlan` (behaviour change for plan-less fixtures, finding 14); passes `plan_id` to `TaskDto.from_task` at both return sites.

## 6. Import-linter checks (existing contracts in `pyproject.toml` unchanged, must hold)

- `domain/services/plan_deletion.py`: imports `entities.plan`, `entities.task`, `exceptions.planning_errors`. Layers ok; "task aggregate does not know plans" / "plan aggregate does not know tasks" constrain only `task.py` and `plan.py`, neither imports this module. Optional hardening (P4): add `domain.services.plan_deletion` to both `forbidden_modules` lists.
- `entities/task.py` (changed): adds only `TaskStarted` from `exceptions`; must not import `plan`, `link`, `plan_readiness`, `plan_deletion` directly or indirectly; `rebuild` takes a `Task`, not a `Plan`.
- `domain/services/transitions.py`: imports unchanged.
- `application/handlers/commands/delete_plan_handler.py`: domain (`PlanDeletion`), ports, DTOs, `exceptions`; layers, "do not import the workflow context", no yaml/parser.
- `application/handlers/commands/edit_task_handler.py`: `member_task`, domain (`check_link_outputs`, `transitions`), ports, DTOs, `exceptions`.
- `application/handlers/queries/list_plans_handler.py`: port and DTO only.
- `application/dtos/*`: `FrozenObject`, domain entities (as existing DTOs).
- `infrastructure/outbound/persistence/*`: application DTOs and ports, domain.
- `interfaces/cli/commands/*`: application handlers and DTOs, responses, `bootstrap`, `errors`; must not import `planning.infrastructure`, `planning.domain`, workflow infrastructure, or `legacy_names`.
- `interfaces/cli/responses/*`: application DTOs.
- `interfaces/cli/legacy_names.py`: only `app.py` imports it.

## 7. Open questions

- Q-001 (reviewer 1): `plan delete` mutates a Plan and its member Tasks in one unit of work; skill says one aggregate per transaction. Contract keeps one unit of work (precedent `compile`, `create_task`, no event mechanism). Decision needed: explicit exception, or idempotent follow-up.
- Q-002 (reviewer 2): external effects (release, discard, receipt removal, pins) are not undone when the commit fails. Follows the `DeleteTaskHandler` rule; for `task edit` a commit failure after the old release leaves the old version unpinned. Post-commit release is safer but contradicts AC7/T22b. Decision needed; add a commit-failure test either way.
- Q-003 (reviewer 3): `plan_id` required and never null (spec R1). An orphan task (interrupted create/compile) makes `task show`/`task list` raise `invalid_record`. Reviewer wants nullable or a distinct state. Decision needed.
- Q-004: `plan_summaries()` replaces requested `summaries()` (name clash). Alternative: separate plan-read adapter class, widens write set.
- Q-005: `task show` text label `plan: <id>` (TS1/F1 agreement) vs capitalised `Plan:`.
- Q-006: what counts as "decision resolved" for `task_started` is a judgment call (rule-decided and no-hitl auto-passed excluded).
- Q-007: `--param` carries over from current pin only when `--workflow` is not given.
- Q-008: `bind` after `delete` can recreate an orphan receipt; `plan delete` leaves a `.workspaces-plan-<id>.lock` file. Accepted.

## 8. Decision table

- D-001 Plan is the deletion boundary, members removed by id in one unit of work. Rejected: per-task events / idempotent follow-up. See Q-001.
- D-002 `PlanDeletion` stateless domain service. Rejected: methods on `Plan` (must not know tasks); logic in handler.
- D-003 `unknown_plan` raised by the handler before the guard (error-model: missing resource is an ApplicationException).
- D-004 `PlanBoundToWorkspace` is a DomainException sharing code `plan_bound` with `PlanBound` (spec, resolutions and tests fix the code; own hint).
- D-005 `Task.rebuild(replacement)` + `ensure_unstarted()`; reuses `build_member`; typed `WorkflowGate`, not `ValueError`.
- D-006 Guard order: unknown, sealed, started, build, unchanged, link check (spec order).
- D-007 Pin new, save, log, release old, all in one write (AC7). See Q-002.
- D-008 `plan_summaries()`. See Q-004.
- D-009 `ListPlans` returns `PlanListDto` (mirrors `ListTasksHandler`, gives `{"plans": [...]}`).
- D-010 `plan_id` passed to DTO mappers; `Task` stays plan-ignorant; adapters resolve the owner by one plan scan / one `plan_tasks` read.
- D-011 `plan delete` and `task edit` one unit of work each; `task edit` has no dry run.
- D-012 `plan_sealed` recovery is `plan delete --force`, then recompile.
- D-013 Remove `plan list`, `plan delete` from `LEGACY_COMMANDS`.
- D-014 `edited` events come from `transitions`.
- D-015 Responses built with `Response.model_validate(dto)`; existing `from_*` mapper names kept (skill's `to_<destination>` naming not retrofitted).
- D-016 No new aggregate, event or context.

## 9. Design review (python-suite:ddd-reviewer, design-review mode), verbatim

Skills loaded: `ddd-hexagonal-python` (SKILL.md only), `ddd-interface-cli`, `python-syntax`.

1. [HIGH] Plan deletion and edit mutate several aggregates in one unit of work. Rule: `ddd-hexagonal-python` Review Checklist 8 ("No cross-aggregate transactions"); 2 ("mutate one aggregate per transaction and use events for cross-aggregate consistency"). The cited precedent `create_task_handler.py:143-159` is the same violation; no event bus exists so a hand-ordered crash rule stands in for a consistency mechanism. Fix: (i) delete the plan record in the command and let member-task removal run as an idempotent follow-up the handler drives, or (ii) record an explicit documented exception with crash-rule test coverage.
2. [HIGH] External effects run before the commit; nothing compensates when a later step fails. A raise inside `uow.write()` rolls back only the buffered record (`file_adapter.py:245-264`), not `catalog.release`, `archive.discard`, `receipts.remove`, `catalog.pin`. Delete: a `StoreError` at commit (`file_adapter.py:259-262`) leaves the plan with evidence destroyed and pins released. Edit: new pins leak if commit fails; releasing old refs one by one can leave the old version partly unpinned while the record rolls back. Fix: idempotent effects ordered after the commit with a pending marker and repair step, or state best-effort explicitly; cover commit failure in tests.
3. [HIGH] Crash-recovery orphan tasks become hard failures for `task show`/`task list`. `file_adapter.py:50-55`, `:179-181` document that a crash between task and plan writes leaves tasks without a plan entry which a repeated create adopts; `summaries` builds the whole list so one orphan breaks `task list`; `delete_task_handler.py:37-41` treats a plan-less task as normal. Fix: nullable `plan_id` in the list read model or a distinct non-fatal orphan state; keep `InvalidRecord` for corrupt records.
4. [HIGH] The `plan_sealed` recovery hint is a dead end: compiling a new plan hits `PlanExists`/`TaskExists` (`planning_errors.py:128-130`). Fix: allow edits on sealed plans, or change next_steps to "run `plan delete PLAN_ID --force --yes`, then compile again"; message should say "cannot be edited in a compiled plan".
5. [MEDIUM] `Task.rebuild(replacement: Task)` copies another aggregate's internals; invariants (seal, bindings, gates) enforced in `Task.put`, `seal`, `compile` are bypassed; `ValueError` sits outside the typed-error model. Fix: a domain method taking the inputs and running the `compile` validation internally.
6. [MEDIUM] A crash mid plan deletion leaves `plan show` failing: `FilePlanningAdapter._plan_tasks` (`file_adapter.py:325-336`) raises `InvalidRecord` for a plan listing a missing task, with no hint that a repeat finishes it; same for SQLite where plan row and `plan_tasks` rows are deleted separately. Fix: say which reads tolerate missing members; report a repairable state.
7. [MEDIUM] `PlanBoundToWorkspace` shares `plan_bound` with `PlanBound` (`planning_errors.py:141-146`, ApplicationException with an `orca start` hint): same code, two categories, contradictory next_steps. Fix: own code e.g. `plan_bound_to_workspace`.
8. [MEDIUM] The refusal ladder reads backwards: a finished non-empty plan refused with `plan_finished` is the safe case; `--force` is the only way to delete any non-empty plan. Fix: state the intended table explicitly; justify `plan_finished`.
9. [LOW] Second read port on the same adapter classes (name clash symptom); `IWorkspaceReceipts.remove` is sync while every other port is async. Fix: separate plan read adapter so the method can be `summaries`; make `remove` async or document why sync is safe.
10. [LOW] Incomplete list of `TaskDto` producers; unstated whether `TaskEvent.kind` type needs `"edited"`. Fix: list every `from_task` call site; state the `kind` type change.

Verdict: not ready as written; import-linter and legacy-name changes sound; core problems findings 1-2, 3-4, 7.

## 10. Findings: resolved or open

1. Cross-aggregate transaction: OPEN (Q-001). Recorded as D-001, judgment call; precedent compile/create_task, no event mechanism.
2. Effects before commit: OPEN (Q-002), partly addressed. Delete keeps the `DeleteTaskHandler` rule (repeat finishes it); edit releases last inside the write so a failing release rolls the record back; residual commit-failure risk documented, commit-failure test required, not eliminated; post-commit alternative conflicts with AC7.
3. Orphan tasks: OPEN (Q-003). Spec R1 says required, non-null; kept, flagged that one orphan breaks `task list` for all tasks.
4. Dead-end `plan_sealed` hint: RESOLVED. next_steps say `plan delete PLAN_ID --force --yes` then compile again (D-012); editing sealed plans stays out of scope per the coordinator resolution.
5. `Task.rebuild(replacement)`: RESOLVED, partly accepted. Wider signature rejected (would duplicate `compile` validation); accepted: typed `WorkflowGate` instead of `ValueError`, refuses a non-empty unsealed replacement.
6. `plan show` after interrupted delete: RESOLVED. Adapters' `InvalidRecord` message says repeating `plan delete PLAN_ID --force --yes` finishes it; no new "partially deleted" state.
7. Shared `plan_bound` code: RESOLVED by rejection. Spec, resolutions and tests fix the code; error-model allows siblings to share a code; own next_steps (D-004).
8. Refusal ladder: RESOLVED by rejection. O1 is a binding coordinator resolution; ladder stated explicitly in section 2.
9. Second read port, sync `remove`: RESOLVED by rejection. Rename kept (D-008, Q-004); `remove` stays sync like sibling receipts methods; the receipt file is local and tiny.
10. Call-site list: RESOLVED. Call sites listed in section 0 item 2; `TaskEvent.kind` is a plain `str`, no type change.
