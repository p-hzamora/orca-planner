# CLI changes: `plan_id`, `plan list`, `plan delete`, `task edit`

New commands, flags, JSON keys, outcomes and error codes added after the rename. One row per name.
Read [rename-map.md](rename-map.md) first for the plan, task and step vocabulary. Every command
accepts `--json`; the envelope is `{"ok": true, "result": ...}` or `{"ok": false, "error": ...}`.

## Commands

| Name | Kind | What it does |
| --- | --- | --- |
| `plan list` | command | Lists every plan: `plan_id`, `open`, `hitl`, `task_count`, `finished_count`, ordered by plan ID. An empty store is an empty list, exit 0. |
| `plan delete PLAN_ID` | command | Without `--yes`, a dry run that counts what it would remove and exits 2 with `confirmation_required`. With `--yes`, removes the plan, its tasks with their event logs and evidence, its links, the pins and run records that name them, and the workspace receipt. |
| `task edit TASK_ID` | command | Changes `--request`, `--workflow` and `--param` of a task in place, keeping its ID, plan and links. Allowed only while nothing has started. Needs `--yes`. |

## Flags

| Name | Kind | What it does |
| --- | --- | --- |
| `--force` | flag of `plan delete` | Allows deleting unfinished work (`plan_unfinished`), finished work (`plan_finished`) and a bound plan (`plan_bound`, the receipt is removed). Never overrides `plan_step_active`. |
| `--yes` | flag of `plan delete`, `task edit` | Confirms the write. Without it `plan delete` is a dry run. |
| `--request FILE` | flag of `task edit` | A file with the new request. |
| `--workflow W[@V]` | flag of `task edit` | Rebuilds the task from this workflow; `--param` values are then taken from the command only. A new workflow must still produce every output its links name. |
| `--param NAME=VALUE` | flag of `task edit` | A workflow parameter. Without `--workflow` it overrides the current value. Repeatable. |

## JSON keys

| Name | Kind | Where and what |
| --- | --- | --- |
| `plan_id` | JSON key | The plan that owns the task. In `task show --json`, in every entry of `task list --json`, in `plan list --json`, in the `plan delete` result and in the `task edit` result. Text output prints `Plan:` in `task show` and `plan:` per line in `task list`. |
| `open` | JSON key | `plan list`: `true` until the plan is compiled (sealed). Text output prints `open` or `sealed`, and `hitl` or `no-hitl`. |
| `hitl` | JSON key | `plan list`: whether the plan's tasks wait for a person at gates. |
| `task_count` | JSON key | `plan list`: tasks in the plan. |
| `finished_count` | JSON key | `plan list`: finished tasks in the plan. |
| `evidence_files` | JSON key | `plan delete`: archived evidence files removed (or, in a dry run, that would be). Also `tasks`, `links`, `pins`, `runs` and `receipt`. |
| `outcome` | JSON key | `plan delete`: `deleted`. `task edit`: `edited` or `unchanged`. |

## Outcomes

| Name | Kind | Meaning |
| --- | --- | --- |
| `unchanged` | result value | A `task edit` with the same values again: nothing is written, exit 0. |

## Error codes

Refusals of `plan delete` fire in this order: `unknown_plan`, `plan_step_active`, then
`plan_unfinished` or `plan_finished`, then `plan_bound`.

| Name | Kind | Raised when |
| --- | --- | --- |
| `unknown_plan` | error code | A `plan delete` or `task edit` names a plan that does not exist (or a task that has no plan). |
| `plan_step_active` | error code | A step of the plan is claimed or dispatched and not settled. Refused even with `--force`: settle it with `step complete` or `step fail`. |
| `plan_unfinished` | error code | The plan has unfinished tasks. Repeat with `--force`. |
| `plan_finished` | error code | Every task is finished: the plan is history. Repeat with `--force`. |
| `plan_bound` | error code | The plan is bound to a coordinator workspace (`plan bind` raises it too for another workspace). Repeat with `--force` on `plan delete`; the receipt is removed. |
| `confirmation_required` | error code | A `plan delete` without `--yes`, exit 2; `error.metadata` holds the counts. |
| `task_in_plan` | error code | A `task delete` of a task in a plan. The message and next steps now name `plan delete PLAN_ID`. |
| `task_started` | error code | A `task edit` after a claim, evidence or a resolved decision; the message gives the reason. |
| `plan_sealed` | error code | A `task edit` of a task whose plan was compiled from a plan file: edit the file and compile a new plan. |
| `invalid_plan` | error code | A `task edit` with a workflow that does not produce every output a link names, or `--param` with no workflow. Nothing changes; `error.metadata.errors` lists each problem. |
