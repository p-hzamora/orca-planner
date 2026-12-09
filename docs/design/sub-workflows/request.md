# Sub-workflows: workflows that use other workflows as nodes

## Problem

A workflow node can only use a step (`uses: NAME@V`). To reuse a whole behaviour, such as
`feature-tdd`, inside a larger flow, such as a `jira-workflow` that takes a ticket, builds it
and closes it, the user has to copy every node of `feature-tdd` into the new workflow. Each
copy then drifts, and nothing can be packaged and reused.

Programs do not solve this: a program runs several plans (assignments) side by side, each from
its own request. This request is about one workflow being built out of other workflows, inside
a single plan.

## What I want

A node may use a whole workflow: `uses: workflow:ID@V`. The design (`docs/design/orca-planner.md`,
"Sub-workflows (later)") already reserves this form.

```yaml
# jira-workflow/1.yaml
params:
  merge_request: {type: bool, default: true}
diagram: |
  flowchart TD
    intake[Jira intake] --> build[[Feature TDD]]
    build --> close[Close ticket]
nodes:
  intake: {uses: jira-intake@1}
  build:
    uses: workflow:feature-tdd@2
    with: {merge_request: params.merge_request}
    outputs: {verification_report: build_report}
  close: {uses: jira-close@1}        # inputs: [build_report]
```

### Settled points

1. **Contexts (scopes).** Each workflow instance in a plan has its own context of outputs.
   The outermost workflow's context is the global one.
   - A step reads an input from its own workflow's context first, then from each enclosing
     context up to the global one. So an inner workflow can rely on what the outer workflow
     already produced (the request, the ticket data) without restating it.
   - What a workflow produces stays in its own context: private by default.
   - A workflow declares the interface it offers when it is used as a node: `inputs:` (names
     it needs from the outside) and `outputs:` (names it publishes to the enclosing context).
     Only declared outputs reach the enclosing context.
   - The using node may rename published outputs (`outputs: {inner_name: outer_name}`), so the
     same sub-workflow can be used twice in one workflow and clashes can be avoided.
   - A workflow can add its own context at any level; nesting gives as much privacy as needed.
2. **Parameters.** `with:` on the node sets the sub-workflow's params. Values are literals or
   `params.X`, which forwards the outer workflow's param. Unset params use the sub-workflow's
   defaults.
3. **Inner gates.** Approvals and decisions inside a sub-workflow stay gates of the plan, with
   the node path as prefix (`build.approve`, `build.deliver`), resolved with
   `decision resolve PLAN build.approve ...`. `resolve` rules read the sub-workflow's params.
4. **Zoom-in.** `workflow show` draws a sub-workflow node collapsed, with the Mermaid
   subroutine shape `[[Label]]`. `--expand NODE` opens one node as a Mermaid `subgraph`
   (a nested path, `build.review`, opens deeper levels); `--expand all` opens every level.
   `plan show` takes the same flags and shows the status of each inner task.
5. **Versions.** A sub-workflow is pinned like a step. A `tested` workflow may only use
   `tested` sub-workflows: `promote` refuses otherwise. A workflow that ends up using itself
   (A uses B uses A) is refused.

## Acceptance criteria

1. `workflow validate` accepts a node `uses: workflow:ID@V` and refuses an unknown workflow
   or version with `invalid_workflow`, naming the node.
2. A cycle of workflows (A uses B uses A) is refused, naming every workflow in the cycle.
3. `plan create` expands a sub-workflow node into its inner tasks and gates, with IDs prefixed
   by the node path (`build.specify`; nested: `build.review.check`).
4. Edges into a sub-workflow node lead to its entry nodes (no inner predecessor); edges out of
   it leave from its exit nodes (no inner successor). Parallelism inside is unchanged.
5. A step's input resolves from its own context, then each enclosing context, then the global
   one. An input that no context provides is refused at validate time with the node path and
   the input name.
6. Only a sub-workflow's declared `outputs` reach the enclosing context. An outer step that
   needs an undeclared inner output is refused at validate time.
7. The same sub-workflow used twice in one workflow validates when the node renames the
   outputs that would clash, and is refused without the renames, naming the output.
8. `with:` sets inner params; `params.X` forwards the outer param; an unknown param or a value
   of the wrong type is refused.
9. Inner approvals and decisions are plan gates named by node path. Under `--no-hitl`, an
   inner decision without a `resolve` rule or `by: agent` refuses `plan create`, and
   `workflow show` lists it in `needs_human` by node path.
10. `workflow show` and `plan show` draw sub-workflows collapsed; `--expand NODE` and
    `--expand all` draw them as subgraphs; `plan show` shows inner task statuses.
11. `promote` refuses a workflow that uses a `draft` sub-workflow. `export` bundles every
    sub-workflow and every step it pins. `delete` of a sub-workflow version a workflow or plan
    pins is refused with `in_use`.
12. An outer loop back to a node before a sub-workflow reopens every inner node that already
    ran; an inner loop stays inside its sub-workflow.
13. Existing workflows and plans behave exactly as before.

## Scope

Design only: `docs/design/sub-workflows/`. No code changes in this plan.

## Test cases requested

- sub-workflow node expanded into prefixed tasks, entry and exit edges wired
- nested sub-workflows two levels deep
- cycle between workflows refused
- input resolved from an enclosing context; input no context provides refused
- undeclared inner output used by an outer step refused
- same sub-workflow twice, with and without output renames
- params forwarded with `params.X`; unknown and mistyped params refused
- inner approval resolved by node path; inner open decision under `--no-hitl` refused
- collapsed and expanded Mermaid for `workflow show` and `plan show`
- promote with a draft sub-workflow refused; export bundles nested workflows
- outer loop reopens inner nodes
