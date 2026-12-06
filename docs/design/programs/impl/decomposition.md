# Decomposition (implementation)

`feature-tdd` fixes the plan's tasks: `tests` and `impl` run in parallel against the sealed
contract, then `integrate`, `verify`, `approve`, then `docs` and `conclude` in parallel, then
`merge`. This document splits the work inside those tasks.

## Plan tasks

| Task | Inputs | Outputs | Writes |
| --- | --- | --- | --- |
| tests | contract, acceptance_criteria, test_designs | test_suite | `tests/test_programs.py` (new) only |
| impl | contract, specification | implementation | `src/**`, `pyproject.toml` (one import-linter contract) |
| docs | specification, verification_report | docs | `docs/cheatsheet.md`, `docs/walkthrough.md`, `README.md`, `src/orca_planner/interfaces/cli/guides/orca-planner.md` |
| conclude | request, decomposition, verification_report | conclusion | `docs/design/programs/impl/conclusion.md` |

`tests` and `impl` write disjoint paths, so they run in parallel, each in its own git worktree on
its own branch; `integrate` merges both branches. `docs` and `conclude` write disjoint paths.

**Why `impl` is not split with `task split`.** Split children run in parallel with no order
between them, but P2–P6 below all consume P1's model and P6 consumes P2–P5. A split would need
P1 finished first, which a split cannot express, so it would only add joins. `impl` runs P1–P6
in order inside one task.

**Why `tests` is one task.** All designs share one fixture module and one file; splitting the
file would only add merge points.

## Order inside `impl` (write sets from contract section 0, per review Q1)

| Step | Work | Writes |
| --- | --- | --- |
| P1 | Domain: `Program`, `Link` (output required), `ProgramIssue`; `Plan.imports` and read helpers; repository ports; unit-of-work type; error classes; import-linter contract | `domain/entities/program.py`, `domain/entities/plan.py`, `domain/repositories/i_program_repository.py`, `domain/repositories/i_planning_repository.py`, `application/ports/transactions/i_planning_unit_of_work.py`, `exceptions/planning_errors.py`, `pyproject.toml` |
| P2 | Compile: parser port and adapter (unlabeled edge refused), DTOs, `CompileProgramHandler` | `ports/i_program_parser.py`, `inbound/program_parser.py`, `dtos/program_dto.py`, `commands/compile_program_handler.py` |
| P3 | Storage: programs in both adapters; program read repository | `outbound/persistence/*`, `ports/read_repositories/i_program_read_repository.py` |
| P4 | Readiness: `program_readiness` service; claim and dispatch check in `WorkflowHandler` | `domain/services/program_readiness.py`, `commands/workflow_handler.py` |
| P5 | Imported inputs in briefs | `queries/task_brief_handler.py`, `dtos/brief_dto.py` |
| P6 | CLI: `program compile|show`, `instructions --program`, responses, bootstrap | `interfaces/cli/**`, `queries/show_program_handler.py`, `queries/program_instructions_handler.py`, `queries/instructions_handler.py`, `dtos/instructions_dto.py` |
| P7 | Docs (plan task `docs`) | see `docs` above |

## Splits and why

- `tests` ∥ `impl`: disjoint writes and both build only against the sealed contract.
- P1 first: every later step imports its types.
- P2, P3, P4, P5 are independent of each other given P1 and the sealed contract; inside one
  task they run in sequence, but none waits for another's code.
- P6 last inside `impl`: it wires every handler.
- `docs` ∥ `conclude`: disjoint writes.
