# Specification: plans (implementation)

Based on `docs/design/plans/spec.md`, with the review settlements from the request applied.
Changed items are marked **(changed)**.

## Behaviour

A **plan** is a set of tasks compiled from one file and driven by one coordinator.

1. **Plan file.** YAML with `id`, `hitl`, a Mermaid `diagram` whose nodes are tasks, and
   `tasks: {NODE: {request, workflow, params}}`. An edge `a -->|out| b` means task `b`
   consumes output `out` of task `a`. Several outputs: `-->|contract, schema|`. **(changed)** Every
   edge names at least one output; an unlabeled edge is refused with `invalid_plan`,
   "edges name the outputs they hand over".
2. **Compile.** `orca-planner plan compile FILE --yes` validates the whole file, then
   creates every task with the plan's `hitl`, records the links and seals the plan.
   Nothing is created when any check fails.
3. **Links.** A consumed output becomes a plan-level *import*: each step in `b` whose step definition
   input is `out`, and that no step inside `b` produces, waits for the producing step in `a`.
   It does not wait for the rest of `a`.
4. **Readiness.** A step's blockers are its in-plan blockers plus unfinished producing
   steps in other tasks, plus cross-plan write conflicts (below).
5. **Instructions.** `orca-planner instructions --plan ID` returns the step definitions of every
   task in one response; each step definition carries its `task`. The plan is `done` when every task
   is done.
6. **Write conflicts across tasks.** Two steps in different tasks whose `writes` overlap,
   and that are not already ordered by a link, are ordered by plan order (the
   topological order of tasks, then the task's own order). Never a cycle.
7. **Failure.** **(changed)** A failed producing step blocks the steps that consume its outputs,
   directly or through later steps, and the steps of other tasks write-ordered after it (as
   inside a task). Unrelated tasks keep running.
8. **Inputs read.** A consumer's brief resolves an imported input to the archived evidence
   of the producing step's completed attempt.
9. **HITL.** One value for the plan. With `hitl: false`, an unresolved decision in any
   task refuses the compile and names the task and node.
10. **Idempotence.** Compiling the same file again returns `unchanged`. A different file
    with the same plan ID is refused with `plan_exists`.

## Constraints

- Tasks stay what they are today. A task created by a plan is an ordinary task, and every
  `task` and `step` command still works on it.
- The task aggregate does not read other tasks. Cross-plan blockers are computed by a
  plan read model over the tasks in one store.
- Both storage backends (file, SQLite). Plan state lives in the same store as its tasks.
- **(changed)** `task show`, `instructions TASK` and `step brief` stay plan-local; `claim` is the
  authority. The docs tell coordinators to use `instructions --plan` and `plan show`.
- Hexagonal layering and import contracts as today: a new `plan` module in the planning
  context, not a new context. It has no library or Typer imports in its domain.
- No change to the step definition or workflow schema.

## Out of scope

- Tasks in different stores or different repositories.
- Changing a sealed plan (add or remove tasks). Create a new plan instead.
- Scheduling limits such as "at most N workers at once". The coordinator decides that.
- Authority grants for actions such as push (the separate O9 idea).
- A backlog of plans.
- **(changed)** Whole-plan links (unlabeled edges).

## Verification of each acceptance criterion

| AC | Verified by |
| --- | --- |
| AC1 | test: three-plan cycle file, `plan compile` exit 1, `invalid_plan` errors name a, b, c |
| AC2 | test: edge label `nope`, error names producer task and `nope` |
| AC3 | test: complete `api.contract`; `plan show` ready includes `backend.<first consumer>`; `api` still has pending steps |
| AC4 | test: `instructions --plan` JSON has step definitions whose `task` are `backend` and `frontend` |
| AC5 | test: two tasks writing `shared/**`; claiming the later one first is refused with `workflow_gate` naming the earlier step |
| AC6 | test: fail `api.contract`; `backend` and `frontend` consumers blocked, unrelated task `site` (workflow `standalone@1`, step `page`) still ready |
| AC7 | test: compile twice gives `unchanged`; edited file gives `plan_exists` |
| AC8 | test: brief of the consumer shows `.../tasks/api/evidence/contract/contract-1/contract/...` |
| AC9 | test: unlabeled edge `api --> backend`, `invalid_plan` with "edges name the outputs they hand over" |
| AC10 | `uv run pytest`, `ruff check`, `mypy`, `lint-imports` exit 0; storage tests run on both backends via the autouse fixture |
