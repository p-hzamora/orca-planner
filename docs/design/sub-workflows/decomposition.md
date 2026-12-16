# Decomposition

Implementation steps for a later `feature-tdd` task. Paths are relative to
`src/orca_planner/` unless they start with `docs/` or `tests/`. Each step lists inputs,
outputs and writes; a step waits only for an output it consumes or a path it shares.
Lesson from `plans`: the contract may still move a write set; if it does, `contract.md`
§0 wins over this table.

```mermaid
flowchart TD
  S1[S1 Mermaid subroutine + subgraph] --> S3[S3 YAML codec]
  S2[S2 Composition model] --> S3
  S2 --> S4[S4 Expansion + bindings]
  S5[S5 Task bindings] --> S4
  S2 --> S6[S6 Store rules]
  S1 --> S7[S7 Drawing]
  S2 --> S7
  S4 --> S8[S8 Plan outputs]
  S3 --> S9[S9 CLI]
  S4 --> S9
  S6 --> S9
  S7 --> S9
  S8 --> S9
  S9 --> S10[S10 Docs]
```

| ID | Step | Inputs | Outputs | Writes |
| --- | --- | --- | --- | --- |
| S1 | Mermaid: parse `id[[Label]]` as kind `workflow`; render a nested `subgraph` with `.` → `__` ID mapping | spec | `mermaid_subroutine` | `shared/mermaid.py` |
| S2 | Composition model: `WorkflowRef` (`workflow:ID@V`), node kind `workflow`, `WorkflowNode.outputs` rename map, `Workflow.inputs/outputs`; pure domain service that builds the instance tree from a workflow lookup and checks cycles, params forwarding, contexts, published outputs, clashes, `needs_human` by path | spec, contract | `composition` | `bounded_context/workflow/domain/entities/workflow.py`, `bounded_context/workflow/domain/entities/step.py` (ref parsing only), `bounded_context/workflow/domain/services/composition.py` (new) |
| S3 | YAML codec: read/write `inputs`, `outputs`, node `outputs`, `workflow:` refs; refuse step-only fields on workflow nodes | `mermaid_subroutine`, `composition` | `workflow_codec` | `bounded_context/workflow/infrastructure/outbound/yaml_workflows.py` |
| S4 | Expansion: `WorkflowCatalog.compile` flattens the tree into prefixed steps and gates, wires entry/exit edges, computes `bindings`, returns every expanded `ID@V` to pin and the instance map for run records | `composition`, `task_bindings` | `expansion` | `bounded_context/planning/infrastructure/outbound/workflow/workflow_adapter.py`, `bounded_context/planning/application/ports/i_workflows.py`, `bounded_context/planning/application/handlers/commands/create_task_handler.py` |
| S5 | Task bindings: optional `bindings` on step definitions; `Task.artifacts` and `_missing_inputs` read them when present; both persistence adapters round-trip them and read old records | spec, contract | `task_bindings` | `bounded_context/planning/domain/entities/step.py`, `bounded_context/planning/domain/entities/task.py`, `bounded_context/planning/application/dtos/step_dto.py`, `bounded_context/planning/infrastructure/outbound/persistence/*` |
| S6 | Store rules: `promote` refuses draft sub-workflows (`drafts`), `export` bundles the tree, workflow-to-workflow usage makes `delete` refuse `in_use` and `edit` version, run records per instance | `composition` | `store_rules` | `bounded_context/workflow/application/handlers/workflow_handlers.py` (promote, export, delete, edit, record_run), `bounded_context/workflow/infrastructure/outbound/yaml_steps.py` (usage scan) |
| S7 | Drawing: collapsed and expanded Mermaid for a workflow tree and for a task with statuses; path validation for `--expand` | `mermaid_subroutine`, `composition` | `drawing` | `bounded_context/workflow/domain/services/drawing.py` (new), `bounded_context/planning/application/handlers/queries/task_drawing_handler.py` (new) |
| S8 | Plan outputs: a plan edge may only name global-context outputs | `expansion` | `plan_outputs` | `bounded_context/planning/application/handlers/commands/compile_plan_handler.py` |
| S9 | CLI: `--expand PATH|all` on `workflow show` and `task show`; `needs_human` by path; brief title `in ID@V`; error metadata (`drafts`, chain) | `workflow_codec`, `expansion`, `store_rules`, `drawing`, `plan_outputs` | `sub_workflow_cli` | `interfaces/cli/commands/workflow_commands.py`, `task_commands.py`, `interfaces/cli/responses/*`, `interfaces/cli/bootstrap.py`, `bounded_context/workflow/application/dtos/workflow_dto.py`, `bounded_context/workflow/domain/services/brief.py` |
| S10 | Docs: workflows reference, cheatsheet, design doc "Sub-workflows" section, guide, a `jira-workflow` example using `feature-tdd` | `sub_workflow_cli` | `sub_workflow_docs` | `docs/**`, `skill_guides/**`, `README.md`, `examples/**`, `interfaces/cli/guides/orca-planner.md` |

Tests (`tests/test_sub_workflows.py`, one file, one shared fixture) are written by the
feature-tdd `tests` step in parallel with all of S1-S9, against the contract only.

## Splits and why

- **S1, S2 and S5 start at once.** Parser syntax, the composition rules and the task's
  binding read path share no file and no output: each only needs the contract.
- **S2 is one step.** Cycle checks, param forwarding, context resolution and clash detection
  all walk the same instance tree; splitting it would have two steps writing one module.
- **S5 is split from S4.** The task aggregate must not know about workflows (it only reads
  bindings), and its persistence change is independent; S4 consumes it.
- **S6 is split from S7.** Both read the composition tree, but S6 writes the workflow
  handlers and the usage scan, S7 writes two new modules. Drawing is kept out of
  `workflow_handlers.py` (where `render_mermaid` lives today) exactly so the two do not share
  a file; S9 rewires `render_mermaid` callers.
- **S8 is separate.** It touches only the plan compile handler and needs the expansion
  result, not the CLI.
- **S9 is one step.** Every CLI file depends on S3, S4, S6, S7 and S8.
- **Tests are one step,** as in `plans-impl` and `step-usage`: one fixture module, one file.

Parallel width: three steps first (S1, S2, S5), then up to four (S3, S4, S6, S7) once S2
lands, plus the tests step throughout.
