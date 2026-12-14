# Tasks: claim, brief, complete, fail, retry, split

```text
orca-planner task claim PLAN TASK ASSIGNMENT --worker NAME [--allow-missing] --yes
orca-planner task brief PLAN TASK
orca-planner task complete PLAN TASK ASSIGNMENT --output NAME=VALUE --check N=NOTE --yes
orca-planner task complete PLAN TASK ASSIGNMENT EVIDENCE_FILE --yes
orca-planner task fail PLAN TASK ASSIGNMENT REASON --yes
orca-planner task retry PLAN TASK ASSIGNMENT --yes
orca-planner task split PLAN TASK CHILDREN_FILE --reason TEXT --yes
orca-planner task put PLAN FILE --yes          # unsealed plans only; see reference `diagrams`
```

## Lifecycle

pending → claimed (`claim` or `orca dispatch`) → completed (`complete`) or failed (`fail`);
failed → pending (`retry`, then claim with a new assignment). pending → split (children run;
the task completes when all of them do). A task on a branch a decision did not choose is skipped.

- `claim`: exactly one of two racing claims wins. The assignment ID is retry-safe: the same
  claim again reports `unchanged`. Completing an assignment you did not claim is refused
  ("Assignment is stale or belongs to a different worker").
- `brief`: the self-contained executor brief. The brief is the full message an executor receives, not a summary: the step's instructions plus the plan's request, inputs, parameters and checks. Text mode prints Markdown; `--json` returns
  `plan_id`, `request`, `task`, `content` (the brief), `inputs` (outputs of earlier tasks it
  consumes, pointing at archived copies), `upstream_outputs`, `imports` (outputs from other plans
  of a program), `prior_conclusions`, `warnings`, `upstream_commits` (upstream outputs that are
  `branch@sha`, as `{task: {output: {branch, commit}}}`). Hand `content` to the executor.
  A brief with outputs tells the executor to write them in its own worktree or a temporary folder,
  that inputs are read-only, and that nothing goes under the plan store; and to report
  each output as an absolute path (file or directory), or `branch@sha` for code. A brief
  without outputs has neither line.
- Missing requirements: `claim` and `orca dispatch` refuse a task whose required skills or agents
  are not installed (`missing_requirements`; `metadata` has `missing_skills`, `missing_agents`).
  Nothing is written and no worker starts. Tell the user what is missing; after it is installed,
  claim again. `--allow-missing` goes ahead anyway: use it only when the user says so. Without a
  working `[capabilities] probe` nothing is checked. An executor that lacks a requirement runs
  `task fail ... "missing: skill X, agent Y"`; report that to the user instead of retrying here.
- `fail` keeps dependents blocked. `retry` releases the failed assignment.

## Evidence (`task complete`)

```json
{
  "outputs":  {"parser": "/abs/path/parser.py"},
  "criteria": {"the module imports without errors": "uv run python -c 'import parser' passed"},
  "gui":      {}
}
```

Keys must match the task's `outputs`, done-when `criteria` and `gui_checks` exactly; anything
missing is refused with `workflow_gate`, whose `metadata` lists `missing` and `unexpected` keys.

Options avoid copying the check text: the brief numbers its "Done when" list, and
`--check N=NOTE` names check N (`--check TEXT=NOTE` also works). `--output NAME=VALUE` gives one
output, `--gui N=NOTE` one GUI check; each is repeatable. With a file too, options are laid over
it. An unknown output name or check number is refused with `invalid_usage` before anything is
recorded.

```text
orca-planner task complete p1 intake intake-1 --output request=docs/request.md \
  --output acceptance_criteria=docs/acceptance.md --output requested_cases=docs/cases.md \
  --check "1=AC1-AC3 each name a command" --check "2=cases.md lists 4 cases" \
  --check "3=src/importer.py" --yes
``` Local file or directory outputs are copied to
`plans/PLAN/evidence/TASK/ASSIGNMENT/`: a single file at `ASSIGNMENT/<file name>`, a directory (or a
second file with the same name) at `ASSIGNMENT/<output>/<name>`; `inputs` and `imports` in the brief
point at these paths, and plans archived earlier keep theirs. Non-path outputs (a branch name, `none`) are kept as text.
A `branch@sha` output is kept as text and shown to dependent briefs as a commit
(`branch@sha (commit SHA on branch BRANCH)`). An output inside the plan store is refused with
`output_in_plan_store` (`metadata`: `output`, `path`, `store`): move it out (into a worktree or a
temporary folder) and complete again; nothing is archived.

## Split

CHILDREN_FILE is a JSON list of task definitions (shape in reference `diagrams`). Children start
after the parent's prerequisites, may `require` only siblings, and inherit `step`, `params`,
`skills` and `agents`. Together they must produce every parent output and cover every done-when
check, stay inside the parent's `writes`, and siblings that may run at once must write different
paths. `--reason` is kept with the plan.

Inputs: a child inherits the parent's `bindings`, then each declared input still unbound resolves
to the nearest required task that outputs it: the parent's prerequisites and the siblings the
child `requires`, nearest first, and through required siblings transitively (`a -> b -> c`: `c`
gets `b`'s outputs, then `a`'s). A gate among them is transparent (the tasks it requires are
searched at its place). Explicit child `bindings` win per name, so a child needs `bindings` only
to override; `request` resolves as for the parent. An input that nobody provides still refuses the
split: `CHILD needs ['INPUT'], which no earlier task produces`. Splitting the same file again is
`unchanged`. Known limitation: re-splitting a plan stored before this rule, whose parent bindings
are not empty and were not repeated by the child, may report it as already split.
