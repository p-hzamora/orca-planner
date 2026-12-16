# Test designs

All tests use the CLI through `orca_planner.interfaces.cli.app.run` with `--json`, on both
backends via the existing autouse fixture. A shared fixture writes the request files and a
plan file built from two small project workflows:

- `producer@1`: `contract[Contract] --> rest[Rest]`. `contract` outputs `contract` and
  writes `api/contract/**`. `rest` outputs `api_done` and writes `api/**`.
- `consumer@1`: `use[Use contract] --> finish[Finish]`. `use` takes input `contract` and
  outputs `client`. `finish` outputs `done`.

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
  - Tasks `left` and `right` on a workflow whose single step writes `shared/**`.
  - No edge between them, and `left` before `right` in the file.
- **Action:** claim `right:only` before `left:only` has completed.
- **Assert:**
  - Exit 1; `workflow_gate`.
  - The message names `left:only`.
  - After `left:only` completes, the claim succeeds.

## T5. Failure isolation (AC6)

- **Setup:** T3, plus an unrelated task `site` on `consumer@1`, with its `contract` input
  supplied by its own request (`--param` free; a site workflow whose first step definition takes
  `request`).
- **Action:** claim `api.contract`, then `step fail`.
- **Assert:**
  - `plan show svc` blocked contains `backend:use` and `frontend:use`, each waiting for `api:contract`.
  - `site`'s first step is still ready.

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
