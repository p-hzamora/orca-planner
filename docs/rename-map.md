# Rename map: program > plan > task becomes plan > task > step

Source of truth for the rename. Read `CONTEXT.md` and `docs/adr/0001-plan-task-step-naming.md` first.
One row per old name and its replacement. The old stores are test data: there is no migration command
and no legacy fallback. Every old command name that cannot be mistaken for a new one fails with `renamed_name` (exit 2)
naming the replacement. The commands added afterwards (`plan_id`, `plan list`, `plan delete`,
`task edit`) are listed in [cli-changes.md](cli-changes.md).

**Read each row by its old name only.** The change is one simultaneous substitution: old `program`
becomes `plan`, old `plan` becomes `task`, old `task` becomes `step`. The new `plan` is not the old
`plan`, and the new `task` is not the old `task`. A name that appears in both columns of different
rows (`plan`, `task`, `step`) changed meaning.

| Level | Old name | New name | Meaning of the new name |
| --- | --- | --- | --- |
| Level 1 | `program` | `plan` | the objective: a map of tasks and the links between them |
| Level 2 | `plan` | `task` | one requirement built from a workflow, with its own evidence and conclusion |
| Level 3 | `task` | `step` | the unit one worker runs (claim, complete, assignment IDs) |
| Template | `step` (workflow template) | `step definition` | the reusable `steps/ID@V.yaml` template; the file name does not change |

A single request is a plan with one task. Every task belongs to exactly one plan, and task IDs are
unique across the whole store.

## Commands

| Kind | Old | New | Notes |
| --- | --- | --- | --- |
| command | `program compile` | `plan compile` | plan file with `links:` |
| command | `program show` | `plan show` | adds `--mermaid`; prints the generated link diagram |
| command | `program create` | `plan create` | empty open plan, no request file |
| command | `program bind` | `plan bind` | |
| command | `program add` | `task create --plan PLAN_ID` | `--takes FROM_TASK:OUTPUT` adds an `after-output` link |
| command | `program` | `plan --help` | any other old `program` subcommand |
| command | `plan list` | `task list` | |
| command | `plan events` | `task events` | |
| command | `plan delete` | `task delete` | a task that is in a plan is refused: `task_in_plan` |
| command | `plan seal` | `task seal` | |
| command | `task put` | `step put` | |
| command | `task split` | `step split` | |
| command | `task brief` | `step brief` | `step brief TASK_ID STEP_ID` |
| command | `task claim` | `step claim` | |
| command | `task complete` | `step complete` | |
| command | `task fail` | `step fail` | |
| command | `task retry` | `step retry` | |
| command | `step create` | `step-definition create` | |
| command | `step edit` | `step-definition edit` | |
| command | `step delete` | `step-definition delete` | |
| command | `step prune` | `step-definition prune` | |
| command | `step latest` | `step-definition latest` | |
| command | `step show` | `step-definition show` | |
| command | `step list` | `step-definition list` | |
| command | `step validate` | `step-definition validate` | |
| command | `step brief` | `step-definition brief` | old form with exactly one positional (the step definition ID); detected by arity |
| command | `orca start --program` | `orca start PLAN_ID` | `orca start` always starts a plan |
| command | `instructions --program` | `instructions PLAN_ID` | `instructions` always takes a plan ID |

### Same name, new meaning

These spellings are valid in both vocabularies, so no error can tell them apart. Check what you pass.

| Kind | Command | Old meaning | New meaning |
| --- | --- | --- | --- |
| same name, new meaning | `plan show` | shows one plan (one requirement) | shows one plan (the objective): its tasks, links, `ready`, `blocked` and generated `mermaid` |
| same name, new meaning | `plan create` | one plan from a request file and a workflow | no request file: an empty open plan. With a request file and `--workflow`: the one-task shortcut (plan ID = task ID) |
| same name, new meaning | `instructions PLAN_ID` | instructions for one plan | instructions for a whole plan; the argument is a plan ID, not a task ID |
| same name, new meaning | `plan list` | lists tasks (one requirement each) | lists plans: `plan_id`, `open`, `hitl`, `task_count`, `finished_count` |
| same name, new meaning | `plan delete` | deletes one requirement | deletes a plan with its tasks, evidence, links, pins, run records and workspace receipt; `--force` and `--yes` |
| same name, new meaning | `step brief` | brief of a step definition (one argument) | brief of a step of a task (`TASK_ID STEP_ID`) |
| same name, new meaning | `decision resolve`, `decision brief`, `diagram compile` | first argument is a plan ID | first argument is a task ID |
| same name, new meaning | `orca dispatch`, `orca reconcile` | first argument is a plan ID, then a task ID | first argument is a task ID, then a step ID |

## Flags

| Kind | Old | New | Notes |
| --- | --- | --- | --- |
| flag | `orca start --program` | `orca start PLAN_ID` | the flag is gone; the plan is the argument |
| flag | `instructions --program` | `instructions PLAN_ID` | the flag is gone; the plan is the argument |
| flag | `--run` | `--run` | unchanged: Orca's own run flag on `orca dispatch` |
| flag | `--takes PLAN:OUTPUT` | `--takes FROM_TASK:OUTPUT` | on `task create`; creates an `after-output` link from that task |
| flag | (none) | `--plan PLAN_ID` | new on `task create`: the plan the task joins |
| flag | (none) | `--mermaid` | new on `plan show`: print only the generated diagram |
| flag | `--workflow`, `--param`, `--hitl`, `--no-hitl`, `--yes`, `--json`, `--store`, `--env-file`, `--backend`, `--project` | same | unchanged |

## JSON keys

| Kind | Old | New | Where |
| --- | --- | --- | --- |
| JSON key | `tasks` | `steps` | task view; inner level of the plan view (`tasks.<id>.steps`) |
| JSON key | `plans` | `tasks` | plan view (old program view): the member tasks |
| JSON key | `definition` | `spec` | step view and step brief |
| JSON key | `step` | `step_definition` | step spec and gate: the `ID@V` of the step definition that made it |
| JSON key | `task` | `step` | binding and step brief: the step an input comes from |
| JSON key | `plan_id` | `task_id` | step brief, decision brief, event log, delete response, run record, memory conclusion |
| JSON key | `program_id` | `plan_id` | instructions response, errors |
| JSON key | `producer` | `from_task` | link |
| JSON key | `consumer` | `to_task` | link |
| JSON key | `output` | `outputs` | link: a list now; also adds `mode` and `metadata` |
| JSON key | `subject` | `plan_id` | coordinator receipt |
| JSON key | `kind` | (removed) | coordinator receipt: always a plan |
| JSON key | `steps` | `actions` | instructions response: the list of things to do |
| JSON key | `mermaid` | `mermaid` | unchanged name, new content on the plan view: generated from `links:`; on the task view: the task's own step graph |
| JSON key | `ready`, `blocked`, `blockers`, `waiting_for`, `sources` | same keys | values are `TASK:STEP` (old `PLAN:TASK`) |

Link keys are `from` and `to` in the plan file and `from_task` and `to_task` everywhere else
(domain, stored JSON, CLI JSON).

## Reference syntax

| Kind | Old | New | Notes |
| --- | --- | --- | --- |
| reference | `PLAN:TASK` | `TASK:STEP` | the only emitted form; `StepRef.parse` rejects `a:b:c`, blank parts and a missing colon |
| reference | `PLAN:OUTPUT` | `FROM_TASK:OUTPUT` | the `--takes` value; a task name and an output name |

## Store paths

| Kind | Old | New | Notes |
| --- | --- | --- | --- |
| store path | `<store>/programs/<id>/program.json` | `<store>/plans/<id>/plan.json` | the plan document |
| store path | `<store>/plans/<id>/plan.json` | `<store>/tasks/<id>/task.json` | the task document |
| store path | `<store>/plans/<id>/events.jsonl` | `<store>/tasks/<id>/events.jsonl` | the task event log |
| store path | `<store>/plans/<plan>/evidence/<task>/<assignment>/` | `<store>/tasks/<task>/evidence/<step>/<assignment>/` | evidence of one assignment |
| store path | `program-<id>.json` | `plan-<id>.json` | coordinator receipt |
| store path | `plans/` | `tasks/` | store folder |
| store path | `programs/` | `plans/` | store folder |
| store path | `plans`, `programs`, `program_plans` | `tasks`, `plans`, `plan_tasks` | SQLite tables; `plan_tasks.task_id` is UNIQUE |
| store path | `plan_id` | `task_id` | SQLite column (old `program_id` becomes `plan_id`) |
| store path | `steps/ID@V.yaml` | `steps/ID@V.yaml` | unchanged: the step definition |
| store path | `workflows/ID@V.yaml` | `workflows/ID@V.yaml` | unchanged |

## Workspace names and receipts

| Kind | Old | New | Notes |
| --- | --- | --- | --- |
| workspace name | `program-<id>` | `plan-<id>` | the Orca workspace of the coordinator; one coordinator per plan |
| workspace name | `plan-<id>` | `plan-<id>` | the old per-plan workspace is gone: there is one workspace per plan, never one per task |
| workspace name | `coordinator_prompt@1` | `coordinator_prompt@2` | prompt version marker `=== ORCA-PLANNER COORDINATOR (coordinator_prompt@2) ===` |

`orca start PLAN_ID` launches one coordinator in workspace `plan-<id>`. Running it twice returns the
stored receipt unchanged and does not call Orca again.

## Plan file format

| Kind | Old | New | Notes |
| --- | --- | --- | --- |
| file-format key | `diagram:` | `links:` | plan file top level. A plan file with `diagram:` is rejected: `invalid_plan_file` |
| file-format key | `a -->|out| b` | `- from: a`, `to: b`, `outputs: [out]` | one `links:` entry per relation; the Mermaid diagram is generated, never written twice |
| file-format key | `plans:` | `tasks:` | map of task ID to `request` (a file), `workflow` and `params` |
| file-format key | (none) | `mode` | link key: `after-output` (default) or `after-task` |
| file-format key | (none) | `metadata` | link key: free mapping, kept as is |
| file-format key | `version`, `id`, `hitl`, `workflow`, `params`, `request` | same | unchanged |
| file-format key | `kind: task` | `kind: task` | unchanged: the kind of a step definition file and of a workflow node (JSON `kind`) that a worker runs; the other kinds are `decision` and `approval` |
| file-format key | `tasks:` (harness file for `diagram compile`) | `tasks:` | unchanged: the harness file keeps its key; each entry becomes a step of the task |
| file-format key | `diagram:` (workflow file) | `diagram:` | unchanged: only the plan file lost `diagram:` |

Link modes. `after-output`: the consumer's steps that import a listed output wait until that output
exists (the old rule). `after-task`: every pending step of the consumer waits until the whole
producer task is finished.

## Error codes

Reused codes now mean something different. Rows read old class and code to new class and code.

| Kind | Old | New | Notes |
| --- | --- | --- | --- |
| error code | `plan_exists` | `task_exists` | also raised by `plan compile` for a task that another plan owns |
| error code | `unknown_plan` | `unknown_task` | |
| error code | `program_exists` | `plan_exists` | |
| error code | `unknown_program` | `unknown_plan` | |
| error code | `invalid_program` | `invalid_plan` | the plan structure, a link or a task is invalid |
| error code | `invalid_plan` | `invalid_record` | a stored record cannot be read |
| error code | `program_sealed` | `plan_sealed` | tasks only join a plan made with `plan create` |
| error code | `program_bound` | `plan_bound` | |
| error code | `plan_unfinished` | `task_unfinished` | metadata `task_id`, `next_step` |
| error code | `plan_in_program` | `task_in_plan` | metadata `task_id`, `plan_id` |
| error code | `incomplete_step` | `incomplete_step_definition` | |
| error code | (none) | `invalid_plan_file` | malformed plan file, including a `diagram:` key |
| error code | (none) | `renamed_name` | an old command name; metadata `old` and `new`; exit 2 |
| error code | `workspace_bound`, `output_in_plan_store`, `workflow_gate`, `dispatch_conflict`, `invalid_diagram` | same | unchanged codes; wording and metadata updated |

Metadata keys: `MissingOrcaRepo`, `MissingWorkerModel` and `MissingRequirements` use `step_id` (old
`task_id`); `MissingCoordinatorModel` and `MissingCoordinatorRepo` use `plan_id` (old `subject` and
`kind`); `workflow_gate` uses `plan` (old `program`).

## Python names

| Kind | Old | New | Notes |
| --- | --- | --- | --- |
| symbol | `Plan` | `Task` | `domain/entities/task.py` |
| symbol | `Program` | `Plan` | `domain/entities/plan.py` |
| symbol | `Task` | `Step` | `domain/entities/step.py` |
| symbol | `TaskDefinition` | `StepSpec` | |
| symbol | `PLAN_ID` | `TASK_ID` | identifier grammar `ENTITY_ID` |
| symbol | `ProgramExists` | `PlanExists` | |
| symbol | `PlanExists` | `TaskExists` | |
| symbol | `PlanInProgram` | `TaskInPlan` | |
