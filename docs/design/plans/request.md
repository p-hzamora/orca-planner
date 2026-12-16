# Plans: tasks that depend on other tasks

## Problem

orca-planner runs one task per request. Inside a task, steps form a dependency graph and run in
parallel. Between tasks there is nothing: a software architect who splits a service into
backend, frontend and end-to-end tasks cannot say that the frontend needs the backend's API
contract, cannot run the tasks from one coordinator loop, and has to come back after each task
to start the next one.

## What I want

A **plan**: a set of tasks declared in one file, linked by the outputs one task hands to
another, compiled and sealed at once, and driven to the end by one coordinator without a person
in the loop.

- Links name an output, not a whole task: `backend` may start as soon as `api` has completed
  the step that produces `contract`, while the rest of `api` is still running.
- The plan file is a Mermaid diagram of tasks, like a harness is a diagram of steps, with
  edge labels naming the output handed over.
- `instructions` for the plan lists the ready step definitions of every task at once.
- Overlapping `writes` across tasks serialize, the same rule as inside a task.
- A failure blocks only what consumes the failed output.
- A consumer reads the archived evidence of the exact producing attempt.
- `--no-hitl` is decided for the whole plan; an unresolved decision in any task refuses
  the compile up front.

## Acceptance criteria

1. Compiling a plan with a cycle between tasks is refused and names every task in it.
2. An edge naming an output the producing workflow does not declare is refused with the
   task and output names.
3. After `api` completes its `contract` step, the first step of `backend` that consumes
   `contract` is ready while `api` still has pending steps.
4. Plan instructions list ready step definitions from two tasks in one response.
5. Two tasks whose steps write the same path never have both steps claimed at once.
6. Failing the producer of `contract` blocks `backend` and `frontend`, and leaves an
   unrelated task's ready steps ready.
7. Compiling the same plan file twice reports `unchanged`; a different file with the same
   ID is refused.
8. A consumer's brief shows the producer's archived output path from the attempt that
   completed.

## Scope

Design only: `docs/design/plans/`. No code changes in this task.

## Test cases requested

- cycle between three tasks
- unknown output on an edge
- output-level readiness while the producer is still running
- cross-plan write conflict
- failure isolation across tasks
- idempotent compile
