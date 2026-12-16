# Workflows: decision diagrams of step definitions

```text
orca-planner workflow list [--status draft|tested]
orca-planner workflow show ID[@V] [--mermaid] [--expand PATH|all]...
orca-planner workflow validate FILE|ID[@V]
orca-planner workflow create ID [--from FILE] [--user] --yes
orca-planner workflow edit ID [--from FILE] [--user] --yes
orca-planner workflow promote ID@V --yes
orca-planner workflow export ID[@V] --output FILE --yes
orca-planner workflow import FILE [--user] --yes
orca-planner workflow delete ID[@V] [--user] [--force] --yes
orca-planner import --path IMAGE|--diagram FILE [--id ID] [--name NAME] [--dry-run] [--model ID] [--placement P] [--timeout S] [--no-wait | --result HANDLE] --yes
```

Nothing is built in: users write their own workflows. `examples/feature-tdd/` in the
orca-planner repo is a worked example (step definitions, workflow, `install.sh`).

- `show` returns nodes with their pinned step definition versions, `needs_human` (decisions without a
  `resolve` rule: only `--hitl` tasks can run them), missing tools, run statistics (tasks
  started, finished, passed verify), warnings and the Mermaid diagram.
- `validate` checks against the step definitions in the workflow store: pinned versions, shapes, parameters, `resolve`
  rules, inputs nothing produces. It warns about edges that serialize steps for no reason.
- `create` writes draft version 1. `edit` changes an unpinned draft in place; a tested or pinned
  version gets a new draft.
- `promote` marks a version `tested`; refused with `promotion_refused` until a task from it
  finished with its `verify` step completed, or while it uses a `draft` sub-workflow
  (`metadata.drafts`).
- `export` writes the workflow, every sub-workflow and every step definition version they pin to one bundle. `import` adds the
  bundle's new versions, all or nothing: a version present with different content is refused with
  `bundle_conflict`.
- `delete` removes one version, or every version in the chosen layer (project, or `--user`).
  Refused with `in_use` (`metadata.pinned_by`) while tasks pin it. Tasks copy their steps at
  creation, so `--force` is safe for them: it deletes the version and drops its pins and runs.
  A version another workflow uses (`workflow:W@V` in `pinned_by`) is refused even with
  `--force`: edit or delete that workflow first.

## Import from an image

`import --path IMAGE` (PNG, JPEG, WEBP, GIF, SVG; format read from the content) saves a draft
workflow `ID@1` in the user store and one placeholder step definition `ID-NODE@1` per node, with an empty
prompt and no `done_when`. Rectangles are steps, diamonds decisions (branch labels kept),
circles approvals; start/end ovals are dropped; other shapes become steps with an
`unknown_shape` warning. `--dry-run` prints `mermaid`, `nodes`, `edges`, `warnings` and saves
nothing; `--diagram FILE` saves an edited copy of that Mermaid instead of an image.

A parseable SVG is read locally. Other images are read by the worker reader (default inside
Orca): one Orca worker writes a Mermaid flowchart, which goes through `--diagram`. The image goes
to the Orca worker's Claude session (subscription), not to the API; no key needed. Options:
`--model` (else `[orca] model`, else `claude-sonnet-5-5`), `--placement` (default `current`),
`--timeout` (default 300, else `vision_worker_timeout`), `--no-wait` (prints a handle) and
`--result HANDLE` (`running|done|failed`). The API reader is opt-in: `[vision] reader = "api"`
with `ANTHROPIC_API_KEY`. Outside Orca without it: `vision_unavailable`, whose next steps name
both options. Other errors: `vision_worker_failed`, `unreadable_image`,
`image_too_large`, `unsupported_image_format`, `no_workflow_found`, `workflow_exists`,
`step_exists`.

The placeholder step definitions are incomplete: `step-definition show` lists `gaps`, `workflow show` warns, and
`plan create` refuses with `incomplete_step_definition`. Fill each with `step-definition edit STEP_ID --from FILE
--user --yes` (writes `@2`, since the workflow pins `@1`), then repin with `workflow edit ID
--from FILE --user --yes`. Do not invent prompts: ask the user what each step definition should do.

## Workflow file (`workflows/ID@V.yaml`)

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

A node may add `worker: {model, effort}`; it replaces the step definition's `worker` wholesale. Precedence for
`orca dispatch`: its `--model`/`--effort` flags, then the node, then the step definition. `instructions` puts
the resolved values in the dispatch command. With no model anywhere dispatch fails with
`invalid_usage`. A legacy `worker.agent` is rejected with `invalid_workflow`: set `worker.model`
to a model id such as `claude-sonnet-5-5`. The model text is not checked until dispatch. Only step nodes and `by: agent` decisions use it; on an approval or a `by: person`
decision it is accepted and ignored.

`resolve` forms: `B if params.X else C` (bool), `B if params.X == 'v' else C` (str), constant `B`.

Who settles a decision:

| Node fields | Settled by | When |
|---|---|---|
| `resolve: RULE` | the rule | at `plan create`, from the parameters |
| none, or `by: person` | a person | at run time; only in `--hitl` tasks |
| `by: agent` | an agent | at run time, in any task, from the decision brief |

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
  counts as approved). `decision resolve TASK_ID NODE rejected` then takes the rejected path.
- A labelled branch of a decision or approval may point back to an earlier node: a loop.
  Taking it makes that node and every node after it that already ran pending again (new
  generation; claim with new assignment IDs), logs `looped` and `reopened` events, and
  counts a round on the gate (`rounds`). After `max_loops` rounds the loop is refused with
  the remaining `options`. Any other edge back to an earlier node is a cycle error, and a
  decision that loops needs a person or an agent, not a `resolve` rule.

A node has `resolve` or `by`, not both. For an agent decision, `instructions` lists
`decision brief TASK_ID NODE --json`: its `content` frames the decision (choose one branch, cite
the evidence, stop if nothing supports a branch), lists the branches and the nodes each leads
to, then the step definition's prompt, the request and what earlier steps produced. Record the answer with
`decision resolve TASK_ID NODE BRANCH --reason "WHY" --yes`; the reason is required and lands on
the gate (`reason`) and in the `decided` event (`by: agent`).
## Late-bound step definition (role and variant)

```yaml
params:
  domain: {type: str, default: technical, values: [technical, legal, marketing]}
nodes:
  draft: {uses: 'role:draft-document', variant: params.domain}   # or a literal: variant: legal
```

A role is a slot; a variant is the specialisation that fills it. The variant is a free label
for whatever differs (a domain, a review lens such as `security`, a language, a market); the
tool never reads it as a programming language.

`uses: role:ROLE` picks the step definition whose `implements` is ROLE and whose `variant` matches. `variant`
is a literal or `params.X` of a `str` param; the param's optional `values` lists the allowed keys.
`workflow validate` checks every candidate variant. `plan create --param domain=legal` finds the
step definition (project layer before user layer) and pins it; a value outside `values` is refused, and a
missing or ambiguous variant names the role and variant. Creating the same task again is
`unchanged`. Step definitions only: no sub-workflow roles.

## Sub-workflows

A node may run a whole workflow: `uses: workflow:ID@V`, drawn `[[Label]]`. Only `uses`,
`with` and `outputs` are allowed on it; the version must be pinned. `examples/jira-workflow/`
in the orca-planner repo wraps `feature-tdd` this way.

```yaml
id: jira-workflow
params:
  merge_request: {type: bool, default: 'true'}
diagram: |
  flowchart TD
    intake[Read ticket] --> build[[Build with feature-tdd]]
    build --> close[Close ticket]
nodes:
  intake: {uses: jira-intake@1}
  build:  {uses: workflow:feature-tdd@1, with: {merge_request: params.merge_request}}
  close:  {uses: jira-close@1}
```

- Interface: a workflow may list `inputs: [NAME, ...]` (names it takes from the enclosing
  context) and `outputs: [NAME, ...]` (names it publishes, each produced by one inner node).
  Without them it publishes nothing.
- Contexts: a step definition's input resolves from its own workflow first, then each enclosing one, then
  the global (top) one; the nearest producer wins. Only declared `outputs` reach the enclosing
  context. Two producers of one name in a context are refused; rename on the using node with
  `outputs: {INNER: OUTER}`, e.g. the same sub-workflow used twice.
- Pass-through: a name in the innermost workflow's `inputs:` resolves outward through levels
  that do not declare it. Validated alone, such an intermediate workflow is refused (`needs
  inputs [...] that no enclosing context provides`): give it `inputs:` to save it on its own.
- `with:` sets inner params: a literal, or `params.X` to forward the outer param. Unknown
  params, wrong types and unset params without default are refused.
- A cycle of workflows is refused, naming each one (`a@1 -> b@1 -> a@1`).
- Creating the task expands it once: inner steps and gates get the node path as prefix
  (`build.specify`, nested `build.review.check`). Edges into the node lead to its entry nodes,
  edges out leave from its exit nodes. Inner gates are resolved by path:
  `decision resolve TASK_ID build.approve approved --yes`. `needs_human` lists them by path.
- An outer loop back before the node reopens every inner node that ran; an inner loop stays
  inside.
- `workflow show` and `task show` draw it collapsed; `--expand PATH` (repeat it for nested
  paths) or `--expand all` draws it as a subgraph, with step statuses in `task show`. An
  unknown path is refused with `invalid_usage` (`metadata.valid`).

Errors: `invalid_workflow` (`metadata.errors`), `unknown_workflow`.
