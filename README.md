# orca-planner

orca-planner turns a detailed request into a plan built from reusable, versioned steps and
workflows, runs its tasks in parallel wherever the data allows, and records every result,
decision and conclusion. The CLI never calls a model (the one exception is `import` reading a
raster image, below): agents and Orca workers do the work, and orca-planner keeps the state and the rules for advancing it. Its checks run on every
write, including after a handoff or context compaction.

See [docs/cheatsheet.md](docs/cheatsheet.md) for every command, flag and file format, with
diagrams, and [docs/walkthrough.md](docs/walkthrough.md) for one issue taken from request to
finished plan.

## Start a plan

With Python 3.14 and uv installed, run the following from this checkout.

```sh
uv sync --locked
ORCA_PLANNER="uv run orca-planner" examples/feature-tdd/install.sh   # add the example workflow
echo 'Add CSV import in src/importer.py. An empty file imports zero rows.' > request.md

uv run orca-planner plan create csv-import request.md --workflow feature-tdd --no-hitl --yes
uv run orca-planner instructions csv-import
uv run orca-planner task brief csv-import intake
```

orca-planner ships no workflows: you write your own and keep them in your workflow store.
`install.sh` adds the `feature-tdd` example to `~/.orca-planner` with `step create` and
`workflow create`; [examples/feature-tdd](examples/feature-tdd/README.md) shows how it is
decomposed. `plan create` builds the plan from a workflow, pins its exact version (here
`feature-tdd@1`) and seals it. Choosing `--hitl` or `--no-hitl` is required. With
`--hitl`, approvals wait for a person and decisions may stay open until run time. With
`--no-hitl`, an approval passes once the tasks before it complete with evidence for every
declared output and done-when check, and every decision must be settled up front by the
workflow's `resolve` rule; otherwise creation is refused and lists the open decisions. Set
workflow parameters with `--param NAME=VALUE`, for example `--param merge_request=false`
to merge directly instead of opening a merge request. `task brief` prints the executor's
brief; each declared input is filled from the nearest earlier task that produced it.

## Run a plan in Orca

In Orca, one command hands a whole plan to a coordinator agent:

```sh
uv run orca-planner orca start csv-import --yes          # or: orca start --program ID --yes
```

`orca start` creates one top-level Orca worktree named `plan-<id>` (`program-<id>` for a
program), launches the coordinator agent in it with a fixed, versioned prompt, and saves a
receipt under `<store>/workspaces/`. Running it again returns the same receipt and never
launches a second coordinator. The coordinator gets the plan store and the project root as
absolute paths, so it reads the same plan from its own worktree, and loops: `instructions`,
dispatch every ready task, end its turn, record each `worker_done`, repeat. Workers open
inside its workspace as children, so a plan adds one entry to the Orca sidebar, not one per
task. Configure it under `[orca]` in `.orca-planner/config.toml`:

```toml
[orca]
repo = "id:REPO_ID"           # the coordinator workspace is top-level and needs a repo
model = "claude-sonnet-5-5"   # worker model, and the coordinator's unless overridden
placement = "child"           # where workers go: child (default) | current | top-level
coordinator_model = "claude-opus-5-5"  # orca start only; also coordinator_effort
```

The Orca agent is derived from the model id (`claude-*` is `claude`, `gpt-*` and `codex-*` are
`codex`); `orca dispatch --model` overrides `model` for one task, and the legacy `agent` and
`coordinator_agent` keys are refused with `invalid_settings`.

### Migrating from `agent` to `model`

`--agent` and `[orca] agent` are gone: pass a model id and orca-planner derives the agent. Old
inputs fail with a message that names the fix (output of `uv run orca-planner`):

```console
$ orca-planner orca dispatch PLAN TASK A --run R --agent claude --yes
error [invalid_usage]: --agent was replaced by --model: pass --model MODEL (such as claude-sonnet-5-5); orca-planner derives the agent.
$ orca-planner orca dispatch PLAN TASK A --run R --yes       # config.toml still has [orca] agent
error [invalid_settings]: [orca] agent in .orca-planner/config.toml was replaced by model: orca-planner now takes a model id and derives the agent.
$ orca-planner orca start PLAN --yes                         # config.toml still has coordinator_agent
error [invalid_settings]: [orca] coordinator_agent in .orca-planner/config.toml was removed: the coordinator's agent is derived from coordinator_model.
```

Rename `agent = "claude"` to `model = "claude-sonnet-5-5"`, and `coordinator_agent` to
`coordinator_model`. Steps and workflows that declare `worker: {agent: ...}` are rejected
(`invalid_step` / `invalid_workflow`); use `worker: {model: ...}`. Receipts saved by an earlier
`orca start` still load.

`orca dispatch --placement` overrides `placement` for one task; only `top-level` needs
`--repo`. Pass `--project PATH` (or `ORCA_PLANNER_PROJECT`) to use a project's config from
another directory. [docs/design/plan-workspace/guide.md](docs/design/plan-workspace/guide.md)
covers the errors, recovery, code layout and tests.

Tasks run in parallel unless a real constraint orders them: a prerequisite edge, or an
earlier task whose `writes` overlap theirs. `workflow validate` warns about edges between
tasks that share no data and no write paths, and rejects a step whose inputs no earlier node
produces. A pending task can be divided into tracked child tasks with `task split`; the
parent completes once all of its children do. Each child inherits the parent's inputs and
receives the outputs of the siblings it requires without explicit `bindings`
([docs/design/split-bindings/guide.md](docs/design/split-bindings/guide.md)).

Each finished plan records a run against its workflow version. `workflow show` reports how
many runs started, finished and passed verify, and `workflow promote ID@VERSION` marks the
version `tested` only after such a run.
`workflow export ID --output FILE` writes the workflow and every step version it pins to a
bundle, and `workflow import FILE` adds them to another project. Identical versions are
skipped, and a version that exists with different content refuses the whole import.

Memory is pluggable and never required. The `plan` step's brief gets a "Prior
conclusions" section recalled for the request, and completing a `conclude` task stores the
conclusion it hands back: Markdown with the sections Decisions, Gotchas, Do differently and
Evidence, plus optional front matter giving the outcome. Configure the adapter in
`.orca-planner/config.toml`:

```toml
[memory]
adapter = "command"            # file (default), none or command
recall = "noesis search --json {query}"
remember = "noesis remember --file {path}"
```

The file adapter keeps `.orca-planner/memory/index.jsonl` and recalls by keyword. Commands
run without a shell; `{query}`, `{limit}` and `{path}` are replaced inside single
arguments. A failing adapter only adds a warning to the command's result.

When a task completes, every output that names a local file or directory is copied to
`.orca-planner/plans/<id>/evidence/<task>/<assignment>/` and the plan keeps the copy, so later
briefs still work after the worker's worktree is gone. Other outputs, such as URLs or branch
names, are kept as given. The brief tells executors to write outputs in their own worktree or a
temporary folder and to report each as an absolute path, or `branch@sha` for code, which later
briefs show as a commit. An output inside the plan store is refused (`output_in_plan_store`).
See [docs/design/brief-outputs/guide.md](docs/design/brief-outputs/guide.md).

Every change to a plan is appended to its transition log: creation, sealing, claims,
dispatches, completions, failures, retries, splits with their reason, decisions and
approvals (with who settled them) and memory warnings. Read it with
`orca-planner plan events ID`.

To remove a plan you no longer need, run `orca-planner plan delete ID` to see what would go (it exits
2 and changes nothing), then `orca-planner plan delete ID --yes`. It deletes the plan, its log,
its evidence, and the pins and run records that name it, so the workflow version it used can be
deleted again. A plan with unfinished work needs `--force`; a plan that belongs to a program cannot
be deleted.

Without `--workflow` a plan starts empty for manual decomposition with `task put` or
`diagram compile`.

Plans survive process exits. By default they are plain files under `.orca-planner/plans/`
in the working directory, one `plan.json` per plan. The file leaves out every field that holds its default
value (an empty list, `null`, an empty object) and reading fills it back, so older files
with all fields still load and shrink on their next save. Choose the storage backend and its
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

Run `orca-planner skills install --yes` once so agents find the tool: it hands the packaged
`orca-planner` skill stub to [`npx skills add`](https://skills.sh) (needs Node.js), which asks
which agents get it. `skills status` reports whether it matches the installed version. Run
`orca-planner skills get orca-planner` for the agent guide packaged with the installed version,
and `orca-planner skills get orca-planner --reference NAME` for one command area in depth
(`skills list` names them). The guides live in [`skill_guides/`](skill_guides/) and ship in the wheel.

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

Project steps live in `.orca-planner/steps/<id>@<version>.yaml` and user steps in
`~/.orca-planner/steps/` (or `$ORCA_PLANNER_HOME`). A version that a workflow or plan pins
is never changed: editing it writes the next version. To check required skills and agents,
configure a probe that prints `{"skills": [...], "agents": [...]}`:

```toml
# .orca-planner/config.toml
[capabilities]
probe = "my-capabilities --json"
```

With a probe, `instructions` names what a ready task is missing (`missing_skills`,
`missing_agents`), and `task claim` and `orca dispatch` refuse the task with
`missing_requirements` unless `--allow-missing` is given. There is no built-in probe: without
one, or when it fails, nothing is checked, and only the brief tells the executor to stop.

## Reusable workflows

A workflow is a Mermaid decision diagram whose nodes pin step versions. Steps and workflows
live in a layered workflow store: the project's `.orca-planner/` wins over your user workflow store
`~/.orca-planner/` (`--user`), which every project shares. Create, edit and delete them with
`step create|edit|delete` and `workflow create|edit|delete`; a version a plan pins is never
changed, and deleting one is refused unless you pass `--force`. The example
`feature-tdd` workflow runs intake, specification, test design and planning, then writes
tests and the implementation in parallel against a frozen contract, integrates, verifies,
asks for approval, writes docs and the conclusion, and delivers through a merge request or
a direct merge depending on its `merge_request` parameter.

```sh
uv run orca-planner workflow list
uv run orca-planner workflow show feature-tdd --mermaid
uv run orca-planner workflow validate my-workflow.yaml
uv run orca-planner workflow create my-workflow --from my-workflow.yaml --user --yes
uv run orca-planner workflow delete my-workflow --user --yes
```

```yaml
id: review
description: Implement, verify and deliver.
params:
  merge_request: {type: bool, default: true}
diagram: |
  flowchart TD
    impl[Implement] --> verify[Verify]
    verify --> deliver{Delivery}
    deliver -->|mr| mr[Open MR]
    deliver -->|direct| merge[Merge]
nodes:
  impl: {uses: implement@1}
  verify: {uses: verify@1, with: {runner: make test}}
  deliver: {uses: delivery-choice@1, resolve: mr if params.merge_request else direct}
  mr: {uses: merge-request@1}
  merge: {uses: merge@1}
```

Shapes give the node kind: `[task]`, `{decision}` and `((approval))`. New and edited
workflows are drafts; a tested or pinned version is never changed in place.

- Sub-workflows: a node `build[[Build]]` with `uses: workflow:feature-tdd@1` runs a whole
  workflow inside a larger one, inside one plan; its tasks are named by path
  (`build.specify`) and `workflow show` / `plan show --expand build` draw them. See
  [`examples/jira-workflow/`](examples/jira-workflow/).

## Import a workflow from an image

`orca-planner import` turns a picture of a workflow diagram (PNG, JPEG, WEBP, GIF or SVG) into
a draft workflow in your user workflow store. It reads the nodes, their labels and the edges with
their branch labels. Each node gets a placeholder step with an empty prompt for you to fill in.

```sh
uv run orca-planner import --path tests/fixtures/images/linear.svg --dry-run   # print it, save nothing
uv run orca-planner import --path tests/fixtures/images/linear.svg --id linear --yes
uv run orca-planner workflow show linear   # Warning: 3 step(s) have no prompt yet: a, b, c
```

Shapes give the node kind: a rectangle is a task, a diamond a decision, a circle an approval.
Start and end ovals are dropped. A shape it does not recognise becomes a task with an
`unknown_shape` warning. The format comes from the file content, not the extension. Fix a
preview before saving by editing the Mermaid that `--dry-run` prints and passing it with
`--diagram FILE` in place of `--path`.

A plan cannot run empty prompts: `plan create` refuses the workflow with `incomplete_step`
until every step is filled. Fill one with `step edit STEP_ID --from FILE --user --yes` (that
writes `STEP_ID@2`, since the workflow pins version 1), then pin the new version with
`workflow edit`. See [`docs/import-from-image.md`](docs/import-from-image.md) for the whole
walk-through, the error codes and how the feature is tested.

An SVG with drawn shapes and text is read locally, without a model. Any other image is read by
one of two readers:

- **Worker reader** (default inside an Orca workspace): one Orca worker opens the image, writes
  a Mermaid flowchart, and `import` feeds it to the `--diagram` path. It needs no API key. The
  image goes to the Orca worker's Claude session (your subscription), not to the API.
  `--model` picks the worker's model (else `[orca] model`, else `claude-sonnet-5-5`),
  `--placement child|current|top-level` where it runs (default `current`; an explicit
  `[orca] placement` is honoured), `--timeout SECONDS` how long to wait (default 300), and
  `--no-wait` prints a handle to collect later with `--result HANDLE`.
- **API reader** (explicit opt-in): set `reader = "api"` under `[vision]`, plus
  `ORCA_PLANNER_VISION_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`, and install the extra with
  `uv sync --locked --extra vision` (add `--extra svg-raster` to rasterise an SVG that has no
  shapes). Then the image is sent to the Anthropic API.

Outside Orca, with no `reader = "api"` and key, a raster image fails with `vision_unavailable`
and next steps naming both options. Image never leaves the machine except to the configured model provider. That is the Orca worker's Claude session, or the API when the API reader is configured. The image itself is not stored.

## Programs: plans linked by outputs

A program runs several plans from one coordinator loop. Its file is a Mermaid diagram of
plans; an edge names the output one plan hands to the next, so a consumer starts as soon as
the producing task completes, not when the whole producer plan does.

```yaml
id: svc
hitl: false
diagram: |
  flowchart TD
    api[API]
    backend[Backend]
    api -->|contract| backend
plans:
  api: {request: requests/api.md, workflow: producer@1}
  backend: {request: requests/backend.md, workflow: consumer@1}
```

```sh
uv run orca-planner program compile svc.yaml --yes
uv run orca-planner instructions --program svc
uv run orca-planner program show svc
```

A program can also start empty and grow, one plan per request, when an Orca workspace
coordinates it. `program bind` records that workspace, so `orca start --program` opens no second one:

```sh
uv run orca-planner program create svc --no-hitl --yes
uv run orca-planner program add svc api requests/api.md --workflow producer@1 --yes
uv run orca-planner program add svc backend requests/backend.md --workflow consumer@1 \
  --takes api:contract --yes
uv run orca-planner program bind svc --workspace WORKTREE_ID --yes
```

`add` is refused on a compiled program (`program_sealed`).

Overlapping `writes` across plans run in program order, a failed producer blocks only what
depends on it, and the consumer's brief reads the producer's archived output. See
[docs/cheatsheet.md](docs/cheatsheet.md#program-plans-linked-by-outputs) and the design in
[docs/design/programs/](docs/design/programs/).

## Implementation plan

[PLAN.md](PLAN.md) tracks the milestones. The agreed design for reusable steps,
workflows and parallel plans is in [docs/design/orca-planner.md](docs/design/orca-planner.md)
and is built as milestones O1–O8.
