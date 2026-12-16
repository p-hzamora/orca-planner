# Contract: `split-bindings`. Split children inherit parent bindings and bind to required steps (sealed; ddd-architect)

**Nothing is implemented.** Every body below is `...`. The bodies are specified in prose. Implementation belongs to step `impl.impl`, tests to step `tests`, and neither is done.

Verdict: **DESIGN READY**, sealed after a `python-suite:ddd-reviewer` design review (verdict *approve with changes*, no blocking finding). The review and how each finding was settled are in §9; DR-03 and DR-10 stay open for the coordinator.

Baseline: `f06a027`. Line references are to `src/orca_planner/bounded_context/planning/domain/entities/task.py` (`task.py`) unless stated.
Inputs: spec `evidence/specify/specify-1/spec.md` (R1–R6, D1–D7, A1), decomposition `evidence/task/task-1/decomposition.md`, test designs `evidence/design/design-1/test_designs.md`.

---

## §0 Final write sets

| Step | Writes (only) | Differs from decomposition? |
|---|---|---|
| T1 `tests` | `tests/test_split_bindings.py` (new). No existing test is edited. | No. |
| T2 `impl.impl` (not split) | `src/orca_planner/bounded_context/planning/domain/entities/task.py` only. Adds one stdlib import (`collections.abc.Mapping`) and no new dependency. `step.py`, `pyproject.toml` and `uv.lock` do not change. | No. |
| T3 `integrate` | Merge of T1 and T2. The coordinator also commits `skill_guides/orca-planner/references/steps.md` (Split section) and `diagrams.md` (Step definition) on the integration branch before `verify`. | **Fixed here.** Decomposition G1 left this open; this contract takes G1 option (a). No step writes `skill_guides/**`. |
| T4 `docs` | `docs/**`, `README.md`. | No. |
| `contract` | This file, `docs/design/split-bindings/contract.md`. | New. |

`ruff format --check` also flags 4 pre-existing `docs/design/*/contract.md` files. Check Python files only.

Layer and context of the change: everything is in the **Planning** bounded context, **domain** layer (aggregate root `Task`). The Workflow context, application, infrastructure and CLI are untouched (§5).

---

## §1 Signatures

All elements below are methods of the aggregate root `Task`. Layer: domain. Context: planning. Python 3.13, mypy strict.

New import in `task.py`: `from collections.abc import Mapping` (stdlib; the domain stays free of frameworks and I/O).

### 1.1 Public (unchanged)

```python
def split(self, key: str, definitions: list[StepDefinition], reason: str) -> bool: ...
```

- Signature, return value (`True` = saved, `False` = unchanged), checks and message strings are unchanged.
- `split` changes in two lines only: L489 (idempotency compare) and L524 (build) call `_children` instead of `_child`.
- In `task.py` as a whole the changes are: the import line for `Mapping`; L489 and L524; `_child` (L553 decorator removed, L554 signature, L560 `bindings=`); the three new private methods of §1.2. Nothing else (DR-02).

### 1.2 Private, new or changed

```python
def _children(
    self, parent: StepDefinition, definitions: list[StepDefinition]
) -> list[StepDefinition]:
    """The stored form of every child of a split: the single place children are built."""
    ...


def _child(
    self,
    parent: StepDefinition,
    child: StepDefinition,
    siblings: Mapping[str, StepDefinition],
) -> StepDefinition:
    """One child: today's `replace(...)` field rules, with `bindings` from the layers."""
    ...


def _derive_bindings(
    self,
    requires: tuple[str, ...],
    inputs: tuple[str, ...],
    bound: Mapping[str, Binding],
    siblings: Mapping[str, StepDefinition],
) -> dict[str, Binding]:
    """Bindings for the declared inputs that `bound` leaves open; only the new entries."""
    ...


def _required_order(
    self, requires: tuple[str, ...], siblings: Mapping[str, StepDefinition]
) -> list[str]:
    """Required step ids, nearest first (breadth first), each once."""
    ...
```

- `_child` changes from `@staticmethod` (L553) to an instance method; it needs `self.steps` for the parent's prerequisites.
- The two calls in `split` are the only callers in the repo (grep over `*.py`: L489, L524, definition L554). No test touches it.
- All four are underscore-private. No new public symbol.
- Unchanged: `_missing_inputs` (L459), `_bound` (L647), `artifacts` (L616), `importers` (L347), `_check_bindings` (L129), `brief_inputs` (L572), `StepDefinition` and `Binding` (`step.py` L25, L33).

### 1.3 Algorithm (prose)

**`_children(parent, definitions)`**

1. Build `siblings = {d.id: d for d in definitions}` (the children file as given).
2. Return `[self._child(parent, d, siblings) for d in definitions]`, in file order.
3. Single entry point: both the idempotency compare (L489) and the build (L524) call it, so they cannot diverge (R4.3).

**`_child(parent, child, siblings)`**

1. `requires = (*parent.requires, *child.requires)` (today's rule).
2. `step definition = child.step definition or parent.step definition` (today's rule).
3. `bindings`, following R1.2:
   - If `child.bindings is None and parent.bindings is None`: `bindings = None`; no derivation (R1.1).
   - Otherwise `merged = dict(child.bindings or {})` (layer 1);
     then each `name, b` of `parent.bindings or {}` with `merged.setdefault(name, b)` (layer 2), a fresh dict so nothing is shared between children or with the parent;
     then, if `step definition is not None`, `merged.update(self._derive_bindings(requires, child.inputs, merged, siblings))` (layer 3; derived entries never overwrite an existing name);
     `bindings = merged`.
4. Return `replace(child, requires=..., step definition=..., <all other fields exactly as at L555–569>, bindings=bindings, split_from=parent.id)`.
5. Only the `bindings=` argument differs from today (L560: `child.bindings if child.bindings is not None else parent.bindings`).

**`_required_order(requires, siblings)`**

1. `order = []`, `frontier = list(requires)`.
2. While the frontier is non-empty: `following = []`; for each `node` in the frontier not yet in `order`, append it to `order` and:
   - if `node in siblings`, extend `following` with `siblings[node].requires` (the file's own `requires`, which are siblings);
   - elif `node in self.gates`, extend **the current frontier** with `self.gates[node].requires` (a gate is transparent and does not count as a level; D-010);
   - else (a step prerequisite or an unknown id) do not expand (D3).
   `frontier = following`.
3. Return `order`.
4. The `not in order` check makes it terminate on any cycle, so the idempotency path is safe on an invalid file. Same nearest-first ordering as `artifacts` (L626–634), restricted to siblings and to gates in front of a prerequisite (DR-09).

**`_derive_bindings(requires, inputs, bound, siblings)`**

1. `order = self._required_order(requires, siblings)`; `found = {}`.
2. For each `name` in `inputs`, in declared order:
   - skip if `name == "request"` or `name in bound` (D4, R1.2);
   - for each `node` in `order`: `outputs = siblings[node].outputs` if `node in siblings`, else `self.steps[node].definition.outputs` if `node in self.steps`, else skip the node (a gate or unknown id produces nothing);
   - if `name in outputs`: `found[name] = Binding(step=node, output=name)` and stop for this name (first match wins, D7).
3. Return `found`.
4. Sibling lookup comes first. At the compare path the siblings are already in `self.steps`, at build time they are not; both give the same outputs. Lookups are guarded, so the method never raises.

---

## §2 Data shapes

| Shape | Definition | Evidence |
|---|---|---|
| Stored binding | `Binding(step: str, output: str)` (frozen). Persisted JSON `{"step": "x", "output": "x_out"}` per input name. A derived binding always has `output == input name`. | `step.py` L25–29 |
| `StepDefinition.bindings` | `dict[str, Binding] \| None`. `None` = search upstream. A dict = read through it, `request` falling back to the task's request. | `step.py` L57–59; `_bound` L647–658; `artifacts` L624–625 |
| Layer order (R1.2) | (1) child's explicit bindings, (2) parent's bindings, copied **whole** (spec R1.2), including names the child does not declare, (3) derived. An earlier layer is never overwritten. Inherited names the child does not declare are stored but never read (`_bound`, `_missing_inputs` iterate `definition.inputs`). | §1.3, DR-01 |
| Which inputs derive | **Declared** inputs of the child only (`child.inputs`). The parent's declared inputs are not inherited (spec §5). | `replace` keeps the child's `inputs` |
| `request` | Never derived (D4). Resolves as today: parent or explicit binding if present, else the task's request through `_bound` (L656–657). | |
| Import names | Derived if a step in the D3 search range produces them; otherwise left unbound (still an import). A producer further upstream than D3 reaches is not found, unlike `importers` with `None` bindings (L362–366). | D-005, DR-06 |
| Search order (R2.1, D3, D7) | Level 1: `(*parent.requires, *child.requires)` in that order. Deeper: the file `requires` of required siblings, transitively. Parent prerequisites not expanded. Nearest first; tie → first in order. | `_required_order` |
| Requires | Stored `requires` stays `(*parent.requires, *child.requires)`. Derivation adds bindings, not edges (case E: `c.requires == ["contract", "b"]`). | |
| Persistence | No format change. | |

---

## §3 Error model

- **No new error type and no new code.** The only refusal is the existing `WorkflowGate`, imported from `exceptions.planning_errors` at L14–20 and rooted in `AppException` (layer: `orca_planner.exceptions`, shared by the planning context).
- **Missing input (R3).** Still raised by the block at L539–550, unchanged. Message `Cannot split <key>: <child> needs ['<input>'], which no earlier step produces.`; metadata `{"conflicts": [...], "missing_inputs": {<child>: [<input>]}}`. `_missing_inputs` (L459) runs after the children are in `self.steps` and now sees the derived bindings.
- **Rollback.** Unchanged (L541–543): the children are removed and `step.children, step.split_reason = (), None`. `_children` runs before any mutation (L524 precedes L525–528), reads state only and raises nothing. Task unchanged; no event, no version bump.
- `_derive_bindings` and `_required_order` never raise and terminate on cycles.
- All other `split` checks and messages stay at L484–523 (unique ids, siblings-only `requires`, writes, outputs, done-when criteria, cycle).

---

## §4 Edge cases

| Case | Behaviour |
|---|---|
| Parent `None`, child `None` | Child stays `None` (R1.1). `tests/test_parallelism.py` unchanged. |
| Parent `{}` (composed `impl.impl`, F2) | A child with no `bindings` gets `{}` plus derived entries; never `None`. |
| Parent `None`, child explicit | Child's dict plus derived entries; layer 2 adds nothing. |
| Explicit child map covers every declared input | Stored map equals today's when the parent map is `{}` (case D). |
| Explicit child map leaves an input open that a required step produces | **Widening, accepted (R4.2).** Refused before, succeeds now. |
| Parent has a non-empty map the child did not repeat | Child now also carries the parent's entries (R4.2): "inherits". |
| Sibling not in `requires` | Not searched; refused (case C `sibling_not_required`). |
| Chain `a -> b -> c` | `c` gets `b_out -> b` at level 1 and `a_out -> a` at level 2 (case E). |
| Tie | First in order wins: parent prerequisites first, then listed siblings. No error (D7). |
| Parent binding vs required step | Parent binding wins (D6). Explicit beats both. |
| Prerequisite that is a gate key | Gates declare no outputs, so the gate itself never matches. Its `requires` are searched at the same level (transparent, D-010), as `artifacts` does through `_requires`. The steps behind it are not expanded further (D3). |
| Prerequisite that is itself a split parent | Found in `self.steps`; its `definition.outputs` are searched. `_delivered` (L281) merges its children at read time, so the binding resolves. |
| Id absent from `self.steps` and `siblings` | Skipped; never an error here. |
| Child whose effective step definition is `None` | Layer 3 skipped (D-006). Layers 1 and 2 still apply. |
| Idempotency (AC5) | Both call sites use `_children`; derivation depends only on file order, `requires` order and static outputs → second call returns `False`. A different reason still raises "already split" (L492). |
| Repeat split of children stored before this change | May now raise "already split" instead of `unchanged`, only where R4.2 changes the stored result (non-empty parent map not repeated by the child). For the plan-workspace shape (parent `{}`) the result is identical → `unchanged`. Accepted (D-007). |
| Existing stored tasks | Never rewritten (R4.4). `_children` runs only inside `split`; load and `put` untouched. |
| Seal-time check | Every **derived** binding names an upstream, output-declaring step for a declared input, so it would pass `_check_bindings` (L129–146). **Inherited** (layer 2) entries for names the child does not declare would fail L140 (`name not in step.definition.inputs`), but seal never re-runs after a split, and the baseline already copies the parent's map onto children the same way: latent, not a regression (DR-01). |
| Invalid file on the compare path (cycle, non-sibling `requires`) | `_required_order` terminates, lookups are guarded; the compare mismatches or the normal checks raise, as today. |
| Done-when criteria (C7) | Parent criteria must still appear verbatim on some child (L514–517). Unchanged. |

---

## §5 Unchanged elements (asserted)

| Element | Layer · context | Why unchanged |
|---|---|---|
| `SplitStep` command and handler | application · planning (inbound port) | One aggregate, one transaction; same call to `Task.split`. |
| `BriefDto` and its `to_<destination>` mappers | application · planning | `inputs` from `Task.artifacts` (L616), `upstream_outputs` from `brief_inputs` (L572). No key added or renamed (C8). Responses stay DTO-built. |
| Ports and the write repository | domain (write repo contract) · application ports (outbound) · planning | No new port; the `Task` write-repository contract stays in the domain. |
| Infrastructure adapters, persistence format | infrastructure · planning | Bindings already persist as `{step, output}`. No class added, so the `Adapter` suffix rule is not exercised. |
| CLI (`step split`, `step brief --json`) | interfaces | No new command or flag. |
| Workflow context (`composition.py`, `workflow_adapter.py`, feature-tdd, `ddd-implement`) | workflow · outside the repo | Spec D2, F7. `Task` stays unaware of workflows; no cross-context import. |
| `StepDefinition`, `Binding`, `Step`, `Gate` | domain · planning | Carry the result only. |
| Import-linter contracts | `pyproject.toml` L73–163 | `Mapping` is stdlib; `task.py` gains no import of `workflow`, `plan`, `yaml` or `typer`. `pyproject.toml`, `uv.lock` unchanged. |

---

## §6 Decisions

| ID | Decision | Chosen over | Basis |
|---|---|---|---|
| D-001 | Materialise the bindings in `_child` at split time (spec D1, R1.4). | Resolve at read time in `_missing_inputs`, `artifacts`, `importers` (three rule sites). | Aggregate behaviour in the aggregate; read rules stay byte-identical. |
| D-002 | `_children` is the single builder used by both call sites. | Two direct `_child` calls. | Enforces AC5 by construction. |
| D-003 | Keep the logic as `Task` methods in `task.py`; `_child` becomes an instance method with a `siblings` mapping. | Module-level function with a lookup callable; a separate domain service. | Write set is `task.py` only; the rule reads aggregate state (`self.steps`). |
| D-004 | BFS order as in `artifacts`: parent prerequisites, listed siblings, then sibling `requires` (spec D3, D7). | Search all ancestors (rejected in spec D3). | Same nearest-first rule as `artifacts` (L626–634); stays narrow. |
| D-005 | Derive for import names too, when a required step produces the name. | Exclude imports like `request`. | `importers` (L359–366) lets an in-plan producer win when bindings are `None`; one rule for both shapes. Spec excludes only `request` (D4). |
| D-006 | Skip layer 3 for a child whose effective step definition is `None`. | Derive for every child. | `_missing_inputs` (L464) and `artifacts` (L622) ignore step-less steps; their bindings could never be used. |
| D-007 | A repeat split of old stored children may raise "already split" where R4.2 changed the result. | A legacy-compare path. | R4.4 forbids a rewrite; a legacy path adds a second rule for a narrow case. |
| D-008 | No new error type; `WorkflowGate` text and metadata unchanged. | A dedicated "no producer" error. | Reuse the project's typed errors; AC3 fixes the wording. |
| D-009 | Spec D1–D7 and A1 adopted as written; names in §1 decided here. D-005, D-006 and D-010 extend the spec (spec §6 is silent on them); see DR-10. | — | Spec §6. |
| D-010 | A gate among the search nodes is transparent: its `requires` join the same level; the gate is not a level. | Skip gates (stricter than `artifacts`; a child would be refused for an output behind an approval gate). | `artifacts` walks through gates via `_requires` (L611–614); keeps one notion of "upstream" (DR-05). |

---

## §7 Architecture checks

| Decision | Skill rule | Observable evidence |
|---|---|---|
| D-001 | Aggregate behaviour in the aggregate | `git diff f06a027` touches only `task.py` in `src/`; `_missing_inputs`, `_bound`, `artifacts`, `importers`, `_check_bindings` byte-identical. |
| D-002 | Aggregate consistency boundary | The only calls to `_child` are inside `_children`; `split` has no direct `_child(` call (grep). |
| D-003 | Dependencies point inward; domain has no framework or I/O | `task.py` imports only stdlib, planning domain and `exceptions.planning_errors`. `lint-imports` passes with `pyproject.toml` unchanged. |
| D-004 | Review (judgment) | Tests A and E: `y.bindings == {"x_out": B("x","x_out")}`; `c.bindings` has `b_out -> b`, `a_out -> a`; `c.requires == ["contract","b"]`. |
| D-005 / D-006 / D-007 / D-010 | Review (judgment) | Stated in §1.3, §2 and §4; settled in §9. |
| D-008 | Errors rooted in `AppException`; inner layers know no exit codes | No new class in `exceptions/`. Test C asserts `code == "workflow_gate"`, exact message and metadata. |
| Bounded contexts | Cross-context links only by ID or contract | Import-linter "Planning domain and application do not import the workflow context" passes. |
| Handlers and DTOs | Handlers are inbound ports and return DTOs; `application/ports` outbound only | No file under `application/` or `interfaces/` in the diff. |
| Typing and snapshots | — | `uv run pytest -q` with no snapshot edited; `uv run mypy` (strict), `ruff check`, `ruff format --check` on Python files, `uv run lint-imports` pass; `git diff f06a027 -- pyproject.toml uv.lock` empty. |

---

## §8 Acceptance criteria and cases → contract elements

| AC / case | Contract elements | Expected result |
|---|---|---|
| AC1, case A | `_children`, `_child` layers 2–3, `_derive_bindings` level 1 | Split succeeds. `y.bindings == {"x_out": {x, x_out}}`, `x.bindings == {}`, `y.requires == ["contract","x"]`. |
| AC2, case B | Layer 2 copies the parent's map; `request` never derived (D4). | `task_request` guard; `intake_bound` gets `request -> intake.request` from layer 2 (spec A1). |
| AC2, B+ (`contract`) | Derivation from inherited prerequisite `contract` (R2.5, D2). | `x.bindings == {"contract": {contract, contract}}`. |
| AC3, case C | `_missing_inputs` after derivation; `WorkflowGate` and rollback L539–550. | `Cannot split impl.impl: z needs ['ghost'], which no earlier step produces.`; task unchanged; `sibling_not_required` refused. |
| AC4, case D | Layer 1 wins; layers 2–3 add nothing (parent `{}`, full map). | Stored maps equal the file's `bindings`; `requires == ["contract", *file requires]`. |
| AC5, case F | `_children` at both call sites; deterministic derivation. | Second split → `False` → `unchanged`; version and event count identical, for both files. |
| Case E | `_required_order` levels 1–2 (D-004). | `c.bindings == {b_out: b, a_out: a}`, `c.requires == ["contract","b"]`. |
| R1.1 | Layer `None` case. | Child of a non-composed parent stays `None`. |
| R1.2 precedence (D5, D6) | `setdefault` merge and `bound` skip. | **Required** (DR-04): a test where an explicit child binding beats the parent's and the parent's beats a derived one, plus a case with a non-empty parent map holding a name the child does not declare (stored, split succeeds, brief `inputs` omits it). |
| D-010 gate transparency | `_required_order` gate branch. | Required: a parent prerequisite that is a gate in front of a producing step; the child input resolves to that step. |
| R5 docs | G1 option (a) (§0). | `steps.md`, `diagrams.md` edited at `integrate`; `tests/test_brief_definition.py` keeps passing. |
| R6, C3, C4 | §5, §7. | No config change; suite, mypy, ruff, lint-imports pass. |

---

## §9 Design review (`python-suite:ddd-reviewer`, design-review mode)

Verdict: **approve with changes**, no blocking finding. The reviewer traced the algorithm through test designs A, B (`task_request`, `intake_bound`), B+, C (`ghost`, `sibling_not_required`), D, E and F: every expected stored binding and refusal matches. All line references checked; `_child(` is called only at L489, L524 (definition L554). Idempotency at both call sites is sound. No layering, port, repository, adapter-naming, DTO or cross-context violation (nothing outside the planning domain changes).

| ID | Sev. | Finding | Settlement |
|---|---|---|---|
| DR-01 | minor | "Every binding passes `_check_bindings`" holds for derived entries only; inherited entries for undeclared names would fail L140. | **Resolved**: §2 and §4 narrowed; latent at baseline, not a regression; spec R1.2 ("copied whole") kept. |
| DR-02 | minor | "Only two lines change" is incomplete. | **Resolved**: §1.1 lists every changed site. |
| DR-03 | major | D-007: for a task stored before this change whose parent map is non-empty and not repeated by the child, a repeat split now raises "already split" instead of `unchanged` (AC5). Spec has no decision for it. | **Open, for the coordinator/user.** Contract keeps D-007 (no legacy path, R4.4 forbids rewriting stored tasks). Not reached by any current task: plan-workspace and split-bindings have parent `{}` (spec F2), where the result is identical. Needs a spec decision (D8) accepting it, or a request for a legacy-compare path (would reopen this step definition). |
| DR-04 | minor | R1.2 precedence test optional; no test for inherited undeclared names. | **Resolved in contract** (§8: required). The `tests` step must add them; test designs mark them optional, so the coordinator should tell the `tests` worker. |
| DR-05 | minor | Skipping gate prerequisites is stricter than `artifacts`. | **Resolved**: D-010, gates transparent (§1.3, §4, §8). |
| DR-06 | minor | Import-name derivation reaches only the D3 range, unlike `importers` with `None` bindings. | **Resolved by documentation**: limit stated in §2; D-005 kept (nearest in-plan producer wins, as `importers` does). |
| DR-07 | minor | `AppException` is not imported in `task.py`. | **Resolved**: §3 reworded. |
| DR-08 | minor | Header referred to a missing review section. | **Resolved**: this §9. |
| DR-09 | info | "Mirrors the BFS of `artifacts`" inaccurate. | **Resolved**: §1.3 step definition 4 reworded. |
| DR-10 | info | D-005/D-006 (and D-010) extend spec §6. | **Open, for the coordinator**: add a note to the spec that D-005, D-006, D-010 extend it (the contract step cannot edit the sealed spec). D-009 records the extension. |

Not verified by the reviewer (no effect on the verdict): the `ruff format` note about four pre-existing files; `application/dtos/brief_dto.py` line references.
