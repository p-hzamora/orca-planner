# Plans: tasks linked by outputs

A plan is the objective: a map of tasks and the links between them. A single request is a plan
with one task (`plan create ID REQUEST_FILE --workflow W`, reference `tasks`). Use the commands
below when the work spans several tasks.

```text
orca-planner plan compile FILE --yes
orca-planner plan create PLAN_ID --hitl|--no-hitl --yes
orca-planner plan create PLAN_ID REQUEST_FILE --hitl|--no-hitl --workflow W[@V] --yes   # one-task shortcut
orca-planner task create TASK_ID REQUEST_FILE --plan PLAN_ID [--workflow W[@V]] [--param NAME=VALUE ...] [--takes FROM_TASK:OUTPUT ...] --yes
orca-planner plan bind PLAN_ID --workspace WORKTREE_ID_OR_ABSOLUTE_PATH --yes
orca-planner plan show PLAN_ID [--mermaid]
orca-planner plan list
orca-planner plan delete PLAN_ID [--force] [--yes]
orca-planner instructions PLAN_ID --json
```

Two ways to make a plan of several tasks: `plan compile` builds the whole plan from a file
(below); `plan create PLAN_ID` makes an empty one that `task create --plan` grows. Pick `create`
when requests arrive one at a time.

## You coordinate plan X (an open plan)

When your prompt says you coordinate plan X, X was made with `plan create` and its
workspace was bound with `plan bind`. You do not compile anything and you never run
`orca start`. For each request the user brings:

1. Save the request in a UTF-8 file.
2. Turn it into a task: `orca-planner task create TASK_ID REQUEST_FILE --plan X --workflow NAME --yes`.
   Add `--takes FROM_TASK:OUTPUT` for every output of a task already in X that this one needs;
   leave it out when the task stands alone. The task follows X's `--hitl`/`--no-hitl` setting, so
   `task create` has no such flag.
3. Drive it: `orca-planner instructions X --json`, and act on every action as for a
   task (reference `instructions`). Repeat until the only action is `done`.

On an empty plan `instructions X` returns one `wait` action whose command is the
`task create --plan` template: wait for a request. When a task finishes, the plan is still open:
the next request is another `task create`.

## Create, task create, bind

- `plan create PLAN_ID`: makes the plan with no tasks. `--hitl` or `--no-hitl` is required and
  applies to every task added later. Same setting again: `unchanged`; another setting, or an ID
  that `compile` made: `plan_exists`.
- `task create --plan`: creates the task, adds it to the plan and records the links with
  `compile`'s checks: no cycle (links only point into the new task from tasks already in the
  plan), a declared output, exactly one producing step that may run, a consumer step that takes
  it, and with `--no-hitl` no open decision. A refusal is `invalid_plan` (`metadata.errors`) and
  changes nothing, not even the task. The same call again: `unchanged`; the task ID with other
  inputs, or a task of another plan: `task_exists`. A task with no `--workflow` is left for
  manual decomposition (`step put`, `task seal`); it cannot take outputs (`--takes` is
  `invalid_plan`). The result is the plan view, with the generated `mermaid` as in `plan show`.
- `task create` on a compiled plan: refused, `plan_sealed`. A compiled plan is the file; adding
  tasks would make `compile` of the same file fail with `plan_exists`. Only `create` plans are
  open (`open: true` in `plan show`).
- `plan bind`: records the Orca workspace that coordinates the plan, as the receipt `orca start`
  writes (`<store>/workspaces/plan-<id>.json`): `worktree` is what you passed, `launched` false,
  `template` `bound`, `agent`, `repo` and `terminal` null. Afterwards `orca start X` returns that
  receipt and opens nothing. The same workspace again returns the receipt; another one is
  `plan_bound`, a workspace already bound to another plan is `workspace_bound` (`metadata`
  {workspace, plan}; one plan per workspace). `--workspace` is an Orca worktree ID,
  `REPO_ID::ABSOLUTE_PATH` (the `worktree.id` Orca prints; the path is not checked), or an
  existing absolute directory; spaces inside a path are fine, empty or padded values are
  `invalid_usage`. bind does not call Orca.

## Plan file

```yaml
version: 1              # optional; must be 1
id: svc
hitl: false             # required; applies to every task
tasks:
  api:
    request: requests/api.md     # relative to the plan file
    workflow: producer@1         # stored workflow, NAME or NAME@VERSION
    params: {}                   # optional, string values
  backend:  {request: requests/backend.md, workflow: consumer@1}
  frontend: {request: requests/frontend.md, workflow: consumer@1}
links:
  - from: api                    # producer task ID
    to: backend                  # consumer task ID
    outputs: [contract]          # at least one output the producer declares
    mode: after-output           # after-output (default) | after-task
    metadata: {}                 # optional, free mapping, kept as written
  - {from: api, to: frontend, outputs: [contract, schema], mode: after-task}
```

Each key of `tasks:` is a task ID. A link means task `to` takes the listed `outputs` of task
`from`. There is no `diagram:` key: a plan file with one is refused (`invalid_plan_file`).
Relations are written once, in `links:`; `plan show` generates the Mermaid diagram from them
(`plan show PLAN_ID --mermaid` prints only the diagram).

## Link modes

- `after-output` (default): a consumer step that imports a listed output waits only for the step of
  the producer task that produces it, not for the whole producer task. Its brief's `imports` point
  at that step's archived output.
- `after-task`: every pending step of the consumer task waits until the whole producer task is
  finished (sealed, every step and gate completed or skipped). `plan show` lists the producer's
  steps among the consumer's `blockers`.

## Rules

- `compile` checks the whole file first; any problem refuses it and creates nothing:
  `invalid_plan_file` for a malformed file (including `diagram:`), `invalid_plan` for the
  structure (`metadata.errors`: `task`, `node`, `output`, `line`, `message`). Refused: cycles
  between tasks, a link naming an unknown task, an output the producer does not declare or
  declares twice, one from a step that may not run, an output no consumer step takes, and with
  `hitl: false` any open decision. A task that another plan already owns, or that exists with
  other inputs, is `task_exists`. Same file again: `unchanged`; another file with the same ID:
  `plan_exists`.
- With sub-workflows a link names only global-context outputs: top-level ones and those a
  sub-workflow publishes in its `outputs:`. An inner private output is refused as not declared.
  An inner step that takes an imported output needs the name in the top workflow's `inputs:`.
- Steps of different tasks whose `writes` overlap run in plan order. A failed producer blocks
  its consumers; unrelated tasks keep running.
- Drive with `instructions PLAN_ID` and `plan show`: each action names its `task`, blockers are
  `TASK:STEP`. `task show` and `step brief` are task-local and do not see cross-task blockers;
  `step claim` enforces them (`workflow_gate`, `metadata.waiting_for`).
- `unknown_plan`: check the ID and the store.

## List and delete plans

- `plan list` returns `plans`, ordered by `plan_id`: `plan_id`, `open`, `hitl`, `task_count`,
  `finished_count`. An empty store is `{"plans": []}`.
- `plan delete PLAN_ID` without `--yes` exits 2 with `confirmation_required` and the counts
  (`tasks`, `links`, `evidence_files`, `pins`, `runs`, `receipt`). With `--yes` it removes the plan,
  its tasks, event logs, evidence, links, pins, run records and receipt. Refusals, in order:
  `unknown_plan`; `plan_step_active` (a claimed step, even with `--force`); `plan_unfinished` or
  `plan_finished`; `plan_bound`. `--force` allows the last three. Repeating a delete that failed
  half way finishes it.
