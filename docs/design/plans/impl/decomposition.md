# Decomposition (implementation)

`feature-tdd` fixes the task's steps: `tests` and `impl` run in parallel against the sealed
contract, then `integrate`, `verify`, `approve`, then `docs` and `conclude` in parallel, then
`merge`. This document splits the work inside those steps.

## Task steps

| Step | Inputs | Outputs | Writes |
| --- | --- | --- | --- |
| tests | contract, acceptance_criteria, test_designs | test_suite | `tests/test_plans.py` (new) only |
| impl | contract, specification | implementation | `src/**`, `pyproject.toml` (one import-linter contract) |
| docs | specification, verification_report | docs | `docs/cheatsheet.md`, `docs/walkthrough.md`, `README.md`, `src/orca_planner/interfaces/cli/guides/orca-planner.md` |
| conclude | request, decomposition, verification_report | conclusion | `docs/design/plans/impl/conclusion.md` |

`tests` and `impl` write disjoint paths, so they run in parallel, each in its own git worktree on
its own branch; `integrate` merges both branches. `docs` and `conclude` write disjoint paths.

**Why `impl` is not split with `step split`.** Split children run in parallel with no order
between them, but P2–P6 below all consume P1's model and P6 consumes P2–P5. A split would need
P1 finished first, which a split cannot express, so it would only add joins. `impl` runs P1–P6
in order inside one step.

**Why `tests` is one step.** All designs share one fixture module and one file; splitting the
file would only add merge points.

## Order inside `impl` (write sets from contract section 0, per review Q1)

| Step definition | Work | Writes |
| --- | --- | --- |
| P1 | Domain: `Plan`, `Link` (output required), `PlanIssue`; `Task.imports` and read helpers; repository ports; unit-of-work type; error classes; import-linter contract | `domain/entities/plan.py`, `domain/entities/task.py`, `domain/repositories/i_plan_repository.py`, `domain/repositories/i_planning_repository.py`, `application/ports/transactions/i_planning_unit_of_work.py`, `exceptions/planning_errors.py`, `pyproject.toml` |
| P2 | Compile: parser port and adapter (unlabeled edge refused), DTOs, `CompilePlanHandler` | `ports/i_plan_parser.py`, `inbound/plan_parser.py`, `dtos/plan_dto.py`, `commands/compile_plan_handler.py` |
| P3 | Storage: plans in both adapters; plan read repository | `outbound/persistence/*`, `ports/read_repositories/i_plan_read_repository.py` |
| P4 | Readiness: `plan_readiness` service; claim and dispatch check in `WorkflowHandler` | `domain/services/plan_readiness.py`, `commands/workflow_handler.py` |
| P5 | Imported inputs in briefs | `queries/step_brief_handler.py`, `dtos/brief_dto.py` |
| P6 | CLI: `plan compile|show`, `instructions --plan`, responses, bootstrap | `interfaces/cli/**`, `queries/show_plan_handler.py`, `queries/plan_instructions_handler.py`, `queries/instructions_handler.py`, `dtos/instructions_dto.py` |
| P7 | Docs (task step `docs`) | see `docs` above |

## Splits and why

- `tests` ∥ `impl`: disjoint writes and both build only against the sealed contract.
- P1 first: every later step definition imports its types.
- P2, P3, P4, P5 are independent of each other given P1 and the sealed contract; inside one
  step they run in sequence, but none waits for another's code.
- P6 last inside `impl`: it wires every handler.
- `docs` ∥ `conclude`: disjoint writes.
