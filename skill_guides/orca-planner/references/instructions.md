# Reading `instructions`

```text
orca-planner instructions PLAN_ID --json
orca-planner instructions --program PROGRAM_ID --json
```

Give exactly one of `PLAN_ID` or `--program` (else `invalid_usage`, exit 2). The output is
byte-identical for the same state, so rerunning it is always safe.

`result` holds:

- `protocol`: the fixed rules of the loop (act on every step in order, record every outcome,
  rerun until `done`, rerun after a restart).
- `steps[]`: what to do now. Each has `kind`, `node`, `title`, `commands` (exact command lines;
  replace `<run-id>`, `<repo>`, `<agent>`, `<reason>`), `options` (branches of a decision),
  `blocked_by`, and `plan` (set in program mode).
- `blocked[]`: `node`, `waiting_for` (task or gate IDs; `plan:task` in program mode), `plan`.

A `dispatch` step also carries `missing_skills` and `missing_agents`: what its task requires and
this machine does not have (from the `[capabilities] probe`; empty when there is no probe or it
fails). When either is not empty, do not dispatch: tell the user what is missing, and wait for them
to install it or move the run. Claiming is refused with `missing_requirements`; pass
`--allow-missing` only when the user says to go ahead.

| `kind` | Do |
|---|---|
| `dispatch` | Run the task: `orca dispatch` to a worker, or `task claim` and do it yourself. Then `task complete` or `task fail`. |
| `wait` | A dispatched worker has not reported. Wait; after a restart run the `orca reconcile` command it names. |
| `retry` | A task failed. `task retry`, then dispatch with a new assignment ID. |
| `decide` | Pick one of `options` with `decision resolve PLAN NODE BRANCH --yes`. May be mapped to an Orca decision gate. A `by: agent` decision lists `decision brief PLAN NODE --json` first (The brief is the full message an executor receives, not a summary: the step's instructions plus the plan's request, inputs, parameters and checks.): decide from its `content` and resolve with `--reason "WHY"`. |
| `approve` | Ask the user. Only after they approve: `decision resolve PLAN NODE approved --yes`. |
| `done` | The plan finished. |

A dispatch step for a task you run yourself: replace the `orca dispatch` command with
`task claim PLAN TASK ASSIGNMENT --worker NAME --yes`; the other commands stay the same.
