# Decomposition

Implementation tasks for a later `feature-tdd` plan. Each task lists its inputs, outputs and
write scope; a task waits only for an output it consumes or a path it shares.

```mermaid
flowchart TD
  model[P1 Program model] --> compile[P2 Compile]
  model --> store[P3 Storage]
  model --> readiness[P4 Cross-plan readiness]
  compile --> cli[P6 CLI]
  store --> cli
  readiness --> brief[P5 Imported inputs]
  readiness --> cli
  brief --> cli
  cli --> docs[P7 Docs]
```

| ID | Task | Inputs | Outputs | Writes |
| --- | --- | --- | --- | --- |
| P1 | Program domain model: `Program` (id, hitl, plans, links), `Link` (producer, output, consumer), validation (cycle, unknown plan) | spec | `program_model` | `planning/domain/entities/program.py` |
| P2 | Compile handler: parse the program file (reusing `shared.mermaid` with comma labels), compile each plan through the existing catalog port, check outputs and decisions, create all plans and the program in one write | `program_model`, contract | `compile_handler` | `planning/application/handlers/commands/compile_program_handler.py`, `planning/infrastructure/inbound/program_parser.py` |
| P3 | Storage: `programs` in both adapters, saved in the same write as its plans | `program_model` | `program_store` | `planning/infrastructure/outbound/persistence/*` |
| P4 | Readiness read model: cross-plan blockers (imports, write conflicts in program order, failure propagation) over the plans of one program; claim checks it | `program_model` | `program_readiness` | `planning/domain/services/program_readiness.py`, `planning/application/handlers/commands/workflow_handler.py` |
| P5 | Imported inputs in briefs: resolve an import to the producer's archived evidence | `program_readiness` | `imported_inputs` | `planning/application/handlers/queries/task_brief_handler.py` |
| P6 | CLI: `program compile|show`, `instructions --program`, `program_exists`/`invalid_program` errors, responses | `compile_handler`, `program_store`, `program_readiness`, `imported_inputs` | `program_cli` | `interfaces/cli/commands/program_commands.py`, `instructions_commands.py`, `responses/*`, `exceptions/planning_errors.py` |
| P7 | Docs: cheatsheet, walkthrough variant, guide | `program_cli` | `program_docs` | `docs/*`, `interfaces/cli/guides/orca-planner.md` |

## Splits and why

- **P2, P3 and P4 are separate tasks.** They share only the model from P1 and write
  disjoint paths, so they run in parallel after P1.
- **P5 is split from P4.** It touches the brief handler, which nothing else in P4 writes.
  It needs only the readiness lookup that resolves which attempt produced an import.
- **P4 is not split further.** Claim checks and readiness share one function, and two tasks
  writing the same function would serialize anyway.
- **P6 is one task.** Every CLI file depends on all of P2–P5, and splitting it would only
  add joins.

Parallel width: three tasks after P1 (P2, P3, P4), then P5 alongside P2 and P3 if they are
still running.
