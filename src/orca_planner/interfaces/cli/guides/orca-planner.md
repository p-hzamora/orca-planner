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

Use `--store PATH` before the command to share a database across directories.
Writes require `--yes` and matching retries report `unchanged`. A conflicting
request, spec, or design leaves existing work intact. For `spec_required`,
save the specification first. For `unknown_case` or `unknown_plan`, inspect the ID
and database. For `invalid_usage`, consult command help. An unreadable input
file needs a readable UTF-8 replacement.
