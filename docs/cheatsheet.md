# orca-planner cheatsheet

Every command, flag and file format in this release, with diagrams of how the pieces fit.
Run `orca-planner COMMAND --help` for the same flags from the installed build. For a complete
run from request to finished plan, see [walkthrough.md](walkthrough.md).

## How it fits together

```mermaid
flowchart LR
  subgraph Store["Workflow store (YAML files, versioned)"]
    direction TB
    S["Steps<br/>steps/ID@V.yaml<br/>prompt, inputs, outputs,<br/>writes, requires, done_when"]
    W["Workflows<br/>workflows/ID@V.yaml<br/>Mermaid diagram,<br/>node uses STEP@V"]
    S -->|pinned by| W
  end

  R["request.md<br/>(detailed request)"]
  W -->|"plan create --workflow ID[@V]<br/>--hitl | --no-hitl  --param k=v"| P
  R --> P
  H["harness.yaml<br/>(manual diagram)"] -->|diagram compile| P
  T["task.json"] -->|"task put + plan seal"| P

  subgraph Plan["Plan (.orca-planner/plans/ID/)"]
    direction TB
    P["plan.json<br/>tasks + gates, policy, pin"]
    E["events.jsonl<br/>transition log"]
    V["evidence/<br/>archived outputs"]
  end

  P -->|instructions| C{{"Coordinator<br/>(you or an agent)"}}
  C -->|"orca dispatch"| O["Orca worker<br/>new worktree"]
  C -->|"task claim"| X["Any executor"]
  O -->|"worker_done"| C
  X --> C
  C -->|"task complete / fail / retry<br/>decision resolve"| P
  P -->|"finished run"| ST["runs/WF@V/<br/>run statistics"]
  ST -->|"workflow promote"| W
  P -->|"conclude step"| M[("Memory<br/>file | none | command")]
  M -->|"prior conclusions<br/>in the plan step brief"| P
```

## The coordinator loop

```mermaid
flowchart TD
  A["orca-planner instructions PLAN --json"] --> B{step kind}
  B -->|dispatch| D["orca-planner orca dispatch PLAN TASK ASSIGNMENT<br/>--run RUN --repo REPO --model MODEL --yes"]
  B -->|wait| W["Wait for Orca to wake you<br/>(orca reconcile after a restart)"]
  B -->|retry| RT["orca-planner task retry PLAN TASK ASSIGNMENT --yes"]
  B -->|decide| DE["orca-planner decision resolve PLAN NODE BRANCH --yes"]
  B -->|approve| AP["Ask the user, then<br/>decision resolve PLAN NODE approved --yes"]
  B -->|done| F["Plan reached review"]
  D --> R["Worker reports"]
  W --> R
  R -->|success| CO["orca-planner task complete PLAN TASK ASSIGNMENT evidence.json --yes"]
  R -->|failure| FA["orca-planner task fail PLAN TASK ASSIGNMENT REASON --yes"]
  CO --> A
  FA --> A
  RT --> A
  DE --> A
  AP --> A
```

## Task lifecycle

```mermaid
stateDiagram-v2
  [*] --> pending: put / compile / plan create
  pending --> claimed: task claim / orca dispatch
  claimed --> completed: task complete (every output and check)
  claimed --> failed: task fail
  failed --> pending: task retry (new generation, new assignment)
  pending --> split: task split
  split --> completed: every child completed
  pending --> skipped: a decision chose another branch
  completed --> [*]
  skipped --> [*]
```

A task is **ready** when it is pending, not skipped, not split, and nothing blocks it.
It waits only on:

1. unfinished prerequisites (`requires`, including a decision or an approval);
2. an earlier task, in dependency order, whose `writes` overlap its own.

A gate (decision or approval) counts as passed only after it is resolved and everything
before it is done.

## Human in the loop

| Node | `--hitl` | `--no-hitl` |
| --- | --- | --- |
| approval `((Name))` | waits for `decision resolve PLAN NODE approved` | passes on its own once every task before it completes; `decision resolve` is refused |
| decision `{Name}` | a `resolve` rule settles it at creation, a person runs `decision resolve`, or with `by: agent` an agent reads `decision brief` and resolves with `--reason` | needs a `resolve` rule or `by: agent`; otherwise `plan create` fails with `error.metadata.decisions` |

The flag is required: leaving it out exits with code 2.

## Example workflow: `feature-tdd@1`

Nothing is built in. Add this example to your user workflow store with
`examples/feature-tdd/install.sh`; [its README](../examples/feature-tdd/README.md) shows
how it is decomposed into steps.

```mermaid
flowchart TD
  intake["Intake<br/>intake@1"] --> specify["Specify<br/>specify@1"]
  specify --> design["Design tests<br/>test-design@1"]
  design --> plan["Plan<br/>plan@1"]
  plan --> contract["Contract<br/>contract@1"]
  contract --> tests["Write tests<br/>write-tests@1"]
  contract --> impl["Implement<br/>implement@1"]
  tests --> integrate["Integrate<br/>integrate@1"]
  impl --> integrate
  integrate --> verify["Verify<br/>verify@1"]
  verify --> approve(("Approve<br/>approve@1"))
  approve --> docs["Write docs<br/>write-docs@1"]
  approve --> conclude["Conclude<br/>conclude@1"]
  docs --> deliver{"Delivery<br/>delivery-choice@1"}
  conclude --> deliver
  deliver -->|mr| mr["Open merge request<br/>merge-request@1"]
  deliver -->|direct| merge["Merge<br/>merge@1"]
```

Parameter: `merge_request` (bool, default `true`). The rule
`mr if params.merge_request else direct` settles `deliver`; pass
`--param merge_request=false` to merge directly. `tests` and `impl` run in parallel, and
so do `docs` and `conclude`.

## Global options

Put these **before** the command: `orca-planner --backend sqlite plan show csv`.

| Option | Meaning |
| --- | --- |
| `--store PATH` | Plan store: a directory (file backend) or a database file (sqlite). |
| `--backend file\|sqlite` | Storage backend. Default `file`. |
| `--env-file PATH` | Settings file (`KEY=VALUE`) for this run. Env: `ORCA_PLANNER_ENV_FILE`. |
| `--project PATH` | Project root holding `.orca-planner/config.toml` and the project workflow layer. Default: the current directory. Env: `ORCA_PLANNER_PROJECT`. |
| `--json` | One JSON envelope: `{"ok": true, "result": ...}` or `{"ok": false, "error": ...}`. Also accepted after the command. |
| `--version` | Print the version. |
| `--install-completion`, `--show-completion` | Shell completion. |

Every command that writes needs `--yes` (`-y`). Without it, nothing is written and the
command fails with `confirmation_required` (exit 2). Repeating a write with the same input
reports `unchanged`.

Where settings come from (first match wins):

| Setting | Option | Environment | Settings file | `.orca-planner/config.toml` | Default |
| --- | --- | --- | --- | --- | --- |
| backend | `--backend` | `ORCA_PLANNER_BACKEND` | `ORCA_PLANNER_BACKEND` | `[storage] backend` | `file` |
| store | `--store` | `ORCA_PLANNER_STORE` | `ORCA_PLANNER_STORE` | `[storage] path` (only for that backend) | `.orca-planner` or `.orca-planner/plans.sqlite3` |
| user workflow store | — | `ORCA_PLANNER_HOME` | — | — | `~/.orca-planner` |
| vision reader (`import`) | — | — | — | `[vision] reader` | unset: worker inside Orca (`worker` \| `api`) |
| vision provider (`import`, API reader) | — | `ORCA_PLANNER_VISION_PROVIDER` | `ORCA_PLANNER_VISION_PROVIDER` | `[vision] provider` | unset (`anthropic` is the only value) |
| vision model (`import`) | — | `ORCA_PLANNER_VISION_MODEL` | `ORCA_PLANNER_VISION_MODEL` | `[vision] model` | `claude-sonnet-5-5` |
| vision API key (`import`) | — | `ANTHROPIC_API_KEY` | `ANTHROPIC_API_KEY` | — (never in config) | — |

## Commands

### `plan`: create and inspect plans

| Command | Arguments | Flags | What it does |
| --- | --- | --- | --- |
| `plan create` | `PLAN_ID REQUEST_FILE` | `--hitl`/`--no-hitl` (required), `--workflow ID[@V]`, `--param NAME=VALUE` (repeatable), `--yes` | Saves the request. With `--workflow` it builds the tasks and gates, pins the version, settles rule-based decisions and seals. Without it the plan starts empty. |
| `plan list` | — | — | Every plan by ID: workflow, next step, progress, ready tasks and the gates waiting for a person. |
| `plan show` | `PLAN_ID` | `--mermaid`, `--expand PATH\|all` (repeatable) | Policy, workflow, parameters, ready tasks, the task tree (split children indented), gates and warnings. With sub-workflows also `pins`, `instances` and a Mermaid diagram with task statuses: sub-workflows collapsed, or drawn as subgraphs with `--expand`. |
| `plan events` | `PLAN_ID` | — | Transition log, oldest first. |
| `plan seal` | `PLAN_ID` | `--yes` | Manual plans only: checks prerequisites, cycles, step inputs and open decisions, then freezes the graph. |
| `plan delete` | `PLAN_ID` | `--force`, `--yes` | Removes the plan, its event log, its archived evidence, and the pin and run records that name it (project store and user store). Without `--yes` it lists what it would remove (evidence files, pins, runs) and exits 2 with `confirmation_required`; nothing changes. A plan with unfinished work is refused (`plan_unfinished`) unless `--force`. A plan in a program is always refused (`plan_in_program`, names the program). An unknown ID is `unknown_plan`. The result counts what this call removed. `--force` here is about unfinished work; `workflow delete --force` drops the pins of a version. |

Plan IDs: lowercase `[a-z0-9][a-z0-9._-]{0,63}`.

### `instructions`: what to do next

| Command | Arguments | What it does |
| --- | --- | --- |
| `instructions` | `PLAN_ID` | The coordinator playbook: dispatch, wait, retry, decide, approve or done steps, each with exact commands, plus what is blocked and why. The output is byte-identical for the same state and machine. Dispatch steps carry `missing_skills` and `missing_agents`. |
| `instructions` | `--program PROGRAM_ID` | The same playbook for every plan of a program at once. Each step and blocked entry names its `plan`; blockers are `plan:task`. Give exactly one of `PLAN_ID` or `--program` (else `invalid_usage`, exit 2). |

### `program`: plans linked by outputs

| Command | Arguments | Flags | What it does |
| --- | --- | --- | --- |
| `program compile` | `FILE` | `--yes` | Checks the whole program file, creates every plan with the file's `hitl`, records the links. Nothing is created when any check fails (`invalid_program`, every problem in `metadata.errors`). Same file again: `unchanged`; a different file with the same ID: `program_exists`. |
| `program create` | `PROGRAM_ID` | `--hitl`/`--no-hitl` (required), `--yes` | Creates an open program with no plans (`open: true`). Same setting again: `unchanged`; another setting, or a compiled program: `program_exists`. |
| `program add` | `PROGRAM_ID PLAN_ID REQUEST_FILE` | `--workflow W[@V]`, `--param NAME=VALUE`, `--takes FROM_PLAN:OUTPUT`, `--yes` | Creates the plan with the program's `hitl`, adds it and records the links, with `compile`'s checks (`invalid_program`, nothing changes). Same call again: `unchanged`; another plan with that ID: `plan_exists`; a compiled program: `program_sealed`. No `--workflow`: manual decomposition, no `--takes`. |
| `program bind` | `PROGRAM_ID` | `--workspace WORKTREE_ID, REPO_ID::ABSOLUTE_PATH or ABSOLUTE_PATH`, `--yes` | Saves the receipt `orca start --program` writes (`launched: false`, `template: bound`, null `agent`/`repo`); `orca start --program` then returns it and opens nothing. Same workspace again: the receipt; another: `program_bound`; a workspace already bound to another program: `workspace_bound` (`metadata` {workspace, program}). |
| `program show` | `PROGRAM_ID` | | Order, links, `ready` and `blocked` as `plan:task`, and each plan's tasks with qualified blockers. |

A consumer task waits only for the task that produces the output it imports, not for the
whole producer plan. Tasks of different plans whose `writes` overlap run in program order.
A failed producer blocks its consumers and write-ordered successors; unrelated plans keep
running. `claim` enforces all of this; `plan show`, `instructions PLAN` and `task brief` are
plan-local, so drive a program with `instructions --program` and `program show`.

### `task`: run work

| Command | Arguments | Flags | What it does |
| --- | --- | --- | --- |
| `task put` | `PLAN_ID FILE` | `--yes` | Adds or replaces a task in an unsealed plan (task JSON below). |
| `task split` | `PLAN_ID TASK_ID FILE` | `--reason TEXT` (required), `--yes` | Splits a pending task into the children listed in FILE (a JSON list). The children together must cover the parent's outputs and checks and stay inside its `writes`. Each child inherits the parent's `bindings` and resolves its other inputs from the tasks it requires (see [split bindings](design/split-bindings/guide.md)); an input nobody provides refuses the split. The same file again is `unchanged`. |
| `task brief` | `PLAN_ID TASK_ID` | — | The executor brief. The brief is the full message an executor receives, not a summary: the step's instructions plus the plan's request, inputs, parameters and checks. Text mode prints the Markdown; `--json` adds `inputs`, `upstream_outputs`, `prior_conclusions`, `warnings` and `upstream_commits` (upstream outputs given as `branch@sha`, as `{task: {output: {branch, commit}}}`). A brief with outputs tells the executor to write them in its own worktree or a temporary folder, never under the plan store, to treat inputs as read-only, and to report each output as an absolute path or `branch@sha`. A `branch@sha` upstream output is shown as `branch@sha (commit SHA on branch BRANCH)`. |
| `task claim` | `PLAN_ID TASK_ID ASSIGNMENT` | `--worker NAME` (required), `--allow-missing`, `--yes` | Claims a ready task. Refused with `missing_requirements` when a required skill or agent is not installed, unless `--allow-missing`. Exactly one of two racing claims wins. Use a new assignment ID for every attempt. |
| `task complete` | `PLAN_ID TASK_ID ASSIGNMENT [FILE]` | `--output NAME=VALUE`, `--check N=NOTE`, `--gui N=NOTE`, `--yes` | Settles the attempt with evidence, from a JSON file, options, or both (options win). `N` is the check's number in the brief. Refused unless every declared output, done-when check and GUI check is present. An output that is an existing path under the plan store's `plans/` is refused with `output_in_plan_store`; nothing is archived and the task stays claimed. |
| `task fail` | `PLAN_ID TASK_ID ASSIGNMENT REASON` | `--yes` | Records a failed attempt; dependents stay blocked. |
| `task retry` | `PLAN_ID TASK_ID ASSIGNMENT` | `--yes` | Releases a failed attempt; claim again with a new assignment ID. |

### `decision`: gates

| Command | Arguments | Flags | What it does |
| --- | --- | --- | --- |
| `decision resolve` | `PLAN_ID NODE BRANCH` | `--reason TEXT`, `--yes` | Chooses a decision branch (the other branch is skipped) or records `approved`. Refused while the gate's prerequisites are unfinished. `--reason` is required for `by: agent` decisions. |
| `decision brief` | `PLAN_ID NODE` | — | The brief for an agent making a decision: fixed decision frame, branches and where they lead, the step prompt, the request and upstream outputs. |

### `diagram`: manual plans from a harness

| Command | Arguments | Flags | What it does |
| --- | --- | --- | --- |
| `diagram validate` | `FILE` | — | Reports every structural error (with line numbers); writes nothing. |
| `diagram compile` | `PLAN_ID FILE` | `--yes` | Creates the tasks, prerequisites, decisions and approvals from the harness, then seals. |

### `orca`: Orca workers

| Command | Arguments | Flags | What it does |
| --- | --- | --- | --- |
| `orca start` | `[PLAN_ID]` | `--program PROGRAM_ID` (instead of `PLAN_ID`), `--yes` | Creates one top-level Orca worktree named `plan-<id>` (or `program-<id>`), launches the coordinator agent in it with the `coordinator_prompt@1` prompt (absolute store and project paths, the dispatch loop), and saves a receipt under `<store>/workspaces/`. Repeating it returns the same receipt and launches nothing. Needs `[orca] repo`. A member plan of a started program, or a program whose member plan has a workspace, is refused (`workflow_gate`). |
| `orca dispatch` | `PLAN_ID TASK_ID ASSIGNMENT` | `--run RUN_ID`, `--placement child\|current\|top-level` (default `[orca] placement`, else `child`), `--repo SELECTOR` (only for `top-level`; optional when `[orca] repo` is set), `--model MODEL` (optional when the node, the step or `[orca]` names a model; the Orca agent is derived from its prefix), `--effort LEVEL`, `--base REF` (not for `current`), `--allow-missing`, `--yes` | Claims the task (same `missing_requirements` refusal as `task claim`; no worker starts), saves the dispatch intent, starts one Orca worker with the brief (a child worktree of the coordinator's workspace by default), and saves the receipt. Repeating it starts no second worker. An assignment reserved before placement existed needs `--placement top-level` to retry. |
| `orca reconcile` | `PLAN_ID TASK_ID ASSIGNMENT` | `--yes` | Finds a worker whose receipt was lost and attaches it without starting another. |

"Tackle plan X" means `orca start X --yes`, then stop: the coordinator it launches runs the
plan. The coordinator workspace is always top-level; workers nest inside it as children.

The Orca executable is `ORCA_CLI_COMMAND` if set, otherwise `orca-dev` in an Orca dev
checkout, `orca-ide` on Linux, `orca` elsewhere. Create a Run first with
`orca-dev orchestration run-create --objective "..." --environment local --json`.

### `step`: reusable steps

| Command | Arguments | Flags | What it does |
| --- | --- | --- | --- |
| `step create` | `STEP_ID` | `--from FILE`, `--user`, `--yes` | Adds version 1 to the project workflow store (or the user store with `--user`). Without `--from` it opens `$EDITOR` on a skeleton. |
| `step edit` | `STEP_ID` | `--from FILE`, `--user`, `--yes` | Edits in place only when the version is in the same layer and nothing pins it; otherwise writes the next version. |
| `step delete` | `ID[@V]` | `--user`, `--yes` | Deletes one version, or every version in that layer. Refused with `in_use` while a workflow uses it, including a workflow saved in another project. |
| `step prune` | `[ID]` | `--user`, `--yes` | Deletes old versions that are not the latest and that no workflow uses, from one layer. Used versions are kept and listed. |
| `step latest` | `ID[@V]` | — | `is_latest`, the latest version, and `label`: `ID@latest` when the version is the newest, else `ID@V`. |
| `step show` | `ID[@V]` | — | The step, its layer, versions, who pins it, and missing skills or agents. |
| `step list` | — | — | The latest version of every step across the layers. |
| `step validate` | `FILE` | — | Checks a step file without saving it. |
| `step brief` | `ID[@V]` | `--request FILE`, `--input NAME=FILE` (repeatable), `--param NAME=VALUE` (repeatable), `--prior FILE` | Previews the brief a task running this step would get. |

### `workflow`: reusable workflows

| Command | Arguments | Flags | What it does |
| --- | --- | --- | --- |
| `workflow create` | `WORKFLOW_ID` | `--from FILE`, `--user`, `--yes` | Adds draft version 1. |
| `workflow edit` | `WORKFLOW_ID` | `--from FILE`, `--user`, `--yes` | A draft that is unpinned and in the same layer changes in place; a tested or pinned version gets a new draft version. |
| `workflow show` | `ID[@V]` | `--mermaid`, `--expand PATH\|all` (repeatable) | Nodes, decisions needing a person, missing tools, run statistics, warnings and the Mermaid diagram (just the diagram with `--mermaid`). Sub-workflows are drawn collapsed; `--expand` draws them as subgraphs. An unknown path: `invalid_usage`. |
| `workflow list` | — | `--status draft\|tested` | The latest version of every workflow. |
| `workflow validate` | `FILE` or `ID[@V]` | — | Checks it against the steps in the workflow store: pinned versions, shapes, parameters, `resolve` rules, and inputs nothing produces. Warns about edges that serialize tasks for no reason. |
| `workflow promote` | `ID@V` | `--yes` | Marks the version `tested`. Refused until a plan from it finished with its `verify` step completed, or while it uses a `draft` sub-workflow. |
| `workflow export` | `ID[@V]` | `--output/-o FILE` (required), `--yes` | Writes the workflow, every sub-workflow and every step version they pin to a bundle. |
| `workflow delete` | `ID[@V]` | `--user`, `--force`, `--yes` | Deletes one version, or every version in that layer. Refused with `in_use` while plans pin it; `--force` deletes anyway (plans keep their tasks) and drops its pins and runs. A version another workflow uses stays refused, even with `--force`. |
| `workflow import` | `FILE` | `--user`, `--yes` | Adds the bundle's new versions. All or nothing: a version that exists with different content is refused with `bundle_conflict`. |

### `import`: a workflow from an image

| Command | Flags | What it does |
| --- | --- | --- |
| `import` | `--path IMAGE` or `--diagram FILE`, `--id ID`, `--name NAME`, `--dry-run`, `--model`, `--placement`, `--timeout`, `--no-wait`, `--result HANDLE`, `--yes` | Reads a PNG, JPEG, WEBP, GIF or SVG diagram (format from the content) and saves a draft workflow `ID@1` in the **user** store, with one placeholder step `ID-NODE@1` per node: empty prompt, no `done_when`. Rectangle → task, diamond → decision (branch labels kept), circle → approval; start/end ovals are dropped; other shapes become tasks with an `unknown_shape` warning. `--dry-run` prints the Mermaid, nodes, edges and warnings and saves nothing (no `--yes` needed). `--diagram` saves an edited dry-run Mermaid instead of an image. Id defaults to the file name slugged. |

```sh
orca-planner import --path tests/fixtures/images/linear.svg --dry-run
orca-planner import --path tests/fixtures/images/linear.svg --id linear --yes
orca-planner step show linear-a --json        # "prompt": "", "gaps": ["prompt", "done_when"]
```

A parseable SVG is read locally. Any other image is read by the worker reader (default inside
Orca: one Orca worker on your subscription, model `--model` / `[orca] model` / `claude-sonnet-5-5`,
placement default `current`) or by the API reader (`[vision] reader = "api"` plus
`ANTHROPIC_API_KEY`; `uv sync --locked --extra vision`, and `--extra svg-raster` for SVGs with
no shapes). The image goes to the Orca worker's Claude session (subscription), not to the API,
unless the API reader is configured. Image never leaves the machine except to the configured model provider. Neither stores it. Outside Orca with no API reader:
`vision_unavailable`.
`workflow show` and `workflow validate` warn "N step(s) have no prompt yet", and `plan create`
refuses the workflow with `incomplete_step` until each step is filled (`step edit` writes
`@2`; repin it with `workflow edit`). Details: [import-from-image.md](import-from-image.md).

### `skills`: agent guides

| Command | Arguments | What it does |
| --- | --- | --- |
| `skills install` | — | Hands the `orca-planner` skill stub to `npx skills add --global`, which asks which agents get it (`--yes`; needs Node.js). With `--json` it asks nothing. Safe to re-run; run again after upgrading. |
| `skills status` | — | `current`, `stale` or `missing` for the installed stub. |
| `skills uninstall` | — | Removes the stub with `npx skills remove` (`--yes`). |
| `skills list` | — | Guides shipped with this release, with their references. |
| `skills get` | `NAME` `[--reference REF]` | Prints a guide, such as `orca-planner`, or one of its references (`plans`, `tasks`, `instructions`, `orca`, `programs`, `diagrams`, `steps`, `workflows`, `memory`, `store`). |

## File formats

### Step (`steps/ID@V.yaml`)

```yaml
id: verify                 # [a-z][a-z0-9-]*
version: 1
kind: task                 # task | decision | approval
profile: verify            # optional, tasks only: review | research | verify (adds a Role section)
description: Run every check on the integrated result.
inputs: [integration_branch, acceptance_criteria]   # outputs of earlier steps, or request
outputs: [verification_report]
writes: [src/**]           # paths or globs it may change (optional)
reads_forbidden: []        # optional
worker: {model: gpt-6-luna, effort: high}   # optional; a suggestion, both keys optional strings
requires:
  skills: [pytest]
  agents: [python-suite:ddd-auditor]
params:
  runner: {default: uv run pytest, description: Command that runs the tests.}
prompt: |                  # fixed text; no templating ({{ or {% is rejected)
  Run the full test suite with the runner parameter...
done_when:
  - every test passes
```

### Workflow (`workflows/ID@V.yaml`)

```yaml
id: review
description: Build, check and deliver.
params:
  merge_request: {type: bool, default: true}   # type bool | str
diagram: |
  flowchart TD
    build[Build] --> check[Check]
    check --> ok((Approve))
    ok --> deliver{Delivery}
    deliver -->|mr| mr[Open MR]
    deliver -->|direct| merge[Merge]
nodes:
  build:   {uses: implement@1}
  check:   {uses: verify@1, with: {runner: make test}}
  ok:      {uses: approve@1}
  deliver: {uses: delivery-choice@1, resolve: mr if params.merge_request else direct}
  mr:      {uses: merge-request@1}
  merge:   {uses: merge@1}
```

Shapes: `[task]`, `{decision}`, `((approval))`. Decision edges need `-->|label|`. An open
decision node may say `by: agent` (or `by: person`, the default) instead of `resolve`.
A node may also declare `worker: {model, effort}`; it replaces the step's `worker` wholesale. `instructions` puts the resolved `--model`/`--effort` in the dispatch command; `orca dispatch` flags win over node over step over `[orca]` in `config.toml`; with no model anywhere it fails with `invalid_usage` (`missing_worker_model`), and a model with no `claude-`, `gpt-` or `codex-` prefix with `unknown_worker_model`. A legacy `worker.agent` is rejected (`invalid_step` / `invalid_workflow`).
`when: {LABEL: meaning}` describes each branch for the decision brief. Approval edges may be
labelled `approved` / `rejected`. A labelled gate branch may loop back to an earlier node
(`-->|fail| impl`): taking it reruns that node and what follows, up to `max_loops` (default 3). The
`resolve` forms are `B if params.X else C` (bool), `B if params.X == 'v' else C` (str), and
a constant `B`.

### Sub-workflow node

```yaml
diagram: |
  flowchart TD
    intake[Read ticket] --> build[[Build]]
    build --> close[Close ticket]
nodes:
  intake: {uses: jira-intake@1}
  build:  {uses: workflow:feature-tdd@1, with: {merge_request: params.merge_request}}
  close:  {uses: jira-close@1}
```

`[[Label]]` and `uses: workflow:ID@V` go together; only `uses`, `with` and `outputs` are
allowed. `with:` takes literals or `params.X` (the outer param). A workflow's optional
top-level `inputs: [NAME]` and `outputs: [NAME]` are what it takes from and publishes to the
enclosing workflow; without `outputs:` it publishes nothing. `outputs: {INNER: OUTER}` on the
node renames a published output. Inputs resolve from the step's own workflow, then each enclosing
one, then the top. `plan create` expands the node: inner IDs get the path prefix
(`build.specify`, `build.approve`), so `decision resolve PLAN build.approve approved --yes`.
Example: [`examples/jira-workflow/`](../examples/jira-workflow/).

### Late-bound step node (role and variant)

```yaml
# steps/draft-legal@1.yaml (and draft-marketing@1.yaml with variant: marketing)
implements: draft-document
variant: legal
# workflows/wf@1.yaml
params:
  domain: {type: str, default: technical, values: [technical, legal, marketing]}
nodes:
  draft: {uses: 'role:draft-document', variant: params.domain}
```

A role is a slot in a workflow; a variant is the specialisation that fills it. The key is a
free label for whatever differs: a domain (`legal`), a lens (`security` for a `review` role),
a language (`typescript` for a `write-code` role), a market, a tool. Nothing in the tool
treats it as a programming language. A step may declare `implements: ROLE` and `variant: KEY`
(both or neither, task steps only, `[a-z][a-z0-9-]*`). Every variant of a role must have the same `inputs` and `outputs`:
`step create` and `step validate` refuse one that differs (`invalid_step`, naming the
difference). A node `uses: role:ROLE` with `variant:` (a literal, or `params.NAME` of a `str`
param; an optional `values: [..]` on the param lists the allowed keys) is checked by
`workflow validate` for every candidate variant. `plan create --param domain=legal` finds the
step (project layer before user layer), pins `draft-legal@N` and shows
`[role:draft-document variant:legal -> draft-legal@1]` on the task; creating the same plan
again is `unchanged`. A missing or ambiguous variant names the role and variant.
`workflow show` and `plan show --mermaid` label the node with role and variant. v1 covers
steps only (no sub-workflow roles).

### Program (`program compile`)

```yaml
version: 1              # optional; must be 1
id: svc
hitl: false             # required, for every plan of the program
diagram: |
  flowchart TD
    api[API]
    backend[Backend]
    frontend[Frontend]
    api -->|contract| backend
    api -->|contract, schema| frontend
plans:
  api:
    request: requests/api.md     # relative to the program file
    workflow: producer@1         # NAME or NAME@VERSION; stored workflows only
    params: {}                   # optional, string values
```

Each node is a plan (`[label]` shape; the node ID is the plan ID). An edge `a -->|out| b`
means plan `b` takes output `out` of plan `a`; list several outputs with commas. Every edge
names at least one output. Compile refuses a cycle between plans, an output the producer
does not declare, one declared by several tasks or by a task that may not run, an output no
consumer task takes, and, with `hitl: false`, any open decision.

### Harness (`diagram compile`)

```yaml
version: 1
diagram: |
  flowchart TD
    parser[Parser] --> import[Import]
    fixtures[Fixtures] --> import
tasks:
  parser:   {objective: ..., instructions: ..., inputs: [request], constraints: [], outputs: [parser], criteria: [imports cleanly]}
  fixtures: {objective: ..., instructions: ..., inputs: [request], constraints: [], outputs: [fixtures], criteria: [files exist]}
  import:   {objective: ..., instructions: ..., inputs: [parser, fixtures], constraints: [], outputs: [report], criteria: [counts match]}
```

### Task definition (`task put`, and each child in a `task split` list)

```json
{
  "id": "parser",
  "objective": "Write a CSV parser module.",
  "instructions": "Create src/importer/parser.py ...",
  "inputs": ["request"],
  "constraints": ["Standard library only"],
  "outputs": ["parser"],
  "criteria": ["the module imports without errors"],
  "requires": [],
  "writes": ["src/importer/parser.py"],
  "gui_checks": []
}
```

Optional fields: `step`, `params`, `reads_forbidden`, `skills`, `agents`, `bindings`
(`{"INPUT": {"task": "TASK", "output": "OUTPUT"}}`). A split child inherits `step`, `params`,
`skills`, `agents`, the parent's `bindings` and the parent's prerequisites, and `requires` may
name only siblings. Each input the child declares that is still unbound resolves to the nearest
task it requires that outputs it (prerequisites and required siblings, transitively through
siblings), so a child needs `bindings` only to override one.

### Evidence (`task complete`)

```json
{
  "outputs":  {"parser": "/abs/path/parser.py"},
  "criteria": {"the module imports without errors": "logs/import.txt"},
  "gui":      {}
}
```

Keys must match the task's `outputs`, `criteria` and `gui_checks` exactly; the refusal lists
`missing` and `unexpected` keys. Instead of a file, give `--output NAME=VALUE` and
`--check N=NOTE` (N numbers the brief's "Done when" list). Outputs that are
local files or directories are copied to `plans/ID/evidence/TASK/ASSIGNMENT/`, and the plan
keeps the copy. A single file lands at `ASSIGNMENT/<file name>`; a directory, or a second
file with the same name in that assignment, lands under `ASSIGNMENT/<output>/`. Plans archived
earlier keep their stored paths. An output inside the plan store (`plans/...`) is refused
(`output_in_plan_store`): move it into a worktree or a temporary folder and complete again.
Code is reported as `branch@sha` and kept as text; dependent briefs show it as a commit.

### Conclusion (handed back by the `conclude` step as `conclusion`)

```markdown
---
outcome: delivered        # delivered | abandoned | failed (plan and workflow are added)
---
## Decisions
## Gotchas
## Do differently
## Evidence
```

### Project config (`.orca-planner/config.toml`)

```toml
[storage]
backend = "file"                        # file | sqlite
path = ".orca-planner"                  # used only when backend matches

[capabilities]
probe = "my-probe --json"               # prints {"skills": [...], "agents": [...]}

[memory]
adapter = "command"                     # file (default) | none | command
recall = "noesis search --json {query}" # {query}, {limit}
remember = "noesis remember --file {path}"

[vision]                                # orca-planner import of a raster image
reader = "worker"                       # worker (Orca, subscription) | api; unset: worker inside Orca
provider = "anthropic"                  # API reader only
model = "claude-sonnet-5-5"

[orca]                                  # defaults for orca dispatch, instructions and orca start
placement = "child"                     # --placement: child (default) | current | top-level
repo = "id:REPO_ID"                     # --repo, for top-level workers and orca start
base = "main"                           # --base
model = "claude-sonnet-5-5"             # --model: flag > node worker > step worker > this
effort = "medium"                       # --effort, with that model
coordinator_model = "claude-opus-5-5"   # orca start only; default: model
coordinator_effort = "high"             # orca start only; default: effort
```

## Where things live

```text
.orca-planner/                   project (this directory)
  config.toml
  steps/ID@V.yaml                project workflow store (wins over the user store)
  workflows/ID@V.yaml
  plans/ID/plan.json             file backend
  plans/ID/events.jsonl
  plans/ID/evidence/...          archived outputs (both backends)
  programs/ID/program.json       programs (file backend; sqlite keeps them in plans.sqlite3)
  plans.sqlite3                  sqlite backend
  pins/WF@V/PLAN                 which plans pin a project workflow version
  runs/WF@V/PLAN.json            finished runs of those versions, for statistics and promotion
  memory/index.jsonl, PLAN.md    file memory
~/.orca-planner/                 user workflow store (ORCA_PLANNER_HOME), shared by every project
  steps/ID@V.yaml, workflows/ID@V.yaml   written with --user
  pins/, runs/                   pins and runs of user workflows, from every project
  projects/<tag>                 projects that saved a workflow; their workflows protect user steps
<package>/skill_guides/          agent guides (skill_guides/ in the repo)
```

## Exit codes and errors

| Exit | Meaning |
| --- | --- |
| 0 | success |
| 1 | failure (`error.code` says which) |
| 2 | usage: a missing flag, `confirmation_required`, `invalid_usage` or `invalid_settings` |
| 130 | interrupted |

| Error code | Usual cause and fix |
| --- | --- |
| `workflow_gate` | The plan's rules refused the change: not ready, a missing output, an open decision without `--hitl`, a write conflict in a split, or a task of a program waiting on another plan (`metadata.waiting_for`). Read `message` and `metadata`. |
| `plan_exists` | The same ID was created with different inputs. |
| `invalid_program` | The program file has problems; `metadata.errors` lists each with `plan`, `node`, `output`, `line` and `message`. Nothing was created. |
| `program_exists` | The program ID was compiled from a different file. |
| `unknown_program` | Check the program ID and the store. |
| `unknown_plan`, `unknown_step`, `unknown_workflow` | Check the ID, the plan store (`--store`, `--backend`) and the workflow store layer (project or `--user`). |
| `invalid_parameter` | A `--param` name or value the workflow does not declare. |
| `invalid_workflow`, `invalid_step`, `invalid_diagram` | `metadata.errors` lists each node, line and problem. |
| `in_use` | A delete hit a version still used: a step by a workflow, a workflow by plans (`metadata.pinned_by`). |
| `promotion_refused` | No finished run passed verify; `metadata` lists the runs. |
| `bundle_conflict` | A version already exists with different content; nothing was imported. |
| `unreadable_image`, `image_too_large` | `import --path`: the file is missing, unreadable or over 5 MiB (exit 2). |
| `unsupported_image_format` | `import`: the content is not PNG, JPEG, WEBP, GIF or SVG. |
| `no_workflow_found` | `import`: no task, decision or approval node in the image. Use a clearer image or `--diagram`. |
| `vision_unavailable` | `import` of a raster image (or a shapeless SVG) with no provider, key, SDK or rasteriser, or a failed provider call (`metadata.reason`). |
| `workflow_exists`, `step_exists` | `import`: the id is taken; pass another `--id`. Nothing was written. |
| `incomplete_step` | `plan create`: the workflow pins steps with empty prompts (`metadata.steps`). Fill them with `step edit` and repin. |
| `orca_unavailable` | Orca failed or timed out; run `orca reconcile` before retrying. |
| `output_in_plan_store` | `task complete`: an output is a file or directory inside the plan store (`metadata.output`, `path`, `store`). Move it out, into a worktree or a temporary folder, and complete again. Nothing was archived. |
| `store_error`, `invalid_plan` | The store is unreadable or not where expected. |
| `CMN-500` | Unexpected error; details are in `${XDG_STATE_HOME:-~/.local/state}/orca-planner/errors.log`. |

## Try it without Orca

```sh
mkdir -p /tmp/op && cd /tmp/op
/path/to/orca-planner/examples/feature-tdd/install.sh   # once: adds feature-tdd to ~/.orca-planner
echo 'Add CSV import in src/importer.py. Empty files import 0 rows.' > request.md
orca-planner plan create csv request.md --workflow feature-tdd --no-hitl --yes
orca-planner instructions csv                 # next steps
orca-planner task brief csv intake            # what the executor gets
orca-planner task claim csv intake a1 --worker me --yes
cat > evidence.json <<'EOF'
{"outputs": {"request": "request.md", "acceptance_criteria": "request.md",
             "requested_cases": "none"},
 "criteria": {"every acceptance criterion is observable": "ok",
              "every requested test case is listed": "ok",
              "the paths in scope are named": "ok"}}
EOF
orca-planner task complete csv intake a1 evidence.json --yes
orca-planner plan show csv
orca-planner plan events csv
```

## Try it with Orca workers

```sh
orca-dev orchestration run-create --objective "Try orca-planner" --environment local --json
orca-dev repo list --json                     # pick the repo id
orca-planner orca dispatch csv intake i1 --run RUN_ID --repo id:REPO_ID --model claude-sonnet-5-5 --yes
# Orca wakes the coordinator with worker_done; record it:
orca-planner task complete csv intake i1 evidence.json --yes
```
