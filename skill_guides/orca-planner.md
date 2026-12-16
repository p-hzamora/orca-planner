# orca-planner: guide for agents

orca-planner turns a detailed request into a plan of tasks and gates, and tells a coordinator
(you) what to do next until the plan is done. It never starts workers itself: you run each task,
or hand it to an Orca worker, and record the outcome. This guide matches the installed version.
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
- Use a new assignment ID for every attempt at a task (`intake-1`, then `intake-2`).
- Report outputs as absolute paths: local files and directories are archived with the plan,
  and later briefs point at the archived copies.
- Never guess a command or flag. If it is not here or in a reference, run `--help`.

## Run a request to the end

1. Save the user's detailed request in a UTF-8 file: scope, paths, constraints, acceptance
   criteria and the test cases they want.
2. Ask whether a person stays in the loop; the flag is required. `--hitl`: approvals wait for
   the user, decisions may stay open. `--no-hitl`: approvals pass on evidence, every decision
   must have a workflow `resolve` rule or `by: agent`.
3. Pick a workflow from the workflow store (`workflow list --json`; the user writes their own, see
   reference `workflows`) and create the plan from it:
   `orca-planner plan create ID REQUEST_FILE --workflow feature-tdd --no-hitl --json --yes`
   (`--param NAME=VALUE` for workflow parameters). It is sealed at once.
4. Loop on `orca-planner instructions ID --json`. Act on every entry of `result.steps`, in
   order; each carries the exact `commands` to run:
   - `dispatch`: run the task. Inside Orca, run its `orca dispatch` command so an Orca worker
     does it (see "Coordinate Orca workers" below). Outside Orca, or when the user asks you to do
     the work here, `task claim ID TASK ASSIGNMENT --worker NAME --yes` and do it yourself (or
     with a subagent). Read what the executor gets with `task brief ID TASK --json`.
     The brief is the full message an executor receives, not a summary: the step's instructions plus the plan's request, inputs, parameters and checks.
   - `wait`: a dispatched worker is still running; wait for it to report.
   - `retry`: `task retry ID TASK ASSIGNMENT --yes`, then dispatch again with a new assignment.
   - `decide`: `decision resolve ID NODE BRANCH --yes`. When its commands start with
     `decision brief`, an agent decides: read the brief (or dispatch it), then resolve with
     `--reason "WHY"`.
   - `approve`: ask the user; only after they approve, `decision resolve ID NODE approved --yes`.
   - `done`: the plan is finished.
5. Record each outcome before rerunning `instructions`:
   `task complete ID TASK ASSIGNMENT --output NAME=PATH --check N=EVIDENCE --yes`, one
   `--output` per declared output and one `--check` per done-when check (N is its number in the
   brief), or the same as an `EVIDENCE.json` file (reference `tasks`), or `task fail ID TASK ASSIGNMENT "REASON" --yes`.
6. Repeat until the only step is `done`. After a restart, run `instructions` again and
   `plan events ID --json` to see what happened.

Everything that can run in parallel is ready at once: a task waits only for its prerequisites
and for earlier tasks whose `writes` overlap its own.

## Coordinate Orca workers

Inside Orca (`ORCA_CLI_COMMAND` is set, or `orca-dev`/`orca-ide` answers), this session is the
coordinator: it plans, dispatches, records and answers the user. Workers do the task work.

- Do not do task work here unless the user asks: no code, tests or docs for a `dispatch` step.
- Load the `orchestration` skill once, before the first dispatch: it creates the Orca run
  (`<run-id>`) and explains how `worker_done` wakes you.
- Dispatch every `dispatch` step of one `instructions` result together, so parallel tasks run at
  once. Then stop and give the user control: say what is running, and answer their questions
  about the plan while the workers work.
- When a worker reports, record it (`task complete` or `task fail`), rerun `instructions`, and
  dispatch what became ready.
- `[orca]` in `.orca-planner/config.toml` fills `--repo`, `--base`, `--model` and `--effort` in
  the dispatch commands (reference `orca`). When `<repo>` or `<model>` still shows, ask the user
  once and offer to save the answer there.

## References

Load a reference only when its condition applies:
`orca-planner skills get orca-planner --reference <name>`.

| Load when | Reference |
|---|---|
| Creating, showing, sealing a plan; `--hitl` vs `--no-hitl`; resolving decisions and approvals | `plans` |
| Claiming, briefing, completing, failing, retrying or splitting tasks; evidence and task JSON | `tasks` |
| Reading `instructions` output: step kinds, `blocked`, the protocol | `instructions` |
| Running tasks as Orca workers with `orca dispatch`, or recovering one with `orca reconcile` | `orca` |
| Linking several plans that hand outputs to each other (`program compile`, `program create`/`add`/`bind`, `--program`) | `programs` |
| Building a plan by hand: `task put`, `plan seal`, or a harness with `diagram compile` | `diagrams` |
| Listing, writing, editing or previewing reusable steps (`step ...`) | `steps` |
| Listing, writing, validating, promoting, exporting or importing workflows (`workflow ...`); sub-workflows (`uses: workflow:ID@V`, `build.specify` task IDs, `--expand`) | `workflows` |
| Prior conclusions in briefs, the `conclude` step, memory adapters | `memory` |
| Store location, backends, settings, `config.toml`, where files live, any error code | `store` |
