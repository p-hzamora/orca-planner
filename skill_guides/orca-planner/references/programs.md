# Programs: plans linked by outputs

```text
orca-planner program compile FILE --yes
orca-planner program show PROGRAM_ID
orca-planner instructions --program PROGRAM_ID --json
```

## Program file

```yaml
version: 1              # optional; must be 1
id: svc
hitl: false             # required; applies to every plan
diagram: |
  flowchart TD
    api[API]
    backend[Backend]
    frontend[Frontend]
    api -->|contract| backend
    api -->|contract, schema| frontend
plans:
  api:
    request: requests/api.md     # relative to the program file
    workflow: producer@1         # stored workflow, NAME or NAME@VERSION
    params: {}                   # optional, string values
  backend:  {request: requests/backend.md, workflow: consumer@1}
  frontend: {request: requests/frontend.md, workflow: consumer@1}
```

Each node is a plan (node ID = plan ID). An edge `a -->|out| b` means plan `b` takes output `out`
of plan `a`; list several with commas. Every edge names at least one output.

## Rules

- `compile` checks the whole file first; any problem refuses it with `invalid_program`
  (`metadata.errors`: `plan`, `node`, `output`, `line`, `message`) and creates nothing. Refused:
  cycles between plans, an output the producer does not declare or declares twice, one from a
  task that may not run, an output no consumer task takes, and with `hitl: false` any open
  decision. Same file again: `unchanged`; another file with the same ID: `program_exists`.
- With sub-workflows an edge names only global-context outputs: top-level ones and those a
  sub-workflow publishes in its `outputs:`. An inner private output is refused as not declared.
  An inner step that takes an imported output needs the name in the top workflow's `inputs:`.
- A consumer task waits only for the producer task of the output it imports, not the whole
  producer plan. Its brief's `imports` point at that task's archived output.
- Tasks of different plans whose `writes` overlap run in program order. A failed producer blocks
  its consumers; unrelated plans keep running.
- Drive with `instructions --program` and `program show`: each step names its `plan`, blockers are
  `plan:task`. `plan show`, `instructions PLAN` and `task brief` are plan-local and do not see
  cross-plan blockers; `task claim` enforces them (`workflow_gate`, `metadata.waiting_for`).
- `unknown_program`: check the ID and the store.
