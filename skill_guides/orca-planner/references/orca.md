# Orca workers

```text
orca-planner orca start PLAN_ID --yes
orca-planner orca start --program PROGRAM_ID --yes
orca-planner orca dispatch PLAN TASK ASSIGNMENT --run RUN_ID [--placement child|current|top-level] [--repo SELECTOR] [--model MODEL] [--effort LEVEL] [--base REF] --yes
orca-planner orca reconcile PLAN TASK ASSIGNMENT --yes
```

## "Tackle plan X": open its workspace, then stop

When the user says "tackle plan X", "run plan X" or "tackle program Y", run
`orca-planner orca start X --yes` (or `orca-planner orca start --program Y --yes`), report
the receipt, and stop. Do not dispatch tasks yourself: `orca start` opens one top-level Orca
worktree named `plan-<id>` (or `program-<id>`) and launches a coordinator agent in it that
runs the whole plan, and its workers open inside that workspace as children.

- Running `orca start` again returns the same receipt and never launches a second coordinator.
  `launched: false` means it adopted an Orca worktree that already had that name; inspect it.
- A program gets one workspace. Its coordinator drives every plan of the program. Starting a
  member plan of a started program, or a program whose member plan already has a workspace,
  is refused (`workflow_gate`).
- The receipt is saved under `<store>/workspaces/<kind>-<subject>.json` only after Orca
  succeeds. `orca_unavailable` saves nothing: retry `orca start` once Orca is back.
- The coordinator workspace is always top-level, so it needs `repo` under `[orca]`
  (`missing_orca_repo` otherwise).
- `orca start` passes the plan store and the project root as absolute paths (`--store`,
  `--project`, and `--backend sqlite` when used), so the coordinator reads the same plan from
  its own worktree. The same works by hand: `orca-planner --store /abs/.orca-planner --project
  /abs/project plan show X`, or set `ORCA_PLANNER_STORE` and `ORCA_PLANNER_PROJECT`.

## Bound workspace: "you coordinate program X"

The Orca app can open the workspace itself and then run
`orca-planner program bind X --workspace WORKTREE_ID --yes`, so the program's receipt points at
it. An agent there has no coordinator preamble: its prompt says it coordinates program X, and
the program usually starts empty. Do not run `orca start`: it returns the bound receipt and
opens nothing. For each request the user brings, turn it into a plan with
`orca-planner program add X PLAN_ID REQUEST_FILE --workflow NAME --yes`, then drive it with
`orca-planner instructions --program X --json`: dispatch with `--placement child` and record
results as in the loop below (reference `programs`). Binding a program that is already bound
elsewhere is `program_bound`; a workspace coordinates one program, so binding it to a second
is `workspace_bound`.

## You are the coordinator: follow the loop

An agent whose prompt starts with the coordinator preamble

```text
=== ORCA-PLANNER COORDINATOR (coordinator_prompt@1) ===
```

is the coordinator that `orca start` launched. Follow that coordinator prompt, not the
"tackle plan" rule above: never run `orca start` from it. Put the global options the prompt
gives (`--store ... --project ...`) right after `orca-planner` on every command, then loop:

1. `instructions` (plan ID, or `--program ID`) and read every step.
2. Dispatch every ready task with the `orca dispatch` command it shows, adding
   `--placement child`, so the worker opens inside this workspace.
3. End your turn when nothing ready is left. Orca wakes you with `worker_done`.
4. On `worker_done`, record `task complete` (or `task fail`), then repeat from 1.

Decisions and approvals pass on recorded evidence: resolve them yourself. Escalate to the human
only what the plan cannot answer.

## Dispatch

- Load the `orchestration` skill first: it resolves the Orca executable, creates the run
  (`orchestration run-create --objective "..." --environment local --json`) and handles
  `worker_done`.
- `dispatch` claims the task, saves the dispatch intent, starts one worker with the brief, and
  saves the receipt. Repeating it never starts a second worker.
- `--placement` says where the worker's worktree goes: `child` (default, a new worktree inside
  the coordinator's workspace), `current` (the coordinator's own worktree), or `top-level` (a
  new root worktree). Only `top-level` needs a repo: find it with `repo list --json` and pass
  `--repo id:REPO_ID`, or set `repo` under `[orca]`. `--base` applies to `child` and
  `top-level`. Without a repo, `top-level` is `invalid_usage` (`missing_orca_repo`); nothing is
  claimed. An unknown placement is `invalid_settings`.
- An assignment reserved before placement existed reads as top-level, so retrying it under the
  `child` default is refused as a conflict (`workflow_gate`): pass `--placement top-level` to
  retry a dispatch reserved before placement existed.
- When Orca wakes you with the worker's `worker_done`, write the evidence file and run
  `task complete` (or `task fail`). Remove the worker's worktree once its evidence is archived.
  Workers write outputs in their own worktree or a temporary folder, never in the
  coordinator's plan store, and read inputs without changing them. `worker_done` reports
  each output as an absolute path or `branch@sha`; pass those values to `task complete` unchanged.
- The worker's model and effort come from, first match wins: `--model`/`--effort`, the
  workflow node's `worker`, the step's `worker`, then `[orca]` `model`/`effort`. A flag model
  drops an effort declared for another model. orca-planner derives the Orca agent from the
  model id prefix: `claude-*` is `claude`, `gpt-*` and `codex-*` are `codex`. The worker starts
  with `orca orchestration worker-start --agent A --model M [--effort E]`.
- Errors, all `invalid_usage` with exit 2: no model anywhere is `missing_worker_model`; a model
  with no known prefix (an alias such as `opus`, or a blank `--model ""`) is
  `unknown_worker_model`. A node or step `worker.model` is not checked until dispatch.
  `--agent` no longer exists: it is a usage error that says to pass `--model`.
- Replaying an assignment with another model of the same agent is refused (`workflow_gate`):
  it already exists with the model it first used. A record saved before models existed accepts
  any model of its agent.
- `reconcile` attaches a worker whose receipt was lost (coordinator crash, timeout) without
  starting another. Run it before retrying after `orca_unavailable`.

## Project defaults

So `instructions` prints complete dispatch commands and `orca start` needs no flags:

```toml
# .orca-planner/config.toml
[orca]
placement = "child"            # --placement: child (default) | current | top-level
repo = "id:REPO_ID"            # --repo, for top-level workers and the coordinator workspace
base = "main"                  # --base
model = "claude-sonnet-5-5"    # --model, after the node and step worker
effort = "medium"              # --effort, with that model
coordinator_model = "claude-opus-5-5"  # orca start only; defaults to model
coordinator_effort = "high"    # orca start only; defaults to effort
```

- Each key is a non-empty string; any other key, a bad `placement`, or a `model` or
  `coordinator_model` without a known prefix is `invalid_settings`. The legacy keys `agent` and
  `coordinator_agent` are `invalid_settings` too: rename `agent` to `model` and replace
  `coordinator_agent` with `coordinator_model`.
- The `coordinator_*` keys apply to `orca start` only and never reach the workers. The
  coordinator runs on `coordinator_model`, else `model`, with `coordinator_effort`, else
  `effort`; the agent is derived from the model. With neither, `orca start` is `invalid_usage`
  (`missing_worker_model`) and calls no Orca.
- The project root is the current directory, or `--project PATH` / `ORCA_PLANNER_PROJECT`.
- The Orca executable is `ORCA_CLI_COMMAND` if set, else `orca-dev` in an Orca dev checkout,
  `orca-ide` on Linux, `orca` elsewhere. Never run bare `orca` on Linux outside Orca's terminals.
