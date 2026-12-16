# orca-planner: guide for agents

orca-planner turns a detailed request into a plan of tasks, and tells a coordinator (you)
what to do next until the plan is done. A **plan** is the objective: a map of tasks and the
links between them (a single request is a plan with one task). A **task** is one requirement of a
plan, built from a workflow. A **step** is the unit one worker runs; a **step definition** is the
reusable template (`steps/ID@V.yaml`) a workflow node uses to make a step. It never starts
workers itself: you run each step, or hand it to an Orca worker, and record the outcome. This
guide matches the installed version.
Run `orca-planner COMMAND --help` for anything it does not cover.

## Rules

- Add `--json` and parse the envelope: `{"ok": true, "result": ...}` or
  `{"ok": false, "error": {"code", "message", "metadata", "next_steps"}}`. Branch on
  `error.code`; read `error.next_steps` before retrying.
- Exit codes: 0 ok, 1 failure (`error.code` says which), 2 usage (a missing flag,
  `confirmation_required`, `invalid_usage`, `invalid_settings`), 130 interrupted.
- Every command that writes needs `--yes`. Repeating a write with the same input reports
  `unchanged`; a conflicting one is refused and existing work stays intact.
- Global options (`--store`, `--backend`, `--env-file`) go before the command.
- Use a new assignment ID for every attempt at a step (`intake-1`, then `intake-2`).
- Report outputs as absolute paths: local files and directories are archived with the task,
  and later briefs point at the archived copies.
- Never guess a command or flag. If it is not here or in a reference, run `--help`. An old command
  name fails with `renamed_name` and names the replacement.

## Run a request to the end

1. Save the user's detailed request in a UTF-8 file: scope, paths, constraints, acceptance
   criteria and the test cases they want.
2. Ask whether a person stays in the loop; the flag is required. `--hitl`: approvals wait for
   the user, decisions may stay open. `--no-hitl`: approvals pass on evidence, every decision
   must have a workflow `resolve` rule or `by: agent`.
3. Pick a workflow from the workflow store (`workflow list --json`; the user writes their own, see
   reference `workflows`) and create the plan from it:
   `orca-planner plan create ID REQUEST_FILE --workflow feature-tdd --no-hitl --json --yes`
   (`--param NAME=VALUE` for workflow parameters). This is the one-task shortcut: a plan `ID`
   with one task `ID`, sealed at once. For several tasks that hand outputs to each other, write
   a plan file with `links:` and run `plan compile` (reference `plans`).
4. Loop on `orca-planner instructions PLAN_ID --json`. Act on every entry of `result.actions`, in
   order; each carries the exact `commands` to run and names its `task`:
   - `dispatch`: run the step. Inside Orca, run its `orca dispatch` command so an Orca worker
     does it (see "Coordinate Orca workers" below). Outside Orca, or when the user asks you to do
     the work here, `step claim TASK_ID STEP_ID ASSIGNMENT --worker NAME --yes` and do it yourself (or
     with a subagent). Read what the executor gets with `step brief TASK_ID STEP_ID --json`.
     The brief is the full message an executor receives, not a summary: the step's instructions plus the task's request, inputs, parameters and checks.
   - `wait`: a dispatched worker is still running; wait for it to report.
   - `retry`: `step retry TASK_ID STEP_ID ASSIGNMENT --yes`, then dispatch again with a new assignment.
   - `decide`: `decision resolve TASK_ID NODE BRANCH --yes`. When its commands start with
     `decision brief`, an agent decides: read the brief (or dispatch it), then resolve with
     `--reason "WHY"`.
   - `approve`: ask the user; only after they approve, `decision resolve TASK_ID NODE approved --yes`.
   - `done`: the plan is finished.
5. Record each outcome before rerunning `instructions`:
   `step complete TASK_ID STEP_ID ASSIGNMENT --output NAME=PATH --check N=EVIDENCE --yes`, one
   `--output` per declared output and one `--check` per done-when check (N is its number in the
   brief), or the same as an `EVIDENCE.json` file (reference `tasks`), or `step fail TASK_ID STEP_ID ASSIGNMENT "REASON" --yes`.
6. Repeat until the only action is `done`. After a restart, run `instructions` again and
   `task events TASK_ID --json` to see what happened.

Everything that can run in parallel is ready at once: a step waits only for its prerequisites,
for earlier steps whose `writes` overlap its own and, across tasks, for what a link of the plan
requires.

## Coordinate Orca workers

Inside Orca (`ORCA_CLI_COMMAND` is set, or `orca-dev`/`orca-ide` answers), this session is the
coordinator: it plans, dispatches, records and answers the user. Workers do the step work.

- Do not do step work here unless the user asks: no code, tests or docs for a `dispatch` action.
- Load the `orchestration` skill once, before the first dispatch: it creates the Orca run
  (`<run-id>`) and explains how `worker_done` wakes you.
- Dispatch every `dispatch` action of one `instructions` result together, so parallel steps run at
  once. Then stop and give the user control: say what is running, and answer their questions
  about the plan while the workers work.
- When a worker reports, record it (`step complete` or `step fail`), rerun `instructions`, and
  dispatch what became ready.
- `[orca]` in `.orca-planner/config.toml` fills `--repo`, `--base`, `--model` and `--effort` in
  the dispatch commands (reference `orca`). When `<repo>` or `<model>` still shows, ask the user
  once and offer to save the answer there.

## References

Load a reference only when its condition applies:
`orca-planner skills get orca-planner --reference <name>`.

| Load when | Reference |
|---|---|
| Linking several tasks that hand outputs to each other (`plan compile`, `plan create`, `plan bind`, `plan show`, `links:`, `after-output` / `after-task`); `task create --plan` | `plans` |
| Creating, showing, sealing or deleting a task; `--hitl` vs `--no-hitl`; claiming, briefing, completing, failing, retrying or splitting steps (`step ...`); evidence and step JSON; resolving decisions and approvals | `tasks` |
| Reading `instructions` output: action kinds, `blocked`, the protocol | `instructions` |
| Running steps as Orca workers with `orca dispatch`, or recovering one with `orca reconcile`; `orca start PLAN_ID` | `orca` |
| Building a task by hand: `step put`, `task seal`, or a harness with `diagram compile` | `diagrams` |
| Listing, writing, editing or previewing reusable step definitions (`step-definition ...`) | `steps` |
| Listing, writing, validating, promoting, exporting or importing workflows (`workflow ...`); sub-workflows (`uses: workflow:ID@V`, `build.specify` step IDs, `--expand`) | `workflows` |
| Prior conclusions in briefs, the `conclude` step, memory adapters | `memory` |
| Store location, backends, settings, `config.toml`, where files live, any error code | `store` |
