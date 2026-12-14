# Plan workspaces: one Orca workspace per plan, workers nested inside

This guide covers what changed, how to use it, and how it is verified. The full requirements
are in [spec.md](spec.md) and the verification evidence is in
[verification.md](verification.md).

## What changed

Before this change, `orca dispatch` started every worker with `--worktree new-top-level`.
Three plans made about 45 root worktrees in the Orca sidebar. Now:

1. **Worker placement.** `orca dispatch --placement child|current|top-level`, with a default
   from `[orca] placement`, chooses where the worker's worktree goes. The default is `child`
   (Orca's `--worktree new-child`): the worker nests inside the caller's workspace.
   `current` runs it in the caller's own worktree. `top-level` keeps the old behaviour. Only
   `top-level` needs a repo, and only `child` and `top-level` send `--base-branch` and `--name`.
2. **`orca start`.** `orca-planner orca start PLAN --yes` (or `--program ID --yes`) opens one
   top-level Orca worktree named `plan-<id>` (or `program-<id>`), launches the coordinator
   agent in it with a fixed prompt, and saves a receipt. Running it again returns the same
   receipt and makes no Orca call.
3. **Fixed coordinator prompt.** The prompt is rendered from the versioned template
   `coordinator_prompt@1`. The same inputs always give the same bytes. It starts with the
   preamble line `=== ORCA-PLANNER COORDINATOR (coordinator_prompt@1) ===` and carries the
   plan or program ID, the absolute store and project paths, how to create or resume the Orca
   Run, and the loop: instructions, dispatch every ready task, end the turn, record each
   `worker_done`, repeat. Decisions and approvals pass on evidence. Delivery merges
   directly into main.
4. **Shared store and project root.** A coordinator's worktree has no `.orca-planner`. The
   prompt therefore puts `--store <abs> --project <abs>` on every command. The new global
   option `--project PATH` (env `ORCA_PLANNER_PROJECT`) makes `.orca-planner/config.toml` and
   the project workflow layer resolve from the original project.
5. **Coordinator settings.** `[orca] coordinator_agent`, `coordinator_model` and
   `coordinator_effort` apply to `orca start` only, and never change what `dispatch` sends.
   The coordinator agent falls back to `agent`. Orca rejects `--effort` without `--model`,
   so an explicit `coordinator_effort` needs `coordinator_model`, and the inherited `effort`
   is used only when `coordinator_model` is set.
6. **Skill guide.** `skill_guides/orca-planner/references/orca.md` says that "tackle plan X"
   means `orca start X --yes`, then stop, and that an agent whose prompt starts with the
   coordinator preamble follows the loop.

## How to use it

Configure `[orca]` in `.orca-planner/config.toml`:

```toml
[orca]
repo = "id:REPO_ID"           # needed by orca start and by top-level workers
agent = "claude"              # worker agent, and the coordinator's unless overridden
placement = "child"           # child (default) | current | top-level
coordinator_agent = "claude"  # orca start only
# coordinator_model = "MODEL_ID"
# coordinator_effort = "high"  # needs coordinator_model
```

Hand a plan, or a whole program, to a coordinator, then stop:

```sh
orca-planner orca start csv-import --yes
orca-planner orca start --program svc --yes
orca-planner orca start csv-import --yes --json     # the receipt as JSON
```

The receipt is saved as `<store>/workspaces/plan-<id>.json` (`program-<id>.json`). With the
sqlite backend the `workspaces/` folder sits next to the database file. Its fields are
`kind`, `subject`, `name`, `worktree`, `terminal`, `store`, `project`, `backend`, `agent`,
`effort`, `model`, `repo`, `launched`, `template` and `created_at`.

From the coordinator's worktree, or any other directory, the same plan is reachable:

```sh
orca-planner --store /abs/project/.orca-planner --project /abs/project plan show csv-import
ORCA_PLANNER_STORE=/abs/project/.orca-planner ORCA_PLANNER_PROJECT=/abs/project \
  orca-planner orca dispatch csv-import intake intake-1 --run RUN_ID --yes
```

Choose a placement for one dispatch:

```sh
orca-planner orca dispatch csv-import intake intake-1 --run RUN_ID --yes                          # child
orca-planner orca dispatch csv-import intake intake-1 --run RUN_ID --placement current --yes
orca-planner orca dispatch csv-import intake intake-1 --run RUN_ID --placement top-level --base main --yes
```

### Errors

| Situation | Code | Exit |
| --- | --- | --- |
| `placement` (config or flag) is not `child`, `current` or `top-level` | `invalid_settings` (`invalid_placement`) | 2 |
| `top-level` dispatch, or `orca start`, without a repo | `invalid_usage` (`missing_orca_repo`) | 2 |
| `orca start` without an agent | `invalid_usage` (`missing_worker_agent`) | 2 |
| `coordinator_effort` without `coordinator_model` | `invalid_settings` (`invalid_coordinator_settings`) | 2 |
| Both or neither of `PLAN_ID` and `--program` | `invalid_usage` | 2 |
| Unknown plan or program | `unknown_plan`, `unknown_program` | 1 |
| A plan of a program that already has a workspace, or a program whose plan has one | `workflow_gate` | 1 |
| A repeated dispatch with a different placement | `workflow_gate` | 1 |
| Orca down, missing or answering badly | `orca_unavailable` | 1 |

When `orca start` fails with `orca_unavailable`, nothing is saved: no receipt and no
temporary file. Run the same `orca start` again once Orca is back. If an earlier attempt did
create the worktree but its reply was lost, the retry finds the worktree `plan-<id>` by name
and adopts it, so no second coordinator starts. The error's `next` hint names
`orca reconcile`, but that command is for dispatches; for `orca start` the retry is the
recovery.

A dispatch reserved before placement existed is read back as `top-level`. To retry it, pass
`--placement top-level`.

## Where the code lives

All paths are under `src/orca_planner/`.

| Piece | Path |
| --- | --- |
| `WorkerPlacement` value object | `bounded_context/planning/domain/entities/worker_placement.py` |
| `Dispatch.placement`, optional `repo` | `bounded_context/planning/domain/entities/task.py` |
| Prompt renderer and template `coordinator_prompt@1` | `bounded_context/planning/domain/services/coordinator_prompt.py` |
| `[orca]` defaults with placement and coordinator keys | `bounded_context/planning/application/dtos/orca_defaults_dto.py` |
| Receipt DTO | `bounded_context/planning/application/dtos/workspace_receipt_dto.py` |
| Ports | `bounded_context/planning/application/ports/i_orca_workers.py`, `i_workspace_receipts.py` |
| `orca start` handler | `bounded_context/planning/application/handlers/commands/orca_start_handler.py` |
| Placement in dispatch and instructions | `orca_dispatch_handler.py`, `workflow_handler.py`, `handlers/queries/instructions_handler.py` |
| Placement → Orca selector, `worktree show/create` | `bounded_context/planning/infrastructure/outbound/orca/workers_adapter.py` |
| Atomic, locked receipt files | `bounded_context/planning/infrastructure/outbound/persistence/workspace_receipts_adapter.py` |
| CLI command, `--placement`, `--project`, settings | `interfaces/cli/commands/orca_commands.py`, `interfaces/cli/app.py`, `interfaces/cli/bootstrap.py` |
| Text output of a receipt | `interfaces/cli/responses/workspace_response.py` |

Only `workers_adapter.py` knows Orca's argv. The placement maps there: `child` →
`new-child`, `current` → `current`, `top-level` → `new-top-level`. A happy `orca start` makes
two Orca calls, a read-only `worktree show --worktree name:plan-<id>` and one
`worktree create ... --no-parent`, both pinned to `--environment local --json`. The handler
saves the receipt only after Orca answers, under a per-subject lock, so a plan start and a
program start racing for the same plan launch one coordinator.

Changing the prompt wording means a new template version: bump `TEMPLATE_VERSION` in
`coordinator_prompt.py` and add new snapshot files. Never edit the `@1` snapshots.

## How it is verified

Automated tests drive the CLI against a fake Orca. The fake is the `FAKE_ORCA` script in
`tests/test_orca.py`, selected with `ORCA_CLI_COMMAND`. It records every call in the JSON
file named by `FAKE_ORCA_STATE`, and its failure switches are `FAKE_ORCA_FAIL`,
`FAKE_ORCA_LOSE_RECEIPT` and `FAKE_ORCA_SHOW_ERROR`.

```sh
uv run pytest -q tests/test_orca.py tests/test_orca_start.py tests/test_orca_start_program.py \
  tests/test_coordinator_prompt.py tests/test_worker_placement.py tests/test_orca_start_docs.py
uv run pytest -q          # the whole suite, including the dispatch and reconcile guards
uv run ruff check .
```

| Test file | Covers |
| --- | --- |
| `tests/test_orca.py` | Default `new-child`, placement mapping, flag beats config, `top-level` without repo, invalid placement, old dispatch/reconcile guards |
| `tests/test_worker_placement.py` | The `WorkerPlacement` value object |
| `tests/test_orca_defaults.py` | `[orca]` key validation, coordinator resolution, `instructions` with and without `--repo` |
| `tests/test_orca_start.py` | One launch and a receipt, idempotent re-run, adoption after a lost reply, `orca_unavailable` saves nothing, coordinator settings, the store seen from another directory |
| `tests/test_orca_start_program.py` | `program-<id>` workspace, member plan refusals, racing starts |
| `tests/test_coordinator_prompt.py` | Loop order, store on every command, determinism, snapshots `tests/snapshots/coordinator_prompt@1.*.txt` |
| `tests/test_orca_start_docs.py` | The skill guide, README and cheatsheet name the command and the settings |

To try it by hand without a real Orca, copy the fake out of the tests and point orca-planner
at it. Work in an empty directory with the `feature-tdd` example installed (see the README).

```sh
python3 - <<'EOF'
import pathlib
src = pathlib.Path("/path/to/orca-planner/tests/test_orca.py").read_text()
body = src.split('FAKE_ORCA = """\\\n', 1)[1].split('\n"""\n', 1)[0]
p = pathlib.Path("fake-orca"); p.write_text("#!/usr/bin/env python3\n" + body + "\n"); p.chmod(0o755)
EOF
export ORCA_CLI_COMMAND=$PWD/fake-orca FAKE_ORCA_STATE=$PWD/orca.json
echo 'Add CSV import in src/importer.py. An empty file imports zero rows.' > request.md
mkdir -p .orca-planner
printf '[orca]\nrepo = "id:REPO_ID"\nagent = "claude"\n' > .orca-planner/config.toml
orca-planner plan create csv-import request.md --workflow feature-tdd --no-hitl --yes
orca-planner orca start csv-import --yes                  # worktree wt_1, terminal term_1
orca-planner orca start csv-import --yes                  # same receipt, no new Orca call
FAKE_ORCA_FAIL=1 orca-planner orca start csv-import --yes  # still the saved receipt: no Orca call
python3 -c "import json; print(json.load(open('orca.json'))['calls'])"
# ['worktree show', 'worktree create']
```

The fake records the prompt it received under `worktrees[0].prompt` in `orca.json`.
