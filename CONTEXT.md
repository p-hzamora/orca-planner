# orca-planner

orca-planner turns requests into work that agents run in order, and records every result.
This glossary fixes the names of the three levels of work and their templates.

## Language

**Plan**:
The objective: a map of tasks and the links between them that says which tasks may run at the same time. A single request is a plan with one task.
_Avoid_: program

**Task**:
One requirement inside a plan, built from a workflow and tracked with its own evidence and conclusion.
_Avoid_: plan (old meaning), job, run, work item

**Step**:
One unit of a task that a single worker runs, claimed and completed with an assignment ID. A step is an instance of a step definition.
_Avoid_: task (old meaning)

**Workflow**:
The reusable, versioned template that builds a task: an ordered graph of steps, decisions and approvals.

**Step definition**:
The reusable, versioned template (`steps/ID@V.yaml`) a workflow node uses to make a step. Called "step" when the context is clear.

**Link**:
The only record of a relation between two tasks of a plan: it names the outputs the consumer takes and a `mode` (`after-output` or `after-task`) plus room for more metadata. Diagrams are generated from links, never written by hand.
_Avoid_: dependency, edge (in user-facing text)
