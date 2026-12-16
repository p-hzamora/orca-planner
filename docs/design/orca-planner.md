# Design: orca-planner

Status: agreed on 2026-12-06. TASK.md tracks implementation as milestones O1–O8.

## Purpose

orca-planner turns a detailed step request into a task built from **reusable step definitions** arranged in
a **reusable workflow**, a decision diagram. The planner runs as many steps in parallel as the
dependencies allow, records evidence for every step definition, and stores a conclusion when the work is
done.

There are three things a user works with:

| Concept | What it is | Lifetime |
| --- | --- | --- |
| **Step definition** | A reusable unit of work: a prompt template, its inputs and outputs, and its gate | Library item, versioned, shared by many workflows |
| **Workflow** | A saved decision diagram whose nodes use step definitions | Library item, versioned, promoted once proven |
| **Task** | One run of a workflow for one request, with the workflow and step definition versions pinned | Per step |

## Scope of this phase

- Built in this repository, as the current `plot` package renamed and extended. The existing
  harness parser (YAML plus a Mermaid subset), gates, step graph and claims are the base.
- Orca integration is **out of scope for now**. Execution stays behind the existing
  `IOrcaWorkers` port and is not extended until this design is implemented and tested here.
  Moving into the Orca repository and binding to `/orchestration` comes afterwards.

## Step definitions

A step definition is a file in the step definition library. It describes what to do and how to tell when it is done,
not where it sits in a workflow.

```yaml
# .orca-planner/steps/write-tests@3.yaml   (one file per version)
id: write-tests
version: 3
kind: step                    # step | decision | approval
description: Write failing tests from the contract and acceptance criteria.
inputs: [contract, acceptance_criteria, requested_cases]
outputs: [test_suite]
writes: ["tests/**"]          # paths this step definition may change
reads_forbidden: ["src/**"]   # TDD isolation
requires:
  skills: [pytest]
  agents: [test-writer]
params:
  framework: { default: pytest }
prompt: |
  Load the pytest skill. Delegate to the test-writer agent.
  Write tests for the contract and acceptance criteria given in Inputs.
  Do not read implementation files. Run `uv run pytest` and confirm every new test fails.
done_when:
  - tests exist for every acceptance criterion and requested case
  - the tests fail against an empty implementation
```

- **Fixed prompt.** The prompt is plain text with no placeholders. It names the exact skills,
  agents and commands to use, because a prompt that names specific tools is what makes a step definition
  reliable and reusable. Task data never goes into the prompt; the brief adds it (see
  Executor briefs).
- **Inputs and outputs** are named artifacts. They are what the planner uses to work out what
  can run in parallel (see Parallelism).
- **`writes`** declares the paths a step definition may change, so the planner can detect conflicts.
  **`reads_forbidden`** enforces isolation, as in TDD.
- **`requires`** names the skills and agents the step definition depends on. `step-definition validate` and
  `task seal` check that they are installed, and the rendered brief tells the executor to load
  them before starting. The step definition's prompt carries the instructions for complying with them.
  Installed capabilities are discovered by a configurable probe:

  ```toml
  [capabilities]
  probe = "claude skills list --json"   # any command that prints installed skills and agents
  ```

  If the probe is missing or fails, validation warns instead of failing.
- **Kinds:** `step` does work. `decision` chooses one outgoing path. `approval` blocks until
  approved (see Human in the loop).

## Executor briefs

The planner builds every brief in the same fixed layout and puts the step definition's prompt in it
unchanged:

```
## Instructions             the step definition's prompt, verbatim
## Request                  from intake
## Inputs                   upstream outputs this step definition declares, by name
## Prior conclusions        memory recall results (plan step only)
## Parameters               workflow and step definition params, e.g. framework: pytest
## Constraints              writes, reads_forbidden, split origin
## Required skills/agents   from requires
## Done when                from done_when
```

Empty sections are left out. Because every brief has the same shape, briefs can be checked
mechanically and compared between runs.

## Workflows: decision diagrams over step definitions

A workflow is the existing harness format. Its nodes reference step definitions from the library instead
of defining steps inline.

```yaml
# .orca-planner/workflows/feature-tdd.yaml
id: feature-tdd
version: 2
status: tested               # draft | tested | deprecated
params:
  merge_request: { type: bool, default: true }
diagram: |
  flowchart TD
    intake[Intake] --> task[Task]
    task --> contract[Contract]
    contract --> tests[Write tests]
    contract --> impl[Implement]
    tests --> integrate[Integrate]
    impl --> integrate
    integrate --> verify[Verify]
    verify --> docs[Docs]
    verify --> conclude[Conclude]
    docs --> deliver{Delivery}
    conclude --> deliver
    deliver -->|mr| mr[Open MR]
    deliver -->|direct| merge[Merge]
nodes:
  intake:    { uses: intake@1 }
  task:      { uses: task@2 }
  contract:  { uses: contract@1 }
  tests:     { uses: write-tests@3, with: { framework: pytest } }
  impl:      { uses: implement@2 }
  integrate: { uses: integrate@1 }
  verify:    { uses: verify@4 }
  docs:      { uses: write-docs@1 }
  conclude:  { uses: conclude@1 }
  deliver:   { uses: delivery-choice@1, resolve: "mr if params.merge_request else direct" }
  mr:        { uses: merge-request@1 }
  merge:     { uses: merge@1 }
```

- **Reuse:** `uses: <step definition>@<version>` pins a step definition version. `with:` overrides step definition parameters
  for this workflow only.
- **Decisions:** a `decision` node branches on edge labels. `resolve` settles it from
  workflow parameters or task facts at planning time. Without `resolve`, a human settles it
  (only allowed under `--hitl`).
- **Rendering:** the diagram is Mermaid, so it can be displayed and reviewed as is.
- **Sub-workflows** (later): a node may say `uses: workflow:<id>@<version>` to embed a whole
  workflow as a single node.

## Parallelism

The default is to **run everything that can run**. A step waits only when a real constraint
makes it wait:

1. **Data dependency.** It needs an output that another step produces.
2. **Write conflict.** Its `writes` paths overlap with those of a step that could run at the
   same time. The planner serializes the two in diagram order.
3. **Explicit edge.** The diagram orders the two steps. This is for ordering that the
   inputs and outputs cannot express.

The ready set is computed from these constraints, not from diagram order alone.
`workflow validate` reports **unnecessary serialization**: an edge between two step definitions with no
data dependency and no write conflict, which could run in parallel. In the example above, docs
and conclude run in parallel after verify.

**AI decomposition.** At the plan step, the planning agent may split a step definition into several steps
(for example `implement` into `parser` and `cli-command`). It is instructed to maximise
parallelism, and each step it produces must declare its own inputs, outputs and `writes`.
Sealing checks for cycles, missing inputs and overlapping writes, and rejects the task with
the exact conflicts if any are found.

Any step definition may be split, as long as every split is tracked:

- each child step records `split_from: <node>` and the step definition version it came from
- the split is an event in `events.jsonl`, with the agent's reason
- the parent node is complete only when all of its children are, and its `done_when` is
  checked against their combined evidence
- `task show` displays the tree of nodes and their children, and the conclusion lists every
  split under Decisions

## Library, versions and reuse

```
<package>/library/          # built-in starter step definitions and workflows (feature-tdd), read-only
~/.orca-planner/            # user library, shared across projects
  steps/  workflows/
<project>/.orca-planner/    # project library and runtime data
  config.toml
  steps/  workflows/
  tasks/<id>/...
```

- **Lookup order:** project first, then user, then built-in. Each workflow and step definition reports which library it
  came from.
- **Versions are immutable once used.** Editing a step definition or workflow that a task has pinned
  creates the next version. Running tasks keep their pinned versions, so a resumed task always
  replays exactly what it started with.
- **Promotion:** every task records its outcome against the workflow version it used. A
  workflow version starts as `draft`. It becomes `tested` once one of its runs reaches verify
  with every test passing and then goes through to the end. `workflow promote` refuses a
  version without such a run. Listings show run counts and success rates, so users can see which workflows
  are proven.
- **Moving between projects:** `workflow export` writes a single bundle file holding the
  workflow and every step definition version it pins. `workflow import` loads a bundle into the project
  or user library and refuses version clashes whose content differs.

## CLI surface (this phase)

```
orca-planner step definition     create <id> [--from file]   edit <id>   show <id>[@v]   list   validate <file>
orca-planner workflow create <id> [--from file]   edit <id>   show <id>[@v] [--mermaid]
                      list [--status tested]   validate <id>   promote <id>@<v>
                      export <id>@<v> -o bundle   import <bundle> [--user]
orca-planner task     create <plan-id> request.md --workflow <id>[@v] (--hitl | --no-hitl)
                      [--param k=v]   show   seal   ready   claim   complete   fail   retry
                      resolve <node> <branch>   brief <step>   conclude
```

A step hands back its results on completion:

```
orca-planner task complete <plan-id> <step> --output contract=contract.md --evidence report.md
```

Completion is refused until every output the step definition declares is provided, because downstream
inputs depend on them. Outputs are copied into `tasks/<id>/evidence/` and become the named
inputs of later briefs.

- `edit` opens the file in `$EDITOR`, validates it on save, and bumps the version if the old
  one is already pinned.
- Every command keeps the current CLI contract: `--json`, `--yes` for writes, idempotent
  retries, and stable exit codes.

## Request detail

The user writes the request in detail: scope, paths, constraints, acceptance criteria and
cases. Intake rejects a request that is missing what the workflow's step definitions declare they need,
rather than guessing. How detailed the request is decides how well decisions resolve and how
far the work can be split into parallel steps.

## Human in the loop

The human-in-the-loop choice is **required** when a task is created. Omitting both flags is a
usage error (exit code 2). The choice is saved on the task as its policy.

| Node kind | `--hitl` | `--no-hitl` |
| --- | --- | --- |
| approval | blocks until a human runs `resolve` | resolves when its `done_when` evidence exists; otherwise the step fails |
| decision | `resolve` rule, or a human chooses | must be settled by a `resolve` rule at planning time; an unresolved decision blocks sealing |

Possible extension: replace the boolean with levels (`none | task | merge | all`).

## Storage

Storage is a port with interchangeable adapters, selected in `config.toml`:

```toml
[storage]
backend = "file"   # or "sqlite"
```

- `FileTaskRepository` (the default) and the existing SQLite adapter both implement the
  repository ports. A shared contract test suite (claim race, resume, retry, version pinning)
  runs against every adapter.
- File writes take `fcntl.flock` on the task directory, check the version, write to a temp
  file and rename it into place.
- The step definition and workflow libraries are always plain files, so users can read, diff and
  version them in git. Only task runtime state goes through the storage backend.

```
.orca-planner/tasks/<id>/
  task.json         # state, pinned workflow and step definition versions, params, policy
  events.jsonl      # append-only transition log
  docs/  briefs/  evidence/
  conclusion.md
```

## Memory: pluggable, never built in

```python
class IMemoryStore(Protocol):
    def recall(self, query: str, limit: int) -> list[MemoryNote]: ...
    def remember(self, conclusion: Conclusion) -> MemoryRef: ...
```

| Adapter | Behaviour |
| --- | --- |
| `file` (default) | keeps `.orca-planner/memory/index.jsonl`; recall is keyword search |
| `none` | recall returns nothing; remember is a no-op |
| `command` | runs user-configured shell commands, for example noesis |

```toml
[memory]
adapter = "command"
recall   = "noesis search --json {query}"
remember = "noesis remember --file {path}"
```

The plan step's brief gets a "Prior conclusions" section filled from `recall(request)`, and
the `conclude` step definition calls `remember`. A memory adapter failure never blocks a task.
It is recorded as a warning in the event log.

## Conclusion format

```markdown
---
task: <id>
workflow: feature-tdd@2
outcome: delivered | abandoned | failed
---
## Decisions
- what was chosen, the alternatives, and why
## Gotchas
- what surprised us and how it was handled
## Do differently
- what the next similar step should change
## Evidence
- links to test runs, review reports, the MR, and files under tasks/<id>/evidence/
```

## Implementation notes

Decisions taken while building, recorded so later milestones follow them.

- **Library layout (O3).** Each step definition version is its own file, `steps/<id>@<version>.yaml`,
  in the project (`.orca-planner/`), user (`$ORCA_PLANNER_HOME` or `~/.orca-planner/`) or
  built-in (`orca_planner/library/`) library. A bare `id` resolves to the highest version
  across layers; on equal versions the project wins, then the user library.
- **Editing (O3).** `step-definition edit` rewrites the latest version in place only when it lives in the
  target library and nothing pins it. Otherwise it writes the next version. Editing a built-in
  step definition therefore creates the next version in the project library and leaves the built-in one
  untouched. Until O4 and O5, pins are found by scanning workflow files for `uses: ID@VERSION`.
- **No placeholders (O3).** A prompt containing `{{` or `{%` is rejected. `step definition brief` previews
  the fixed brief layout for any step definition, with `--request`, `--input NAME=FILE`, `--param` and
  `--prior`; declared inputs that are not given show as "(not provided)".
- **Capability probe (O3).** `[capabilities] probe` in `config.toml` is a command, run without
  a shell, that prints `{"skills": [...], "agents": [...]}`. A bare requirement such as
  `pytest` also matches a namespaced install such as `python-suite:pytest`. Without a probe,
  or when it fails, requirements are reported as unchecked rather than missing.
- **Workflows (O4).** Workflows use the same layout, `workflows/<id>@<version>.yaml`, and the
  same diagram subset as harnesses; the parser now lives in `orca_planner.shared.mermaid`.
  Every node must pin `uses: STEP@VERSION`, its shape must match the step definition kind, and `with`
  may only set parameters the step definition declares. `resolve` accepts
  `BRANCH if params.NAME else BRANCH` for bool parameters,
  `BRANCH if params.NAME == 'VALUE' else BRANCH` for str parameters, or a constant `BRANCH`.
  A decision without `resolve` is reported under `needs_human`. Status belongs to the
  library: `create` and `edit` always produce a `draft`, and a `tested` or pinned version is
  never changed in place. Task pins arrive with O5.
- **Tasks from workflows (O5).** Planning reaches the library only through its own ports
  (`IWorkflowCatalog`, `IBriefRenderer`); the adapters live in planning infrastructure.
  Decisions with a `resolve` rule are settled when the task is created, but a gate counts as
  passed only once its own prerequisites are done, so a pre-settled branch never runs early.
  Without a human, approvals settle automatically after each completion or resolution and
  `decision resolve` refuses them. Pins are empty files at
  `.orca-planner/pins/<workflow>@<version>/<plan-id>`, written before the task is saved, so
  a failure leaves at worst a stale pin that only freezes a version. A task's identity for
  idempotent retries is its request, HITL policy and workflow pin with parameters.
- **Parallelism (O6).** Write scopes are paths or globs; a plain path covers everything below
  it. Write conflicts are not stored as edges: they are derived each time from the
  dependency order (ties broken by insertion order), and only between steps that neither
  precede nor follow each other. A split is validated as a whole and leaves the task
  untouched if it fails: children must stay within the parent's `writes`, together cover
  its outputs and done-when checks, require only siblings, and siblings that could run
  together must not overlap. The split reason is stored on the parent step, shown by
  `task show` (children beneath their parent) and logged as a `split` event.
- **Reuse (O7).** A run passes verify when a step running a step definition with ID `verify` (any
  version) completed, which already requires evidence for each of its done-when checks. Run
  records and pins live in the project directory, so statistics are per project. Promotion
  changes only the status; content comparison for imports ignores status, so importing a
  tested copy over an identical local draft keeps the local file. A bundle is YAML with
  `format: 1` and the step definition and workflow documents as text blocks; its workflows are
  validated against the incoming step definitions before anything is written.
- **Evidence.** Completion copies every output that names an existing local file or
  directory into `tasks/<id>/evidence/<step>/<assignment>/<output>/` (beside the SQLite
  database for that backend) before the task is written, and stores the copy's path. A
  retried completion whose source is gone reuses the copy, so the retry stays idempotent.
  `workflow validate` also accepts `WORKFLOW[@VERSION]` and `workflow list --status` filters.
- **Event log.** Events are not emitted by the aggregate: each write diffs the task before
  and after the command (`domain/services/transitions.py`), so no use case can forget one.
  Kinds: created, step_added, sealed, split, skipped, claimed, dispatched, completed,
  failed, retried, decided, approved and warning; a resolved gate records `by` person, rule
  or evidence. The file backend appends to `tasks/<id>/events.jsonl` after the task is
  replaced (a crash in between loses a line, never state); SQLite writes an `events` table
  in the same transaction. `task events ID` prints the log.
- **Memory (O8).** The port lives in planning, where recall and remember happen; adapters
  are in planning infrastructure. Recall runs for step definitions with ID `task` and remember after a
  step with step definition ID `conclude` completes, after the task is saved. The conclusion's `task`
  and `workflow` always come from the task; front matter may set `outcome` (default
  `delivered`). Memory failures are returned as `warnings` in the command result and logged
  as `warning` events. The command adapter splits its template with shell
  rules but never runs a shell, and gives up after 60 seconds.
- **Storage (O2).** Task IDs are lowercase portable path segments. A `[storage] path` in the
  project config applies only to the backend the project config names (file by default).

## Proposed order

1. Rename `plot` → `orca-planner` (package `orca_planner`): CLI entry point, skill, guide,
   README. Drop v0.1/v0.2 compatibility.
2. Storage port: adapter selection, shared contract tests, `FileTaskRepository`.
3. Step definition library: schema, `step-definition create|edit|show|list|validate`, versioning, brief assembly,
   built-in layer with the starter step definitions.
4. Workflow library: harness nodes with `uses`, `workflow create|edit|show|validate`,
   decision `resolve` rules.
5. Tasks from workflows: version pinning, the required `--hitl | --no-hitl` flag, parameters,
   declared outputs on completion. Replace the hardcoded intake, specify and test-design flow
   with library step definitions.
6. Parallelism: ready set from data dependencies and write conflicts, the unnecessary-edge
   lint, AI decomposition checks at seal.
7. Reuse: user library, `promote`, run statistics, `export` and `import`.
8. Memory port with the file, none and command adapters; conclusion format.
9. Later: Orca execution and the move to the Orca repository.

Step definitions 3 and 4 depend on 1 only and can be built in parallel. Step definitions 2 and 8 are independent of
the library work.

## Decisions so far

- Task runtime state lives in `.orca-planner/`. Storage is a port, with file (default) and
  SQLite adapters.
- The human-in-the-loop flag is required, with no default.
- Memory tools such as noesis are external and plug in through the `command` adapter.
- Merging is not part of verify. Integrate comes before verify. Delivery (merge or MR) is an
  ordinary step definition chosen by a workflow parameter.
- Workflows are decision diagrams, not linked lists. Parallelism is maximised and limited
  only by data dependencies, write conflicts and explicit edges.
- Step definitions and workflows are reusable, versioned and editable library items. Workflows are
  promoted once proven and can be exported to other projects.
- The planning agent may split any step definition into steps, and every split is tracked.
- Step definitions declare the skills and agents they require. Validation checks them, and the prompt
  carries the instructions for complying with them.
- No templating. Step definition prompts are fixed text naming specific tools, and the planner adds task
  data through a fixed brief layout.
- A workflow version becomes `tested` after a run that passes verify with every test green
  and finishes.
- A conclusion contains decisions, gotchas, what to do differently, and links to evidence.
- The CLI never calls a model. An agent session drives it through the skill; the CLI stores
  state and enforces rules, so it stays deterministic and testable.
- The fixed intake, specify and test-design flow becomes ordinary library step definitions in the default
  workflow. The hardcoded sequence is removed.
- No backward compatibility with v0.1/v0.2 tasks or databases. The rename is a clean cut.
- Starter step definitions and the `feature-tdd` workflow ship in the package as a built-in library layer.
- A step cannot complete until it provides every declared output.
- Names: Python package `orca_planner`, command `orca-planner`.
