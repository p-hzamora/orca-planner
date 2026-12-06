# orca-planner

orca-planner helps a user and a planning agent turn an idea into a plan that another agent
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

uv run orca-planner plan create csv-import request.md --yes --request-test 'empty file'
uv run orca-planner plan specify csv-import spec.md --yes
uv run orca-planner plan show csv-import --json
uv run orca-planner plan cover csv-import 1 empty-case.md --yes
```

After `specify`, `show` reports `test_design` and pending case `1`. After
`cover`, it reports `decomposition`. Repeat `--request-test` for every case the
user asks for. Omit it when there are no requested cases and saving the
specification takes the plan directly to decomposition.

Plans survive process exits. By default they are plain files under `.orca-planner/plans/`
in the working directory, one `plan.json` per plan. Choose the storage backend and its
location with `--backend` and `--store`, the `ORCA_PLANNER_BACKEND` and
`ORCA_PLANNER_STORE` variables, the same keys in a settings file (`--env-file`), or the
project config:

```toml
# .orca-planner/config.toml
[storage]
backend = "sqlite"                    # "file" (default) or "sqlite"
path = ".orca-planner/plans.sqlite3"  # a directory for file, a database for sqlite
```

Each setting resolves independently, in that order of precedence. To resume from another
directory, pass the same absolute store path, for example
`orca-planner --store /path/to/.orca-planner plan show csv-import`. Place global options
before the command. Each command accepts `--json`.

Writes require `--yes`. Identical retries return `outcome: unchanged`,
including when the plan has advanced since creation. Conflicting inputs leave the
saved work intact. Version 0.3 renamed the tool from Plot and does not read Plot
databases. Plan commands live only under `orca-planner plan`. Exit codes are 0 for success, 1 for workflow or storage failures,
2 for usage or unreadable input, and 130 for interruption.

Run `orca-planner skills get orca-planner` for the agent guide packaged with the installed version.

## Reusable steps

Steps are reusable units of work: a fixed prompt that names the tools to use, the
artifacts the step consumes and produces, the paths it may change and how to tell it is
done. Fifteen starter steps ship with the package.

```sh
uv run orca-planner step list
uv run orca-planner step show write-tests
uv run orca-planner step brief write-tests --request request.md
uv run orca-planner step create lint --from lint.yaml --yes
uv run orca-planner step edit lint --yes        # opens $EDITOR
```

Project steps live in `.orca-planner/steps/<id>/<version>.yaml` and user steps in
`~/.orca-planner/steps/` (or `$ORCA_PLANNER_HOME`). A version that a workflow or plan pins
is never changed: editing it writes the next version. To check required skills and agents,
configure a probe that prints `{"skills": [...], "agents": [...]}`:

```toml
# .orca-planner/config.toml
[capabilities]
probe = "my-capabilities --json"
```

## Implementation plan

[PLAN.md](PLAN.md) tracks the milestones. The agreed design for reusable steps,
workflows and parallel plans is in [docs/design/orca-planner.md](docs/design/orca-planner.md)
and is built as milestones O1–O8.
