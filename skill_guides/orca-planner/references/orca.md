# Orca workers

```text
orca-planner orca dispatch PLAN TASK ASSIGNMENT --run RUN_ID [--repo SELECTOR] [--agent AGENT] [--effort LEVEL] [--base REF] --yes
orca-planner orca reconcile PLAN TASK ASSIGNMENT --yes
```

- Load the `orchestration` skill first: it resolves the Orca executable, creates the run
  (`orchestration run-create --objective "..." --environment local --json`) and handles
  `worker_done`. Find the repo with `repo list --json` and pass `--repo id:REPO_ID`, or set it
  once in `[orca]` (below).
- `dispatch` claims the task, saves the dispatch intent, starts one worker in a new Orca worktree
  (from `--base`) with the brief, and saves the receipt. Repeating it never starts a second worker.
- When Orca wakes you with the worker's `worker_done`, write the evidence file and run
  `task complete` (or `task fail`). Remove the worker's worktree once its evidence is archived.
- The worker's agent and effort come from, first match wins: `--agent`/`--effort`, the
  workflow node's `worker`, the step's `worker`, then `[orca]`. A flag agent drops an effort
  declared for another agent. No agent anywhere: `invalid_usage` (`missing_worker_agent`).
  No repo from `--repo` or `[orca]`: `invalid_usage` (`missing_orca_repo`); nothing is claimed. Orca's own errors for an unknown agent
  are reported unchanged. The worker starts with `orca orchestration worker-start`, which takes
  `--effort`.
- Project defaults, so `instructions` prints complete dispatch commands:

  ```toml
  # .orca-planner/config.toml
  [orca]
  repo = "id:REPO_ID"   # --repo
  base = "main"         # --base
  agent = "claude"      # --agent, after the node and step worker
  effort = "medium"     # --effort, with that agent
  ```

  Only these four keys, each a non-empty string; anything else is `invalid_settings`.
- `reconcile` attaches a worker whose receipt was lost (coordinator crash, timeout) without
  starting another. Run it before retrying after `orca_unavailable`.
- The Orca executable is `ORCA_CLI_COMMAND` if set, else `orca-dev` in an Orca dev checkout,
  `orca-ide` on Linux, `orca` elsewhere. Never run bare `orca` on Linux outside Orca's terminals.
