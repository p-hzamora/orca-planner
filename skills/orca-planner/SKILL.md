---
name: orca-planner
description: >-
  Turn a detailed request into a plan of tasks with the `orca-planner` CLI, and coordinate it
  to the end: claim or dispatch each ready step, record evidence, resolve decisions and
  approvals. Also author, edit and delete reusable step definitions and workflows in your
  workflow store, and link the tasks of a plan to each other.
when_to_use: >-
  Use when the user wants work planned and driven through orca-planner: "plan this feature",
  "create a plan from feature-tdd", "what's next on plan X", "run the plan", "drive the
  plan", "brief this step", "complete this step", "create/edit/delete a workflow or step
  definition", "make a reusable workflow for …", "/orca-planner <request or plan id>". Also
  when a prompt names an orca-planner plan, task, step or assignment ID.
argument-hint: "[request file | plan id | workflow id]"
---

# orca-planner

This stub finds the `orca-planner` command and loads the guide that matches its installed
version. Arguments, if any, name a request file, a plan or a workflow.

## 1. Resolve the CLI

Run `orca-planner --version`. If it fails with "command not found", tell the user orca-planner
is not installed (`uv tool install --editable <path to the orca-planner checkout>`) and stop.
Do not try other executables and do not guess commands.

## 2. Load the version-matched guide before running any other orca-planner command

```text
orca-planner skills get orca-planner
```

Follow that guide, starting with "Run a request to the end". It ends with a References table:
load a reference only when its condition applies
(`orca-planner skills get orca-planner --reference <name>`). Prefer `--json`; use
`orca-planner <command> --help` for anything the guide does not cover. If `skills get` is
unknown, say orca-planner is too old and use `--help` for read-only discovery only.

## Inspecting, editing and deleting plans and tasks

Every task JSON carries its `plan_id`. `plan list` lists the plans, `plan delete PLAN_ID` (dry run
first, then `--yes`; `--force` for unfinished, finished or bound plans) removes one, and
`task edit TASK_ID` changes a task's request, workflow or parameters before any work starts. The
guide's `plans` and `tasks` references have the details.

## Importing a workflow from an image

`orca-planner import --path IMAGE` builds a draft workflow from a diagram image (the `workflows`
reference has the details). Image never leaves the machine except to the configured model provider.
A parseable SVG is read locally; tell the user before importing a raster image, which is sent
to that provider.
