# Specification: `split-bindings`. Split tasks see their siblings' outputs and the parent's inputs

Status: refined (specify@2) · 2026-12-14 · task `specify` of plan `split-bindings`
Inputs: intake `request.md`, `acceptance_criteria.md` (AC1–AC5 plus constraint checks), `requested_cases.md` (A–F).
Baseline: worktree at `f06a027`.
Method: sdd-workflow (spec, then tests, then code) with ddd-hexagonal-python (dependencies point
inward, domain free of I/O, handlers return DTOs, typed errors rooted in `raised.AppException`).

Where this spec quotes the user, it keeps their words in quotation marks or code. Everything else
refines those words and never contradicts them.

---

## 1. Problem and goal (user's wording)

- Problem: "`task split` copies the parent's `bindings` onto every child [...] `Plan._missing_inputs`
  then counts only those bindings and never looks at the outputs of the tasks a child requires."
  Example: "`a-ports needs ['placement_domain'], which no earlier task produces`".
- Second gap: "`impl.impl` declares only `request` as input, so its children never receive the
  `contract`, although every child implements it."
- Goal: "The coordinator must be able to delegate split work without repeating what the plan
  already knows: each child must receive, by itself, the parent's inputs and the outputs of the
  siblings it requires."

### 1.1 Facts checked against the baseline (they correct the request in two places)

| # | Fact | Where |
|---|---|---|
| F1 | In a **composed** plan (built from a workflow with sub-workflows, such as feature-tdd@5) every task gets a `bindings` map that is not `None`; inputs the composer cannot resolve are left out of the map. | `workflow/domain/services/composition.py` L515–522 |
| F2 | `impl.impl` in the `split-bindings` and `plan-workspace` plans has `bindings = {}` (empty), **not** `{request: intake.request}` as the request says. Its `request` input resolves to the plan's request text through the fallback in `Plan._bound`. | `plan.json` of both plans; `plan.py` `_bound` |
| F3 | `{}` and `None` mean different things: `None` = search upstream (`artifacts` breadth-first, `_missing_inputs` over ancestors); not `None` = read through bindings only, with `request` falling back to the plan's request. | `plan.py` `_missing_inputs`, `artifacts`, `_bound`, `importers` |
| F4 | A child's `requires` is `(*parent.requires, *child.requires)`. For `impl.impl` the parent's prerequisite is `contract`, so **every child already requires the task that produces `contract`**. | `plan.py` `_child`; feature-tdd@5 `contract --> impl` |
| F5 | `task brief --json` `inputs` comes from `Plan.artifacts`; `upstream_outputs` comes from `Plan.brief_inputs` (the delivered outputs of each direct requirement). `brief_inputs` does not resolve inputs by name and already lists siblings, because they are in `requires`. | `application/dtos/brief_dto.py` L28–34 |
| F6 | `Plan.split` calls `_missing_inputs` on the children only; it does not call `_check_bindings` (that runs at seal). | `plan.py` `split` |
| F7 | The feature-tdd workflow and the `ddd-implement` step live in the user layer `~/.orca-planner/`, outside this repository. | `~/.orca-planner/workflows/feature-tdd@5.yaml`, `steps/ddd-implement@1.yaml` |
| F8 | No current test splits a task whose parent has `bindings`. | `tests/test_parallelism.py`, `tests/test_sub_workflows.py` |

## 2. Bounded contexts, layers and ubiquitous language

### 2.1 Contexts touched

| Context | Package | Role in this change |
|---|---|---|
| **Planning** | `bounded_context/planning` | Owns the `Plan` aggregate and `Plan.split`. Every functional requirement (R1–R4) belongs here, in the **domain** layer. |
| **Workflow** | `bounded_context/workflow` | **Not changed.** It is named because it produces the bindings the parent carries (F1) and because its `Binding` collides with planning's `Binding` (§2.3). |
| CLI interface | `interfaces/cli` | **Not changed.** `task split` and `task brief --json` keep their surface; they show the new behaviour through the domain. |
| Skill guide (docs) | `skill_guides/orca-planner/references/` | `tasks.md` (Split section) and `diagrams.md` (task definition) are deliverables (R5). |

No new bounded context, port, adapter, handler or DTO is needed.

### 2.2 Model elements

| Element | Kind | Layer | Change |
|---|---|---|---|
| `Plan` | Aggregate root | domain (`planning/domain/entities/plan.py`) | **Changed**: `split` and `_child` compute each child's effective bindings (R1–R2). `_missing_inputs` and `_bound` keep their rules and read the child's stored bindings. |
| `TaskDefinition` | Value object (frozen dataclass) | domain (`planning/domain/entities/task.py`) | Not changed. Its `bindings: dict[str, Binding] \| None` carries the result. |
| `Binding` (planning) | Value object | domain (`planning/domain/entities/task.py`) | Not changed. Derived bindings are ordinary `Binding(task, output)` values. |
| `Task` | Entity (in `Plan`) | domain | Not changed. |
| `WorkflowGate` | Typed domain error | domain | Not changed. The refusal in R3 keeps its message and metadata shape. |
| `SplitTask` / its handler | Command + command handler | application | Not changed (one aggregate, one transaction, as today). |
| `BriefDto` | DTO | application | Not changed: `inputs` still comes from `Plan.artifacts` (F5). |
| `ddd-implement@1` step / feature-tdd@5 workflow | Workflow store data | user layer, outside repo | **Not changed** (decision D2). |

### 2.3 Ubiquitous language: terms flagged

| Term | Meaning A | Meaning B | Rule in this spec |
|---|---|---|---|
| **Binding** | *Workflow context*: `composition.Binding`, the result of `resolve_input` across sub-workflow instances. | *Planning context*: `task.Binding(task, output)`, stored on a `TaskDefinition`. | Two classes, mapped by `workflow_adapter.py`. "Binding" in this spec means the **planning** value object. |
| **inputs** (of a brief) | *Declared*: `TaskDefinition.inputs`, names a step takes. | *Resolved*: `task brief --json` `inputs`, a name → path map from `Plan.artifacts`. | "Declared inputs" vs "resolved inputs" wherever both appear. |
| **brief_inputs** | The method `Plan.brief_inputs` returns what each **required task delivered** (it fills `upstream_outputs`). | The brief JSON key `inputs` (resolved inputs, from `artifacts`). | The name is misleading but is out of scope (§5). This change does not touch `brief_inputs`. |
| **request** | *Plan*: `Plan.request`, the plan's request text, the fallback for an unbound `request` input. | *Intake output*: the archived `request.md` that `intake` produces. | A child's `request` resolves **the same way as its parent's** (R1.3). For `impl.impl` today that is meaning A (F2). |
| **required task / sibling** | *Sibling*: another child of the same split parent. | *Required task*: anything in a child's `requires`, which includes the parent's prerequisites (F4). | "Required task" = any entry of the child's stored `requires`; "required sibling" = one that is a sibling. |
| **unchanged** | CLI result of an idempotent command (`Plan.split` returns `False`). | — | Used only in this sense. |

## 3. Requirements

All requirements live in the **Planning** context, **domain** layer, in the `Plan` aggregate, unless
stated. Each keeps the user's constraint text in quotes.

### R1. A child inherits the parent's bindings (Planning · domain · `Plan._child`)

User constraint: "A child inherits the parent's bindings and may add bindings for sibling outputs;
an input a required sibling produces resolves to that sibling without an explicit binding."

- **R1.1** When the parent's `bindings` is `None` and the child gives none, the child's `bindings`
  stays `None` (unbound plans already search upstream, F3). Unchanged behaviour.
- **R1.2** Otherwise the child's effective bindings are built in this order; a later layer never
  overwrites a name an earlier one set:
  1. the child's own explicit `bindings` (children file), if any;
  2. the parent's `bindings`, copied whole (as today, so a child with no derivations stores exactly
     what it stores today);
  3. **derived bindings** (R2) for each **declared** input of the child that is still unbound.
- **R1.3** `request` keeps today's rule: if no layer binds it, it resolves to the plan's request
  through `_bound`, exactly as for the parent. Derivation (R2) does not bind `request` (D4).
- **R1.4** The result is a plain `dict[str, Binding]` on the child's `TaskDefinition`; the
  inherited and derived entries are stored, so `plan show`, the brief and the event log see them,
  and `_bound`/`_missing_inputs`/`importers` need no new rule.

### R2. Inputs resolve to the tasks the child requires (Planning · domain · `Plan.split`/`_child`)

User wording: "an input a required sibling produces resolves to that sibling without an explicit
binding"; "never looks at the outputs of the tasks a child requires".

- **R2.1** For a declared child input `name` not bound by R1.2 layers 1–2, search the child's
  required tasks breadth first, nearest first:
  - level 1: the child's own `requires` in order: the parent's prerequisites, then the siblings it
    lists (F4);
  - deeper levels: the `requires` of each **required sibling**, transitively within the split.
    The parent's prerequisites are not expanded further (D3).
- **R2.2** The first task whose definition declares `name` in its `outputs` gives
  `Binding(task=<that task>, output=name)`. Siblings are looked up in the children file being
  split (they are not yet in `plan.tasks`); prerequisites are looked up in `plan.tasks`.
- **R2.3** Case E: in a chain `a -> b -> c`, `c` gets `b`'s outputs at level 1 and `a`'s outputs
  at level 2. So `c` may take `a`'s output without an explicit binding (decision D3).
- **R2.4** The derived binding always names an upstream task of the child, so it passes
  `_check_bindings` at any later seal.
- **R2.5** With `impl.impl`, a child that declares `contract` gets
  `contract: {task: contract, output: contract}` from its inherited prerequisite: this closes the
  second gap **without changing the workflow** (decision D2).

### R3. Inputs nobody provides are still refused (Planning · domain · `Plan.split`)

User wording (AC3): "An input that neither the parent's bindings nor a required sibling provides is
still refused, naming the child and the input."

- **R3.1** After R1–R2, `_missing_inputs` runs on the children as today. A declared input that is
  not `request`, not an import and not bound is missing.
- **R3.2** The refusal is today's `WorkflowGate`: message contains
  `<child> needs ['<input>'], which no earlier task produces`, metadata
  `{"conflicts": [...], "missing_inputs": {<child>: [<input>]}}`; the children are rolled back and
  the plan is unchanged (no task added, no event, no version bump).

### R4. Explicit bindings and idempotency keep today's results (Planning · domain · `Plan.split`)

User constraints: "A child with explicit `bindings` keeps working exactly as today (the
plan-workspace children file must still split)"; AC5 "Splitting the same file twice is `unchanged`."

- **R4.1** A child whose explicit `bindings` already cover every declared input stores exactly what
  it stores today when the parent's bindings are `{}` (the plan-workspace case, F2): layer 2 adds
  nothing and layer 3 has nothing to fill. Test D compares against the baseline result.
- **R4.2** Known widening (accepted, D5): a child with explicit bindings that left a non-`request`
  input unbound was refused before; it may now succeed if a required task produces the input.
  No split that succeeded at the baseline changes result, except when the parent's bindings are a
  non-empty map that the child's explicit map did not repeat; then the child now also carries the
  parent's entries (layer 2). This is what "inherits the parent's bindings" asks for.
- **R4.3** The idempotency check in `split` compares the stored children with `_child(...)`
  recomputed from the same file and the same plan state; derivation is deterministic (ordered by
  `requires` and children-file order), so the same file twice returns `False` (`unchanged`).
- **R4.4** Stored plans are never rewritten on load: existing children keep their stored
  bindings, and briefs of existing plans render unchanged.

### R5. Docs (skill guide · not code)

- **R5.1** `skill_guides/orca-planner/references/tasks.md`, Split section: children inherit the
  parent's bindings; an input is resolved from the tasks the child requires (the parent's
  prerequisites and its required siblings, nearest first); explicit `bindings` win per name; a
  missing input refuses the split naming child and input.
- **R5.2** `skill_guides/orca-planner/references/diagrams.md`, task definition: list `bindings` as
  optional (`{input: {task, output}}`) and say it is needed in a split child only to override.

### R6. Guards (non-functional)

- **R6.1** "mypy strict, ruff, import-linter contracts kept. No new dependency."
- **R6.2** "Existing plans and their briefs load and render unchanged." (existing snapshot tests
  pass unmodified).
- **R6.3** The domain change imports nothing new outside the planning domain.

## 4. Constraints

- C1 "A child inherits the parent's bindings and may add bindings for sibling outputs; an input a
  required sibling produces resolves to that sibling without an explicit binding." → R1, R2.
- C2 "A child with explicit `bindings` keeps working exactly as today (the plan-workspace children
  file must still split)." → R4.1, R4.2.
- C3 "Existing plans and their briefs load and render unchanged." → R4.4, R6.2.
- C4 "mypy strict, ruff, import-linter contracts kept. No new dependency." → R6.1.
- C5 (convention, noesis *orca-planner features are implemented with feature-tdd@3 and the DDD
  hexagonal skill*): dependencies point inward; the logic is pure domain code in the planning
  context; no workflow knowledge enters `Plan` beyond the bindings it already stores.
- C6 (gotcha, noesis *task split: children inherit parent bindings, so sibling inputs are refused*):
  the hand-written workaround (explicit bindings for `request`, `contract` and every sibling output)
  must keep working (R4.1) and become unnecessary (R2).
- C7 (gotcha, same record): "Split also requires every parent done-when check to appear verbatim on
  some child". Unchanged; tests must put the parent's criteria on a child.
- C8 (decision, noesis *Keep the name brief; define it once*): snapshot tests guard the CLI surface
  and the `task brief --json` keys; no key is added or renamed.

## 5. Out of scope

- Changing the feature-tdd workflow, the `ddd-implementer@1` sub-workflow or the `ddd-implement@1`
  step (adding `contract` to its inputs). Not needed after R2.5; they also live outside the repo (F7).
- Fixing F2 (making `impl.impl`'s `request` bind to `intake.request` in composition): workflow
  context, separate change.
- The `ddd-implement` prompt saying "Implement exactly the contract in Inputs" while the step
  declares no `contract` input.
- Children **inheriting the parent's declared inputs** automatically: a child still lists the inputs
  it takes; only their resolution is automatic.
- Searching beyond the parent's direct prerequisites (their ancestors) for a child input (D3).
- Renaming `Plan.brief_inputs` (§2.3) or changing `upstream_outputs`.
- Migrating or rewriting children already stored in existing plans.
- `Plan.put`, `Plan.compile`, `seal`, `_check_bindings`, `importers` rules.
- The worker-writes-into-coordinator-store gotcha (noesis *Orca workers write outputs into the
  coordinator's plan store*).
- CLI surface, DTOs, ports, adapters, persistence format.

## 6. Decisions and ambiguities (resolved here, so later tasks do not guess)

| # | Question | Decision | Why |
|---|---|---|---|
| D1 | Materialise bindings at split time, or resolve at read time in `_missing_inputs`/`artifacts`? | Materialise in `_child` (R1.4). | One rule site; `_bound`, `_missing_inputs`, `importers`, `_check_bindings` stay as they are; the stored definition shows exactly where each input comes from. |
| D2 | Does `impl.impl` take `contract` as an input (workflow change)? | **No.** The child resolves `contract` from its inherited prerequisite `contract` (R2.5). | The request prefers "a fix that does not need the workflow change"; F4 makes it possible; F7. |
| D3 | Chain a -> b -> c: does `c` see `a`'s output? How far does the search go? | Yes, transitively through required **siblings**; the parent's prerequisites are searched only one level (their own outputs). | Matches the nearest-first rule of `artifacts`, and stays narrow so a composed plan's bindings are not bypassed by a far-upstream name. |
| D4 | Does derivation bind `request`? | No; `request` resolves as for the parent (parent binding, else the plan's request). | Keeps parent and children reading the same request (F2); keeps today's result for every child. |
| D5 | Merge explicit child bindings with the parent's, or use them alone as today? | Merge, explicit wins per name (R1.2). | User wording "inherits [...] and may add". For the plan-workspace file the result is identical (R4.1). The only differences are listed in R4.2. |
| D6 | Precedence when a parent binding and a required task both give a name. | Parent binding wins (layer 2 before layer 3). | "inherits the parent's bindings and may add bindings": inherited first, derived only adds. |
| D7 | Ties at the same BFS level (two required tasks declare the same output). | The first in the child's `requires` order wins. | Deterministic (R4.3); same as `artifacts`. Not an error. |
| A1 | AC2 observable says `inputs["request"]` equals intake's archived `request`. At the baseline `impl.impl`'s bindings are `{}` (F2), so parent and children read the **plan's request**. | AC2 is verified as "the child's `inputs["request"]` equals the parent's resolved `request`". A test with a parent bound `request: intake.request` additionally checks the intake path. | Keeps the user's criterion ("the parent's bound inputs") true for both shapes. **Flagged to the coordinator.** |

## 7. Acceptance criteria → verification

All tests are pytest in `tests/` (new module `tests/test_split_bindings.py`), driving the CLI
(`task split`, `task complete`, `task brief --json`) on a plan built from a fixture workflow that
mirrors feature-tdd's shape: `intake -> contract -> impl` with `impl` a sub-workflow node
(`workflow:<impl>@1`), so the plan is **composed** and `impl.impl` has non-`None` bindings (F1).

| AC (user's wording) | Verification | Cases |
|---|---|---|
| 1. "Splitting `impl.impl` of a feature-tdd plan into children where one requires a sibling and takes its output, with no `bindings` in the children file, succeeds." | `task split` with children `x` (outputs `x_out`) and `y` (`requires: [x]`, `inputs: [request, x_out]`), no `bindings` key: exit 0, outcome `saved`; both children in `plan show`; stored `y.bindings["x_out"] == {task: x, output: x_out}`. | A |
| 2. "That child's `task brief --json` `inputs` point at the sibling's archived output once the sibling is complete, and at the parent's bound inputs (`request`, and `contract` if the spec adds it)." | Complete `x` with evidence; `task brief <plan> y --json`: `inputs["x_out"]` equals `x`'s archived evidence path; `inputs["request"]` equals `task brief <plan> impl.impl`-equivalent resolution (plan request at baseline shape, A1); a second fixture whose parent binds `request: intake.request` gives intake's archived path. A child declaring `contract` gets `inputs["contract"]` = `contract`'s archived path (R2.5). | A, B |
| 3. "An input that neither the parent's bindings nor a required sibling provides is still refused, naming the child and the input." | Child `z` declares `ghost`: exit non-zero, `workflow_gate`, message contains `z needs ['ghost'], which no earlier task produces`, metadata `missing_inputs == {"z": ["ghost"]}`; `plan show` and the event log are unchanged (no children, no `split` event). Also: `y` requires no sibling but takes `x_out` → refused (sibling not required). | C |
| 4. "A children file with explicit `bindings` (the plan-workspace one) gives the same result as today." | Fixture: the 8-child plan-workspace children file (explicit bindings for `request`, `contract`, sibling outputs) on a composed plan of the same shape; every stored child definition equals the baseline expectation (written in the test from the f06a027 `plan.json` children), and each brief's `inputs` keys/paths match after completing producers. | D |
| 5. "Splitting the same file twice is `unchanged`." | Run the same `task split` twice with the same `--reason`: second exits 0 with `unchanged`; plan version and event count identical. Run for the no-bindings file (A) and the explicit-bindings file (D). | F |
| Case E "chain of three siblings (a -> b -> c)" | `a` (out `a_out`), `b` requires `a` takes `a_out` (out `b_out`), `c` requires `b` takes `b_out` and `a_out`: split succeeds; `c.bindings` has `b_out → b`, `a_out → a`; after completing `a`, `b`, `c`'s brief `inputs` give both archived paths. | E |
| R1.1 unbound plans unchanged | Existing `tests/test_parallelism.py` split tests pass unmodified; a child of a non-composed plan stores `bindings is None`. | — |
| R1.2 precedence (D5/D6) | Unit test on `Plan.split`: explicit child binding beats parent's; parent's beats derived. | — |
| C3 "Existing plans and their briefs load and render unchanged." | `tests/snapshots` and the whole suite pass unmodified. | — |
| C4 "mypy strict, ruff, import-linter contracts kept. No new dependency." | `uv run mypy`, `uv run ruff check`, `uv run ruff format --check`, `uv run lint-imports` pass; `git diff f06a027 -- pyproject.toml uv.lock` is empty. | — |
| R5 docs | `tasks.md` Split section and `diagrams.md` task definition state R5.1/R5.2; reviewed in the docs task. | — |

## 8. Test design notes (for the next task)

- Build the composed fixture in `tests/fixtures` (a parent workflow with a sub-workflow node), so
  `impl.impl`'s bindings are `{}` like feature-tdd; add a variant where the parent binds
  `request: intake.request` for AC2's second check (A1).
- Put every parent done-when check on one child (C7).
- Tests are written first and fail at the baseline for A, B (contract), E and F on the A file; C, D and F on the D file pass at the
  baseline and must keep passing (regression guards).
