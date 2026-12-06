# orca-planner agent guide

Run `orca-planner plan --help` for the installed commands. Use `--json` on commands
and branch on `ok` and the stable `error.code`. Read `error.next_steps`
before retrying a failed command. Follow recovery steps when the user agrees.

1. Save the user's detailed request in a UTF-8 file: scope, paths, constraints,
   acceptance criteria and the test cases they want.
2. Ask the user whether a person stays in the loop; the choice is required.
   `--hitl` makes approvals wait for a person and lets decisions stay open until run time.
   `--no-hitl` passes approvals on evidence and requires every decision to be settled by a
   workflow `resolve` rule; a plan that cannot be settled is refused with
   `error.metadata.decisions`.
3. Build the plan from a workflow:
   `orca-planner plan create ID REQUEST_FILE --workflow feature-tdd --no-hitl --json --yes`.
   Pass workflow parameters with `--param NAME=VALUE`. The plan pins the exact workflow
   version (for example `feature-tdd@1`) and is sealed at once.
4. Drive it with `orca-planner instructions ID --json`, which lists the next steps. For each
   ready task, read its brief with `orca-planner task brief ID TASK --json`; `content` is the
   executor's brief and `inputs` holds the outputs of earlier tasks it consumes.
5. Complete a task with `orca-planner task complete ID TASK ASSIGNMENT EVIDENCE_FILE --yes`.
   The evidence JSON needs `outputs` keyed by every declared output name and `criteria` keyed
   by every done-when check; anything missing is refused.

Everything that can run in parallel is ready at once. A task waits only for its
prerequisites and for earlier tasks whose `writes` overlap its own. To divide a pending task
into parallel parts, write a JSON list of child definitions, each with its own `outputs`,
`criteria` and `writes`, and run
`orca-planner task split ID TASK CHILDREN_FILE --reason "WHY" --json --yes`. Children may
`require` each other; together they must cover the task's outputs and done-when checks and
stay inside its `writes`, and siblings that could run together must write different paths.
The task completes, with their outputs merged, once every child completes.

When a plan built from a workflow finishes, its run is recorded; `workflow show` reports
how many plans started, finished and passed verify. Once a run has finished with its
`verify` step completed, mark the version reusable with
`orca-planner workflow promote WORKFLOW@VERSION --json --yes`. Share a workflow with
`orca-planner workflow export WORKFLOW --output FILE --yes` and add it to another project
with `orca-planner workflow import FILE --json --yes`; an existing version with different
content is refused with `bundle_conflict` and nothing is imported.

Memory is pluggable. The brief of a `plan` step lists prior conclusions recalled for the
request. When a `conclude` task completes, the file named by its `conclusion` output is
checked for the sections Decisions, Gotchas, Do differently and Evidence and stored. A
memory failure never blocks the plan; it is reported in `result.warnings`.

Report outputs as absolute paths where possible: local files and directories are archived
with the plan when the task completes, and later briefs point at the archived copies.

`orca-planner plan events ID --json` returns the plan's transition log, oldest first; use
it to explain what happened after a restart.

Without `--workflow`, a plan starts empty: add tasks with `orca-planner task put` or compile
a harness with `orca-planner diagram compile`, then `orca-planner plan seal`.

Steps are reusable units of work in a layered library (project, user, built-in).
Run `orca-planner step list --json` to see them and `orca-planner step show ID --json`
for one, including what pins it and whether its required skills and agents are installed.
Add a step with `orca-planner step create ID --from FILE --json --yes` and change one with
`orca-planner step edit ID --from FILE --json --yes`; a pinned version is never changed, so
the edit reports `versioned` with the new number. Check a file with `step validate FILE`.
Preview what an executor receives with `orca-planner step brief ID --request FILE
--input NAME=FILE --json`. Prompts are fixed text; never put placeholders in them.

Workflows are decision diagrams whose nodes pin step versions. Run
`orca-planner workflow list --json` and `orca-planner workflow show ID --json`; the
`mermaid` field renders the diagram with each node's step version, and `needs_human` lists
decisions without a `resolve` rule, which only a plan with a human in the loop can run.
Add or change workflows with `workflow create|edit ID --from FILE --json --yes` and check a
file with `workflow validate FILE --json`; errors name the node in `error.metadata.errors`.

Use `--store PATH` before the command to share a store across directories.
Writes require `--yes` and matching retries report `unchanged`. A conflicting
request leaves existing work intact. For `unknown_plan`, inspect the ID and store. For `invalid_usage`, consult command help. An unreadable input
file needs a readable UTF-8 replacement.

Several plans that hand outputs to each other form a program. Declare them in one YAML file:
`id`, `hitl`, a Mermaid `diagram` whose nodes are plan IDs and whose edges `a -->|out| b`
name the output plan `b` takes from plan `a`, and `plans` mapping each node to its `request`
file and library `workflow`. Compile it with
`orca-planner program compile FILE --json --yes`; any problem is refused with
`invalid_program` and nothing is created. Drive the program with
`orca-planner instructions --program ID --json`, which lists the ready steps of every plan,
each naming its `plan`; a consumer task becomes ready as soon as the task producing its input
completes, and its brief's `inputs` point at that task's archived output. `plan show`,
`instructions PLAN` and `task brief` are plan-local; trust the program views and `claim`.
