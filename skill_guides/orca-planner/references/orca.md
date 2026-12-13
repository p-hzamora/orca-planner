# Orca workers

```text
orca-planner orca dispatch PLAN TASK ASSIGNMENT --run RUN_ID --repo SELECTOR [--agent AGENT] [--effort LEVEL] [--base REF] --yes
orca-planner orca reconcile PLAN TASK ASSIGNMENT --yes
```

- Create the Orca run first: `orca-dev orchestration run-create --objective "..." --environment local --json`;
  find the repo with `orca-dev repo list --json` and pass `--repo id:REPO_ID`.
- `dispatch` claims the task, saves the dispatch intent, starts one worker in a new Orca worktree
  (from `--base`) with the brief, and saves the receipt. Repeating it never starts a second worker.
- When Orca wakes you with the worker's `worker_done`, write the evidence file and run
  `task complete` (or `task fail`). Remove the worker's worktree once its evidence is archived.
- The worker's agent and effort default to the task's `worker` (node over step); `--agent` and
  `--effort` override. No agent anywhere: `invalid_usage`. Orca's own errors for an unknown agent
  are reported unchanged. The worker starts with `orca orchestration worker-start`, which takes
  `--effort`.
- `reconcile` attaches a worker whose receipt was lost (coordinator crash, timeout) without
  starting another. Run it before retrying after `orca_unavailable`.
- The Orca executable is `ORCA_CLI_COMMAND` if set, else `orca-dev` in an Orca dev checkout,
  `orca-ide` on Linux, `orca` elsewhere. Never run bare `orca` on Linux outside Orca's terminals.
