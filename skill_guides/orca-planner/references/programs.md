# Programs: plans linked by outputs

```text
orca-planner program compile FILE --yes
orca-planner program create PROGRAM_ID --hitl|--no-hitl --yes
orca-planner program add PROGRAM_ID PLAN_ID REQUEST_FILE [--workflow W[@V]] [--param NAME=VALUE ...] [--takes FROM_PLAN:OUTPUT ...] --yes
orca-planner program bind PROGRAM_ID --workspace WORKTREE_ID_OR_ABSOLUTE_PATH --yes
orca-planner program show PROGRAM_ID
orca-planner instructions --program PROGRAM_ID --json
```

Two ways to make a program: `compile` builds a whole one from a file (below); `create` makes an
empty one that `add` grows. Pick `create` when requests arrive one at a time.

## You coordinate program X (an open program)

When your prompt says you coordinate program X, X was made with `program create` and its
workspace was bound with `program bind`. You do not compile anything and you never run
`orca start`. For each request the user brings:

1. Save the request in a UTF-8 file.
2. Turn it into a plan: `orca-planner program add X PLAN_ID REQUEST_FILE --workflow NAME --yes`.
   Add `--takes FROM_PLAN:OUTPUT` for every output of a plan already in X that this one needs;
   leave it out when the plan stands alone. The plan follows X's `--hitl`/`--no-hitl` setting, so
   `add` has no such flag.
3. Drive it: `orca-planner instructions --program X --json`, and act on every step as for a
   plan (reference `instructions`). Repeat until the only step is `done`.

On an empty program `instructions --program X` returns one `wait` step whose command is the
`program add` template: wait for a request. When a plan finishes, the program is still open:
the next request is another `add`.

## Create, add, bind

- `create`: makes the program with no plans. `--hitl` or `--no-hitl` is required and applies to
  every plan added later. Same setting again: `unchanged`; another setting, or an ID that
  `compile` made: `program_exists`.
- `add`: creates the plan, adds it to the program and records the links with `compile`'s
  checks: no cycle (links only point into the new plan from plans already in the program), a
  declared output, exactly one producing task that may run, a consumer task that takes it, and
  with `--no-hitl` no open decision. A refusal is `invalid_program` (`metadata.errors`) and
  changes nothing, not even the plan. The same `add` again: `unchanged`; the plan ID with other
  inputs, or a plan of another program: `plan_exists`. A plan with no `--workflow` is left for
  manual decomposition (`task put`, `plan seal`); it cannot take outputs (`--takes` is
  `invalid_program`).
- `add` on a compiled program: refused, `program_sealed`. A compiled program is the file; adding
  plans would make `compile` of the same file fail with `program_exists`. Only `create` programs
  are open (`open: true` in `program show`).
- `bind`: records the Orca workspace that coordinates the program, as the receipt `orca start
  --program` writes (`<store>/workspaces/program-<id>.json`): `worktree` is what you passed,
  `launched` false, `template` `bound`, `agent`, `repo` and `terminal` null. Afterwards `orca
  start --program X` returns that receipt and opens nothing. The same workspace again returns
  the receipt; another one is `program_bound`, a workspace already bound to another program is
  `workspace_bound` (`metadata` {workspace, program}; one program per workspace), and a plan of the program with its own
  workspace is `workflow_gate`. `--workspace` is an Orca worktree ID, `REPO_ID::ABSOLUTE_PATH` (the `worktree.id`
  Orca prints; the path is not checked), or an existing absolute directory; spaces inside a path
  are fine, empty or padded values are `invalid_usage`. bind does not call Orca.

## Program file

```yaml
version: 1              # optional; must be 1
id: svc
hitl: false             # required; applies to every plan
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
    workflow: producer@1         # stored workflow, NAME or NAME@VERSION
    params: {}                   # optional, string values
  backend:  {request: requests/backend.md, workflow: consumer@1}
  frontend: {request: requests/frontend.md, workflow: consumer@1}
```

Each node is a plan (node ID = plan ID). An edge `a -->|out| b` means plan `b` takes output `out`
of plan `a`; list several with commas. Every edge names at least one output.

## Rules

- `compile` checks the whole file first; any problem refuses it with `invalid_program`
  (`metadata.errors`: `plan`, `node`, `output`, `line`, `message`) and creates nothing. Refused:
  cycles between plans, an output the producer does not declare or declares twice, one from a
  task that may not run, an output no consumer task takes, and with `hitl: false` any open
  decision. Same file again: `unchanged`; another file with the same ID: `program_exists`.
- With sub-workflows an edge names only global-context outputs: top-level ones and those a
  sub-workflow publishes in its `outputs:`. An inner private output is refused as not declared.
  An inner step that takes an imported output needs the name in the top workflow's `inputs:`.
- A consumer task waits only for the producer task of the output it imports, not the whole
  producer plan. Its brief's `imports` point at that task's archived output.
- Tasks of different plans whose `writes` overlap run in program order. A failed producer blocks
  its consumers; unrelated plans keep running.
- Drive with `instructions --program` and `program show`: each step names its `plan`, blockers are
  `plan:task`. `plan show`, `instructions PLAN` and `task brief` are plan-local and do not see
  cross-plan blockers; `task claim` enforces them (`workflow_gate`, `metadata.waiting_for`).
- `unknown_program`: check the ID and the store.
