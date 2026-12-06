# Programs: plans that depend on other plans

## Problem

orca-planner runs one plan per request. Inside a plan, tasks form a dependency graph and run in
parallel. Between plans there is nothing: a software architect who splits a service into
backend, frontend and end-to-end plans cannot say that the frontend needs the backend's API
contract, cannot run the plans from one coordinator loop, and has to come back after each plan
to start the next one.

## What I want

A **program**: a set of plans declared in one file, linked by the outputs one plan hands to
another, compiled and sealed at once, and driven to the end by one coordinator without a person
in the loop.

- Links name an output, not a whole plan: `backend` may start as soon as `api` has completed
  the task that produces `contract`, while the rest of `api` is still running.
- The program file is a Mermaid diagram of plans, like a harness is a diagram of tasks, with
  edge labels naming the output handed over.
- `instructions` for the program lists the ready steps of every plan at once.
- Overlapping `writes` across plans serialize, the same rule as inside a plan.
- A failure blocks only what consumes the failed output.
- A consumer reads the archived evidence of the exact producing attempt.
- `--no-hitl` is decided for the whole program; an unresolved decision in any plan refuses
  the compile up front.

## Acceptance criteria

1. Compiling a program with a cycle between plans is refused and names every plan in it.
2. An edge naming an output the producing workflow does not declare is refused with the
   plan and output names.
3. After `api` completes its `contract` task, the first task of `backend` that consumes
   `contract` is ready while `api` still has pending tasks.
4. Program instructions list ready steps from two plans in one response.
5. Two plans whose tasks write the same path never have both tasks claimed at once.
6. Failing the producer of `contract` blocks `backend` and `frontend`, and leaves an
   unrelated plan's ready tasks ready.
7. Compiling the same program file twice reports `unchanged`; a different file with the same
   ID is refused.
8. A consumer's brief shows the producer's archived output path from the attempt that
   completed.

## Scope

Design only: `docs/design/programs/`. No code changes in this plan.

## Test cases requested

- cycle between three plans
- unknown output on an edge
- output-level readiness while the producer is still running
- cross-plan write conflict
- failure isolation across plans
- idempotent compile
