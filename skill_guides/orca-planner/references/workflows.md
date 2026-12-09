# Workflows: decision diagrams of steps

```text
orca-planner workflow list [--status draft|tested]
orca-planner workflow show ID[@V] [--mermaid]
orca-planner workflow validate FILE|ID[@V]
orca-planner workflow create ID [--from FILE] [--user] --yes
orca-planner workflow edit ID [--from FILE] [--user] --yes
orca-planner workflow promote ID@V --yes
orca-planner workflow export ID[@V] --output FILE --yes
orca-planner workflow import FILE [--user] --yes
orca-planner workflow delete ID[@V] [--user] [--force] --yes
```

Nothing is built in: users write their own workflows. `examples/feature-tdd/` in the
orca-planner repo is a worked example (steps, workflow, `install.sh`).

- `show` returns nodes with their pinned step versions, `needs_human` (decisions without a
  `resolve` rule: only `--hitl` plans can run them), missing tools, run statistics (plans
  started, finished, passed verify), warnings and the Mermaid diagram.
- `validate` checks against the steps in the workflow store: pinned versions, shapes, parameters, `resolve`
  rules, inputs nothing produces. It warns about edges that serialize tasks for no reason.
- `create` writes draft version 1. `edit` changes an unpinned draft in place; a tested or pinned
  version gets a new draft.
- `promote` marks a version `tested`; refused with `promotion_refused` until a plan from it
  finished with its `verify` step completed.
- `export` writes the workflow and every step version it pins to one bundle. `import` adds the
  bundle's new versions, all or nothing: a version present with different content is refused with
  `bundle_conflict`.
- `delete` removes one version, or every version in the chosen layer (project, or `--user`).
  Refused with `in_use` (`metadata.pinned_by`) while plans pin it. Plans copy their tasks at
  creation, so `--force` is safe for them: it deletes the version and drops its pins and runs.

## Workflow file (`workflows/ID/V.yaml`)

```yaml
id: review
description: Build, check and deliver.
params:
  merge_request: {type: bool, default: true}   # bool | str
diagram: |
  flowchart TD
    build[Build] --> check[Check]
    check --> ok((Approve))
    ok --> deliver{Delivery}
    deliver -->|mr| mr[Open MR]
    deliver -->|direct| merge[Merge]
nodes:
  build:   {uses: implement@1}
  check:   {uses: verify@1, with: {runner: make test}}
  ok:      {uses: approve@1}
  deliver: {uses: delivery-choice@1, resolve: mr if params.merge_request else direct}
  mr:      {uses: merge-request@1}
  merge:   {uses: merge@1}
```

`resolve` forms: `B if params.X else C` (bool), `B if params.X == 'v' else C` (str), constant `B`.

Who settles a decision:

| Node fields | Settled by | When |
|---|---|---|
| `resolve: RULE` | the rule | at `plan create`, from the parameters |
| none, or `by: person` | a person | at run time; only in `--hitl` plans |
| `by: agent` | an agent | at run time, in any plan, from the decision brief |

### Branch meaning, rejections and loops

```yaml
diagram: |
  flowchart TD
    impl[Build] --> verify[Check]
    verify --> pass{Tests pass?}
    pass -->|pass| ship[Ship]
    pass -->|fail| impl
nodes:
  pass:
    uses: delivery-choice@1
    by: agent
    when: {pass: every test passes, fail: a test fails and the build needs a fix}
    max_loops: 3           # default 3
```

- `when` says what each branch means; the decision brief shows it next to the branch.
- An approval may label its edges `approved` and `rejected` (an unlabelled approval edge
  counts as approved). `decision resolve PLAN NODE rejected` then takes the rejected path.
- A labelled branch of a decision or approval may point back to an earlier node: a loop.
  Taking it makes that node and every node after it that already ran pending again (new
  generation; claim with new assignment IDs), logs `looped` and `reopened` events, and
  counts a round on the gate (`rounds`). After `max_loops` rounds the loop is refused with
  the remaining `options`. Any other edge back to an earlier node is a cycle error, and a
  decision that loops needs a person or an agent, not a `resolve` rule.

A node has `resolve` or `by`, not both. For an agent decision, `instructions` lists
`decision brief PLAN NODE --json`: its `content` frames the decision (choose one branch, cite
the evidence, stop if nothing supports a branch), lists the branches and the nodes each leads
to, then the step's prompt, the request and what earlier tasks produced. Record the answer with
`decision resolve PLAN NODE BRANCH --reason "WHY" --yes`; the reason is required and lands on
the gate (`reason`) and in the `decided` event (`by: agent`).
Errors: `invalid_workflow` (`metadata.errors`), `unknown_workflow`.
