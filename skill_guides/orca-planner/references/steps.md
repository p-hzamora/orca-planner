# Steps: reusable units of work

```text
orca-planner step list
orca-planner step show ID[@V]
orca-planner step create ID [--from FILE] [--user] --yes
orca-planner step edit ID [--from FILE] [--user] --yes
orca-planner step validate FILE
orca-planner step delete ID[@V] [--user] --yes
orca-planner step brief ID[@V] [--request FILE] [--input NAME=FILE]... [--param NAME=VALUE]... [--prior FILE]
```

- The workflow store is layered: project (`.orca-planner/steps/`) wins over user
  (`~/.orca-planner/steps/`, `--user`), which every project shares. Nothing is built in.
- `show` returns the step, its layer, versions, what pins it, and missing skills or agents.
- `create` writes version 1; without `--from` it opens `$EDITOR` on a skeleton. `edit` changes a
  version in place only when it is in the same layer and nothing pins it; otherwise it writes the
  next version and reports `versioned`.
- `delete` removes one version, or every version in the chosen layer. Refused with `in_use`
  while any workflow uses it: edit or delete that workflow first.
- A user-store step counts as used by workflows in this project, in the user store, and in
  every other project that has saved a workflow (those register in `~/.orca-planner/projects/`).
  `show` labels a use from another project with its path, `workflow:W@V (/repo/.orca-planner)`;
  `edit` then writes a new version and `delete` is refused. Removed projects are ignored.
- `brief` previews exactly what a task running this step receives.

## Step file (`steps/ID/V.yaml`)

```yaml
id: verify                 # [a-z][a-z0-9-]*
version: 1
kind: task                 # task | decision | approval
description: Run every check on the integrated result.
inputs: [integration_branch, acceptance_criteria]   # outputs of earlier steps, or request
outputs: [verification_report]
writes: [src/**]           # optional
reads_forbidden: []        # optional
requires:
  skills: [pytest]
  agents: [python-suite:ddd-auditor]
params:
  runner: {default: uv run pytest, description: Command that runs the tests.}
prompt: |                  # fixed text: `{{` or `{%` is rejected
  Run the full test suite with the runner parameter...
done_when:
  - every test passes
```

Missing skills and agents are found by the probe in `config.toml` (reference `store`).
Errors: `invalid_step` (`metadata.errors`), `unknown_step`.
