# Test designs

All tests drive the CLI through `orca_planner.interfaces.cli.app.run` with `--json`, on both
backends via the existing autouse fixture, in a new `tests/test_sub_workflows.py`. A shared
fixture writes project step definitions and workflows into `.orca-planner/`:

Step definitions (one output each unless noted, `done_when: [done]`):

- `make-x`: outputs `x`. `make-ticket`: outputs `ticket`.
- `use-x`: inputs `[x]`, outputs `y`. `use-ticket`: inputs `[ticket]`, outputs `spec`.
- `use-y`: inputs `[y]`, outputs `z`. `check`: profile `verify`, inputs `[y]`, outputs `report`.
- `ok`: an approval step definition. `pick`: a decision step definition.

Workflows:

- `side`: outputs `side_out`.
- `inner@1`: `inputs: [ticket]`, `outputs: [y]`. Diagram
  `spec[Spec] --> mk[Make x] --> use[Use x] --> check[Check] --> ok((Ok))` and
  `spec --> side[Side]`. Nodes: `spec: use-ticket@1`, `mk: make-x@1`, `use: use-x@1`,
  `check: check@1`, `side: side@1`, `ok: ok@1`. Entry `spec`; exits `ok` and `side`;
  `mk` and `side` run in parallel.
- `outer@1`: `intake[Intake] --> build[[Build]] --> close[Close]`. `intake: make-ticket@1`,
  `build: workflow:inner@1`, `close: use-y@1`.
- `deep@1`: `outer@1` wrapped once more: `start[Start] --> wrap[[Wrap]]`,
  `start: make-ticket@1`, `wrap: workflow:mid@1`, where `mid@1` has `inputs: [ticket]` and
  `review[[Review]]` using `workflow:inner@1`.

## T1. Expansion, prefixes and wiring (AC3, AC4)

- **Setup:** `outer@1`.
- **Action:** `plan create p req.md --workflow outer@1 --no-hitl --yes`, then `task show p`.
- **Assert:**
  - step IDs == `{intake, build.spec, build.mk, build.use, build.check, build.side, close}`; gates ==
    `{build.ok}`.
  - `build.spec.requires == ["intake"]` (edge into the node reaches the entry).
  - `close.requires` is `{build.ok, build.side}` (every exit).
  - after completing `intake` and `build.spec`, `ready == {build.mk, build.side}`.

## T2. Two levels deep (AC3)

- **Setup:** `deep@1`.
- **Action:** `plan create d ... --workflow deep@1 --no-hitl`.
- **Assert:** step IDs include `wrap.review.spec` and `wrap.review.use`; gate
  `wrap.review.ok` exists; `task show d` lists the pins `deep@1`, `mid@1`, `inner@1`.

## T3. Cycle between workflows (AC2)

- **Setup:** `a@1` with node `n: workflow:b@1`; `b@1` with node `n: workflow:a@1`.
- **Action:** `workflow validate a@1`.
- **Assert:** exit 1; `invalid_workflow`; one error message contains `a@1 -> b@1 -> a@1`.
- **Also:** `n: workflow:nope@1` and `n: workflow:b@9` each give `invalid_workflow` with
  `node == "n"` (AC1); `inner@1` alone validates (AC1).

## T4. Input from an enclosing context; input nobody provides (AC5)

- **Setup:** `outer@1` (`build.spec` needs `ticket`, produced only by outer `intake`).
- **Action:** complete `intake` with `ticket=/abs/ticket.md`; `step brief p build.spec --json`.
- **Assert:** `result.inputs["ticket"]` points at the archived copy of `intake`'s `ticket`.
- **Negative:** `outer-bad@1` = `outer@1` without `intake`. `workflow validate` exits 1;
  an error has `node == "build.spec"` (or `build` with the path in the message) and names
  `ticket`.
- **Shadowing:** `inner-shadow@1` adds an inner `make-ticket` before `spec`; the brief's
  `ticket` points at the inner producer, not the outer one.

## T5. Undeclared inner output used outside (AC6)

- **Setup:** `outer-leak@1`: `close` uses a step definition whose input is `x` (inner, not in
  `inner@1`'s `outputs`).
- **Action:** `workflow validate outer-leak@1`.
- **Assert:** exit 1; error on `close` naming `x`.

## T6. Same sub-workflow twice (AC7)

- **Setup:** `twice@1`: `intake --> a[[A]]`, `intake --> b[[B]]`, both `workflow:inner@1`.
- **Action:** validate.
- **Assert:** exit 1; error names output `y` and both nodes `a` and `b`.
- **Then:** add `outputs: {y: y_a}` to `a` and `{y: y_b}` to `b`; validate passes; a task
  from it has steps `a.use` and `b.use`, and a step definition reading `y_a` is bound to `a.use`.
- **Also:** `outputs: {nope: q}` is refused, naming `nope`.

## T7. Parameters (AC8)

- **Setup:** `inner-p@1` with `params: {fast: {type: bool, default: false}}` and a decision
  `resolve: quick if params.fast else slow`; `outer-p@1` with
  `params: {fast: {type: bool, default: true}}` and `with: {fast: params.fast}`.
- **Action:** `plan create ... --workflow outer-p@1 --param fast=false`.
- **Assert:** gate `build.choice.resolution == "slow"`; with `fast=true`, `"quick"`.
- **Negative (validate):** `with: {nope: true}` → names `nope`; `with: {fast: params.nope}`
  → names `params.nope`; `with: {fast: maybe}` → "true or false"; forwarding a `str` outer
  param into a `bool` inner param is refused.

## T8. Inner gates (AC9)

- **Setup:** `outer@1`, `--hitl`.
- **Action:** complete up to `build.check`; `decision resolve p build.ok approved --yes`.
- **Assert:** ok; `build.ok.resolution == "approved"`; `close` becomes ready once
  `build.side` is done.
- **Negative:** `inner-open@1` has a decision `choose` with no `resolve` and no `by`;
  `outer-open@1` uses it. `plan create --no-hitl` exits 1 naming `build.choose`;
  `workflow show outer-open@1` has `needs_human == ["build.choose"]`.

## T9. Drawing collapsed and expanded (AC10)

- **Action/assert:**
  - `workflow show outer@1 --json`: `mermaid` contains `build[["Build<br/>inner@1"]]` and
    no `subgraph`.
  - `--expand build`: contains `subgraph build ["inner@1"]`, `build__spec`, `intake -->
    build__spec` and `build__ok --> close`, `build__side --> close`.
  - `workflow show deep@1 --expand wrap.review`: contains `subgraph wrap` and
    `subgraph wrap__review`.
  - `--expand all` equals `--expand wrap --expand wrap.review` for `deep@1`.
  - `--expand nope`: exit 2, `invalid_usage`, metadata lists `["build"]`.
  - `task show p --json` after completing `intake` and `build.spec`: collapsed label of
    `build` contains `1/5 completed`; with `--expand build`, the `build__spec` label contains
    `completed` and `build__mk` contains `pending`.

## T10. Promote, export, delete (AC11)

- **Promote:** `inner@1` draft, `outer@1` has a passed run (fake via a completed task with a
  verify step). `workflow promote outer@1` → `promotion_refused`, `metadata.drafts ==
  ["inner@1"]`. After `inner@1` is promoted (its own run passed, recorded by the same task
  because `check` sits inside it), `outer@1` promotes.
- **Export:** `workflow export outer@1 --output b.yaml`: `result.workflows ==
  ["outer@1", "inner@1"]`; `result.step definitions` includes `use-ticket@1` and `make-ticket@1`.
  Import into a fresh store, then `workflow validate outer@1` passes.
- **Delete:** `workflow delete inner@1 --yes` → `in_use`, `metadata.pinned_by["inner@1"]`
  contains `workflow:outer@1`. `workflow edit inner` writes version 2 (`versioned`).

## T11. Loops (AC12)

- **Setup:** `outer-loop@1`: `intake --> build[[Build]] --> gate{Again?}`,
  `gate -->|again| intake`, `gate -->|done| close`, `by: agent`.
- **Action:** run every step to `gate`; `decision resolve p gate again --reason r --yes`.
- **Assert:** `intake`, `build.spec`, `build.mk`, `build.use`, `build.check`, `build.side` each have
  `generation == 2` (generations start at 1; contract Q-001) and are pending again; `build.ok` resolution is cleared.
- **Inner loop:** `inner-loop@1` = `inner@1` with `check --> retry{Retry?}`,
  `retry -->|again| mk`, `retry -->|ok| ok`, `by: agent`; resolving `build.retry again`
  reopens `build.mk`, `build.use`, `build.check` and leaves
  outer `intake` at generation 1.

## T12. Nothing changes for existing workflows (AC13)

- **Action:** the existing suite runs unchanged on both backends.
- **Assert:** green. Plus: a task record written before this change (fixture JSON without
  `bindings`) loads; its brief resolves inputs exactly as before.
