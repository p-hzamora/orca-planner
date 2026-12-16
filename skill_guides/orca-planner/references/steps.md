# Step definitions: reusable units of work

```text
orca-planner step-definition list
orca-planner step-definition show ID[@V]
orca-planner step-definition create ID [--from FILE] [--user] --yes
orca-planner step-definition edit ID [--from FILE] [--user] --yes
orca-planner step-definition validate FILE
orca-planner step-definition delete ID[@V] [--user] --yes
orca-planner step-definition prune [ID] [--user] --yes
orca-planner step-definition latest ID[@V]
orca-planner step-definition brief ID[@V] [--request FILE] [--input NAME=FILE]... [--param NAME=VALUE]... [--prior FILE]
```

- The workflow store is layered: project (`.orca-planner/steps/`) wins over user
  (`~/.orca-planner/steps/`, `--user`), which every project shares. Nothing is built in.
- `show` returns the step definition, its layer, versions, what pins it, and missing skills or agents.
- `create` writes version 1; without `--from` it opens `$EDITOR` on a skeleton. `edit` changes a
  version in place only when it is in the same layer and nothing pins it; otherwise it writes the
  next version and reports `versioned`.
- `delete` removes one version, or every version in the chosen layer. Refused with `in_use`
  while any workflow uses it: edit or delete that workflow first.
- `prune` deletes every version that is not the latest and that no workflow uses, in the chosen layer, and lists the old versions it kept. `latest` returns `is_latest` and a `label` (`ID@latest` or `ID@V`) for display.
- A user-store step definition counts as used by workflows in this project, in the user store, and in
  every other project that has saved a workflow (those register in `~/.orca-planner/projects/`).
  `show` labels a use from another project with its path, `workflow:W@V (/repo/.orca-planner)`;
  `edit` then writes a new version and `delete` is refused. Removed projects are ignored.
- `brief` previews exactly what a step made from this step definition receives. The brief is the full message an executor receives, not a summary: the step's instructions plus the task's request, inputs, parameters and checks.

## Step definition file (`steps/ID@V.yaml`)

```yaml
id: verify                 # [a-z][a-z0-9-]*
version: 1
kind: task                 # task | decision | approval; `task` is a step definition a worker runs
profile: verify            # optional, `kind: task` only: review | research | verify
description: Run every check on the integrated result.
inputs: [integration_branch, acceptance_criteria]   # outputs of earlier step definitions, or request
outputs: [verification_report]
writes: [src/**]           # optional
reads_forbidden: []        # optional
requires:                  # the executor must have these
  skills: [pytest]
  agents: [python-suite:ddd-auditor]
  tools: [uv]              # commands or MCP tools; listed in the brief, not probed
optional:                  # used only where the executor has them
  - skill: noesis          # one of skill | agent | tool
    use: Run `noesis search` on the request's topics and apply the prior decisions it returns.
    otherwise: Search the repository and its docs for the context you need.
worker: {model: gpt-6-luna, effort: high}   # optional suggestion; both keys optional strings; legacy `agent` is rejected (`invalid_step`), the model is not checked until dispatch
implements: draft-document # optional, with `variant`: this step definition fills the slot of a role
variant: legal             # [a-z][a-z0-9-]*, any label (domain, lens, language...); `kind: task` only; all variants of a role share inputs and outputs
params:
  runner: {default: uv run pytest, description: Command that runs the tests.}
prompt: |                  # fixed text: `{{` or `{%` is rejected
  Run the full test suite with the runner parameter...
done_when:
  - every test passes
```

A profile is a fixed kind of work. It opens the step definition's brief with a `Role` section, before the
prompt, so the prompt only says what is specific to the step definition:

| Profile | Role text says | Limit |
|---|---|---|
| `review` | Check someone else's work and report findings with file and line. | Changes no files: `writes` is refused, the brief adds the constraint. |
| `research` | Answer from code, docs and primary sources; cite them; say what stays uncertain. | Changes no files, as for `review`. |
| `verify` | Run every check as written and report each result; do not fix to make it pass. | None. |

Decision and approval step definitions take no profile: their kind already sets the frame (reference
`workflows`, decision briefs).

`optional` is how a step definition adapts to where it runs: the brief lists each entry under "Optional
skills and tools" as "If the skill `noesis` is available: USE. Otherwise: OTHERWISE.", and tells
the executor to fall back instead of stopping. A name may be required or optional, not both;
`use` is required, `otherwise` is optional. Use `requires` only for what the step definition cannot run without.

`worker` is only a suggestion for `orca dispatch` and `instructions`; a node may replace it
(reference `workflows`). `implements` and `variant` come together; `step-definition create` and `step-definition
validate` refuse a variant whose `inputs` or `outputs` differ from another variant of the role
(`invalid_step`).

Missing skills and agents are found by the probe in `config.toml` (reference `store`).
Errors: `invalid_step` (`metadata.errors`), `unknown_step`.
