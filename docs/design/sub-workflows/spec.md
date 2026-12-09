# Specification: sub-workflows

## Behaviour

A **sub-workflow node** is a workflow node whose `uses` names a whole workflow instead of a
step. When a plan is created, the node is replaced by the inner workflow's tasks and gates.
The plan stays an ordinary, flat plan: nothing at run time knows about nesting except the
task IDs, the input bindings and the drawings.

1. **Node form.** `uses: workflow:ID@V`. The diagram draws the node with the Mermaid
   subroutine shape `id[[Label]]`; the shape gives the new node kind `workflow`. A node drawn
   `[[...]]` must use `workflow:...`, and a `workflow:` node must be drawn `[[...]]`.
   Allowed fields: `uses`, `with`, `outputs`. `resolve`, `by`, `when` and `max_loops` are
   refused on a workflow node. The version must be pinned (`@V`), like a step.
2. **Interface.** A workflow may declare two new optional top-level lists:
   - `inputs: [NAME, ...]`: names it needs from the enclosing context. An inner step input
     that no earlier inner node produces must be listed here, or be `request`, or validation
     fails as today ("needs inputs [...] that no earlier node produces").
   - `outputs: [NAME, ...]`: names it publishes to the enclosing context. Each must be
     produced by exactly one inner node (step task, or a nested sub-workflow that publishes
     it).
   A workflow without these lists behaves exactly as today and publishes nothing.
3. **Contexts.** Each workflow instance in a plan has a context: the outputs its own nodes
   produce, plus the outputs its nested sub-workflows publish. The plan's top workflow is the
   global context.
   - A step input resolves, in order: (a) an output of an earlier node (graph ancestor) in
     the step's own context; (b) otherwise the same lookup, from the sub-workflow node, in
     each enclosing context outward to the global one; (c) otherwise `request` from the plan,
     or a program import. Nearest wins: an inner output shadows an outer one with the same
     name.
   - An inner workflow's outputs never reach the enclosing context unless listed in its
     `outputs`.
   - The using node may rename published outputs: `outputs: {INNER: OUTER}`. Unlisted
     published outputs keep their names. Renaming a name the sub-workflow does not publish
     is refused.
   - Two producers of the same name in one context (a step and a sub-workflow, or two
     sub-workflow nodes) are refused, naming the output and both nodes.
4. **Parameters.** `with:` on a workflow node sets inner workflow params. A value is a
   literal, or `params.X`, which takes the enclosing workflow's param `X`. Unset params take
   the inner default; an unset param without default is refused. An unknown param, an
   unknown `params.X`, or a value that is not `true`/`false` for a `bool` param (a forwarded
   param must have the same type) is refused, naming the node and param.
5. **Expansion (`plan create`).** Recursive, depth first:
   - Inner task and gate IDs are prefixed with the node path and `.`: `build.specify`;
     nested: `build.review.check`. Top-level IDs are unchanged.
   - Edges into the workflow node lead to every **entry** node (no inner predecessor).
     Edges out of it leave from every **exit** node (no inner successor). An exit on a
     branch that is skipped counts as finished for the outer successor, as a skipped task
     does today.
   - Inner `resolve` rules are evaluated with the inner params resolved by `with:`.
   - Each step task gets **bindings**: for every input, the producing task ID (and the
     producer's output name, which differs when renamed), `request`, or an import. They are
     computed once from the contexts and stored in the task definition. The brief reads
     inputs through the bindings; a task without bindings (every existing plan, harness
     tasks) keeps today's nearest-upstream lookup.
6. **Gates.** Inner approvals and decisions become plan gates under their prefixed IDs and
   keep their `by`, `resolve`, `when` and `max_loops`. `decision resolve PLAN build.approve
   approved --yes` resolves them. Under `--no-hitl`, any inner decision without a `resolve`
   rule or `by: agent`, at any depth, refuses `plan create`; `workflow show` lists it in
   `needs_human` by node path.
7. **Loops.** A loop edge inside a sub-workflow stays inside it (its targets are inner
   nodes). An outer loop that targets a workflow node targets its entry nodes. Reopening
   follows the expanded `requires`, so every inner node after the target that already ran
   runs again, as today.
8. **Drawing (zoom-in).**
   - `workflow show ID [--mermaid]` draws workflow nodes collapsed: `build[["Feature
     TDD<br/>feature-tdd@2"]]`.
   - `--expand PATH` (repeatable) opens the workflow node at `PATH` (`build`, or nested
     `build.review`) as a Mermaid `subgraph` titled `ID@V`, with edges wired to its entry and
     exit nodes; opening a nested path also opens its parents. `--expand all` opens every
     level. An unknown path is refused with `invalid_usage`, listing the valid paths.
   - `plan show ID` takes the same flags. A collapsed workflow node shows the aggregate
     status of its inner tasks (`3/12 completed`, `failed`, ...); expanded nodes show each
     inner task's status.
   - Mermaid IDs may not contain `.`: drawings map `build.specify` to `build__specify` and
     keep the dotted path in the label.
9. **Versions and the store.**
   - Validation resolves sub-workflows from the workflow store like steps: an unknown
     workflow or version is refused (`invalid_workflow`, naming the node).
   - A cycle of workflow references (A uses B uses A, at any depth, any version) is refused,
     naming the chain `a@1 -> b@1 -> a@1`.
   - `promote` refuses a workflow that uses, at any depth, a sub-workflow that is not
     `tested` (`promotion_refused`, `metadata.drafts`).
   - `plan create` pins the top workflow and every sub-workflow version it expands.
   - A workflow version used by another workflow's file, or pinned by a plan, is in use:
     `workflow delete` refuses it with `in_use`, `metadata.pinned_by` listing
     `workflow:ID@V` and plans; `workflow edit` creates a new version instead of changing
     it in place.
   - `export` bundles every sub-workflow at any depth and every step they pin; `import`
     stays all or nothing.
   - Run statistics: a plan records a run for every workflow version it expands. That
     run is `passed` when a `verify`-profile task inside that instance completed. So a
     sub-workflow becomes promotable by being run inside another workflow.
10. **Programs.** A program edge may only name outputs in the plan's global context (top
    level outputs and published ones). Inner private outputs are refused as "not declared".
11. **Briefs.** A task inside a sub-workflow shows its path and the workflow it came from
    in the title: `build.specify (specify@1, in feature-tdd@2)`.

## Constraints

- Existing workflow files, plans and harness diagrams behave exactly as before; the only
  plan-level change is the optional `bindings` field on task definitions, absent on old
  plans (both storage backends must read old records unchanged).
- Expansion lives in the workflow context's compile path (`WorkflowCatalog.compile`); the
  plan aggregate only learns to read bindings. No new bounded context.
- Mermaid syntax stays only in `shared/mermaid.py` (`[[...]]` parsing and subgraph output).
- No new runtime dependency. Python 3.14, mypy strict, ruff, import-linter contracts kept.

## Out of scope

- Choosing a sub-workflow at run time (a decision that picks a workflow).
- Sub-workflows in hand-written harness diagrams (`diagram compile`, `task put`).
- A different `hitl` per sub-workflow: the plan's setting applies to every level.
- A graphical or HTML zoom viewer; only the CLI `--expand` flags.
- Unpinned sub-workflow references (`workflow:ID` without `@V`).
- A depth limit; cycles are refused, depth is otherwise free.

## Verification of each acceptance criterion

| AC | Verified by |
| --- | --- |
| AC1 | test: `workflow validate` on a file with `workflow:inner@1` passes; with `workflow:nope@1` and `workflow:inner@9` exits 1, `invalid_workflow` errors name the node |
| AC2 | test: a@1 uses b@1 uses a@1; validate refuses, message contains `a@1 -> b@1 -> a@1` |
| AC3 | test: `plan create` from outer; `plan show` task IDs include `build.specify`; two levels: `build.review.check` |
| AC4 | test: inner entry tasks `require` the outer predecessor; the outer successor requires every inner exit; two parallel inner tasks are both ready at once |
| AC5 | test: inner step input produced only by an outer task resolves to it in the brief; an input nobody provides is refused with node path and name |
| AC6 | test: outer step needing an inner output not in `outputs:` is refused at validate time |
| AC7 | test: one sub-workflow used twice; refused naming the output; validates with `outputs: {x: x_a}` and `{x: x_b}` |
| AC8 | test: `with: {flag: params.flag}` forwards; unknown param, unknown `params.y`, `flag: maybe` refused |
| AC9 | test: `decision resolve P build.approve approved` resolves the inner gate; an inner open decision under `--no-hitl` refuses `plan create`; `workflow show` `needs_human` lists `build.choose` |
| AC10 | test: collapsed Mermaid contains `[[`; `--expand build` contains `subgraph build`; `--expand all` opens nested levels; `plan show --expand build` labels carry task statuses |
| AC11 | test: promote with a draft inner refused (`drafts`); export bundle lists inner workflow and its steps; delete of a used inner refused `in_use` with `workflow:outer@1` |
| AC12 | test: outer decision loops back to the node before `build`; inner completed tasks get a new generation; inner loop reopens only inner nodes |
| AC13 | the existing suite passes unchanged on both backends; an old plan record loads and briefs as before |
