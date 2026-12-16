# Implement sub-workflows: workflows that use other workflows as nodes

## Request

Implement the sub-workflows feature designed by the task `sub-workflows`, in
`docs/design/sub-workflows/` (commit 5982f39). A workflow node may use a whole workflow,
`uses: workflow:ID@V`, so behaviour such as `feature-tdd` can be packaged once and reused
inside a larger workflow (for example a `jira-workflow` whose build step definition is `feature-tdd`)
without copying its step definitions. Build it test-first with `feature-tdd@3`, under `--no-hitl`.

Plans are a different feature and stay as they are: a plan runs many tasks side by
side. This feature builds one workflow out of other workflows, inside a single task.

### The design is the source of truth

Read these files before doing anything; every step works from them, not from memory:

| File | What it holds |
| --- | --- |
| `docs/design/sub-workflows/request.md` | the original request: contexts, params, gates, zoom-in, versions |
| `docs/design/sub-workflows/spec.md` | behaviour 1-11, constraints, out of scope, AC verification table |
| `docs/design/sub-workflows/contract.md` | signatures, DTOs, errors, storage, edge cases, import-linter, D-001-D-020 |
| `docs/design/sub-workflows/test-designs.md` | T1-T12, setup, action and exact assertion |
| `docs/design/sub-workflows/decomposition.md` | S1-S10 step split and why |
| `docs/design/sub-workflows/review.md` | AC1-AC13 traced to contract sections and tests |
| `docs/design/sub-workflows/settlements.md` | the user's decisions at the gate; they override the rest |

### Settlements (override contract.md and test-designs.md where they differ)

- **S-0, write sets.** Step write sets come from `contract.md` section 0, not from
  `decomposition.md`.
- **Q-A, pass-through (overrides contract section 2.4 step definition 3 and D-007).** An instance that
  lists a name in its `inputs:` resolves it outward through **every** enclosing level until a
  producer is found. Intermediate levels need no declaration. Step definitions 1, 2, 4 and 5 of
  section 2.4 stay. Step definition 3 becomes: not found, the instance is nested, and `name` is in the
  `inputs:` of the instance or of any nested instance that is resolving it: repeat step definition 1 in
  the parent, starting from the using node, then continue outward. Validation of an
  intermediate workflow treats such pass-through names as open (as if declared), so `mid@1`
  validates without `inputs: [ticket]`. Plan imports (Q-003) still need the **top**
  workflow's `inputs:`.
- **Q-001.** `Step.generation` starts at 1: in T11, reopened nodes are at generation `2` after
  one loop, untouched ones stay at `1` (already corrected in `test-designs.md`).
- **Q-002.** `Task.verified` counts a step with step definition id `verify` **or** profile `verify` for
  composed tasks only; flat tasks keep step definition id `verify` (D-020).
- **Q-003 to Q-009.** Accepted as `contract.md` section 17 proposes.

### Design pattern: Domain-Driven Design, hexagonal architecture

Follow the `python-suite:ddd-hexagonal-python` skill, and `python-suite:ddd-interface-cli`
for every file under `interfaces/cli/`. In particular:

- Dependencies point inward. The domain (`composition.py`, `drawing.py`, entities) has no
  I/O, no yaml, no framework import; application imports only the domain and its own ports.
- `composition.py` and `drawing.py` are pure domain services. Expansion into a flat task
  happens once, at `plan create`, in `WorkflowCatalog.compile` (infrastructure adapter), and
  the planning context never imports the workflow context's domain.
- Handlers are the inbound ports; `application/ports` holds outbound contracts only.
- Responses are built from DTOs, never from entities; mappers are named `to_<destination>`.
- No new exception classes: reuse the existing codes (`contract.md` section 10).
- The import-linter contracts (`contract.md` section 13) must pass, including the new one.
- Before any code is written, run a `python-suite:ddd-reviewer` design-review round on the
  contract and record its findings (the design run skipped it).

## Acceptance criteria

1. `workflow validate` accepts a node `uses: workflow:ID@V` and refuses an unknown workflow or
   version with `invalid_workflow`, naming the node.
2. A cycle of workflows (A uses B uses A) is refused, naming every workflow in the cycle.
3. `plan create` expands a sub-workflow node into its inner steps and gates, with IDs prefixed
   by the node path (`build.specify`; nested: `build.review.check`).
4. Edges into a sub-workflow node lead to its entry nodes (no inner predecessor); edges out of
   it leave from its exit nodes (no inner successor). Parallelism inside is unchanged.
5. A step definition's input resolves from its own context, then each enclosing context, then the global
   one. An input that no context provides is refused at validate time with the node path and
   the input name. A name declared only in the innermost `inputs:` passes through
   intermediate levels that do not declare it (Q-A).
6. Only a sub-workflow's declared `outputs` reach the enclosing context. An outer step definition that
   needs an undeclared inner output is refused at validate time.
7. The same sub-workflow used twice in one workflow validates when the node renames the
   outputs that would clash, and is refused without the renames, naming the output.
8. `with:` sets inner params; `params.X` forwards the outer param; an unknown param or a value
   of the wrong type is refused.
9. Inner approvals and decisions are task gates named by node path. Under `--no-hitl`, an
   inner decision without a `resolve` rule or `by: agent` refuses `plan create`, and
   `workflow show` lists it in `needs_human` by node path.
10. `workflow show` and `task show` draw sub-workflows collapsed; `--expand NODE` and
    `--expand all` draw them as subgraphs; `task show` shows inner step statuses.
11. `promote` refuses a workflow that uses a `draft` sub-workflow. `export` bundles every
    sub-workflow and every step definition it pins. `delete` of a sub-workflow version a workflow or task
    pins is refused with `in_use`.
12. An outer loop back to a node before a sub-workflow reopens every inner node that already
    ran; an inner loop stays inside its sub-workflow.
13. Existing workflows and tasks behave exactly as before: a task record written before this
    change (no `bindings`) loads and its briefs resolve inputs as today.
14. The existing suite, `ruff format --check`, `ruff check`, `mypy --strict` and
    `lint-imports` pass, on both storage backends. Tests run with `uv run pytest`.

## Test cases requested

One per test design in `test-designs.md`, in `tests/test_sub_workflows.py` with one shared
fixture of project-store workflows and step definitions:

- T1 sub-workflow node expanded into prefixed steps, entry and exit edges wired
- T2 nested sub-workflows two levels deep, **plus** the pass-through case: `mid@1` without
  `inputs:`, and `wrap.review.spec`'s brief binds `ticket` to `deep`'s `start` (Q-A)
- T3 cycle between workflows refused
- T4 input resolved from an enclosing context, inner producer shadows outer; input no
  context provides refused
- T5 undeclared inner output used by an outer step definition refused
- T6 same sub-workflow twice, with and without output renames
- T7 params forwarded with `params.X`; unknown and mistyped params refused
- T8 inner approval resolved by node path; inner open decision under `--no-hitl` refused
- T9 collapsed and expanded Mermaid for `workflow show` and `task show`
- T10 promote with a draft sub-workflow refused; export bundles nested workflows; delete of a
  used version refused with `in_use`
- T11 outer loop reopens inner nodes (generation 2); inner loop stays inside
- T12 old task record without `bindings` loads and resolves as before

Each design is labelled `new` (must fail before the change) or `guard` (passes today).

## Implementation steps

The implement step is split into the contract's S1-S9 (S10 docs is the workflow's docs
step). Each child gets the contract sections it implements, the write set from section 0
and the dependencies there: S1, S2, S5 first; S3 after S1+S2; S4 after S2+S5; S6 and S7
after S2; S8 after S4+S5; S9 after all.

## Working rules

- Every source-changing step works in its own git worktree and branch made from `main`
  (`sub-workflows-impl/<step>`), through the `git-worktree-management` skill; the integrate
  step merges them. Never force-push, never rewrite history.
- The tests step never reads implementation files; implementation steps never edit tests.
- If the contract is wrong or incomplete, stop and record the amendment in
  `docs/design/sub-workflows/impl/contract-amendments.md` before coding around it.
- Delivery: open a GitHub pull request against `main` (the default `merge_request`); never
  merge it.

## Paths in scope

- `src/orca_planner/bounded_context/workflow/**`
- `src/orca_planner/bounded_context/planning/**`
- `src/orca_planner/shared/mermaid.py`, new `src/orca_planner/shared/mermaid_draw.py`
- `src/orca_planner/interfaces/cli/**`
- `tests/**`
- `pyproject.toml` (one import-linter contract)
- `docs/**`, `README.md`, `examples/**` (a `jira-workflow` example using `feature-tdd`),
  `src/orca_planner/interfaces/cli/guides/orca-planner.md`, skill guides
- `docs/design/sub-workflows/impl/` (this task's records)

Not in scope: the `library` context, the plans file format, any change to existing step definition
or workflow YAML in the stores.
