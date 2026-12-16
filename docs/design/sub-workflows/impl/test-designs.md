# Test designs: sub-workflows (implementation run)

Inputs: `impl/cases.md` (T1-T12), `impl/spec.md`, `../test-designs.md`, `../contract.md`,
`../settlements.md`. Precedence: `settlements.md` > `contract.md` > `../test-designs.md`.
Error codes, metadata keys and messages below are the ones in `contract.md` sections 2.1,
2.2, 2.3, 9 and 10; Mermaid lines follow sections 1.2-1.4.

All designs live in one new file, `tests/test_sub_workflows.py`. No existing test file is
edited.

## Conventions (copied from the existing suite)

- **Driving the CLI.** Every action goes through `orca_planner.interfaces.cli.app.run` with
  `--json`, as `tests/test_plans.py` and `tests/test_reuse.py` do:

  ```python
  def call(capsys, *args: str, code: int = 0) -> Any:
      status = run([*args, "--json"])
      out = json.loads(capsys.readouterr().out)
      assert status == code, out
      return out["result" if code == 0 else "error"]
  ```

- **Both storage backends.** `tests/conftest.py` has the autouse fixture
  `backend(params=["file", "sqlite"])`, which sets `ORCA_PLANNER_BACKEND`. Every design below
  therefore runs twice, once per backend, with no extra code. T12a also asks for the
  `backend` value, because it edits the stored record directly.
- **Isolation (autouse `isolate`).** `monkeypatch.chdir(tmp_path)`; set
  `ORCA_PLANNER_HOME=tmp_path/"home"`; `delenv("ORCA_PLANNER_STORE")`; write `request.md`
  (`"Build the thing."`); then write the shared fixture below. The feature-tdd example is
  not installed: these tests need only their own step definitions and workflows.
- **Helpers** (in the test file):
  - `store_step(id, text)` / `store_workflow(id, text, version=1)`: write
    `.orca-planner/steps/<id>/1.yaml` or `.orca-planner/workflows/<id>/<version>.yaml`
    directly, as `tests/test_plans.py::_write_workflows` does. Writing files directly
    bypasses validation, so invalid variants can be stored and validated by reference.
  - `validate_file(text) -> list[tuple[str | None, str]]`: write `wf.yaml`, run
    `workflow validate wf.yaml` with `code=1`, assert `error["code"] == "invalid_workflow"`,
    and return `[(e["node"], e["message"]) for e in error["metadata"]["errors"]]`, as
    `tests/test_workflows.py::errors` does.
  - `create(task, workflow, *extra)`: `plan create TASK request.md --workflow WORKFLOW
    --no-hitl --yes` (or `--hitl` when passed in `extra`), returns the task.
  - `finish(task, key) -> task`: as `tests/test_plans.py::complete`. It reads the step
    definition from `task show`, claims with attempt `f"{key}-{n}"` (n counts per key),
    writes a real file `artifacts/<task>/<key>/<output>.md` with the text
    `f"{output} of {task}:{key}"` for every output, completes with
    `{"outputs": ..., "criteria": dict.fromkeys(criteria, "ok")}`, and returns the result.
  - `archived(task_result, key, output) -> str`:
    `task_result["steps"][key]["attempts"][-1]["evidence"]["outputs"][output]`, the archived
    copy the brief must point at.
  - `lines(mermaid) -> set[str]`: `{line.strip() for line in mermaid.splitlines()}`.
    Assertions are on stripped lines so subgraph indentation is not part of the contract.

## Shared fixture (project store, written by `isolate`)

Every step definition file is `.orca-planner/steps/<id>/1.yaml`. Step step definitions all end with
`prompt: Do it.` and `done_when: [done]`.

```yaml
# make-ticket
id: make-ticket
version: 1
kind: step
description: Writes the ticket.
outputs: [ticket]
prompt: Do it.
done_when: [done]
```

The other step definitions, same shape (only the differing fields are shown):

| Step definition | kind | profile | inputs | outputs |
| --- | --- | --- | --- | --- |
| `make-ticket` | step | | | `[ticket]` |
| `make-x` | step | | | `[x]` |
| `use-ticket` | step | | `[ticket]` | `[spec]` |
| `use-x` | step | | `[x]` | `[y]` |
| `use-y` | step | | `[y]` | `[z]` |
| `use-ya` | step | | `[y_a]` | `[w]` |
| `check` | step | `verify` | `[y]` | `[report]` |
| `side` | step | | | `[side_out]` |
| `ok` | approval | | | |
| `pick` | decision | | | |

```yaml
# ok (approval)
id: ok
version: 1
kind: approval
description: A person approves.
prompt: Approve it.
```

```yaml
# pick (decision)
id: pick
version: 1
kind: decision
description: Choose a branch.
prompt: Choose.
```

Every workflow file is `.orca-planner/workflows/<id>/1.yaml` and starts
`id: <id>`, `version: 1`, `status: draft`, `description: <id>.`. The four core workflows:

```yaml
# inner@1: entry spec; exits ok and side; mk and side run in parallel after spec
id: inner
version: 1
status: draft
description: inner.
inputs: [ticket]
outputs: [y]
diagram: |
  flowchart TD
    spec[Spec] --> mk[Make x]
    mk --> use[Use x]
    use --> check[Check]
    check --> ok((Ok))
    spec --> side[Side]
nodes:
  spec: {uses: use-ticket@1}
  mk: {uses: make-x@1}
  use: {uses: use-x@1}
  check: {uses: check@1}
  ok: {uses: ok@1}
  side: {uses: side@1}
```

```yaml
# outer@1
id: outer
version: 1
status: draft
description: outer.
diagram: |
  flowchart TD
    intake[Intake] --> build[[Build]]
    build --> close[Close]
nodes:
  intake: {uses: make-ticket@1}
  build: {uses: workflow:inner@1}
  close: {uses: use-y@1}
```

```yaml
# mid@1: NO inputs: list (settlement Q-A, pass-through)
id: mid
version: 1
status: draft
description: mid.
diagram: |
  flowchart TD
    review[[Review]]
nodes:
  review: {uses: workflow:inner@1}
```

```yaml
# deep@1
id: deep
version: 1
status: draft
description: deep.
diagram: |
  flowchart TD
    start[Start] --> wrap[[Wrap]]
nodes:
  start: {uses: make-ticket@1}
  wrap: {uses: workflow:mid@1}
```

Variant workflows are written by the test that needs them, with `store_workflow`, so that
the core fixture's references stay exact for T10d. Each variant is listed in its design.

Task step IDs of `outer@1`: `intake`, `build.spec`, `build.mk`, `build.use`,
`build.check`, `build.side`, `close`; gate `build.ok`.

---

## T1. Sub-workflow node expanded into prefixed steps, entry and exit edges wired (AC1, AC3, AC4)

### T1. Expansion, prefixes and wiring. Kind: `new`

- **Setup:** core fixture.
- **Action:**
  1. `workflow validate outer@1`.
  2. `plan create p request.md --workflow outer@1 --no-hitl --yes`.
  3. `finish(p, "intake")`, `finish(p, "build.spec")`, then `build.mk`, `build.use`,
     `build.check`, `build.side`.
- **Assertion:**
  - Validate: exit 0; `entry["needs_human"] == []`; `entry["paths"] == ["build"]`;
    `entry["workflow"]["nodes"]["build"]["kind"] == "workflow"`;
    `entry["workflow"]["nodes"]["build"]["uses"] == "workflow:inner@1"`.
    `workflow validate inner@1` alone also exits 0 (its `ticket` is open at the top).
  - After create: `set(task["steps"]) == {"intake", "build.spec", "build.mk", "build.use",
    "build.check", "build.side", "close"}`; `set(task["gates"]) == {"build.ok"}`.
  - `task["steps"]["build.spec"]["definition"]["requires"] == ["intake"]` (an edge into the
    node reaches the entry).
  - `task["steps"]["build.mk"]["definition"]["requires"] == ["build.spec"]` and the same for
    `build.side`; `task["gates"]["build.ok"]["requires"] == ["build.check"]`.
  - `sorted(task["steps"]["close"]["definition"]["requires"]) == ["build.ok", "build.side"]`
    (every exit).
  - `task["steps"]["close"]["definition"]["bindings"] == {"y": {"step": "build.use",
    "output": "y"}}` (a published output binds to its inner producer).
  - `task["ready"] == ["intake"]`; after `intake`: `["build.spec"]`; after `build.spec`:
    `sorted(ready) == ["build.mk", "build.side"]` (parallelism inside unchanged).
  - After `build.check` (no-hitl): `gates["build.ok"]["resolution"] == "approved"`; after
    `build.side` too: `ready == ["close"]`.
  - `task show p`: `workflow == "outer@1"`.

---

## T2. Nested sub-workflows two levels deep, plus pass-through (AC3, AC5, Q-A)

### T2a. Two levels deep. Kind: `new`

- **Setup:** core fixture (`deep@1` -> `mid@1` -> `inner@1`).
- **Action:** `plan create d request.md --workflow deep@1 --no-hitl --yes`; `task show d`.
- **Assertion:**
  - `set(steps) == {"start", "wrap.review.spec", "wrap.review.mk", "wrap.review.use",
    "wrap.review.check", "wrap.review.side"}`; `set(gates) == {"wrap.review.ok"}`.
  - `steps["wrap.review.spec"]["definition"]["requires"] == ["start"]` (entry of an entry).
  - `steps["wrap.review.use"]["definition"]["bindings"] == {"x": {"step": "wrap.review.mk",
    "output": "x"}}`.
  - `task show d`: `pins == ["deep@1", "mid@1", "inner@1"]`;
    `instances == {"": "deep@1", "wrap": "mid@1", "wrap.review": "inner@1"}`;
    `paths == ["wrap", "wrap.review"]`.

### T2b. Pass-through: `deep@1` validates with `mid@1` declaring no `inputs:`, and binds `ticket` to `start`. Kind: `new`

- **Setup:** core fixture. `mid@1` has no `inputs:` list (see the fixture).
- **Action:**
  1. `workflow validate mid@1` with `code=1`; `workflow validate deep@1`.
  2. `plan create d request.md --workflow deep@1 --no-hitl --yes`.
  3. `done = finish(d, "start")`; `step brief d wrap.review.spec`.
- **Assertion:**
  - `workflow validate deep@1` exits 0 with `needs_human == []`. `workflow validate mid@1`
    (run with `code=1`) exits 1 with `error["code"] == "invalid_workflow"`, and
    `("review.spec", "needs inputs ['ticket'] that no enclosing context provides")` is among
    the `(node, message)` pairs of `error["metadata"]["errors"]`. (Pass-through applies only
    inside an enclosing workflow; a standalone `mid@1` is refused. Q-I-001, settlements.md.)
  - `steps["wrap.review.spec"]["definition"]["bindings"] == {"ticket": {"step": "start",
    "output": "ticket"}}`.
  - `brief["inputs"] == {"ticket": archived(done, "start", "ticket")}` and
    `Path(brief["inputs"]["ticket"]).read_text() == "ticket of d:start"`.
  - `brief["instance"] == "inner@1"`.

### T2c. Pass-through with no producer at any level is refused. Kind: `new`

- **Setup:** `store_workflow("deep-bad", ...)`: like `deep@1` without `start`
  (diagram `wrap[[Wrap]]`, node `wrap: {uses: workflow:mid@1}`).
- **Action:** `workflow validate deep-bad@1` with `code=1`.
- **Assertion:** `error["code"] == "invalid_workflow"`; `("wrap.review.spec",
  "needs inputs ['ticket'] that no enclosing context provides")` is in the
  `(node, message)` pairs of `error["metadata"]["errors"]`.

---

## T3. Cycle between workflows refused; unknown references refused (AC1, AC2)

### T3a. Cycle. Kind: `new`

- **Setup:** `store_workflow("a")`: diagram `n[[N]]`, node `n: {uses: workflow:b@1}`.
  `store_workflow("b")`: diagram `n[[N]]`, node `n: {uses: workflow:a@1}`.
  `store_workflow("a", version=2)`: diagram `n[[N]]`, node `n: {uses: workflow:a@1}`.
- **Action:** `workflow validate a@1`, `workflow validate b@1`, `workflow validate a@2`,
  each with `code=1`.
- **Assertion:**
  - `a@1`: `code == "invalid_workflow"`; one error has `node == "n"` and its message
    contains `"workflow cycle: a@1 -> b@1 -> a@1"`.
  - `b@1`: one error with `node == "n"` contains `"workflow cycle: b@1 -> a@1 -> b@1"`.
  - `a@2` (cycle by ID, any version; Q-006): one error with `node == "n"` contains
    `"workflow cycle: a@2 -> a@1"`.
  - `plan create c request.md --workflow a@1 --no-hitl --yes` exits 1 with
    `invalid_workflow`, and `task show c` then exits 1 with `unknown_task`.

### T3b. Unknown or malformed workflow references name the node. Kind: `new`

- **Setup:** `OUTER` = the text of `outer@1`. Parametrized over `(change, node, message)`,
  applied with `OUTER.replace(*change)` and checked with `validate_file`:

  | change | node | message (substring) |
  | --- | --- | --- |
  | `workflow:inner@1` -> `workflow:nope@1` | `build` | `uses unknown workflow nope@1` |
  | `workflow:inner@1` -> `workflow:inner@9` | `build` | `uses unknown workflow inner@9` |
  | `workflow:inner@1` -> `workflow:inner` | `build` | `pin a workflow version` |
  | `build[[Build]]` -> `build[Build]` | `build` | `uses a workflow, so draw it [[Label]]` |
  | `{uses: workflow:inner@1}` -> `{uses: make-x@1}` | `build` | `is drawn [[...]] but uses a step definition; use workflow:ID@V` |
  | `{uses: workflow:inner@1}` -> `{uses: workflow:inner@1, max_loops: 2}` | `build` | `a workflow node allows only uses, with and outputs` |
  | `{uses: use-y@1}` -> `{uses: use-y@1, outputs: {z: q}}` | `close` | `outputs is only for workflow nodes` |

- **Action:** `validate_file(OUTER.replace(*change))`.
- **Assertion:** `any(n == node and message in m for n, m in found)`.

---

## T4. Input from an enclosing context; inner shadows outer; unprovided input refused (AC5)

### T4a. Input resolved from the enclosing context. Kind: `new`

- **Setup:** core fixture; `build.spec` needs `ticket`, produced only by outer `intake`.
- **Action:** `create("p", "outer@1")`; `done = finish(p, "intake")`;
  `step brief p build.spec`.
- **Assertion:**
  - `brief["inputs"] == {"ticket": archived(done, "intake", "ticket")}`.
  - `brief["instance"] == "inner@1"`; `"build.spec (use-ticket@1, in inner@1)" in
    brief["content"]`.
  - `task show p`: `steps["build.spec"]["definition"]["bindings"] == {"ticket":
    {"step": "intake", "output": "ticket"}}`.

### T4b. Inner producer shadows the outer one. Kind: `new`

- **Setup:**
  - `store_workflow("inner-shadow")`: `inputs: [ticket]`, `outputs: [y]`, diagram
    `tk[Ticket] --> spec[Spec] --> mk[Make x] --> use[Use x]`, nodes
    `tk: make-ticket@1`, `spec: use-ticket@1`, `mk: make-x@1`, `use: use-x@1`.
  - `store_workflow("outer-shadow")`: diagram `intake[Intake] --> build[[Build]] -->
    close[Close]`, nodes `intake: make-ticket@1`, `build: workflow:inner-shadow@1`,
    `close: use-y@1`.
- **Action:** `create("s", "outer-shadow@1")`; `finish(s, "intake")`;
  `done = finish(s, "build.tk")`; `step brief s build.spec`.
- **Assertion:**
  - `steps["build.spec"]["definition"]["bindings"] == {"ticket": {"step": "build.tk",
    "output": "ticket"}}`.
  - `brief["inputs"] == {"ticket": archived(done, "build.tk", "ticket")}` and
    `Path(brief["inputs"]["ticket"]).read_text() == "ticket of s:build.tk"` (not
    `"ticket of s:intake"`).

### T4c. Input no context provides is refused. Kind: `new`

- **Setup:** `store_workflow("outer-bad")`: `outer@1` without `intake` (diagram
  `build[[Build]] --> close[Close]`).
- **Action:** `workflow validate outer-bad@1` with `code=1`; then
  `plan create b request.md --workflow outer-bad@1 --no-hitl --yes` with `code=1`.
- **Assertion:**
  - Validate: `code == "invalid_workflow"`; `("build.spec", "needs inputs ['ticket'] that
    no enclosing context provides")` is among the `(node, message)` pairs.
  - Create: `code == "invalid_workflow"` (the compile tolerance covers only the top-level
    wording `that no earlier node produces`).

---

## T5. Undeclared inner output used by an outer step definition refused (AC6)

### T5. Kind: `new`

- **Setup:** `store_workflow("outer-leak")`: diagram `intake[Intake] --> build[[Build]] -->
  close[Close]`, nodes `intake: make-ticket@1`, `build: workflow:inner@1`,
  `close: use-x@1` (`use-x` needs `x`, which `inner@1` produces in `mk` but does not
  publish).
- **Action:** `workflow validate outer-leak@1` with `code=1`.
- **Assertion:** `code == "invalid_workflow"`; `("close", "needs inputs ['x'] that no
  earlier node produces")` is among the `(node, message)` pairs. No error names `build.mk`.

---

## T6. Same sub-workflow twice, with and without output renames (AC7)

### T6a. Without renames: clash refused. Kind: `new`

- **Setup:** `store_workflow("twice")`: diagram
  `intake[Intake] --> a[[A]]` and `intake --> b[[B]]`; nodes `intake: make-ticket@1`,
  `a: {uses: workflow:inner@1}`, `b: {uses: workflow:inner@1}`.
- **Action:** `workflow validate twice@1` with `code=1`.
- **Assertion:** `code == "invalid_workflow"`; `("b", "output 'y' is produced by both 'a'
  and 'b'; rename one with outputs: {y: NEW}")` is among the `(node, message)` pairs.

### T6b. With renames: validates, and a reader binds to the renamed producer. Kind: `new`

- **Setup:** `store_workflow("twice-ok")`: diagram
  ```
  flowchart TD
    intake[Intake] --> a[[A]]
    intake --> b[[B]]
    a --> fin[Fin]
    b --> fin
  ```
  nodes `intake: make-ticket@1`, `a: {uses: workflow:inner@1, outputs: {y: y_a}}`,
  `b: {uses: workflow:inner@1, outputs: {y: y_b}}`, `fin: {uses: use-ya@1}`.
- **Action:** `workflow validate twice-ok@1`; `create("t", "twice-ok@1")`.
- **Assertion:**
  - Validate exits 0; `entry["workflow"]["nodes"]["a"]["outputs"] == {"y": "y_a"}`;
    `entry["paths"] == ["a", "b"]`.
  - `{"a.use", "b.use", "a.spec", "b.spec"} <= set(task["steps"])`;
    `set(task["gates"]) == {"a.ok", "b.ok"}`.
  - `task["steps"]["fin"]["definition"]["bindings"] == {"y_a": {"step": "a.use",
    "output": "y"}}`.
  - `sorted(task["steps"]["fin"]["definition"]["requires"]) == ["a.ok", "a.side", "b.ok",
    "b.side"]`.

### T6c. Renaming an output the sub-workflow does not publish. Kind: `new`

- **Setup:** `twice-ok@1` text with `outputs: {y: y_a}` replaced by `outputs: {nope: q}`.
- **Action:** `validate_file(text)`.
- **Assertion:** `("a", "renames output 'nope' that inner@1 does not publish")` is among
  the pairs (substring match on the message).

---

## T7. Params forwarded with `params.X`; unknown and mistyped params refused (AC8)

Variants:

```yaml
# inner-p@1
id: inner-p
version: 1
status: draft
description: inner-p.
params:
  fast: {type: bool, default: 'false'}
diagram: |
  flowchart TD
    mk[Make x] --> choice{Choice}
    choice -->|quick| q[Quick]
    choice -->|slow| s[Slow]
nodes:
  mk: {uses: make-x@1}
  choice: {uses: pick@1, resolve: quick if params.fast else slow}
  q: {uses: side@1}
  s: {uses: side@1}
```

```yaml
# outer-p@1
id: outer-p
version: 1
status: draft
description: outer-p.
params:
  fast: {type: bool, default: 'true'}
diagram: |
  flowchart TD
    intake[Intake] --> build[[Build]]
nodes:
  intake: {uses: make-ticket@1}
  build: {uses: workflow:inner-p@1, with: {fast: params.fast}}
```

### T7a. Forwarded param drives the inner decision. Kind: `new`

- **Setup:** `store_workflow` both variants.
- **Action:**
  1. `plan create f1 request.md --workflow outer-p@1 --param fast=false --no-hitl --yes`.
  2. `plan create f2 request.md --workflow outer-p@1 --param fast=true --no-hitl --yes`.
  3. `plan create f3 request.md --workflow outer-p@1 --no-hitl --yes` (outer default).
  4. `store_workflow("outer-lit")` = `outer-p@1` with `with: {fast: 'false'}` (a literal);
     `plan create f4 ... --workflow outer-lit@1 --param fast=true ...`.
- **Assertion:**
  - `f1`: `gates["build.choice"]["resolution"] == "slow"`; `task["params"] == {"fast":
    "false"}`.
  - `f2`: `gates["build.choice"]["resolution"] == "quick"`.
  - `f3`: `gates["build.choice"]["resolution"] == "quick"`.
  - `f4`: `gates["build.choice"]["resolution"] == "slow"` (the literal wins over the outer
    value).

### T7b. Unknown, unforwardable and mistyped params refused. Kind: `new`

- **Setup:** `OUTER_P` = the text of `outer-p@1`. Parametrized, checked with
  `validate_file`:

  | change | message (substring), node `build` |
  | --- | --- |
  | `with: {fast: params.fast}` -> `with: {nope: 'true'}` | `sets parameters ['nope'] that inner-p@1 does not declare` |
  | `with: {fast: params.fast}` -> `with: {fast: params.nope}` | `params.nope is not a parameter of this workflow` |
  | `with: {fast: params.fast}` -> `with: {fast: maybe}` | `parameter 'fast' must be true or false` |
  | `fast: {type: bool, default: 'true'}` -> `mode: {type: str, default: quick}` and `params.fast` -> `params.mode` | `forwards str parameter 'mode' into bool parameter 'fast'` |

  Plus one stored pair for an unset required param: `inner-req@1` declares
  `params: {level: {type: str}}` (no default) on top of `inner-p@1`'s nodes, and
  `outer-req@1` uses `workflow:inner-req@1` with no `with:`.
- **Action:** `validate_file(OUTER_P.replace(...))` per row;
  `workflow validate outer-req@1` with `code=1`.
- **Assertion:** `any(n == "build" and message in m for n, m in found)` per row;
  for `outer-req@1`: `("build", "needs a value for parameter 'level'")` among the pairs
  (substring).

---

## T8. Inner approval resolved by node path; inner open decision under `--no-hitl` refused (AC9)

### T8a. Inner approval resolved by its node path. Kind: `new`

- **Setup:** core fixture.
- **Action:** `plan create h request.md --workflow outer@1 --hitl --yes`; `finish` for
  `intake`, `build.spec`, `build.mk`, `build.use`, `build.check`, `build.side`;
  `decision brief h build.ok`; `decision resolve h build.ok approved --yes`.
- **Assertion:**
  - Before resolving: `task show h` has `ready == []`,
    `gates["build.ok"]["resolution"] is None`, and `"build.ok" in
    steps["close"]["blockers"]`.
  - Decision brief: `"build.ok (ok@1, in inner@1)" in brief["content"]`.
  - Resolve exits 0; `result["gates"]["build.ok"]["resolution"] == "approved"`;
    `result["ready"] == ["close"]`.

### T8b. Inner open decision under `--no-hitl`. Kind: `new`

- **Setup:**
  - `store_workflow("inner-open")`: diagram `mk[Make x] --> choose{Choose}`,
    `choose -->|left| l[Left]`, `choose -->|right| r[Right]`; nodes `mk: make-x@1`,
    `choose: {uses: pick@1}` (no `resolve`, no `by`), `l: side@1`, `r: side@1`.
  - `store_workflow("outer-open")`: diagram `intake[Intake] --> build[[Build]]`; nodes
    `intake: make-ticket@1`, `build: workflow:inner-open@1`.
- **Action:** `workflow show outer-open@1`; `workflow validate inner-open@1`;
  `plan create o request.md --workflow outer-open@1 --no-hitl --yes` with `code=1`;
  `task show o` with `code=1`.
- **Assertion:**
  - `workflow show outer-open@1`: `needs_human == ["build.choose"]`.
  - `workflow validate inner-open@1`: `needs_human == ["choose"]` (unchanged rule).
  - Create: `code == "workflow_gate"`; `metadata == {"decisions": ["build.choose"]}`.
  - `task show o`: `code == "unknown_task"` (nothing saved).
  - `plan create o2 ... --workflow outer-open@1 --hitl --yes` exits 0 and has gate
    `build.choose` with `resolution is None`.

---

## T9. Collapsed and expanded Mermaid for `workflow show` and `task show` (AC10)

### T9a. `workflow show`, one level. Kind: `new`

- **Setup:** core fixture.
- **Action:** `workflow show outer@1`; `workflow show outer@1 --expand build`;
  `workflow show outer@1 --expand nope` with `code=2`.
- **Assertion:**
  - Collapsed: `mermaid.splitlines()[0] == "flowchart TD"`; `lines(mermaid) >=
    {'intake["Intake<br/>make-ticket@1"]', 'build[["Build<br/>inner@1"]]',
    'close["Close<br/>use-y@1"]', "intake --> build", "build --> close"}`;
    `mermaid.count("build --> close") == 1` (the two exits are deduplicated);
    no line starts with `subgraph`; `paths == ["build"]`.
  - `--expand build`: `lines(mermaid) >= {'subgraph build ["inner@1"]',
    'build__spec["Spec<br/>use-ticket@1<br/>build.spec"]',
    'build__ok(("Ok<br/>ok@1<br/>build.ok"))', "intake --> build__spec",
    "build__spec --> build__mk", "build__spec --> build__side", "build__ok --> close",
    "build__side --> close", "end"}`; no line starts with `build[[`.
  - `--expand nope`: `code == "invalid_usage"`; `metadata == {"valid": ["build"]}`;
    `message == "No workflow node 'nope' to expand."`.

### T9b. `workflow show`, nested and `all`. Kind: `new`

- **Setup:** core fixture.
- **Action:** `workflow show deep@1`; `--expand wrap`; `--expand wrap.review`;
  `--expand all`; `--expand wrap --expand wrap.review`.
- **Assertion:**
  - Collapsed: `'wrap[["Wrap<br/>mid@1"]]' in lines`; `paths == ["wrap", "wrap.review"]`.
  - `--expand wrap`: lines include `'subgraph wrap ["mid@1"]'` and
    `'wrap__review[["Review<br/>inner@1"]]'`; `start --> wrap__review`.
  - `--expand wrap.review` (opens its parent too): lines include
    `'subgraph wrap ["mid@1"]'`, `'subgraph wrap__review ["inner@1"]'`,
    `'wrap__review__spec["Spec<br/>use-ticket@1<br/>wrap.review.spec"]'`,
    `"start --> wrap__review__spec"`; `[l.strip() for l in mermaid.splitlines()].count("end") == 2`.
  - `--expand all` `mermaid` == `--expand wrap --expand wrap.review` `mermaid` (string
    equality).

### T9c. `task show` with inner statuses. Kind: `new`

- **Setup:** `create("p", "outer@1")`; `finish(p, "intake")`; `finish(p, "build.spec")`.
- **Action:** `task show p`; `task show p --expand build`; `task show p --expand nope`
  with `code=2`; then claim `build.mk` (attempt `m1`), `step fail p build.mk m1 broken
  --yes`, `task show p`.
- **Assertion:**
  - `pins == ["outer@1", "inner@1"]`; `instances == {"": "outer@1", "build": "inner@1"}`;
    `paths == ["build"]`.
  - Collapsed: lines include `'build[["build<br/>inner@1<br/>1/5 completed"]]'`,
    `'intake["intake<br/>completed"]'`, `'close["close<br/>pending"]'`,
    `"intake --> build"`, `"build --> close"`.
  - `--expand build`: lines include `'subgraph build ["inner@1"]'`,
    `'build__spec["build.spec<br/>completed"]'`, `'build__mk["build.mk<br/>pending"]'`,
    `'build__side["build.side<br/>pending"]'`.
  - `--expand nope`: `code == "invalid_usage"`, `metadata == {"valid": ["build"]}`.
  - After the failure: `'build[["build<br/>inner@1<br/>1/5 completed, 1 failed"]]'` in
    lines.

### T9d. A flat task or workflow has no drawing to expand. Kind: `new`

- **Setup:** `store_workflow("flat")`: diagram `t[Ticket] --> s[Spec]`, nodes
  `t: make-ticket@1`, `s: use-ticket@1`. `create("f", "flat@1")`.
- **Action:** `task show f`; `task show f --expand x` with `code=2`;
  `workflow show flat@1 --expand x` with `code=2`.
- **Assertion:** `task show f`: `mermaid == ""`, `pins == []`, `instances == {}`,
  `paths == []` (Q-004); both `--expand x`: `code == "invalid_usage"`,
  `metadata == {"valid": []}`.

### T9e. Mermaid ID collision with a literal `__` key. Kind: `new`

- **Setup:** `store_workflow("clash")`: diagram `build__spec[Lit] --> build[[Build]] -->
  close[Close]`, nodes `build__spec: make-ticket@1`, `build: workflow:inner@1`,
  `close: use-y@1`.
- **Action:** `workflow show clash@1 --expand build`.
- **Assertion:** lines include `'build__spec["Lit<br/>make-ticket@1"]'`,
  `'build__spec_2["Spec<br/>use-ticket@1<br/>build.spec"]'`, and
  `"build__spec --> build__spec_2"`.

---

## T10. Promote with a draft sub-workflow refused; export bundles nested workflows; delete of a used version refused (AC11, Q-002, Q-005)

### T10a. Promote refuses a draft sub-workflow; composed verify counts profile `verify` (Q-002). Kind: `new`

- **Setup:** core fixture (all `draft`). `create("p", "outer@1")`; `finish` every step in
  order `intake`, `build.spec`, `build.mk`, `build.use`, `build.check`, `build.side`,
  `close` (no-hitl, so `build.ok` passes by itself). The only verify step is
  `build.check`, step definition id `check`, profile `verify`.
- **Action:** `workflow show outer@1`; `workflow show inner@1`;
  `workflow promote outer@1 --yes` (`code=1`); `workflow promote inner@1 --yes`;
  `workflow promote outer@1 --yes`.
- **Assertion:**
  - Last `finish` returns `next_step == "review"`.
  - `workflow show outer@1`: `stats == {"started": 1, "finished": 1, "passed": 1,
    "failed_attempts": 0}`; `workflow show inner@1`: the same `stats` (one run per
    distinct version, recorded by the same task; Q-002 makes `check` count).
  - First promote: `code == "promotion_refused"`; `metadata == {"drafts": ["inner@1"]}`.
  - Promote `inner@1`: `outcome == "promoted"`; `workflow["status"] == "tested"`.
  - Promote `outer@1`: `outcome == "promoted"`; `workflow["status"] == "tested"`.
  - Also, before any task exists, `workflow promote deep@1 --yes` gives
    `promotion_refused` with `metadata == {"drafts": ["mid@1", "inner@1"]}` (tree order,
    any depth).

### T10b. Flat tasks keep the step-id `verify` rule (Q-002, D-020). Kind: `guard`

- **Setup:** `store_workflow("flatcheck")`: diagram `mk[Make x] --> use[Use x] -->
  chk[Check]`, nodes `mk: make-x@1`, `use: use-x@1`, `chk: check@1` (profile `verify`,
  step definition id `check`). `create("f", "flatcheck@1")`; `finish` `mk`, `use`, `chk`.
- **Action:** `workflow show flatcheck@1`; `workflow promote flatcheck@1 --yes`
  (`code=1`).
- **Assertion:** `stats["passed"] == 0`; `code == "promotion_refused"`;
  `metadata == {"runs": ["f"], "finished": ["f"]}`. Passes today; must keep passing.

### T10c. Export bundles every sub-workflow and every step definition; import validates. Kind: `new`

- **Setup:** core fixture.
- **Action:** `workflow export outer --output outer.bundle --yes`;
  `workflow export deep --output deep.bundle --yes`; then in a fresh project
  (`monkeypatch.chdir(tmp_path/"other")`, `ORCA_PLANNER_HOME=tmp_path/"other"/"home"`),
  write `outer.bundle` there, `workflow import outer.bundle --yes`,
  `workflow validate outer@1`.
- **Assertion:**
  - outer: `result["workflows"] == ["outer@1", "inner@1"]`; `sorted(result["step definitions"]) ==
    ["check@1", "make-ticket@1", "make-x@1", "ok@1", "side@1", "use-ticket@1",
    "use-x@1", "use-y@1"]`.
  - deep: `result["workflows"] == ["deep@1", "mid@1", "inner@1"]`;
    `sorted(result["step definitions"]) == ["check@1", "make-ticket@1", "make-x@1", "ok@1",
    "side@1", "use-ticket@1", "use-x@1"]`.
  - Import: `outcome == "imported"`; `set(result["added"]) == {"check@1",
    "make-ticket@1", "make-x@1", "ok@1", "side@1", "use-ticket@1", "use-x@1", "use-y@1",
    "outer@1", "inner@1"}`.
  - `workflow validate outer@1` in the fresh project exits 0;
    `workflow show inner@1` there has `layer == "project"`.

### T10d. Delete of a used version refused with `in_use`, even with `--force`; edit versions. Kind: `new`

- **Setup:** core fixture (`inner@1` is referenced by `outer@1` and `mid@1`; `mid@1` by
  `deep@1`).
- **Action, in order:**
  1. `workflow edit inner --from inner2.yaml --yes`, where `inner2.yaml` is the
     `inner@1` text with `description: inner, edited.`.
  2. `workflow delete inner@1 --yes` (`code=1`).
  3. `create("p", "outer@1")`; `workflow show inner@1`.
  4. `workflow delete inner@1 --yes` (`code=1`);
     `workflow delete inner@1 --force --yes` (`code=1`).
  5. `workflow delete mid@1 --force --yes` (`code=1`).
  6. `workflow delete deep@1 --yes`; then `workflow delete mid@1 --yes`.
  7. `workflow delete outer@1 --force --yes`.
- **Assertion:**
  1. `outcome == "versioned"`; `workflow["version"] == 2`;
     `.orca-planner/workflows/inner/1.yaml` text unchanged (a version another workflow
     references is never edited in place).
  2. `code == "in_use"`; `sorted(metadata["pinned_by"]["inner@1"]) ==
     ["workflow:mid@1", "workflow:outer@1"]`.
  3. `workflow show inner@1`: `"task:p" in pinned_by` (plan create pins every nested
     version).
  4. Both: `code == "in_use"`; `metadata["pinned_by"]["inner@1"][0] == "task:p"` and
     `sorted(metadata["pinned_by"]["inner@1"]) == ["task:p", "workflow:mid@1",
     "workflow:outer@1"]`; `.orca-planner/workflows/inner/1.yaml` still exists (Q-005:
     `--force` never overrides a workflow-file reference).
  5. `code == "in_use"`; `metadata == {"pinned_by": {"mid@1": ["workflow:deep@1"]}}`.
  6. `deep@1`: `versions == [1]`; then `mid@1`: `versions == [1]` (the reference scan
     is live).
  7. `versions == [1]`; `forgotten_pins == ["task:p"]` (task pins stay overridable).

---

## T11. Outer loop reopens inner nodes (generation 2); inner loop stays inside (AC12, Q-001)

`Step.generation` starts at 1 (Q-001). `StepDto` does not carry `generation`, so the
designs read it where the CLI exposes it: the `reopened` event detail
(`{"generation": "2"}`, from `transitions.py`) and `attempts[-1]["generation"]` of a
step's latest attempt.

### T11a. Outer loop. Kind: `new`

- **Setup:** `store_workflow("outer-loop")`:
  ```yaml
  diagram: |
    flowchart TD
      intake[Intake] --> build[[Build]]
      build --> more{More?}
      more -->|again| intake
      more -->|done| close[Close]
  nodes:
    intake: {uses: make-ticket@1}
    build: {uses: workflow:inner@1}
    more: {uses: pick@1, by: agent}
    close: {uses: use-y@1}
  ```
  `create("l", "outer-loop@1")`; `finish` `intake`, `build.spec`, `build.mk`,
  `build.use`, `build.check`, `build.side`.
- **Action:** `decision resolve l more again --reason r --yes`; `task events l`;
  `finish(l, "intake")`.
- **Assertion:**
  - Before resolving: `gates["build.ok"]["resolution"] == "approved"`;
    every finished step has `attempts[-1]["generation"] == 1`.
  - Resolve result: `steps[k]["status"] == "pending"` for every `k` in
    `{"intake", "build.spec", "build.mk", "build.use", "build.check", "build.side"}`;
    `gates["build.ok"]["resolution"] is None`; `gates["more"]["rounds"] == 1`;
    `ready == ["intake"]`; `steps["close"]["status"] == "pending"`.
  - Events: `{e["node"]: e["detail"] for e in events if e["kind"] == "reopened"} ==
    {k: {"generation": "2"} for k in those six}` (`close` never ran, so it is not
    reopened and stays at 1).
  - After the second `finish(l, "intake")`: `steps["intake"]["attempts"][-1]
    ["generation"] == 2`.

### T11b. Inner loop stays inside its sub-workflow. Kind: `new`

- **Setup:**
  - `store_workflow("inner-loop")` = `inner@1` with the edge `check --> ok((Ok))` replaced
    by `check --> retry{Retry?}`, `retry -->|again| mk`, `retry -->|pass| ok((Ok))`, and
    node `retry: {uses: pick@1, by: agent}`. Same `inputs: [ticket]`, `outputs: [y]`.
  - `store_workflow("outer-iloop")`: `outer@1` with `build: {uses: workflow:inner-loop@1}`.
  - `create("i", "outer-iloop@1")`; `finish` `intake`, `build.spec`, `build.mk`,
    `build.use`, `build.check`, `build.side`.
- **Action:** `decision resolve i build.retry again --reason r --yes`; `task events i`;
  `finish(i, "build.mk")`.
- **Assertion:**
  - `task["gates"]["build.retry"]["loops"] == {"again": ["build.mk"]}` (loop target is the
    inner flat ID).
  - Resolve result: `ready == ["build.mk"]`; status `pending` for `build.mk`, `build.use`,
    `build.check`; status `completed` for `intake`, `build.spec`, `build.side`.
  - Events: `{e["node"]: e["detail"] for e in events if e["kind"] == "reopened"} ==
    {"build.mk": {"generation": "2"}, "build.use": {"generation": "2"},
    "build.check": {"generation": "2"}}`.
  - `steps["intake"]["attempts"][-1]["generation"] == 1` and the same for `build.spec`
    and `build.side` (untouched stay at 1); after the second `finish(i, "build.mk")`:
    `steps["build.mk"]["attempts"][-1]["generation"] == 2`.

---

## T12. Old task record without `bindings` loads and resolves as before (AC13, AC14)

### T12a. Old record without `bindings`, `exports`, `instances`. Kind: `guard`

Runs on both backends; it uses the `backend` fixture value to edit the stored record.

- **Setup:** `store_workflow("flat")` (as in T9d: `t: make-ticket@1 --> s: use-ticket@1`).
  `create("old", "flat@1")`; `done = finish(old, "t")`; `before = task show old`.
- **Action:** rewrite the stored record the way an older version wrote it:
  - read the document: file backend `.orca-planner/tasks/old/task.json`; SQLite
    `SELECT document FROM tasks WHERE id = 'old'` in `.orca-planner/plans.sqlite3`;
  - `doc["steps"][k]["definition"].pop("bindings", None)` for every step;
    `doc.pop("exports", None)`; `doc["workflow"].pop("instances", None)`;
  - write it back (file: overwrite `task.json`; SQLite:
    `UPDATE tasks SET document = ? WHERE id = 'old'`);
  - then `task show old`, `step brief old s`, `finish(old, "s")`.
- **Assertion:**
  - `task show old` exits 0; `after["steps"] == before["steps"]`;
    `after["steps"]["s"]["definition"].get("bindings") is None`;
    `after["steps"]["s"]["definition"]["requires"] == ["t"]`.
  - `brief["inputs"] == {"ticket": archived(done, "t", "ticket")}` (today's
    nearest-upstream lookup).
  - `finish(old, "s")["next_step"] == "review"`.
  - Passes today (the pops are no-ops on today's records); must keep passing.

### T12b. The existing suite runs unchanged. Kind: `guard`

- **Setup:** none beyond the repository.
- **Action:** `uv run pytest` (whole suite, both backends through the autouse `backend`
  fixture); `git diff --stat main -- tests ':!tests/test_sub_workflows.py'`.
- **Assertion:** every existing test passes on `file` and `sqlite`; the diff is empty (no
  existing test file changed). Together with `uv run ruff format --check`,
  `uv run ruff check`, `uv run mypy --strict` and `uv run lint-imports` this is AC14.

---

## Summary

| Design | Case | Kind | Backends |
| --- | --- | --- | --- |
| T1 | expansion, prefixes, entry/exit wiring | new | file, sqlite |
| T2a | two levels deep, pins | new | file, sqlite |
| T2b | pass-through: `deep@1` validates with `mid@1` lacking `inputs:`, standalone `mid@1` refused; `wrap.review.spec` binds `ticket` to `start` (Q-A, Q-I-001) | new | file, sqlite |
| T2c | pass-through with no producer refused | new | file, sqlite |
| T3a | workflow cycle (and Q-006 by ID) | new | file, sqlite |
| T3b | unknown / unpinned / misdrawn references | new | file, sqlite |
| T4a | input from enclosing context | new | file, sqlite |
| T4b | inner producer shadows outer | new | file, sqlite |
| T4c | input no context provides refused | new | file, sqlite |
| T5 | undeclared inner output refused | new | file, sqlite |
| T6a | same sub-workflow twice, clash | new | file, sqlite |
| T6b | same sub-workflow twice, renames | new | file, sqlite |
| T6c | rename of an unpublished output | new | file, sqlite |
| T7a | `params.X` forwarding resolves inner decision | new | file, sqlite |
| T7b | unknown, mistyped, unforwardable, unset params | new | file, sqlite |
| T8a | inner approval by node path | new | file, sqlite |
| T8b | inner open decision under `--no-hitl` | new | file, sqlite |
| T9a | `workflow show` collapsed / `--expand build` / unknown path | new | file, sqlite |
| T9b | nested `--expand` and `all` | new | file, sqlite |
| T9c | `task show` statuses and aggregate | new | file, sqlite |
| T9d | flat task and workflow: no drawing | new | file, sqlite |
| T9e | Mermaid ID collision | new | file, sqlite |
| T10a | promote refused for draft sub-workflow; composed verify by profile (Q-002) | new | file, sqlite |
| T10b | flat tasks keep step-id `verify` (Q-002) | guard | file, sqlite |
| T10c | export bundles nested workflows; import validates | new | file, sqlite |
| T10d | delete of a used version: `in_use` even with `--force` (Q-005); edit versions | new | file, sqlite |
| T11a | outer loop: generation 2 for reopened, 1 for untouched (Q-001) | new | file, sqlite |
| T11b | inner loop stays inside | new | file, sqlite |
| T12a | old task record without `bindings` | guard | file, sqlite |
| T12b | existing suite unchanged | guard | file, sqlite |

30 designs: 27 `new`, 3 `guard`. Every design runs on both storage backends through the
autouse `backend` fixture in `tests/conftest.py`; T12a additionally branches on it to edit
the stored record.
