# Implementing Plot

A user should be able to leave after planning with a capable agent and come back to completed, verifiable work from less expensive executors. Each handoff must stand on its own. Plot owns the saved record and the rules for advancing it. The planner supplies the detail and the orchestrator decides where to send eligible work.

## Walkthrough to build toward

Use “add CSV import” as the acceptance scenario. The user asks for cases covering duplicate rows and an empty file. The planner captures that request, writes a specification with constraints and acceptance criteria, and describes both checks. It decomposes the work into a parser and independent fixture preparation, followed by an import command that needs both. The orchestrator dispatches the first two in parallel. A new orchestrator session can recover their assignments and deliver their outputs to the third executor. The user can trace the final result back to both requested cases. Repeat the walkthrough with no requested tests and verify the test-design step definition is skipped.

## Execution order and handoffs

| ID | Deliverable and implementation scope | Depends on | Acceptance evidence |
| --- | --- | --- | --- |
| P1 | Bootstrap the Python package and implement durable intake, specification, requested test cases, and resume. Preserve supplied documents and derive the next step from saved facts. | — | From separate CLI processes, create a task, reject an out-of-order test design, save its specification, and show exactly which cases still need a design. A task with zero cases goes straight to decomposition. |
| P2 | Add step decomposition. Give each step a stable ID, objective, instructions, relevant paths or inputs, constraints, expected outputs, and observable completion criteria. Support declaring prerequisite step IDs and sealing the graph before dispatch. | P1 | Missing prerequisites, cycles, and incomplete handoffs prevent sealing. A sealed task with two independent steps and one join exposes both roots as ready and identifies both blockers on the join. |
| P3 | Export a self-contained executor brief from the sealed task. Include original intent, applicable specification and requested checks, step instructions, and the actual outputs of completed prerequisites. | P2 | An executor with only the exported brief can identify its inputs, permitted scope, deliverables, and verification step definitions. The join brief contains both upstream results. |
| P4 | Implement step claims, completion with evidence, failure, and explicit retry. Record the assignment and attempt. Compute readiness inside the same transaction that claims a step. | P2 | In a race for one step exactly one claim succeeds. Restart preserves the claim. A failed prerequisite blocks the join. Retrying and completing it releases the join once. |
| P5 | Connect the orchestrator to Orca. Map claims to worker dispatches and worktrees, persist Orca identifiers, and reconcile interrupted dispatches before retrying. Declare any GUI verification in the step brief and use Orca computer use when required. | P3, P4 | Run both root steps in separate worktrees, restart the coordinator after dispatch, recover both assignments without duplicate workers, and dispatch the join only when both results are recorded. |
| P6 | Implement review, revision, and closeout. Map acceptance criteria and user-requested cases to evidence, preserve prior attempts, and invalidate affected downstream work when a reviewed spec changes. | P3, P4 | Missing evidence keeps the task open. A changed requirement reopens affected work. A final report links each requested check and deliverable to its evidence and records the review outcome. |
| P7 | Exercise the complete workflow and write the orchestrator and executor usage guides against the installed commands. | P5, P6 | Run the CSV scenario from a clean checkout, including a failed worker and a fresh-session resume. Compare its final report with the initial request. Repeat without requested tests. |

P3 and P4 can proceed in parallel once P2 defines the step and output contracts. P5 and P6 can proceed in parallel once P3 and P4 pass. For each milestone, start with the listed acceptance scenario, implement the smallest public commands that satisfy it, and record the passing checks here before moving on.

## Implementation decisions

- Apply the ddd-interface-cli and ddd-hexagonal-python contracts to each milestone. Commands translate input to commands or queries, call handlers built for that invocation, and render public response models from DTOs. Run the import-boundary checks and test JSON, exit codes, and retry behavior before marking a milestone complete.
- Use a local SQLite file for the first release. One coordinator can share it across CLI invocations and identify a task by ID. Orca workers will receive exported briefs and return results to the coordinator. They need no access to the coordinator's filesystem.
- Capture the user's requested tests explicitly at intake. A case needs a design before decomposition and execution evidence at review. The planner is responsible for faithfully capturing the user's words and judging whether a design addresses them.
- Keep orchestration separate from task state. The first four milestones can be verified without launching agents. Runtime integration belongs in P5.

## Progress

- P1 complete. The v0.2 CLI uses application handlers and a transactional SQLite adapter. Contract tests exercise in-process parsing, configuration, confirmation, errors, retries and v0.1 databases. Subprocess tests cover concurrent updates and fresh-session resume. Ruff and strict mypy pass. The wheel was installed in a fresh environment and its installed command created, specified, and resumed a task.
- P2 complete. The CLI rejects missing prerequisites and cycles, preserves editable drafts, seals valid graphs, and reports ready steps and blockers. P3 exports the full request, specification, requested checks, step definition, and upstream output map. P4 complete. A two-process race awarded exactly one claim. A stale report was rejected after retry, and completion released the join with both upstream outputs.
- P5 in progress. `plot orca dispatch` and `plot orca reconcile` save the dispatch intent before launching, then attach the Orca receipt. `tests/test_orca.py` drives the CLI against a fake Orca executable (`ORCA_CLI_COMMAND`). Covered: both roots dispatched, a repeated dispatch from a fresh process starts no second worker, a lost receipt is recovered by `reconcile` or a repeated dispatch, a conflicting placement is refused, a failed worker is retried under a new assignment, and the join is refused until both results are recorded. Its brief then carries both upstream outputs. The live Orca run `run_de941e1c413a` started both roots in separate worktrees, and both succeeded. Still open: record those results in Plot, then dispatch the join live. A launch that never reached Orca cannot be reconciled. Fail the attempt, retry it, and dispatch under a new assignment. P6–P7 pending.

## Next: orca-planner (O1–O8)

The design in [docs/design/orca-planner.md](docs/design/orca-planner.md) was agreed on
2026-12-06. Plot becomes orca-planner: reusable, versioned step definitions and workflows (decision
diagrams), maximal parallelism, a required human-in-the-loop flag, pluggable storage and
memory, and stored conclusions.

- **P5 complete (2026-12-06).** Live Orca run `run_4858a31716f9`: orca-planner dispatched
  the `parser` and `fixtures` roots as two Claude workers in separate new worktrees at once.
  A repeated dispatch from a fresh process returned `unchanged` and started no second worker,
  and `orca reconcile` found the saved dispatch. Dispatching the `import` join was refused
  until both results were recorded. Completing the roots archived their outputs under
  `tasks/csv/evidence/`, the join brief pointed at those copies, and the join worker reported
  `dup.csv: 2` and `empty.csv: 0`. The task reached review with every transition, dispatch
  and workspace in its event log. Worker calls now pass `--environment local`.
- **P6 and P7 are superseded.** Review, revision and closeout become library step definitions (verify,
  docs, conclude). The end-to-end walkthrough is part of O5–O7.

| ID | Deliverable | Depends on | Acceptance evidence |
| --- | --- | --- | --- |
| O1 | Rename to `orca-planner` (package `orca_planner`), drop v0.1/v0.2 compatibility | — | Installed `orca-planner` command passes the existing suite; no `plot` imports remain |
| O2 | Storage port with file (default) and SQLite adapters, selected in `.orca-planner/config.toml` | O1 | One contract suite (claim race, resume, retry) passes on both adapters |
| O3 | Step definition library: schema, `step-definition` commands, versioning, fixed brief layout, built-in starter step definitions | O1 | Editing a pinned step definition creates a new version; a brief renders the step definition prompt verbatim in the fixed sections; missing required skills are reported |
| O4 | Workflow library: harness nodes with `uses`, `workflow` commands, decision `resolve` rules | O1 | `feature-tdd` validates and renders as Mermaid; an unknown step definition version or an unresolvable decision is rejected with the node name |
| O5 | Tasks from workflows: pinning, required `--hitl`/`--no-hitl`, params, declared outputs; intake/specify/test-design as library step definitions | O3, O4 | Omitting the HITL flag exits 2; `--no-hitl` refuses to seal with an open decision; completion without a declared output is refused |
| O6 | Parallelism: ready set from data dependencies and write conflicts, unnecessary-edge lint, tracked splits | O5 | docs and conclude are ready together after verify; overlapping `writes` serialize; a split step shows `split_from` and its parent completes only with all children |
| O7 | Reuse: user and built-in layers, run statistics, `promote`, `export`/`import` | O5 | Promotion is refused without a run that passed verify and finished; a bundle imports into another project and refuses a conflicting version |
| O8 | Memory port (file, none, command) and conclusion format | O5 | A noesis-style command adapter receives the conclusion; a failing adapter logs a warning and does not block the task |

O2 can be built alongside O3 and O4, which can be built in parallel with each other. O6, O7
and O8 can proceed in parallel once O5 passes.

Progress:

- O1 complete. The package is `orca_planner` and the command `orca-planner` (version 0.3.0).
  Task commands live only under `orca-planner task`; the legacy top-level aliases and the
  v0.1 database test are gone. The default store is `.orca-planner/tasks.sqlite3`, selected by
  `--store`, `ORCA_PLANNER_STORE` or a settings file. Ruff, strict mypy, the import contracts
  and all 49 tests pass, and the installed command creates a task from a clean directory.
- O2 complete. Storage is chosen per setting by `--backend`/`--store`, the environment, a
  settings file, or `[storage]` in `.orca-planner/config.toml`; file is the default. The file
  adapter keeps one `task.json` per task, serializes writers with `flock` on the store and
  replaces documents atomically, so readers never see a partial task. Task IDs are now
  portable path segments (`invalid_id`). The whole suite runs against both backends, and
  `tests/test_storage.py` holds the adapter contract: round trip, unknown store and task,
  rollback of a failed use case, and four processes appending forty updates without a loss.
  The existing two-process claim race also passes on the file backend.
- O3 complete. A new `library` bounded context holds step definitions: validated entities with fixed
  prompts, declared inputs, outputs, writes, forbidden reads, required skills and agents,
  parameters and done-when checks. `step-definition create|edit|show|list|validate|brief` work on the
  project, user and built-in libraries, with one YAML file per version. Editing a pinned
  version writes the next one; editing a built-in step definition overrides it in the project. Briefs use
  the fixed section layout and reject unknown or missing parameters. A configurable probe
  reports missing skills and agents. Fifteen starter step definitions ship in the wheel. Import
  contracts keep the library core free of Typer, YAML and the planning context.
- O4 complete. Workflows live in the same layered library as step definitions. The Mermaid subset moved
  to `orca_planner.shared.mermaid` and serves both harnesses and workflows. Validation
  rejects unpinned or unknown step definition versions, shape and kind mismatches, undeclared `with`
  parameters and `resolve` rules naming unknown branches or parameters, each with its node
  name. `workflow create|edit|show|list|validate` work like the `step-definition` commands; `show
  --mermaid` renders each node with its step definition version. The built-in `feature-tdd@1`
  validates, and step definitions now report the workflow versions that pin them.
- O5 complete. `plan create ID REQUEST --workflow X[@V] (--hitl|--no-hitl) [--param K=V]`
  compiles the workflow into steps and gates through a planning port to the library, records
  the pin under `.orca-planner/pins/` and seals the task. The specification and test-case
  flow is gone: intake, specify and test-design are ordinary library step definitions. Steps
  carry their step definition, resolved parameters, write scope and required skills and
  agents. Without a human, decisions must have a `resolve` rule and approvals pass once
  their prerequisites complete; a person cannot force such an approval. Briefs render in
  the library's fixed layout and fill declared inputs from the nearest upstream output.
- O6 complete. A step's blockers are its unfinished prerequisites plus unfinished earlier
  steps, in dependency order, whose `writes` overlap and that are not already ordered with
  it, so the extra waits never form a cycle. Sealing a task and validating a workflow reject
  step definition inputs that no ancestor produces; `workflow validate` warns about task-to-task edges
  with no shared data or write paths. `step split` records `split_from` on each child and
  the reason and children on the parent, which completes with their merged outputs.
- O7 complete. Finishing a task built from a workflow records a run under
  `.orca-planner/runs/<workflow>@<version>/`, after the task is saved. `workflow show`
  reports started, finished and passed runs and failed attempts. `workflow promote` refuses
  until a finished run completed a `verify` step definition; promoting a built-in version writes a
  tested project copy. `workflow export` bundles the workflow with its pinned step definitions;
  `workflow import` writes all new versions or none and reports `bundle_conflict` for a
  version that exists with different content.
- O8 complete. Planning owns a memory port with file, none and command adapters chosen by
  `[memory]` in the project config. The brief of a `plan` step recalls up to five
  conclusions for the request. Completing a `conclude` step reads the file named by its
  `conclusion` output, checks the four sections and outcome, and remembers the normalised
  Markdown with the task and workflow in its front matter. Failures, including a malformed
  conclusion, become `warnings` in the result and never block the task.
- Evidence archive complete: file outputs are copied under `tasks/<id>/evidence/` on
  completion. `workflow validate` accepts a saved workflow and `workflow list --status`
  filters by status.
- Event log complete. Each write diffs the task before and after the command and appends
  the transitions to `tasks/<id>/events.jsonl` (file) or an `events` table (SQLite) in the
  same write; memory warnings are logged too. `task events ID` prints them.

## Starting P2 from a fresh session

Read the P1 examples in README.md and run `uv run pytest` before changing the workflow. Extend the planning aggregate under `src/plot/bounded_context/planning/domain/`. Place the use cases in `application/handlers/`, behind the existing repository and transaction ports. Add SQLite persistence under `infrastructure/outbound/persistence/`. Expose the use cases through the CLI bootstrap, command modules and versioned responses in `src/plot/interfaces/cli/`. Run `uv run lint-imports` alongside the tests. Extend the saved model with defaults so a P1 task still loads.

Begin with three failing command-level examples in `tests/test_cli.py`:

1. Try to add a step to a task with a missing requested test design. The command should name the blocking case and leave the task unchanged.
2. On a task ready for decomposition, add parser, fixtures, and import steps with complete instructions and criteria. Declare parser and fixtures as prerequisites of import. Seal the graph, reopen it in a fresh process, and list exactly parser and fixtures as ready.
3. Try to seal tasks with a missing dependency and a cycle. Report the offending step IDs, leave each task editable, correct the edges, and seal successfully. Sealing freezes the handoff contents that P3 and P4 will consume.

Deliver the saved step schema, JSON examples for a ready step and a blocked step, and passing installed-command tests. P2 ends at readiness discovery. Worker claims begin in P4.
