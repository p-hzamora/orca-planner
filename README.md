# orca-planner

orca-planner turns a detailed request into a plan of tasks built from reusable, versioned workflows and
step definitions, runs the steps in parallel wherever the data allows, and records every result,
decision and conclusion. The CLI never calls a model (the one exception is `import` reading a
raster image, below): agents and Orca workers do the work, and orca-planner keeps the state and the rules for advancing it. Its checks run on every
write, including after a handoff or context compaction.

See [docs/cheatsheet.md](docs/cheatsheet.md) for every command, flag and file format, with
diagrams, and [docs/walkthrough.md](docs/walkthrough.md) for one issue taken from request to
finished plan.

## Plans, tasks and steps

Three levels of work, from the glossary in [CONTEXT.md](CONTEXT.md):

- A **plan** is the objective: a map of tasks and the links between them. A single request is a plan
  with one task.
- A **task** is one requirement of a plan, built from a workflow, with its own evidence and conclusion.
- A **step** is the unit one worker runs, claimed and completed with an assignment ID.

A **step definition** (`steps/ID@V.yaml`) is the reusable template a workflow node uses to make a step.

## Start a plan

With Python 3.14 and uv installed, run the following from this checkout.

```sh
uv sync --locked
ORCA_PLANNER="uv run orca-planner" examples/feature-tdd/install.sh   # add the example workflow
echo 'Add CSV import in src/importer.py. An empty file imports zero rows.' > request.md

uv run orca-planner plan create csv-import request.md --workflow feature-tdd --no-hitl --yes
uv run orca-planner instructions csv-import
uv run orca-planner step brief csv-import intake
```

orca-planner ships no workflows: you write your own and keep them in your workflow store.
`install.sh` adds the `feature-tdd` example to `~/.orca-planner` with `step-definition create` and
`workflow create`; [examples/feature-tdd](examples/feature-tdd/README.md) shows how it is
decomposed. `plan create` with a request file is the one-task shortcut: it makes the plan `csv-import`
with one task of the same ID, builds the task from the workflow, pins its exact version (here
`feature-tdd@1`) and seals it. A plan of several tasks comes from `plan compile FILE` or from
`plan create ID` plus `task create TASK_ID REQUEST_FILE --plan ID`, below. Choosing `--hitl` or `--no-hitl` is required. With
`--hitl`, approvals wait for a person and decisions may stay open until run time. With
`--no-hitl`, an approval passes once the steps before it complete with evidence for every
declared output and done-when check, and every decision must be settled up front by the
workflow's `resolve` rule; otherwise creation is refused and lists the open decisions. Set
workflow parameters with `--param NAME=VALUE`, for example `--param merge_request=false`
to merge directly instead of opening a merge request. `step brief` prints the executor's
brief; each declared input is filled from the nearest earlier step that produced it.

## Run a plan in Orca

In Orca, one command hands a whole plan to a coordinator agent:

```sh
uv run orca-planner orca start csv-import --yes
```

`orca start PLAN_ID` always starts a plan. It creates one top-level Orca worktree named
`plan-<id>`, launches the coordinator agent in it with a fixed, versioned prompt
(`coordinator_prompt@2`), and saves a
receipt under `<store>/workspaces/`. Running it again returns the same receipt and never
launches a second coordinator. The coordinator gets the plan store and the project root as
absolute paths, so it reads the same plan from its own worktree, and loops: `instructions`,
dispatch every ready step, end its turn, record each `worker_done`, repeat. Workers open
inside its workspace as children, so a plan adds one entry to the Orca sidebar, not one per
step. Configure it under `[orca]` in `.orca-planner/config.toml`:

```toml
[orca]
repo = "id:REPO_ID"           # the coordinator workspace is top-level and needs a repo
model = "claude-sonnet-5-5"   # worker model, and the coordinator's unless overridden
placement = "child"           # where workers go: child (default) | current | top-level
coordinator_model = "claude-opus-5-5"  # orca start only; also coordinator_effort
```

The Orca agent is derived from the model id (`claude-*` is `claude`, `gpt-*` and `codex-*` are
`codex`); `orca dispatch --model` overrides `model` for one step, and the legacy `agent` and
`coordinator_agent` keys are refused with `invalid_settings`.

### Migrating from `agent` to `model`

`--agent` and `[orca] agent` are gone: pass a model id and orca-planner derives the agent. Old
inputs fail with a message that names the fix (output of `uv run orca-planner`):

```console
$ orca-planner orca dispatch TASK STEP A --run R --agent claude --yes
error [invalid_usage]: --agent was replaced by --model: pass --model MODEL (such as claude-sonnet-5-5); orca-planner derives the agent.
$ orca-planner orca dispatch TASK STEP A --run R --yes       # config.toml still has [orca] agent
error [invalid_settings]: [orca] agent in .orca-planner/config.toml was replaced by model: orca-planner now takes a model id and derives the agent.
$ orca-planner orca start PLAN --yes                         # config.toml still has coordinator_agent
error [invalid_settings]: [orca] coordinator_agent in .orca-planner/config.toml was removed: the coordinator's agent is derived from coordinator_model.
```

Rename `agent = "claude"` to `model = "claude-sonnet-5-5"`, and `coordinator_agent` to
`coordinator_model`. Step definitions and workflows that declare `worker: {agent: ...}` are rejected
(`invalid_step` / `invalid_workflow`); use `worker: {model: ...}`. Receipts saved by an earlier
`orca start` still load.

`orca dispatch --placement` overrides `placement` for one step; only `top-level` needs
`--repo`. A `child` takes `--repo` too when the step works in another repository than the
coordinator: the worker still nests under the coordinator's workspace. Pass `--project PATH` (or `ORCA_PLANNER_PROJECT`) to use a project's config from
another directory. [docs/design/plan-workspace/guide.md](docs/design/plan-workspace/guide.md)
covers the errors, recovery, code layout and tests.

Steps run in parallel unless a real constraint orders them: a prerequisite edge, or an
earlier step whose `writes` overlap theirs. `workflow validate` warns about edges between
steps that share no data and no write paths, and rejects a step definition whose inputs no earlier node
produces. A pending step can be divided into tracked child steps with `step split`; the
parent completes once all of its children do. Each child inherits the parent's inputs and
receives the outputs of the siblings it requires without explicit `bindings`
([docs/design/split-bindings/guide.md](docs/design/split-bindings/guide.md)).

Each finished task records a run against its workflow version. `workflow show` reports how
many runs started, finished and passed verify, and `workflow promote ID@VERSION` marks the
version `tested` only after such a run.
`workflow export ID --output FILE` writes the workflow and every step definition version it pins to a
bundle, and `workflow import FILE` adds them to another project. Identical versions are
skipped, and a version that exists with different content refuses the whole import.

Memory is pluggable and never required. The `plan` step's brief gets a "Prior
conclusions" section recalled for the request, and completing a `conclude` step stores the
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

When a step completes, every output that names a local file or directory is copied to
`.orca-planner/tasks/<id>/evidence/<step>/<assignment>/` and the task keeps the copy, so later
briefs still work after the worker's worktree is gone. Other outputs, such as URLs or branch
names, are kept as given. The brief tells executors to write outputs in their own worktree or a
temporary folder and to report each as an absolute path, or `branch@sha` for code, which later
briefs show as a commit. An output inside the plan store is refused (`output_in_plan_store`).
See [docs/design/brief-outputs/guide.md](docs/design/brief-outputs/guide.md).

Every change to a task is appended to its transition log: creation, sealing, claims,
dispatches, completions, failures, retries, splits with their reason, decisions and
approvals (with who settled them) and memory warnings. Read it with
`orca-planner task events ID`.

To remove a task you no longer need, run `orca-planner task delete ID` to see what would go (it exits
2 and changes nothing), then `orca-planner task delete ID --yes`. It deletes the task, its log,
its evidence, and the pins and run records that name it, so the workflow version it used can be
deleted again. A task with unfinished work needs `--force`; a task that belongs to a plan cannot
be deleted (`task_in_plan`): delete the plan with `orca-planner plan delete PLAN_ID`.

Every task belongs to one plan, and `task show --json` and `task list --json` carry its `plan_id`.
`orca-planner plan list` lists the plans (`plan_id`, `open`, `hitl`, task and finished counts).
`orca-planner plan delete PLAN_ID` is a dry run that exits 2 (`confirmation_required`); with `--yes`
it removes the plan, its tasks, evidence, links, pins, run records and workspace receipt. Unfinished
or finished work, and a plan bound to a workspace, need `--force`; a claimed step is always refused.
`orca-planner task edit TASK_ID [--request FILE] [--workflow W[@V]] [--param NAME=VALUE] --yes`
changes a task in place until its first claim, evidence or decision (`task_started` after that,
`plan_sealed` for a plan compiled from a file). See [docs/cli-changes.md](docs/cli-changes.md).

Without `--workflow` a task starts empty for manual decomposition with `step put` or
`diagram compile`. Task transition logs and evidence are keyed by the task ID, which is unique across
the store.

Tasks survive process exits. By default they are plain files under `.orca-planner/tasks/`
in the working directory, one `task.json` per task. The file leaves out every field that holds its default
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
`orca-planner --store /path/to/.orca-planner task show csv-import`. Place global options
before the command. Each command accepts `--json`.

Writes require `--yes`. Identical retries return `outcome: unchanged`,
including when the task has advanced since creation. Conflicting inputs leave the
saved work intact. Version 0.3 renamed the tool from Plot and does not read Plot
databases. Plan commands live under `orca-planner plan`, task commands under `orca-planner task` and step commands
under `orca-planner step`. Exit codes are 0 for success, 1 for workflow or storage failures,
2 for usage or unreadable input, and 130 for interruption.

Run `orca-planner skills install --yes` once so agents find the tool: it hands the packaged
`orca-planner` skill stub to [`npx skills add`](https://skills.sh) (needs Node.js), which asks
which agents get it. `skills status` reports whether it matches the installed version. Run
`orca-planner skills get orca-planner` for the agent guide packaged with the installed version,
and `orca-planner skills get orca-planner --reference NAME` for one command area in depth
(`skills list` names them). The guides live in [`skill_guides/`](skill_guides/) and ship in the wheel.

## Reusable step definitions

Step definitions are reusable units of work: a fixed prompt that names the tools to use, the
artifacts the step definition consumes and produces, the paths it may change and how to tell it is
done. Fifteen starter step definitions ship with the package.

```sh
uv run orca-planner step-definition list
uv run orca-planner step-definition show write-tests
uv run orca-planner step-definition brief write-tests --request request.md
uv run orca-planner step-definition create lint --from lint.yaml --yes
uv run orca-planner step-definition edit lint --yes        # opens $EDITOR
```

Project step definitions live in `.orca-planner/steps/<id>@<version>.yaml` and user step definitions in
`~/.orca-planner/steps/` (or `$ORCA_PLANNER_HOME`). A version that a workflow or task pins
is never changed: editing it writes the next version. To check required skills and agents,
configure a probe that prints `{"skills": [...], "agents": [...]}`:

```toml
# .orca-planner/config.toml
[capabilities]
probe = "my-capabilities --json"
```

With a probe, `instructions` names what a ready step is missing (`missing_skills`,
`missing_agents`), and `step claim` and `orca dispatch` refuse the step with
`missing_requirements` unless `--allow-missing` is given. There is no built-in probe: without
one, or when it fails, nothing is checked, and only the brief tells the executor to stop.

## Reusable workflows

A workflow is a Mermaid decision diagram whose nodes pin step definition versions. Step definitions and workflows
live in a layered workflow store: the project's `.orca-planner/` wins over your user workflow store
`~/.orca-planner/` (`--user`), which every project shares. Create, edit and delete them with
`step-definition create|edit|delete` and `workflow create|edit|delete`; a version a task pins is never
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

Shapes give the node kind: `[step]`, `{decision}` and `((approval))`. New and edited
workflows are drafts; a tested or pinned version is never changed in place.

- Sub-workflows: a node `build[[Build]]` with `uses: workflow:feature-tdd@1` runs a whole
  workflow inside a larger one, inside one task; its steps are named by path
  (`build.specify`) and `workflow show` / `task show --expand build` draw them. See
  [`examples/jira-workflow/`](examples/jira-workflow/).

## Import a workflow from an image

`orca-planner import` turns a picture of a workflow diagram (PNG, JPEG, WEBP, GIF or SVG) into
a draft workflow in your user workflow store. It reads the nodes, their labels and the edges with
their branch labels. Each node gets a placeholder step definition with an empty prompt for you to fill in.

```sh
uv run orca-planner import --path tests/fixtures/images/linear.svg --dry-run   # print it, save nothing
uv run orca-planner import --path tests/fixtures/images/linear.svg --id linear --yes
uv run orca-planner workflow show linear   # Warning: 3 step(s) have no prompt yet: a, b, c
```

Shapes give the node kind: a rectangle is a step, a diamond a decision, a circle an approval.
Start and end ovals are dropped. A shape it does not recognise becomes a step with an
`unknown_shape` warning. The format comes from the file content, not the extension. Fix a
preview before saving by editing the Mermaid that `--dry-run` prints and passing it with
`--diagram FILE` in place of `--path`.

A task cannot run empty prompts: `plan create` refuses the workflow with `incomplete_step_definition`
until every step definition is filled. Fill one with `step-definition edit STEP_ID --from FILE --user --yes` (that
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
and next step definitions naming both options. Image never leaves the machine except to the configured model provider. That is the Orca worker's Claude session, or the API when the API reader is configured. The image itself is not stored.

## Plans: tasks linked by outputs

A plan runs several tasks from one coordinator loop. Its file lists the tasks and the `links:`
between them; a link names the outputs one task hands to the next and a `mode`. Relations are
written once, in `links:`: orca-planner generates the Mermaid diagram from them
(`plan show svc --mermaid`).

```yaml
id: svc
hitl: false
tasks:
  api: {request: requests/api.md, workflow: producer@1}
  backend: {request: requests/backend.md, workflow: consumer@1}
links:
  - from: api
    to: backend
    outputs: [contract]
    mode: after-output     # or after-task; after-output is the default
    metadata: {}           # free; kept as written
```

With `after-output` a consumer step starts as soon as the producing step has completed the named
output. With `after-task` every step of the consumer waits until the whole producer task is finished.

```sh
uv run orca-planner plan compile svc.yaml --yes
uv run orca-planner instructions svc
uv run orca-planner plan show svc
```

A plan can also start empty and grow, one task per request, when an Orca workspace
coordinates it. `plan bind` records that workspace, so `orca start` opens no second one:

```sh
uv run orca-planner plan create svc --no-hitl --yes
uv run orca-planner task create api requests/api.md --plan svc --workflow producer@1 --yes
uv run orca-planner task create backend requests/backend.md --plan svc --workflow consumer@1 \
  --takes api:contract --yes
uv run orca-planner plan bind svc --workspace WORKTREE_ID --yes
```

`task create` is refused on a compiled plan (`plan_sealed`).

Overlapping `writes` across tasks run in plan order, a failed producer blocks only what
depends on it, and the consumer's brief reads the producer's archived output. See
[docs/cheatsheet.md](docs/cheatsheet.md#plan-tasks-linked-by-outputs) and the design in
[docs/design/plans/](docs/design/plans/).

## Implementation plan

[PLAN.md](PLAN.md) tracks the milestones. The agreed design for reusable step definitions,
workflows and parallel tasks is in [docs/design/orca-planner.md](docs/design/orca-planner.md)
and is built as milestones O1–O8.

## Old name, new name

The rename moved every level of work one name down. Old stores are test data: there is no migration
command and no legacy fallback, and every old command name fails with an error that names its
replacement. [docs/rename-map.md](docs/rename-map.md) lists every old and new command, flag, JSON
key, store path, workspace name and file-format key, one row each.

| Old name | New name | Meaning of the new name |
| --- | --- | --- |
| `program` | `plan` | the objective: a map of tasks and the links between them |
| `plan` | `task` | one requirement built from a workflow, with its own evidence and conclusion |
| `task` | `step` | the unit one worker runs (claim, complete, assignment IDs) |
| `step` (template) | `step definition` | the reusable `steps/ID@V.yaml` template |
| `diagram:` in a plan file | `links:` | one entry per relation: `from`, `to`, `outputs`, `mode`, `metadata` |
| `program compile`, `program show` | `plan compile`, `plan show` | |
| `plan list`, `plan events`, `plan delete`, `plan seal` | `task list`, `task events`, `task delete`, `task seal` | |
| `task claim`, `task complete`, `task brief` | `step claim`, `step complete`, `step brief` | |
| `step create`, `step edit`, `step show` | `step-definition create`, `step-definition edit`, `step-definition show` | |
| `orca start --program ID` | `orca start PLAN_ID` | workspace `plan-<id>` |
