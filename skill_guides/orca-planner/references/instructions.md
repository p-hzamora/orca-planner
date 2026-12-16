# Reading `instructions`

```text
orca-planner instructions PLAN_ID --json
```

`instructions` always takes a plan ID and covers every task of the plan (a one-task plan has one
task). The output is byte-identical for the same state, so rerunning it is always safe.

`result` holds:

- `protocol`: the fixed rules of the loop (act on every action in order, record every outcome,
  rerun until `done`, rerun after a restart).
- `actions[]`: what to do now. Each has `kind`, `node`, `title`, `commands` (exact command lines;
  replace `<run-id>`, `<repo>`, `<model>`, `<reason>`), `options` (branches of a decision),
  `blocked_by` and `task` (the task the action belongs to).
- `blocked[]`: `node`, `waiting_for` (`TASK:STEP` references), `task`.

A `dispatch` action also carries `missing_skills` and `missing_agents`: what its step requires and
this machine does not have (from the `[capabilities] probe`; empty when there is no probe or it
fails). When either is not empty, do not dispatch: tell the user what is missing, and wait for them
to install it or move the run. Claiming is refused with `missing_requirements`; pass
`--allow-missing` only when the user says to go ahead.

| `kind` | Do |
|---|---|
| `dispatch` | Run the step: `orca dispatch` to a worker, or `step claim` and do it yourself. Then `step complete` or `step fail`. |
| `wait` | A dispatched worker has not reported. Wait; after a restart run the `orca reconcile` command it names. |
| `retry` | A step failed. `step retry`, then dispatch with a new assignment ID. |
| `decide` | Pick one of `options` with `decision resolve TASK_ID NODE BRANCH --yes`. May be mapped to an Orca decision gate. A `by: agent` decision lists `decision brief TASK_ID NODE --json` first (The brief is the full message an executor receives, not a summary: the step's instructions plus the task's request, inputs, parameters and checks.): decide from its `content` and resolve with `--reason "WHY"`. |
| `approve` | Ask the user. Only after they approve: `decision resolve TASK_ID NODE approved --yes`. |
| `done` | The plan is finished. |

A dispatch action for a step you run yourself: replace the `orca dispatch` command with
`step claim TASK_ID STEP_ID ASSIGNMENT --worker NAME --yes`; the other commands stay the same.
