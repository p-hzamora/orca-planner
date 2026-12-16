# Implement plans: tasks that depend on other tasks

## Request

Implement the plans feature designed by the task `plans`, in
`docs/design/plans/`. A plan is a set of tasks compiled from one file, linked by the
outputs one task hands to another, and driven by one coordinator without a person in the loop.
Build it test-first with the `feature-tdd` workflow, under `--no-hitl`.

The design is the starting point: `spec.md`, `test-designs.md`, `decomposition.md`,
`contract.md` and `review.md`. The review left open points; they are settled here, and these
settlements override the design where they differ:

- **Q1, stale decomposition.** Step write sets come from `contract.md` section 0, not from
  `decomposition.md`.
- **Q2, plan-local views (D-007).** `task show`, `instructions TASK` and `step brief` stay
  plan-local. The docs say to drive a plan with `instructions --plan` and
  `plan show`; `claim` is the authority.
- **Q3, unlabeled edges (D-008).** Not in the first version. Every edge names at least one
  output. An unlabeled edge is a compile error, "edges name the outputs they hand over". No
  whole-plan links, no `task:*` blockers.
- **R2, failure versus write order (D-009).** Accepted. A failed step also blocks the steps
  of other tasks that are write-ordered after it, exactly as inside a task. Spec item 7 is
  read that way.
- **R3, weak test T5.** The unrelated task `site` runs a project workflow `standalone@1` with
  one step `page` that takes no input but `request` and writes `site/**`.
- **R4, partial file commit.** Covered by adoption (D-012); a test compiles after the tasks of
  a plan exist without the plan and expects `saved`.

## Acceptance criteria

1. Compiling a plan whose tasks form a cycle is refused with `invalid_plan` and names
   every task in the cycle.
2. An edge naming an output the producing workflow does not declare is refused with the
   producer task and the output name.
3. After `api` completes its `contract` step, the first step of `backend` that consumes
   `contract` is ready while `api` still has pending steps.
4. `instructions --plan` lists ready step definitions from two tasks in one response.
5. Two tasks whose steps write the same path never have both steps claimed at once: the later
   claim is refused with `workflow_gate` naming the earlier step.
6. Failing the producer of `contract` blocks `backend` and `frontend` and leaves an unrelated
   task's ready step ready.
7. Compiling the same plan file twice reports `unchanged`; a different file with the same
   ID is refused with `plan_exists`.
8. A consumer's brief shows the producer's archived output path from the attempt that
   completed.
9. An unlabeled edge is refused with `invalid_plan`.
10. The existing suite, ruff, mypy strict and import-linter still pass, on both storage
    backends.

## Test cases requested

- cycle between three tasks
- unknown output on an edge
- output-level readiness while the producer is still running
- plan instructions across tasks
- cross-plan write conflict
- failure isolation across tasks
- idempotent compile, and `plan_exists` for a different file
- imported input in the brief
- unlabeled edge refused
- compile adopts tasks left without their plan

## Paths in scope

- `src/orca_planner/bounded_context/planning/**` (domain, application, infrastructure)
- `src/orca_planner/exceptions/planning_errors.py`
- `src/orca_planner/interfaces/cli/**`
- `tests/**`
- `pyproject.toml` (one import-linter contract)
- `docs/**`, `README.md`, `src/orca_planner/interfaces/cli/guides/orca-planner.md`

Not in scope: `src/orca_planner/shared/mermaid.py`, the step definition and workflow schema, the
`library` context.
