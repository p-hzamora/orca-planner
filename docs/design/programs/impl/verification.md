# Verification report: programs-impl

Integration branch `programs-impl/integration` (merges `a61024b` tests and `f226465` impl, then
`0fc21c0` test fixes), worktree `../plot-worktrees/integration`.

## Checks

| Check | Command | Result |
| --- | --- | --- |
| Tests, both backends | `uv run pytest -q` | 300 passed (276 existing + 24 new: 12 tests × file, sqlite) |
| Format | `uv run ruff format tests` / `src` | unchanged |
| Lint | `uv run ruff check src tests` | All checks passed |
| Types | `uv run mypy` (strict) | no issues in 152 source files |
| Import contracts | `uv run lint-imports` | 7 kept, 0 broken, incl. new "The plan aggregate does not know programs" |
| Design audit | python-suite:ddd-auditor | PASS, no blocking violations (below) |

Format and lint were run directly by the coordinator rather than through the
python-suite:ruff-linter agent; the commands are the same.

## First integrated run

7 of 300 failed. All were test-side bugs, fixed in `0fc21c0`:
- T3, T7, T10 compiled `svc.yaml` without writing it first (missing `service()` call).
- T9 on SQLite looked for `*.db`/`*.sqlite`; the store is `.orca-planner/plans.sqlite3`.

No implementation change was needed.

## Acceptance criteria

| AC | Evidence |
| --- | --- |
| AC1 | `test_cycle_between_three_plans_is_refused_and_nothing_is_created` |
| AC2 | `test_edge_with_unknown_output_names_producer_and_output` |
| AC3 | `test_consumer_is_ready_as_soon_as_the_output_exists` |
| AC4 | `test_consumer_is_ready_as_soon_as_the_output_exists`, `test_program_instructions_name_the_plan_of_every_step` |
| AC5 | `test_overlapping_writes_across_plans_run_one_after_the_other` |
| AC6 | `test_failed_producer_blocks_consumers_but_not_unrelated_plans` |
| AC7 | `test_compile_is_idempotent_and_refuses_a_different_file_with_the_same_id` |
| AC8 | `test_brief_shows_the_archived_output_of_the_producing_attempt` |
| AC9 | `test_unlabeled_edge_is_refused` |
| AC10 | 300 passed on both backends, ruff, mypy, lint-imports above |
| R4 | `test_compile_adopts_plans_left_without_their_program` |

Manual end-to-end run (scratch store, four plans, `site` unrelated): compile `saved`; ready
`api:contract`, `site:page`; each consumer waits on `api:contract`; `instructions --program` lists
steps from `api` and `site` with the program protocol rule 8.

## Design audit (python-suite:ddd-auditor)

PASS on: domain/application purity; plan aggregate imports no program module; cross-plan check
only in `WorkflowHandler` using the pre-claim state; both adapters implement the program ports;
composition-root wiring; error classes and codes per amendment C.1; one `uow.write` in
`CompileProgramHandler`. The auditor's `ddd-check.py` could not find the topology
(`NO_TOPOLOGY`), so layering was checked by grep plus `lint-imports`.

Non-blocking:
1. `compile_program_handler.py:36` `_inputs` returns a tuple typed with `object`.
2. `CompileProgramHandler` is the heaviest handler (compiles, pins, saves).

## Accepted deviations from the contract

1. `library_adapter.py` (outside section F write sets, inside the task's `src/**`):
   `LibraryCatalog.compile` tolerates "no earlier node produces" workflow errors, since the input
   may come from another plan; `Plan.seal` still refuses unsupplied inputs.
2. `Program.check_outputs` runs producer-side checks even when the consumer fails to seal, so a
   wrong output name gives exactly one error.
3. `ProgramInstructionsResponse` lives in `responses/instructions_response.py`.
