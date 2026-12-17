# Tasks, steps and gates

A task is one requirement of a plan, built from a workflow; a step is the unit one worker runs.
The first half of this page is about tasks, the second half about steps.

```text
orca-planner plan create PLAN_ID REQUEST_FILE (--hitl | --no-hitl) [--workflow ID[@V]] [--param NAME=VALUE]... --yes   # one-task shortcut
orca-planner task create TASK_ID REQUEST_FILE --plan PLAN_ID [--workflow ID[@V]] [--param NAME=VALUE]... --yes   # reference `plans`
orca-planner task list
orca-planner task show TASK_ID [--mermaid] [--expand PATH|all]...
orca-planner task events TASK_ID
orca-planner task seal TASK_ID --yes
orca-planner task delete TASK_ID [--force] --yes
orca-planner task edit TASK_ID [--request FILE] [--workflow ID[@V]] [--param NAME=VALUE]... --yes
orca-planner decision resolve TASK_ID NODE BRANCH [--reason TEXT] --yes
orca-planner decision brief TASK_ID NODE
```

- Task IDs: lowercase `[a-z0-9][a-z0-9._-]{0,63}`, unique across the store; a task belongs to
  exactly one plan.
- `plan create PLAN_ID REQUEST_FILE` is the one-task shortcut: it saves the request as a plan and a
  task with the same ID. With `--workflow` it builds steps and gates from the workflow, pins the
  exact version (`feature-tdd@1`), settles rule-based decisions and seals. Without it the task
  starts empty: add steps (reference `diagrams`) and `task seal`. `--workflow` or `--param`
  without a request file is `invalid_usage`. For several tasks use `task create --plan`
  (reference `plans`).
- `--param` only accepts parameters the workflow declares (`invalid_parameter` otherwise).
  `feature-tdd` has `merge_request` (bool, default `true`): `--param merge_request=false` merges
  directly instead of opening a merge request.
- `task show` returns `id`, `request`, `hitl`, `workflow`, `params`, `next_step`, `outcome`,
  `steps` (split children nested), `sealed`, `ready`, `gates`, `warnings`.
- Sub-workflows (reference `workflows`): steps and gates inside one carry the node path,
  `build.specify`, `build.approve`; use that ID in every command. `task show` then fills
  `pins` (every workflow version used), `instances` (path to version, `""` is the top),
  `paths` and `mermaid` (empty for flat tasks): sub-workflows drawn collapsed with a count of completed steps;
  `--expand PATH` or `--expand all` draws them with each step's status. The brief title names
  the source: `build.specify (specify@1, in feature-tdd@1)`.
- `task show --json` and each `task list` entry carry `plan_id`, the plan that owns the task.
- `task edit` changes the request, workflow and `--param` values in place (ID, plan and links kept)
  until a claim, evidence or a resolved decision exists: then `task_started` with the reason.
  `plan_sealed` for a plan compiled from a file; `unchanged` for the same values; `invalid_plan`
  (nothing changes) if the new workflow lacks an output a link names.
- `task list` returns `tasks`, ordered by ID, each with `id`, `plan_id`, `request`, `hitl`, `workflow`,
  `next_step`, `sealed`, `statuses` (step count per status), `ready` and `waiting` (open gates
  whose prerequisites are done: approvals and decisions to resolve now). An empty store lists none.
- `task events` is the append-only transition log, oldest first. Use it to explain what happened
  after a restart.
- `task seal` (manual tasks only) checks prerequisites, cycles, step inputs and open decisions,
  then freezes the graph.

- `task delete` removes the task, its events, archived evidence, and the pin and run records that
  name it (both stores, matched by exact task ID). Refused first: `unknown_task`; `task_in_plan`
  (even with `--force`; the error names the plan); `task_unfinished` unless `--force`. Then,
  without `--yes`, it lists the counts and exits 2 (`confirmation_required`); nothing changes. The result is
  `{task_id, evidence_files, pins, runs, outcome}`, counting what this call removed. A deleted
  task frees its workflow version for `workflow delete`.
- A node bound by role (`uses: role:ROLE`, reference `workflows`) shows on its step as
  `[role:ROLE variant:KEY -> step definition@N]`; `task show --mermaid` labels the node with role and variant.

## Human in the loop

| Node | `--hitl` | `--no-hitl` |
|---|---|---|
| approval `((Name))` | waits for `decision resolve TASK NODE approved` | passes once every step before it completes; `decision resolve` is refused |
| decision `{Name}` | a `resolve` rule settles it at creation, a person runs `decision resolve`, or (`by: agent`) an agent decides from `decision brief` | needs a `resolve` rule or `by: agent`, else `plan create` or `task create` fails with `error.metadata.decisions` |

`decision resolve` picks a branch (the other branches are skipped) or records `approved`. It is
refused while the gate's prerequisites are unfinished. A gate counts as passed only once it is
resolved and everything before it is done. Gates carry `decider` (`rule`, `person`, `agent`)
and, once settled with `--reason`, `reason`; `--reason` is required for agent decisions.
A gate with looping branches also carries `loops`, `when`, `max_loops` and `rounds`: choosing
a loop reopens the earlier work, so re-read `instructions` and claim it again.

## Example workflow `feature-tdd@1`

Not built in: add it with `examples/feature-tdd/install.sh` from the orca-planner repo.

intake → specify → design → plan → contract → (tests ∥ impl) → integrate → verify → approve →
(docs ∥ conclude) → deliver → mr | merge.

## Errors

`task_exists` (same ID, different inputs), `unknown_task` (check the ID, `--store`, `--backend`),
`invalid_parameter`, `workflow_gate` (read `message` and `metadata`). An old command name fails with
`renamed_name`; `metadata.old` and `metadata.new` name the replacement.

## Steps: claim, brief, complete, fail, retry, split

```text
orca-planner step claim TASK STEP ASSIGNMENT --worker NAME [--allow-missing] --yes
orca-planner step brief TASK STEP
orca-planner step complete TASK STEP ASSIGNMENT --output NAME=VALUE --check N=NOTE --yes
orca-planner step complete TASK STEP ASSIGNMENT EVIDENCE_FILE --yes
orca-planner step fail TASK STEP ASSIGNMENT REASON --yes
orca-planner step retry TASK STEP ASSIGNMENT --yes
orca-planner step split TASK STEP CHILDREN_FILE --reason TEXT --yes
orca-planner step put TASK FILE --yes          # unsealed tasks only; see reference `diagrams`
```

## Lifecycle

pending → claimed (`claim` or `orca dispatch`) → completed (`complete`) or failed (`fail`);
failed → pending (`retry`, then claim with a new assignment). pending → split (children run;
the step completes when all of them do). A step on a branch a decision did not choose is skipped.

- `claim`: exactly one of two racing claims wins. The assignment ID is retry-safe: the same
  claim again reports `unchanged`. Completing an assignment you did not claim is refused
  ("Assignment is stale or belongs to a different worker").
- `brief`: the self-contained executor brief. The brief is the full message an executor receives, not a summary: the step's instructions plus the task's request, inputs, parameters and checks. Text mode prints Markdown; `--json` returns
  `task_id`, `request`, `step`, `content` (the brief), `inputs` (outputs of earlier steps it
  consumes, pointing at archived copies), `upstream_outputs`, `imports` (outputs from other tasks
  of a plan), `prior_conclusions`, `warnings`, `upstream_commits` (upstream outputs that are
  `branch@sha`, as `{step: {output: {branch, commit}}}`). Hand `content` to the executor.
  A brief with outputs tells the executor to write them in its own worktree or a temporary folder,
  that inputs are read-only, and that nothing goes under the plan store; and to report
  each output as an absolute path (file or directory), or `branch@sha` for code. A brief
  without outputs has neither line.
- Missing requirements: `claim` and `orca dispatch` refuse a step whose required skills or agents
  are not installed (`missing_requirements`; `metadata` has `missing_skills`, `missing_agents`).
  Nothing is written and no worker starts. Tell the user what is missing; after it is installed,
  claim again. `--allow-missing` goes ahead anyway: use it only when the user says so. Without a
  working `[capabilities] probe` nothing is checked. An executor that lacks a requirement runs
  `step fail ... "missing: skill X, agent Y"`; report that to the user instead of retrying here.
- `fail` keeps dependents blocked. `retry` releases the failed assignment.

## Evidence (`step complete`)

```json
{
  "outputs":  {"parser": "/abs/path/parser.py"},
  "criteria": {"the module imports without errors": "uv run python -c 'import parser' passed"},
  "gui":      {}
}
```

Keys must match the step's `outputs`, done-when `criteria` and `gui_checks` exactly; anything
missing is refused with `workflow_gate`, whose `metadata` lists `missing` and `unexpected` keys.

Options avoid copying the check text: the brief numbers its "Done when" list, and
`--check N=NOTE` names check N (`--check TEXT=NOTE` also works). `--output NAME=VALUE` gives one
output, `--gui N=NOTE` one GUI check; each is repeatable. With a file too, options are laid over
it. An unknown output name or check number is refused with `invalid_usage` before anything is
recorded.

```text
orca-planner step complete p1 intake intake-1 --output request=docs/request.md \
  --output acceptance_criteria=docs/acceptance.md --output requested_cases=docs/cases.md \
  --check "1=AC1-AC3 each name a command" --check "2=cases.md lists 4 cases" \
  --check "3=src/importer.py" --yes
```

Local file or directory outputs are copied to
`tasks/TASK/evidence/STEP/ASSIGNMENT/`: a single file at `ASSIGNMENT/<file name>`, a directory (or a
second file with the same name) at `ASSIGNMENT/<output>/<name>`; `inputs` and `imports` in the brief
point at these paths, and tasks archived earlier keep theirs. Non-path outputs (a branch name, `none`) are kept as text.
A `branch@sha` output is kept as text and shown to dependent briefs as a commit
(`branch@sha (commit SHA on branch BRANCH)`). An output inside the plan store is refused with
`output_in_plan_store` (`metadata`: `output`, `path`, `store`): move it out (into a worktree or a
temporary folder) and complete again; nothing is archived.

## Split

CHILDREN_FILE is a JSON list of steps (shape in reference `diagrams`). Children start
after the parent's prerequisites, may `require` only siblings, and inherit `step_definition`, `params`,
`skills` and `agents`. Together they must produce every parent output and cover every done-when
check, stay inside the parent's `writes`, and siblings that may run at once must write different
paths. `--reason` is kept with the task.

Inputs: a child inherits the parent's `bindings`, then each declared input still unbound resolves
to the nearest required step that outputs it: the parent's prerequisites and the siblings the
child `requires`, nearest first, and through required siblings transitively (`a -> b -> c`: `c`
gets `b`'s outputs, then `a`'s). A gate among them is transparent (the steps it requires are
searched at its place). Explicit child `bindings` win per name, so a child needs `bindings` only
to override; `request` resolves as for the parent. An input that nobody provides still refuses the
split: `CHILD needs ['INPUT'], which no earlier step produces`. Splitting the same file again is
`unchanged`. Known limitation: re-splitting a task stored before this rule, whose parent bindings
are not empty and were not repeated by the child, may report it as already split.
