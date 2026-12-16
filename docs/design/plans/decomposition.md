# Decomposition

Implementation steps for a later `feature-tdd` task. Each step lists its inputs, outputs and
write scope; a step waits only for an output it consumes or a path it shares.

```mermaid
flowchart TD
  model[P1 Plan model] --> compile[P2 Compile]
  model --> store[P3 Storage]
  model --> readiness[P4 Cross-plan readiness]
  compile --> cli[P6 CLI]
  store --> cli
  readiness --> brief[P5 Imported inputs]
  readiness --> cli
  brief --> cli
  cli --> docs[P7 Docs]
```

| ID | Step | Inputs | Outputs | Writes |
| --- | --- | --- | --- | --- |
| P1 | Plan domain model: `Plan` (id, hitl, tasks, links), `Link` (producer, output, consumer), validation (cycle, unknown task) | spec | `plan_model` | `planning/domain/entities/plan.py` |
| P2 | Compile handler: parse the plan file (reusing `shared.mermaid` with comma labels), compile each task through the existing catalog port, check outputs and decisions, create all tasks and the plan in one write | `plan_model`, contract | `compile_handler` | `planning/application/handlers/commands/compile_plan_handler.py`, `planning/infrastructure/inbound/plan_parser.py` |
| P3 | Storage: `plans` in both adapters, saved in the same write as its tasks | `plan_model` | `plan_store` | `planning/infrastructure/outbound/persistence/*` |
| P4 | Readiness read model: cross-plan blockers (imports, write conflicts in plan order, failure propagation) over the tasks of one plan; claim checks it | `plan_model` | `plan_readiness` | `planning/domain/services/plan_readiness.py`, `planning/application/handlers/commands/workflow_handler.py` |
| P5 | Imported inputs in briefs: resolve an import to the producer's archived evidence | `plan_readiness` | `imported_inputs` | `planning/application/handlers/queries/step_brief_handler.py` |
| P6 | CLI: `plan compile|show`, `instructions --plan`, `plan_exists`/`invalid_plan` errors, responses | `compile_handler`, `plan_store`, `plan_readiness`, `imported_inputs` | `plan_cli` | `interfaces/cli/commands/plan_commands.py`, `instructions_commands.py`, `responses/*`, `exceptions/planning_errors.py` |
| P7 | Docs: cheatsheet, walkthrough variant, guide | `plan_cli` | `plan_docs` | `docs/*`, `interfaces/cli/guides/orca-planner.md` |

## Splits and why

- **P2, P3 and P4 are separate steps.** They share only the model from P1 and write
  disjoint paths, so they run in parallel after P1.
- **P5 is split from P4.** It touches the brief handler, which nothing else in P4 writes.
  It needs only the readiness lookup that resolves which attempt produced an import.
- **P4 is not split further.** Claim checks and readiness share one function, and two steps
  writing the same function would serialize anyway.
- **P6 is one step.** Every CLI file depends on all of P2–P5, and splitting it would only
  add joins.

Parallel width: three steps after P1 (P2, P3, P4), then P5 alongside P2 and P3 if they are
still running.
