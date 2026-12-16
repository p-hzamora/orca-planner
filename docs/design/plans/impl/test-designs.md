# Test designs (implementation)

Based on `docs/design/plans/test-designs.md`. New file `tests/test_plans.py`. Changed or
new designs are marked **(changed)** or **(new)**.

All tests use the CLI through `orca_planner.interfaces.cli.app.run` with `--json`, on both
backends via the existing autouse fixture. A shared fixture `chdir`s to `tmp_path`, sets
`ORCA_PLANNER_HOME`, clears `ORCA_PLANNER_STORE`, and writes the request files and these project
step definitions and workflows under `.orca-planner/steps/` and `.orca-planner/workflows/`:

- `producer@1`: `contract[Contract] --> rest[Rest]`. `contract` outputs `contract` and
  writes `api/contract/**`. `rest` outputs `api_done` and writes `api/**`.
- `consumer@1`: `use[Use contract] --> finish[Finish]`. `use` takes input `contract` and
  outputs `client`. `finish` outputs `done`.
- `standalone@1` **(new)**: one step `page` with no inputs but the request, output `page`,
  writes `site/**`.
- `exclusive@1` **(new)**: one step `only`, output `only_out`, writes `shared/**`.

Evidence for a completed step points every output at a real file under `artifacts/`, so the
archived copy exists (AC8).

## T1. Cycle between three tasks (AC1)

- **Setup:** plan with tasks a, b and c, all on `producer@1`, with an extra input
  wired through the edges `a -->|api_done| b`, `b -->|api_done| c` and
  `c -->|api_done| a`.
- **Action:** `plan compile cycle.yaml --yes`.
- **Assert:** exit 1; `error.code == "invalid_plan"`;
  `{e["task"] for e in error.metadata.errors} == {"a", "b", "c"}`; and
  `plan show cycle` gives `unknown_plan`, because nothing was created.

## T2. Unknown output on an edge (AC2)

- **Setup:** `api -->|nope| backend`.
- **Action:** compile.
- **Assert:** exit 1; `invalid_plan`; one error with `task == "api"`,
  `output == "nope"`, and `"producer@1 declares no output 'nope'"` in its message.

## T3. Output-level readiness (AC3, AC4)

- **Setup:**
  - `api` on `producer@1`.
  - `backend` and `frontend` on `consumer@1`.
  - Edges `api -->|contract| backend` and `api -->|contract| frontend`.
- **Action:** claim and complete `api.contract` with evidence.
- **Assert:**
  - `plan show svc` ready contains `backend:use` and `frontend:use`.
  - `api.rest` is still `pending`.
  - `instructions --plan svc --json` has dispatch step definitions for tasks `{"api", "backend", "frontend"}`, so at least two distinct tasks appear.

## T4. Cross-plan write conflict (AC5)

- **Setup:**
  - Tasks `left` and `right` on `exclusive@1`, whose step `only` writes `shared/**`.
  - No edge between them, and `left` before `right` in the file.
- **Action:** claim `right:only` before `left:only` has completed.
- **Assert:**
  - Exit 1; `workflow_gate`.
  - The message names `left:only`.
  - After `left:only` completes, the claim succeeds.

## T5. Failure isolation (AC6)

- **Setup (changed):** T3's plan plus a fourth task `site` on `standalone@1`, with no
  edge.
- **Action:** claim `api.contract`, then `step fail`.
- **Assert:**
  - `plan show svc` blocked contains `backend:use` and `frontend:use`, each waiting for `api:contract`.
  - `site:page` is in `ready`.

## T6. Idempotent compile (AC7)

- **Action:** compile `svc.yaml` twice, then compile an edited copy (one more task) with the
  same `id`.
- **Assert:**
  - The outcomes are `saved`, then `unchanged`.
  - The third compile exits 1 with `plan_exists`.
  - The store holds exactly the tasks of the first file.

## T7. Imported input in the brief (AC8)

- **Setup:** T3 after `api.contract` completes with assignment `contract-1`.
- **Action:** `step brief backend use --json`.
- **Assert:**
  - `result.inputs.contract` ends with `tasks/api/evidence/contract/contract-1/contract/contract.md`.
  - The file exists.
  - `result.imports.contract == "api:contract"`.

## T8. Unlabeled edge refused (AC9) (new)

- **Setup:** T3's file with the edge `api --> backend` (no label).
- **Action:** compile.
- **Assert:** exit 1; `invalid_plan`; an error whose message contains
  `"edges name the outputs they hand over"`; `plan show svc` gives `unknown_plan`.

## T9. Compile adopts tasks left without their plan (R4) (new)

- **Setup:** compile `svc.yaml`, claim and complete `api.contract`, then delete only the
  plan record: `plans/svc/` for the file backend, the `plans` and `plan_tasks`
  rows for SQLite. The tasks remain, as after a crash between the task and plan writes.
- **Action:** compile `svc.yaml` again.
- **Assert:** outcome `saved`; `plan show svc` lists the three tasks; `api.contract` is
  still `completed`.

## T10. Instructions across tasks and done (AC4) (new)

- **Setup:** T3 before anything completes.
- **Assert:** `instructions --plan svc --json` has a dispatch step definition for `api` node
  `contract` with `task == "api"`; `blocked` has an entry with `task == "backend"`, node `use`,
  waiting for `api:contract`. `instructions` with both a task ID and `--plan` exits 1 with
  `invalid_usage`.
