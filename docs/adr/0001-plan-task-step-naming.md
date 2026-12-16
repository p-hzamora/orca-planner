# Plan, task, step replace program, plan, task

Status: accepted 2026-12-16 (naming only; implementation not scheduled).

The three levels were program > plan > task, which read backwards: a "plan" was one requirement
built by one workflow, and the "program" was the real plan. We renamed them plan > task > step:
a plan maps requirements (tasks) and how they relate, a task is one requirement built by a
workflow, and a step is the unit a worker runs. Every task belongs to a plan (a single request
is a plan of one task), and links live in the plan file, compiled once.

Rejected: `plan > job > task` (keeps the old inner name but gives a requirement a name people
do not use for requirements) and `plan > run > task` (clashes with Orca's Run). Because old
stores are test data, there is no migration command.

Consequence: the word "plan" changes meaning, so the rename must land in one change across
CLI, store folders, workspace names, the coordinator prompt version, docs and skills.

Links: the plan file declares relations only as `links:` entries (`from`, `to`, `outputs`,
`mode: after-output | after-task`, free `metadata`). Mermaid diagrams are generated from the
links by a service, so a relation is never written twice. The hand-written `diagram:` section of
the old program file goes away. `plan compile`, `plan show`, `orca start`, the store folders
(`programs/` to `plans/`, `plans/` to `tasks/`), workspace names and the coordinator prompt
version all change in the same commit.
