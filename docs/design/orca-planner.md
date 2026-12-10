# Design: orca-planner

Status: agreed on 2026-12-06. PLAN.md tracks implementation as milestones O1–O8.

## Purpose

orca-planner turns a detailed task request into a plan built from **reusable steps** arranged in
a **reusable workflow**, a decision diagram. The planner runs as many tasks in parallel as the
dependencies allow, records evidence for every step, and stores a conclusion when the work is
done.

There are three things a user works with:

| Concept | What it is | Lifetime |
| --- | --- | --- |
| **Step** | A reusable unit of work: a prompt template, its inputs and outputs, and its gate | Library item, versioned, shared by many workflows |
| **Workflow** | A saved decision diagram whose nodes use steps | Library item, versioned, promoted once proven |
| **Plan** | One run of a workflow for one request, with the workflow and step versions pinned | Per task |

## Scope of this phase

- Built in this repository, as the current `plot` package renamed and extended. The existing
  harness parser (YAML plus a Mermaid subset), gates, task graph and claims are the base.
- Orca integration is **out of scope for now**. Execution stays behind the existing
  `IOrcaWorkers` port and is not extended until this design is implemented and tested here.
  Moving into the Orca repository and binding to `/orchestration` comes afterwards.

## Steps

A step is a file in the step library. It describes what to do and how to tell when it is done,
not where it sits in a workflow.

```yaml
# .orca-planner/steps/write-tests@3.yaml   (one file per version)
id: write-tests
version: 3
kind: task                    # task | decision | approval
description: Write failing tests from the contract and acceptance criteria.
inputs: [contract, acceptance_criteria, requested_cases]
outputs: [test_suite]
writes: ["tests/**"]          # paths this step may change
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
  agents and commands to use, because a prompt that names specific tools is what makes a step
  reliable and reusable. Plan data never goes into the prompt; the brief adds it (see
  Executor briefs).
- **Inputs and outputs** are named artifacts. They are what the planner uses to work out what
  can run in parallel (see Parallelism).
- **`writes`** declares the paths a step may change, so the planner can detect conflicts.
  **`reads_forbidden`** enforces isolation, as in TDD.
- **`requires`** names the skills and agents the step depends on. `step validate` and
  `plan seal` check that they are installed, and the rendered brief tells the executor to load
  them before starting. The step's prompt carries the instructions for complying with them.
  Installed capabilities are discovered by a configurable probe:

  ```toml
  [capabilities]
  probe = "claude skills list --json"   # any command that prints installed skills and agents
  ```

  If the probe is missing or fails, validation warns instead of failing.
- **Kinds:** `task` does work. `decision` chooses one outgoing path. `approval` blocks until
  approved (see Human in the loop).

## Executor briefs

The planner builds every brief in the same fixed layout and puts the step's prompt in it
unchanged:

```
## Instructions             the step's prompt, verbatim
## Request                  from intake
## Inputs                   upstream outputs this step declares, by name
## Prior conclusions        memory recall results (plan step only)
## Parameters               workflow and step params, e.g. framework: pytest
## Constraints              writes, reads_forbidden, split origin
## Required skills/agents   from requires
## Done when                from done_when
```

Empty sections are left out. Because every brief has the same shape, briefs can be checked
mechanically and compared between runs.

## Workflows: decision diagrams over steps

A workflow is the existing harness format. Its nodes reference steps from the library instead
of defining tasks inline.

```yaml
# .orca-planner/workflows/feature-tdd.yaml
id: feature-tdd
version: 2
status: tested               # draft | tested | deprecated
params:
  merge_request: { type: bool, default: true }
diagram: |
  flowchart TD
    intake[Intake] --> plan[Plan]
    plan --> contract[Contract]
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
  plan:      { uses: plan@2 }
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

- **Reuse:** `uses: <step>@<version>` pins a step version. `with:` overrides step parameters
  for this workflow only.
- **Decisions:** a `decision` node branches on edge labels. `resolve` settles it from
  workflow parameters or plan facts at planning time. Without `resolve`, a human settles it
  (only allowed under `--hitl`).
- **Rendering:** the diagram is Mermaid, so it can be displayed and reviewed as is.
- **Sub-workflows** (later): a node may say `uses: workflow:<id>@<version>` to embed a whole
  workflow as a single node.

## Parallelism

The default is to **run everything that can run**. A task waits only when a real constraint
makes it wait:

1. **Data dependency.** It needs an output that another task produces.
2. **Write conflict.** Its `writes` paths overlap with those of a task that could run at the
   same time. The planner serializes the two in diagram order.
3. **Explicit edge.** The diagram orders the two tasks. This is for ordering that the
   inputs and outputs cannot express.

The ready set is computed from these constraints, not from diagram order alone.
`workflow validate` reports **unnecessary serialization**: an edge between two steps with no
data dependency and no write conflict, which could run in parallel. In the example above, docs
and conclude run in parallel after verify.

**AI decomposition.** At the plan step, the planning agent may split a step into several tasks
(for example `implement` into `parser` and `cli-command`). It is instructed to maximise
parallelism, and each task it produces must declare its own inputs, outputs and `writes`.
Sealing checks for cycles, missing inputs and overlapping writes, and rejects the plan with
the exact conflicts if any are found.

Any step may be split, as long as every split is tracked:

- each child task records `split_from: <node>` and the step version it came from
- the split is an event in `events.jsonl`, with the agent's reason
- the parent node is complete only when all of its children are, and its `done_when` is
  checked against their combined evidence
- `plan show` displays the tree of nodes and their children, and the conclusion lists every
  split under Decisions

## Library, versions and reuse

```
<package>/library/          # built-in starter steps and workflows (feature-tdd), read-only
~/.orca-planner/            # user library, shared across projects
  steps/  workflows/
<project>/.orca-planner/    # project library and runtime data
  config.toml
  steps/  workflows/
  plans/<id>/...
```

- **Lookup order:** project first, then user, then built-in. Each workflow and step reports which library it
  came from.
- **Versions are immutable once used.** Editing a step or workflow that a plan has pinned
  creates the next version. Running plans keep their pinned versions, so a resumed plan always
  replays exactly what it started with.
- **Promotion:** every plan records its outcome against the workflow version it used. A
  workflow version starts as `draft`. It becomes `tested` once one of its runs reaches verify
  with every test passing and then goes through to the end. `workflow promote` refuses a
  version without such a run. Listings show run counts and success rates, so users can see which workflows
  are proven.
- **Moving between projects:** `workflow export` writes a single bundle file holding the
  workflow and every step version it pins. `workflow import` loads a bundle into the project
  or user library and refuses version clashes whose content differs.

## CLI surface (this phase)

```
orca-planner step     create <id> [--from file]   edit <id>   show <id>[@v]   list   validate <file>
orca-planner workflow create <id> [--from file]   edit <id>   show <id>[@v] [--mermaid]
                      list [--status tested]   validate <id>   promote <id>@<v>
                      export <id>@<v> -o bundle   import <bundle> [--user]
orca-planner plan     create <plan-id> request.md --workflow <id>[@v] (--hitl | --no-hitl)
                      [--param k=v]   show   seal   ready   claim   complete   fail   retry
                      resolve <node> <branch>   brief <task>   conclude
```

A task hands back its results on completion:

```
orca-planner plan complete <plan-id> <task> --output contract=contract.md --evidence report.md
```

Completion is refused until every output the step declares is provided, because downstream
inputs depend on them. Outputs are copied into `plans/<id>/evidence/` and become the named
inputs of later briefs.

- `edit` opens the file in `$EDITOR`, validates it on save, and bumps the version if the old
  one is already pinned.
- Every command keeps the current CLI contract: `--json`, `--yes` for writes, idempotent
  retries, and stable exit codes.

## Request detail

The user writes the request in detail: scope, paths, constraints, acceptance criteria and
cases. Intake rejects a request that is missing what the workflow's steps declare they need,
rather than guessing. How detailed the request is decides how well decisions resolve and how
far the work can be split into parallel tasks.

## Human in the loop

The human-in-the-loop choice is **required** when a plan is created. Omitting both flags is a
usage error (exit code 2). The choice is saved on the plan as its policy.

| Node kind | `--hitl` | `--no-hitl` |
| --- | --- | --- |
| approval | blocks until a human runs `resolve` | resolves when its `done_when` evidence exists; otherwise the task fails |
| decision | `resolve` rule, or a human chooses | must be settled by a `resolve` rule at planning time; an unresolved decision blocks sealing |

Possible extension: replace the boolean with levels (`none | plan | merge | all`).

## Storage

Storage is a port with interchangeable adapters, selected in `config.toml`:

```toml
[storage]
backend = "file"   # or "sqlite"
```

- `FilePlanRepository` (the default) and the existing SQLite adapter both implement the
  repository ports. A shared contract test suite (claim race, resume, retry, version pinning)
  runs against every adapter.
- File writes take `fcntl.flock` on the plan directory, check the version, write to a temp
  file and rename it into place.
- The step and workflow libraries are always plain files, so users can read, diff and
  version them in git. Only plan runtime state goes through the storage backend.

```
.orca-planner/plans/<id>/
  plan.json         # state, pinned workflow and step versions, params, policy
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
the `conclude` step calls `remember`. A memory adapter failure never blocks a plan.
It is recorded as a warning in the event log.

## Conclusion format

```markdown
---
plan: <id>
workflow: feature-tdd@2
outcome: delivered | abandoned | failed
---
## Decisions
- what was chosen, the alternatives, and why
## Gotchas
- what surprised us and how it was handled
## Do differently
- what the next similar task should change
## Evidence
- links to test runs, review reports, the MR, and files under plans/<id>/evidence/
```

## Implementation notes

Decisions taken while building, recorded so later milestones follow them.

- **Library layout (O3).** Each step version is its own file, `steps/<id>@<version>.yaml`,
  in the project (`.orca-planner/`), user (`$ORCA_PLANNER_HOME` or `~/.orca-planner/`) or
  built-in (`orca_planner/library/`) library. A bare `id` resolves to the highest version
  across layers; on equal versions the project wins, then the user library.
- **Editing (O3).** `step edit` rewrites the latest version in place only when it lives in the
  target library and nothing pins it. Otherwise it writes the next version. Editing a built-in
  step therefore creates the next version in the project library and leaves the built-in one
  untouched. Until O4 and O5, pins are found by scanning workflow files for `uses: ID@VERSION`.
- **No placeholders (O3).** A prompt containing `{{` or `{%` is rejected. `step brief` previews
  the fixed brief layout for any step, with `--request`, `--input NAME=FILE`, `--param` and
  `--prior`; declared inputs that are not given show as "(not provided)".
- **Capability probe (O3).** `[capabilities] probe` in `config.toml` is a command, run without
  a shell, that prints `{"skills": [...], "agents": [...]}`. A bare requirement such as
  `pytest` also matches a namespaced install such as `python-suite:pytest`. Without a probe,
  or when it fails, requirements are reported as unchecked rather than missing.
- **Workflows (O4).** Workflows use the same layout, `workflows/<id>@<version>.yaml`, and the
  same diagram subset as harnesses; the parser now lives in `orca_planner.shared.mermaid`.
  Every node must pin `uses: STEP@VERSION`, its shape must match the step kind, and `with`
  may only set parameters the step declares. `resolve` accepts
  `BRANCH if params.NAME else BRANCH` for bool parameters,
  `BRANCH if params.NAME == 'VALUE' else BRANCH` for str parameters, or a constant `BRANCH`.
  A decision without `resolve` is reported under `needs_human`. Status belongs to the
  library: `create` and `edit` always produce a `draft`, and a `tested` or pinned version is
  never changed in place. Plan pins arrive with O5.
- **Plans from workflows (O5).** Planning reaches the library only through its own ports
  (`IWorkflowCatalog`, `IBriefRenderer`); the adapters live in planning infrastructure.
  Decisions with a `resolve` rule are settled when the plan is created, but a gate counts as
  passed only once its own prerequisites are done, so a pre-settled branch never runs early.
  Without a human, approvals settle automatically after each completion or resolution and
  `decision resolve` refuses them. Pins are empty files at
  `.orca-planner/pins/<workflow>@<version>/<plan-id>`, written before the plan is saved, so
  a failure leaves at worst a stale pin that only freezes a version. A plan's identity for
  idempotent retries is its request, HITL policy and workflow pin with parameters.
- **Parallelism (O6).** Write scopes are paths or globs; a plain path covers everything below
  it. Write conflicts are not stored as edges: they are derived each time from the
  dependency order (ties broken by insertion order), and only between tasks that neither
  precede nor follow each other. A split is validated as a whole and leaves the plan
  untouched if it fails: children must stay within the parent's `writes`, together cover
  its outputs and done-when checks, require only siblings, and siblings that could run
  together must not overlap. The split reason is stored on the parent task, shown by
  `plan show` (children beneath their parent) and logged as a `split` event.
- **Reuse (O7).** A run passes verify when a task running a step with ID `verify` (any
  version) completed, which already requires evidence for each of its done-when checks. Run
  records and pins live in the project directory, so statistics are per project. Promotion
  changes only the status; content comparison for imports ignores status, so importing a
  tested copy over an identical local draft keeps the local file. A bundle is YAML with
  `format: 1` and the step and workflow documents as text blocks; its workflows are
  validated against the incoming steps before anything is written.
- **Evidence.** Completion copies every output that names an existing local file or
  directory into `plans/<id>/evidence/<task>/<assignment>/<output>/` (beside the SQLite
  database for that backend) before the plan is written, and stores the copy's path. A
  retried completion whose source is gone reuses the copy, so the retry stays idempotent.
  `workflow validate` also accepts `WORKFLOW[@VERSION]` and `workflow list --status` filters.
- **Event log.** Events are not emitted by the aggregate: each write diffs the plan before
  and after the command (`domain/services/transitions.py`), so no use case can forget one.
  Kinds: created, task_added, sealed, split, skipped, claimed, dispatched, completed,
  failed, retried, decided, approved and warning; a resolved gate records `by` person, rule
  or evidence. The file backend appends to `plans/<id>/events.jsonl` after the plan is
  replaced (a crash in between loses a line, never state); SQLite writes an `events` table
  in the same transaction. `plan events ID` prints the log.
- **Memory (O8).** The port lives in planning, where recall and remember happen; adapters
  are in planning infrastructure. Recall runs for steps with ID `plan` and remember after a
  task with step ID `conclude` completes, after the plan is saved. The conclusion's `plan`
  and `workflow` always come from the plan; front matter may set `outcome` (default
  `delivered`). Memory failures are returned as `warnings` in the command result and logged
  as `warning` events. The command adapter splits its template with shell
  rules but never runs a shell, and gives up after 60 seconds.
- **Storage (O2).** Plan IDs are lowercase portable path segments. A `[storage] path` in the
  project config applies only to the backend the project config names (file by default).

## Proposed order

1. Rename `plot` → `orca-planner` (package `orca_planner`): CLI entry point, skill, guide,
   README. Drop v0.1/v0.2 compatibility.
2. Storage port: adapter selection, shared contract tests, `FilePlanRepository`.
3. Step library: schema, `step create|edit|show|list|validate`, versioning, brief assembly,
   built-in layer with the starter steps.
4. Workflow library: harness nodes with `uses`, `workflow create|edit|show|validate`,
   decision `resolve` rules.
5. Plans from workflows: version pinning, the required `--hitl | --no-hitl` flag, parameters,
   declared outputs on completion. Replace the hardcoded intake, specify and test-design flow
   with library steps.
6. Parallelism: ready set from data dependencies and write conflicts, the unnecessary-edge
   lint, AI decomposition checks at seal.
7. Reuse: user library, `promote`, run statistics, `export` and `import`.
8. Memory port with the file, none and command adapters; conclusion format.
9. Later: Orca execution and the move to the Orca repository.

Steps 3 and 4 depend on 1 only and can be built in parallel. Steps 2 and 8 are independent of
the library work.

## Decisions so far

- Plan runtime state lives in `.orca-planner/`. Storage is a port, with file (default) and
  SQLite adapters.
- The human-in-the-loop flag is required, with no default.
- Memory tools such as noesis are external and plug in through the `command` adapter.
- Merging is not part of verify. Integrate comes before verify. Delivery (merge or MR) is an
  ordinary step chosen by a workflow parameter.
- Workflows are decision diagrams, not linked lists. Parallelism is maximised and limited
  only by data dependencies, write conflicts and explicit edges.
- Steps and workflows are reusable, versioned and editable library items. Workflows are
  promoted once proven and can be exported to other projects.
- The planning agent may split any step into tasks, and every split is tracked.
- Steps declare the skills and agents they require. Validation checks them, and the prompt
  carries the instructions for complying with them.
- No templating. Step prompts are fixed text naming specific tools, and the planner adds plan
  data through a fixed brief layout.
- A workflow version becomes `tested` after a run that passes verify with every test green
  and finishes.
- A conclusion contains decisions, gotchas, what to do differently, and links to evidence.
- The CLI never calls a model. An agent session drives it through the skill; the CLI stores
  state and enforces rules, so it stays deterministic and testable.
- The fixed intake, specify and test-design flow becomes ordinary library steps in the default
  workflow. The hardcoded sequence is removed.
- No backward compatibility with v0.1/v0.2 plans or databases. The rename is a clean cut.
- Starter steps and the `feature-tdd` workflow ship in the package as a built-in library layer.
- A task cannot complete until it provides every declared output.
- Names: Python package `orca_planner`, command `orca-planner`.
