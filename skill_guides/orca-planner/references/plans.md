# Plans and gates

```text
orca-planner plan create PLAN_ID REQUEST_FILE (--hitl | --no-hitl) [--workflow ID[@V]] [--param NAME=VALUE]... --yes
orca-planner plan list
orca-planner plan show PLAN_ID [--mermaid] [--expand PATH|all]...
orca-planner plan events PLAN_ID
orca-planner plan seal PLAN_ID --yes
orca-planner plan delete PLAN_ID [--force] --yes
orca-planner decision resolve PLAN_ID NODE BRANCH [--reason TEXT] --yes
orca-planner decision brief PLAN_ID NODE
```

- Plan IDs: lowercase `[a-z0-9][a-z0-9._-]{0,63}`.
- `plan create` saves the request. With `--workflow` it builds tasks and gates from the workflow,
  pins the exact version (`feature-tdd@1`), settles rule-based decisions and seals. Without it the
  plan starts empty: add tasks (reference `diagrams`) and `plan seal`.
- `--param` only accepts parameters the workflow declares (`invalid_parameter` otherwise).
  `feature-tdd` has `merge_request` (bool, default `true`): `--param merge_request=false` merges
  directly instead of opening a merge request.
- `plan show` returns `id`, `request`, `hitl`, `workflow`, `params`, `next_step`, `outcome`,
  `tasks` (split children nested), `sealed`, `ready`, `gates`, `warnings`.
- Sub-workflows (reference `workflows`): tasks and gates inside one carry the node path,
  `build.specify`, `build.approve`; use that ID in every command. `plan show` then fills
  `pins` (every workflow version used), `instances` (path to version, `""` is the top),
  `paths` and `mermaid` (empty for flat plans): sub-workflows drawn collapsed with a count of completed tasks;
  `--expand PATH` or `--expand all` draws them with each task's status. The brief title names
  the source: `build.specify (specify@1, in feature-tdd@1)`.
- `plan list` returns `plans`, ordered by ID, each with `id`, `request`, `hitl`, `workflow`,
  `next_step`, `sealed`, `statuses` (task count per status), `ready` and `waiting` (open gates
  whose prerequisites are done: approvals and decisions to resolve now). An empty store lists none.
- `plan events` is the append-only transition log, oldest first. Use it to explain what happened
  after a restart.
- `plan seal` (manual plans only) checks prerequisites, cycles, step inputs and open decisions,
  then freezes the graph.

- `plan delete` removes the plan, its events, archived evidence, and the pin and run records that
  name it (both stores, matched by exact plan ID). Refused first: `unknown_plan`; `plan_in_program`
  (even with `--force`; the error names the program); `plan_unfinished` unless `--force`. Then,
  without `--yes`, it lists the counts and exits 2 (`confirmation_required`); nothing changes. The result is
  `{plan_id, evidence_files, pins, runs, outcome}`, counting what this call removed. A deleted
  plan frees its workflow version for `workflow delete`.
- A node bound by role (`uses: role:ROLE`, reference `workflows`) shows on its task as
  `[role:ROLE variant:KEY -> step@N]`; `plan show --mermaid` labels the node with role and variant.

## Human in the loop

| Node | `--hitl` | `--no-hitl` |
|---|---|---|
| approval `((Name))` | waits for `decision resolve PLAN NODE approved` | passes once every task before it completes; `decision resolve` is refused |
| decision `{Name}` | a `resolve` rule settles it at creation, a person runs `decision resolve`, or (`by: agent`) an agent decides from `decision brief` | needs a `resolve` rule or `by: agent`, else `plan create` fails with `error.metadata.decisions` |

`decision resolve` picks a branch (the other branches are skipped) or records `approved`. It is
refused while the gate's prerequisites are unfinished. A gate counts as passed only once it is
resolved and everything before it is done. Gates carry `decider` (`rule`, `person`, `agent`)
and, once settled with `--reason`, `reason`; `--reason` is required for agent decisions.
A gate with looping branches also carries `loops`, `when`, `max_loops` and `rounds`: choosing
a loop reopens the earlier work, so re-read `instructions` and claim it again.

## Example workflow `feature-tdd@1`

Not built in: add it with `examples/feature-tdd/install.sh` from the orca-planner repo.

intake → specify → design → plan → contract → (tests ∥ impl) → integrate → verify → approve →
(docs ∥ conclude) → deliver → mr | merge.

## Errors

`plan_exists` (same ID, different inputs), `unknown_plan` (check the ID, `--store`, `--backend`),
`invalid_parameter`, `workflow_gate` (read `message` and `metadata`).
