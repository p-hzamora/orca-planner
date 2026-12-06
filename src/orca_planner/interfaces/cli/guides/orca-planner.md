# orca-planner agent guide

Run `orca-planner plan --help` for the installed commands. Use `--json` on commands
and branch on `ok` and the stable `error.code`. Read `error.next_steps`
before retrying a failed command. Follow recovery steps when the user agrees.

1. Save the original request in a UTF-8 file. When the user requests tests,
   pass each case once with `--request-test` at intake.
2. Run `orca-planner plan create ID REQUEST_FILE --json --yes` for authorized work.
3. Save the detailed specification with `orca-planner plan specify ID SPEC_FILE --json --yes`.
4. Read `orca-planner plan show ID --json`. For each pending case, run
   `orca-planner plan cover ID NUMBER DESIGN_FILE --json --yes`.
5. Resume with `orca-planner plan show ID --json`. The current release ends at decomposition.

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

Use `--store PATH` before the command to share a database across directories.
Writes require `--yes` and matching retries report `unchanged`. A conflicting
request, spec, or design leaves existing work intact. For `spec_required`,
save the specification first. For `unknown_case` or `unknown_plan`, inspect the ID
and database. For `invalid_usage`, consult command help. An unreadable input
file needs a readable UTF-8 replacement.
