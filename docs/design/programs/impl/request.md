# Implement programs: plans that depend on other plans

## Request

Implement the programs feature designed by the plan `programs`, in
`docs/design/programs/`. A program is a set of plans compiled from one file, linked by the
outputs one plan hands to another, and driven by one coordinator without a person in the loop.
Build it test-first with the `feature-tdd` workflow, under `--no-hitl`.

The design is the starting point: `spec.md`, `test-designs.md`, `decomposition.md`,
`contract.md` and `review.md`. The review left open points; they are settled here, and these
settlements override the design where they differ:

- **Q1, stale decomposition.** Task write sets come from `contract.md` section 0, not from
  `decomposition.md`.
- **Q2, plan-local views (D-007).** `plan show`, `instructions PLAN` and `task brief` stay
  plan-local. The docs say to drive a program with `instructions --program` and
  `program show`; `claim` is the authority.
- **Q3, unlabeled edges (D-008).** Not in the first version. Every edge names at least one
  output. An unlabeled edge is a compile error, "edges name the outputs they hand over". No
  whole-plan links, no `plan:*` blockers.
- **R2, failure versus write order (D-009).** Accepted. A failed task also blocks the tasks
  of other plans that are write-ordered after it, exactly as inside a plan. Spec item 7 is
  read that way.
- **R3, weak test T5.** The unrelated plan `site` runs a project workflow `standalone@1` with
  one task `page` that takes no input but `request` and writes `site/**`.
- **R4, partial file commit.** Covered by adoption (D-012); a test compiles after the plans of
  a program exist without the program and expects `saved`.

## Acceptance criteria

1. Compiling a program whose plans form a cycle is refused with `invalid_program` and names
   every plan in the cycle.
2. An edge naming an output the producing workflow does not declare is refused with the
   producer plan and the output name.
3. After `api` completes its `contract` task, the first task of `backend` that consumes
   `contract` is ready while `api` still has pending tasks.
4. `instructions --program` lists ready steps from two plans in one response.
5. Two plans whose tasks write the same path never have both tasks claimed at once: the later
   claim is refused with `workflow_gate` naming the earlier task.
6. Failing the producer of `contract` blocks `backend` and `frontend` and leaves an unrelated
   plan's ready task ready.
7. Compiling the same program file twice reports `unchanged`; a different file with the same
   ID is refused with `program_exists`.
8. A consumer's brief shows the producer's archived output path from the attempt that
   completed.
9. An unlabeled edge is refused with `invalid_program`.
10. The existing suite, ruff, mypy strict and import-linter still pass, on both storage
    backends.

## Test cases requested

- cycle between three plans
- unknown output on an edge
- output-level readiness while the producer is still running
- program instructions across plans
- cross-plan write conflict
- failure isolation across plans
- idempotent compile, and `program_exists` for a different file
- imported input in the brief
- unlabeled edge refused
- compile adopts plans left without their program

## Paths in scope

- `src/orca_planner/bounded_context/planning/**` (domain, application, infrastructure)
- `src/orca_planner/exceptions/planning_errors.py`
- `src/orca_planner/interfaces/cli/**`
- `tests/**`
- `pyproject.toml` (one import-linter contract)
- `docs/**`, `README.md`, `src/orca_planner/interfaces/cli/guides/orca-planner.md`

Not in scope: `src/orca_planner/shared/mermaid.py`, the step and workflow schema, the
`library` context.
