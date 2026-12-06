# Test designs (implementation)

Based on `docs/design/programs/test-designs.md`. New file `tests/test_programs.py`. Changed or
new designs are marked **(changed)** or **(new)**.

All tests use the CLI through `orca_planner.interfaces.cli.app.run` with `--json`, on both
backends via the existing autouse fixture. A shared fixture `chdir`s to `tmp_path`, sets
`ORCA_PLANNER_HOME`, clears `ORCA_PLANNER_STORE`, and writes the request files and these project
steps and workflows under `.orca-planner/steps/` and `.orca-planner/workflows/`:

- `producer@1`: `contract[Contract] --> rest[Rest]`. `contract` outputs `contract` and
  writes `api/contract/**`. `rest` outputs `api_done` and writes `api/**`.
- `consumer@1`: `use[Use contract] --> finish[Finish]`. `use` takes input `contract` and
  outputs `client`. `finish` outputs `done`.
- `standalone@1` **(new)**: one task `page` with no inputs but the request, output `page`,
  writes `site/**`.
- `exclusive@1` **(new)**: one task `only`, output `only_out`, writes `shared/**`.

Evidence for a completed task points every output at a real file under `artifacts/`, so the
archived copy exists (AC8).

## T1. Cycle between three plans (AC1)

- **Setup:** program with plans a, b and c, all on `producer@1`, with an extra input
  wired through the edges `a -->|api_done| b`, `b -->|api_done| c` and
  `c -->|api_done| a`.
- **Action:** `program compile cycle.yaml --yes`.
- **Assert:** exit 1; `error.code == "invalid_program"`;
  `{e["plan"] for e in error.metadata.errors} == {"a", "b", "c"}`; and
  `program show cycle` gives `unknown_program`, because nothing was created.

## T2. Unknown output on an edge (AC2)

- **Setup:** `api -->|nope| backend`.
- **Action:** compile.
- **Assert:** exit 1; `invalid_program`; one error with `plan == "api"`,
  `output == "nope"`, and `"producer@1 declares no output 'nope'"` in its message.

## T3. Output-level readiness (AC3, AC4)

- **Setup:**
  - `api` on `producer@1`.
  - `backend` and `frontend` on `consumer@1`.
  - Edges `api -->|contract| backend` and `api -->|contract| frontend`.
- **Action:** claim and complete `api.contract` with evidence.
- **Assert:**
  - `program show svc` ready contains `backend:use` and `frontend:use`.
  - `api.rest` is still `pending`.
  - `instructions --program svc --json` has dispatch steps for plans `{"api", "backend", "frontend"}`, so at least two distinct plans appear.

## T4. Cross-plan write conflict (AC5)

- **Setup:**
  - Plans `left` and `right` on `exclusive@1`, whose task `only` writes `shared/**`.
  - No edge between them, and `left` before `right` in the file.
- **Action:** claim `right:only` before `left:only` has completed.
- **Assert:**
  - Exit 1; `workflow_gate`.
  - The message names `left:only`.
  - After `left:only` completes, the claim succeeds.

## T5. Failure isolation (AC6)

- **Setup (changed):** T3's program plus a fourth plan `site` on `standalone@1`, with no
  edge.
- **Action:** claim `api.contract`, then `task fail`.
- **Assert:**
  - `program show svc` blocked contains `backend:use` and `frontend:use`, each waiting for `api:contract`.
  - `site:page` is in `ready`.

## T6. Idempotent compile (AC7)

- **Action:** compile `svc.yaml` twice, then compile an edited copy (one more plan) with the
  same `id`.
- **Assert:**
  - The outcomes are `saved`, then `unchanged`.
  - The third compile exits 1 with `program_exists`.
  - The store holds exactly the plans of the first file.

## T7. Imported input in the brief (AC8)

- **Setup:** T3 after `api.contract` completes with assignment `contract-1`.
- **Action:** `task brief backend use --json`.
- **Assert:**
  - `result.inputs.contract` ends with `plans/api/evidence/contract/contract-1/contract/contract.md`.
  - The file exists.
  - `result.imports.contract == "api:contract"`.

## T8. Unlabeled edge refused (AC9) (new)

- **Setup:** T3's file with the edge `api --> backend` (no label).
- **Action:** compile.
- **Assert:** exit 1; `invalid_program`; an error whose message contains
  `"edges name the outputs they hand over"`; `program show svc` gives `unknown_program`.

## T9. Compile adopts plans left without their program (R4) (new)

- **Setup:** compile `svc.yaml`, claim and complete `api.contract`, then delete only the
  program record: `programs/svc/` for the file backend, the `programs` and `program_plans`
  rows for SQLite. The plans remain, as after a crash between the plan and program writes.
- **Action:** compile `svc.yaml` again.
- **Assert:** outcome `saved`; `program show svc` lists the three plans; `api.contract` is
  still `completed`.

## T10. Instructions across plans and done (AC4) (new)

- **Setup:** T3 before anything completes.
- **Assert:** `instructions --program svc --json` has a dispatch step for `api` node
  `contract` with `plan == "api"`; `blocked` has an entry with `plan == "backend"`, node `use`,
  waiting for `api:contract`. `instructions` with both a plan ID and `--program` exits 1 with
  `invalid_usage`.
