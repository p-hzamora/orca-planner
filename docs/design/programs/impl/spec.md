# Specification: programs (implementation)

Based on `docs/design/programs/spec.md`, with the review settlements from the request applied.
Changed items are marked **(changed)**.

## Behaviour

A **program** is a set of plans compiled from one file and driven by one coordinator.

1. **Program file.** YAML with `id`, `hitl`, a Mermaid `diagram` whose nodes are plans, and
   `plans: {NODE: {request, workflow, params}}`. An edge `a -->|out| b` means plan `b`
   consumes output `out` of plan `a`. Several outputs: `-->|contract, schema|`. **(changed)** Every
   edge names at least one output; an unlabeled edge is refused with `invalid_program`,
   "edges name the outputs they hand over".
2. **Compile.** `orca-planner program compile FILE --yes` validates the whole file, then
   creates every plan with the program's `hitl`, records the links and seals the program.
   Nothing is created when any check fails.
3. **Links.** A consumed output becomes a plan-level *import*: each task in `b` whose step
   input is `out`, and that no task inside `b` produces, waits for the producing task in `a`.
   It does not wait for the rest of `a`.
4. **Readiness.** A task's blockers are its in-plan blockers plus unfinished producing
   tasks in other plans, plus cross-plan write conflicts (below).
5. **Instructions.** `orca-planner instructions --program ID` returns the steps of every
   plan in one response; each step carries its `plan`. The program is `done` when every plan
   is done.
6. **Write conflicts across plans.** Two tasks in different plans whose `writes` overlap,
   and that are not already ordered by a link, are ordered by program order (the
   topological order of plans, then the plan's own order). Never a cycle.
7. **Failure.** **(changed)** A failed producing task blocks the tasks that consume its outputs,
   directly or through later tasks, and the tasks of other plans write-ordered after it (as
   inside a plan). Unrelated plans keep running.
8. **Inputs read.** A consumer's brief resolves an imported input to the archived evidence
   of the producing task's completed attempt.
9. **HITL.** One value for the program. With `hitl: false`, an unresolved decision in any
   plan refuses the compile and names the plan and node.
10. **Idempotence.** Compiling the same file again returns `unchanged`. A different file
    with the same program ID is refused with `program_exists`.

## Constraints

- Plans stay what they are today. A plan created by a program is an ordinary plan, and every
  `plan` and `task` command still works on it.
- The plan aggregate does not read other plans. Cross-plan blockers are computed by a
  program read model over the plans in one store.
- Both storage backends (file, SQLite). Program state lives in the same store as its plans.
- **(changed)** `plan show`, `instructions PLAN` and `task brief` stay plan-local; `claim` is the
  authority. The docs tell coordinators to use `instructions --program` and `program show`.
- Hexagonal layering and import contracts as today: a new `program` module in the planning
  context, not a new context. It has no library or Typer imports in its domain.
- No change to the step or workflow schema.

## Out of scope

- Plans in different stores or different repositories.
- Changing a sealed program (add or remove plans). Create a new program instead.
- Scheduling limits such as "at most N workers at once". The coordinator decides that.
- Authority grants for actions such as push (the separate O9 idea).
- A backlog of programs.
- **(changed)** Whole-plan links (unlabeled edges).

## Verification of each acceptance criterion

| AC | Verified by |
| --- | --- |
| AC1 | test: three-plan cycle file, `program compile` exit 1, `invalid_program` errors name a, b, c |
| AC2 | test: edge label `nope`, error names producer plan and `nope` |
| AC3 | test: complete `api.contract`; `program show` ready includes `backend.<first consumer>`; `api` still has pending tasks |
| AC4 | test: `instructions --program` JSON has steps whose `plan` are `backend` and `frontend` |
| AC5 | test: two plans writing `shared/**`; claiming the later one first is refused with `workflow_gate` naming the earlier task |
| AC6 | test: fail `api.contract`; `backend` and `frontend` consumers blocked, unrelated plan `site` (workflow `standalone@1`, task `page`) still ready |
| AC7 | test: compile twice gives `unchanged`; edited file gives `program_exists` |
| AC8 | test: brief of the consumer shows `.../plans/api/evidence/contract/contract-1/contract/...` |
| AC9 | test: unlabeled edge `api --> backend`, `invalid_program` with "edges name the outputs they hand over" |
| AC10 | `uv run pytest`, `ruff check`, `mypy`, `lint-imports` exit 0; storage tests run on both backends via the autouse fixture |
