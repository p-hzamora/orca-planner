# Plot

Plot helps a user and a planning agent turn an idea into a plan that another agent
can execute from a fresh session. The CLI saves the original request, specification,
and requested test designs, then reports what the planner must do next. Its checks
run on every write, including after a handoff or context compaction.

## Start a plan

With Python 3.14 and uv installed, run the following from this checkout.

```sh
uv sync --locked
echo 'Add CSV import. Cover the empty-file case.' > request.md
echo 'Import CSV rows. An empty file should import zero rows.' > spec.md
echo 'Import an empty file and assert that the imported row count is zero.' > empty-case.md

uv run plot plan create csv-import request.md --yes --request-test 'empty file'
uv run plot plan specify csv-import spec.md --yes
uv run plot plan show csv-import --json
uv run plot plan cover csv-import 1 empty-case.md --yes
```

After `specify`, `show` reports `test_design` and pending case `1`. After
`cover`, it reports `decomposition`. Repeat `--request-test` for every case the
user asks for. Omit it when there are no requested cases and saving the
specification takes the plan directly to decomposition.

Plans survive process exits in `.plot.sqlite3` in the working directory. To
resume from another directory, pass the same absolute database path with
`plot --store /path/to/.plot.sqlite3 show csv-import`. Place global options
such as `--store` and `--env-file` before the command. Each command accepts
`--json`. A settings file may define `PLOT_STORE`; an explicit `--store`
takes precedence over the environment variable, which takes precedence over the file.

In v0.2, writes require `--yes`. Identical retries return `outcome: unchanged`,
including when the plan has advanced since creation. Conflicting inputs leave the
saved work intact. Existing v0.1 databases and the original top-level commands
are supported. Exit codes are 0 for success, 1 for workflow or storage failures,
2 for usage or unreadable input, and 130 for interruption.

Run `plot skills get plot` for the agent guide packaged with the installed version.

## Implementation plan

[PLAN.md](PLAN.md) tracks the milestones from intake through task dependencies,
parallel execution in Orca worktrees, verification, and review. The current CLI
covers intake through test design. Task decomposition is the next milestone.
