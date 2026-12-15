# Store, settings and errors

## Global options (before the command)

| Option | Meaning |
|---|---|
| `--store PATH` | A directory (file backend) or a database file (sqlite). |
| `--backend file\|sqlite` | Default `file`. |
| `--env-file PATH` | `KEY=VALUE` settings for this run (env `ORCA_PLANNER_ENV_FILE`). |
| `--json` | One JSON envelope; also accepted after the command. |

Settings, first match wins: option, environment (`ORCA_PLANNER_BACKEND`, `ORCA_PLANNER_STORE`),
settings file, `.orca-planner/config.toml` (`[storage] backend`, `path`), default
(`.orca-planner` or `.orca-planner/plans.sqlite3`). User workflow store: `ORCA_PLANNER_HOME`, default
`~/.orca-planner`.

```toml
[storage]
backend = "file"
path = ".orca-planner"
[capabilities]
probe = "my-probe --json"    # prints {"skills": [...], "agents": [...]}
[orca]
repo = "id:REPO_ID"          # dispatch defaults: repo, base, model, effort (reference orca)
model = "claude-sonnet-5-5"
```

## Where things live

```text
.orca-planner/
  config.toml
  steps/ID@V.yaml, workflows/ID@V.yaml   project workflow store
  plans/ID/plan.json, events.jsonl       file backend
  plans/ID/evidence/TASK/ASSIGNMENT/     archived outputs (both backends); see below
  programs/ID/program.json               file backend
  plans.sqlite3                          sqlite backend (plans and programs)
  pins/WF@V/PLAN                         which plans pin a workflow version
  runs/WF@V/PLAN.json                    finished runs, for promotion
  memory/                                file memory
~/.orca-planner/                         user workflow store, shared by every project
  steps/, workflows/                     written with --user
  pins/, runs/                           pins and runs of user workflows, from every project
  projects/<tag>                         projects that saved a workflow; their workflows protect user steps
```

`plan.json` (file backend) leaves out every field that holds its default (empty list, `null`,
empty object); reading fills them back, so older full files still load. The sqlite backend stores
the full document. A changed model default is therefore a migration.

Evidence layout: a single file output lands at `ASSIGNMENT/<file name>`; a directory, or a second
file with the same name in that assignment, lands at `ASSIGNMENT/<output>/<name>`. Re-archiving the
same bytes is `unchanged`. Plans archived earlier keep their stored paths and still resolve.

`plan delete` removes, in this order: the event log, the evidence folder, then `plan.json`
(file backend), or the `events` and `plans` rows (sqlite); plus the plan's pins and runs in the
project and user stores.

Only `steps/` and `workflows/` of a project belong in git; the rest is runtime state. Keep
reusable workflows (a DDD build, a k8s deploy, a test run for one language) in the user workflow store
with `--user`, and share them with `workflow export` / `workflow import`. A pinned user version
is never changed from any project: an edit writes the next version.

## Error codes

| Code | Cause and fix |
|---|---|
| `confirmation_required` | Add `--yes` (exit 2). |
| `invalid_usage`, `invalid_settings` | Read the command's `--help` (exit 2). |
| `workflow_gate` | The plan's rules refused it: not ready, missing evidence key, open decision, write conflict, cross-plan wait (`metadata.waiting_for`). |
| `plan_exists`, `program_exists` | Same ID, different inputs. |
| `unknown_plan`, `unknown_program`, `unknown_step`, `unknown_workflow`, `unknown_guide` | Check the ID; for plans `--store` and `--backend`, for steps and workflows the store layer (project or `--user`). |
| `invalid_parameter` | A `--param` the workflow does not declare. |
| `invalid_program`, `invalid_workflow`, `invalid_step`, `invalid_diagram` | `metadata.errors` lists each problem. |
| `in_use` | A delete hit a version still used (`metadata.pinned_by`). `plan delete` frees pins. |
| `plan_unfinished`, `plan_in_program` | `plan delete` refused: add `--force` for unfinished work; a plan in a program cannot be deleted. |
| `promotion_refused` | No finished run passed verify. |
| `bundle_conflict` | A version exists with different content; nothing imported. |
| `orca_unavailable` | Orca failed or timed out; `orca reconcile` before retrying. |
| `store_error`, `invalid_plan` | The store is unreadable or not where expected. |
| `npx_missing`, `npx_failed` | `skills install`, `status` and `uninstall` run `npx skills`; install Node.js, or read the `output` metadata. |
| `CMN-500` | Unexpected; see `${XDG_STATE_HOME:-~/.local/state}/orca-planner/errors.log`. |
