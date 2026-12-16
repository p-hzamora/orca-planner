# Decomposition: sub-workflows (implementation run)

The coordinator uses this file to `step split` the workflow's single `impl` step into the
children `s1`-`s9`. Inputs: `impl/spec.md`, `impl/test-designs.md`, `../contract.md`
(section 0 write sets win over `../decomposition.md`, settlement S-0), `../settlements.md`,
and `../decomposition.md` as the starting point.

Precedence, as in `impl/spec.md`: `settlements.md` > `contract.md` > `test-designs.md` >
`spec.md` > `decomposition.md`. If the workflow's later `contract` step definition moves a write set,
that step definition wins over this file (lesson from `plans`).

Every path below is repo-relative and was checked against the repo at `5982f39`: paths
marked **new** do not exist yet; every other path exists.

Steps outside the split:

- **`tests`** (the workflow's step, `writes: tests/**`, `reads_forbidden: src/**`) writes
  `tests/test_sub_workflows.py` and its shared fixture, in parallel with every child.
- **`docs`** (the workflow's step, S10) writes `docs/**` and `README.md`. It also needs
  `examples/**` (the `jira-workflow` example) and the guides; see Problem P6.
- **`integrate`** merges the child branches and the tests branch, and adds the
  `pyproject.toml` import-linter contract (Problem P1).

All children inherit `impl`'s limits: `writes` inside `src/**`, `reads_forbidden: tests/**`.

## DAG

Solid arrows are `requires` (a consumed output). Dotted arrows are soft: the child codes
against the contract signature of the sibling and does not wait for it (Problem P3).

```mermaid
flowchart TD
  s1["s1 Mermaid parse + draw primitives<br/>shared kernel"]
  s2["s2 Composition model<br/>workflow domain"]
  s5["s5 Task bindings + run records<br/>planning domain/application"]
  s3["s3 YAML codec<br/>workflow infrastructure"]
  s4["s4 Expansion<br/>planning infrastructure/application"]
  s6["s6 Store rules<br/>workflow application/infrastructure"]
  s7["s7 Drawing<br/>workflow domain + planning application"]
  s8["s8 Plan outputs<br/>planning domain/application"]
  s9["s9 CLI<br/>interface"]
  s1 --> s3
  s2 --> s3
  s2 --> s4
  s5 --> s4
  s1 --> s6
  s2 --> s6
  s1 --> s7
  s2 --> s7
  s4 --> s8
  s5 --> s8
  s7 -.-> s6
  s5 -.-> s7
  s3 --> s9
  s4 --> s9
  s6 --> s9
  s7 --> s9
  s8 --> s9
  s1 --> s9
  s2 --> s9
  s5 --> s9
```

Waves: **s1, s2, s5** at once; then **s3, s6, s7** (after s1+s2) and **s4** (after s2+s5);
then **s8** (after s4+s5); **s9** last. Critical path: s2/s5 -> s4 -> s8 -> s9.

The `requires` follow contract §0. Two edges are added to its one-line summary, both from
s1, and both are needed by imports the contract itself prescribes (Problem P2): s6 needs s1
(`render_mermaid` delegates to `mermaid_draw.render`, §6.2) and s7 needs s1 (`drawing.py`
builds `shared.mermaid_draw.Drawing`, §7.1; §0 says the DAG of `decomposition.md`, which has
`S1 --> S7`, is unchanged). s1 is in the first wave, so neither edge narrows the parallel
width.

## Steps

### s1. Mermaid: parse `[[...]]` and the drawing primitives

- **Bounded context:** shared kernel. **Layer:** shared (used by domain, application and
  infrastructure).
- **Objective:** let `parse_flowchart` read `id[[Label]]` as kind `workflow` only when asked,
  and add the yaml-free drawing primitives every drawing is rendered with.
- **Contract:** §1.1 (parsing, `workflows=False` default, D-018), §1.2 (`DrawNode`,
  `DrawGroup`, `DrawEdge`, `Drawing`, `group_paths`, `normalize_expand`, `mermaid_ids`,
  `render`, edge mapping), §1.3 (ID mapping and collisions, D-017), §1.4 (labels), §13 (the
  new contract: `mermaid_draw` imports neither `yaml` nor `shared.mermaid`), D-014.
- **Settlements:** Q-008 accepted (separate `mermaid_draw.py`). No other settlement touches it.
- **Inputs:** `contract`, `specification`. **Output:** `mermaid_subroutine`.
- **Requires:** none.
- **Writes:**
  - `src/orca_planner/shared/mermaid.py`
  - `src/orca_planner/shared/mermaid_draw.py` (**new**)
- **Done when:**
  1. `parse_flowchart(..., workflows=True)` returns kind `"workflow"` for `id[[X]]`, and with
     the default it reports `workflow nodes ([[...]]) are only allowed in workflows`; the
     harness and plan parser files are unchanged (`git diff --stat` lists only the two
     written files).
  2. `shared/mermaid_draw.py` exposes the §1.2 names with the contract signatures; `grep -n
     "yaml\|shared.mermaid\b" src/orca_planner/shared/mermaid_draw.py` finds no import.
  3. `uv run lint-imports <scratch>.toml` passes with a scratch config holding only the §13
     contract (Problem P1), and `uv run lint-imports` still keeps the 7 existing contracts.
  4. `uv run ruff check`, `uv run ruff format --check` and `uv run mypy --strict` are clean
     on the written files; the existing suite passes.
- **Test designs:** T9a, T9b, T9c, T9e (render, `--expand`, `__` collisions), T3b (misdrawn
  node), T1 (the `[[...]]` diagram parses).
- **Why split:** the shared kernel changes depend on nothing in either bounded context and
  share no file with s2 or s5, so all three start at once. Parsing and drawing stay in one
  step because both are the shared Mermaid surface, and §1.3's ID rule serves both `render`
  and the T9e collision case.

### s2. Composition model

- **Bounded context:** `workflow`. **Layer:** domain (entities + pure domain service).
- **Objective:** model sub-workflow nodes and workflow `inputs`/`outputs`, and add the pure
  `composition` service that builds the instance tree, validates it, resolves inputs and
  expands it flat.
- **Contract:** §2.1 (`WORKFLOW_PREFIX`, `parse_uses`, `NodeKind`, `WorkflowNode.outputs` and
  `reference`, `Workflow.inputs/outputs`, `has_workflows`, `problems(lookup, flows)`), §2.2
  (`Binding`, `Instance`, `build_tree`, `paths`, `unresolved_decisions`, cycle rule by ID),
  §2.3 (`check_tree` rules 1-5), §2.4 (`resolve_input`), §2.5 (`FlatNode`, `Expansion`,
  `expand`, entries/exits, `requires`, branches, loops, bindings, exports), §12 (edge cases),
  D-006, D-007 (superseded), D-008, D-009, D-011.
- **Settlements:**
  - **Q-A** replaces §2.4 step definition 3 in `resolve_input`: a name in the `inputs:` of the instance
    *or of any nested instance resolving it* hops outward through every enclosing level from
    the using node; intermediate levels need no declaration. `check_tree` rule 4 treats such
    pass-through names as open when validating an intermediate workflow, so `mid@1` validates
    without `inputs: [ticket]`. Plan imports still need the top workflow's `inputs:`
    (Q-003), so step definition 4 (`"open"`) stays top-only.
  - Q-006 (cycle by workflow ID, any version), Q-007 (`params.` is always a forward).
  - Q-001: `expand` maps an outer loop target that is a workflow node to its entries, which
    T11's generation numbers rely on.
- **Inputs:** `contract`, `specification`. **Output:** `composition`.
- **Requires:** none.
- **Writes:**
  - `src/orca_planner/bounded_context/workflow/domain/entities/workflow.py`
  - `src/orca_planner/bounded_context/workflow/domain/entities/step.py` (the `workflow:`
    prefix helper only)
  - `src/orca_planner/bounded_context/workflow/domain/services/composition.py` (**new**)
- **Done when:**
  1. The functions and types of §2.2-§2.5 exist in `composition.py` with the contract
     signatures, and `resolve_input` implements Q-A (a nested resolver's declared name
     reaches `deep`'s `start` through `mid@1` without `inputs:`).
  2. `composition.py` imports only workflow domain entities, the standard library and
     `orca_planner.shared` modules (no `yaml`, no `planning`); `uv run lint-imports` keeps
     every contract.
  3. A flat workflow's `problems()` result is unchanged (the existing suite passes), and
     `uv run mypy --strict` and ruff are clean on the written files.
- **Test designs:** T1, T2a, T2b, T2c, T3a, T3b, T4a, T4b, T4c, T5, T6a, T6b, T6c, T7a, T7b,
  T8b (`unresolved_decisions`), T11a, T11b (loop targets).
- **Why split:** the cycle check, param forwarding, context resolution, clash detection and
  flat expansion all walk the same instance tree in one module; splitting them would put two
  steps in `composition.py`. The entity changes stay with it because `check_tree` and
  `problems()` share the D-009 boundary and must agree on which rule lives where.

### s3. YAML codec

- **Bounded context:** `workflow`. **Layer:** infrastructure (outbound adapter).
- **Objective:** read and write `inputs`, `outputs`, node `outputs` and `workflow:` references
  in workflow files, with the shape/`uses` consistency checks.
- **Contract:** §3 (`FIELDS`, `NODE_FIELDS`, decode with `workflows=True`, shape/`uses`
  errors, encode order), §1.1 (the caller side of the flag), §10 (`invalid_workflow`).
- **Settlements:** Q-A (the codec reads `inputs:` as an optional list; a missing list is `()`,
  which is what lets `mid@1` omit it).
- **Inputs:** `mermaid_subroutine`, `composition`. **Output:** `workflow_codec`.
- **Requires:** s1, s2.
- **Writes:**
  - `src/orca_planner/bounded_context/workflow/infrastructure/outbound/yaml_workflows.py`
- **Done when:**
  1. Decoding a node drawn `[[...]]` with a step definition `uses`, or a `workflow:` `uses` not drawn
     `[[...]]`, reports the two §3 messages on that node; a malformed top-level `inputs`
     reports `inputs must be a list of names`.
  2. Encode emits keys in the §3 order and omits empty lists, so encoding an existing flat
     workflow is byte-identical (the existing codec tests pass).
  3. `YamlBundleCodec` is unchanged; ruff and `uv run mypy --strict` are clean.
- **Test designs:** T1-T8 (every fixture workflow is decoded), T3b (misdrawn or unpinned
  reference), T10c (the bundle encodes nested workflows).
- **Why split:** one infrastructure file with a single concern, parallel with s4, s6 and s7;
  it consumes both the parser flag (s1) and `parse_uses` (s2), so it cannot start earlier.

### s4. Expansion at `plan create`

- **Bounded context:** `planning` (anti-corruption adapter onto `workflow`). **Layers:**
  infrastructure (adapter), application (outbound port DTO, command handler).
- **Objective:** make `WorkflowCatalog.compile` flatten the instance tree into prefixed steps
  and gates with bindings, instances and exports, and make `CreateTaskHandler` store and pin
  them.
- **Contract:** §5.1 (`CompiledWorkflowDto.instances`, `exports`, `pins()`, `exported()`),
  §5.2 (`WorkflowCatalog.compile` step definitions 1-6, the brief title `in ID@V` in
  `WorkflowBriefRenderer`), §5.3 (`CreateTaskHandler`: `WorkflowPin(instances=...)`,
  `compile(exports=...)`, pin every `pin.refs()`), §13 (`workflow_adapter.py` imports
  `composition`), D-001, D-002, D-003.
- **Settlements:** **Q-A** (bindings come from s2's `resolve_input`, so a pass-through name
  is bound to the outer producer); Q-003 (compile tolerates only the top-level
  `that no earlier node produces` errors); Q-007 (inner `resolve` evaluated against
  `FlatNode.params`).
- **Inputs:** `composition`, `task_bindings`. **Output:** `expansion`.
- **Requires:** s2, s5.
- **Writes:**
  - `src/orca_planner/bounded_context/planning/infrastructure/outbound/workflow/workflow_adapter.py`
  - `src/orca_planner/bounded_context/planning/application/ports/i_workflows.py`
  - `src/orca_planner/bounded_context/planning/application/handlers/commands/create_task_handler.py`
- **Done when:**
  1. `CompiledWorkflowDto` has the §5.1 fields and methods; for a flat workflow `compile`
     returns `instances={}`, `exports=None` and every `bindings=None` (the existing suite
     passes unchanged).
  2. The planning domain and application import no workflow module; only
     `workflow_adapter.py` imports `workflow.domain.services.composition`; `uv run
     lint-imports` keeps every contract.
  3. `CreateTaskHandler` pins every ref of `pin.refs()` before saving, and ruff and `uv run
     mypy --strict` are clean on the written files.
- **Test designs:** T1, T2a, T2b, T4a, T4b, T6b, T7a, T8a, T8b, T11a, T11b, T12a (flat
  compile unchanged).
- **Why split:** the only step that crosses from `workflow` into `planning`; it needs the
  expansion (s2) on one side and the task's binding fields (s5) on the other. It is split
  from s5 so the task aggregate never learns about workflows: s5 only reads bindings.

### s5. Task bindings, exports and per-instance run records

- **Bounded context:** `planning`. **Layers:** domain (aggregate, value objects),
  application (DTOs, the workflow command handler's run records).
- **Objective:** let a step definition carry bindings and the task carry exports and instance
  pins, read inputs through them, and record one run per workflow version.
- **Contract:** §4.1 (`Binding`, `StepDefinition.bindings`), §4.2 (`WorkflowPin.instances`,
  `refs()`, `Task.exports`, `compile`, `artifacts`, `producers`, `exported_name`,
  `importers`, `_missing_inputs`, `seal` `bad_bindings`, `_child`, `scope`, `instance_of`,
  `verified_in`, `finished_in`, `failed_attempts_in`, `verified`), §4.3 (`BindingDto`,
  `DefinitionDto.bindings`, `BriefDto.instance`, `DecisionBriefDto.instance`), §4.4 (run
  records), §4.5, §11 (storage: defaults only, no persistence edit), D-002, D-004, D-005,
  D-013, D-019, D-020.
- **Settlements:**
  - **Q-002:** `verified_in` counts step definition id `verify` or profile `verify`; `verified` keeps
    the step-id rule for flat tasks.
  - Q-001: `_reopen` and `Step.generation` are not changed (generation starts at 1).
  - Q-009 (one run record per version and task).
- **Inputs:** `contract`, `specification`. **Output:** `task_bindings`.
- **Requires:** none.
- **Writes:**
  - `src/orca_planner/bounded_context/planning/domain/entities/step.py`
  - `src/orca_planner/bounded_context/planning/domain/entities/task.py`
  - `src/orca_planner/bounded_context/planning/application/dtos/step_dto.py`
  - `src/orca_planner/bounded_context/planning/application/dtos/brief_dto.py`
  - `src/orca_planner/bounded_context/planning/application/handlers/commands/workflow_handler.py`
    (per-instance run records only)
- **Done when:**
  1. The §4.1-§4.3 fields default (`None`, `None`, `{}`), so an old task document loads
     through `TypeAdapter(Task)` on both backends with no change under
     `infrastructure/outbound/persistence/` (`git diff --stat` shows none).
  2. `Task.verified` is unchanged for a task with no instances, and `verified_in` follows
     Q-002; the existing suite passes.
  3. `task.py` imports nothing from `plan.py` or the workflow context; `uv run
     lint-imports` keeps every contract; ruff and `uv run mypy --strict` are clean.
- **Test designs:** T2b and T4a/T4b (briefs read bindings), T10a, T10b (Q-002), T11a, T11b
  (`_reopen` unchanged), T12a (old record loads and briefs as before).
- **Why split:** the task's read path for bindings shares no file or output with s1 or s2,
  so it starts in the first wave. The run records (`workflow_handler.py`) stay here because
  they need only the new `Task` helpers (`finished_in`, `verified_in`) and no workflow code.

### s6. Store rules

- **Bounded context:** `workflow`. **Layers:** application (service, DTOs), infrastructure
  (usage adapters).
- **Objective:** make validate/create/edit check the whole tree, make `workflow show` report
  paths and nested `needs_human`, and enforce promote, export, import and delete rules for
  sub-workflows.
- **Contract:** §6.1 (`WorkflowReferenceUsage`, `WorkflowUsage`), §6.2 (`workflow_lookup`,
  `check`, `tree`, `show(expand)`, `entry(expand)`, `render_mermaid`, `edit`, `delete`,
  `promote`, `export`, `import_bundle`), §6.3 (`WorkflowNodeDto.outputs`, kind `workflow`,
  `WorkflowDto.inputs/outputs`, `WorkflowEntryDto.paths`), §10 (`promotion_refused` `drafts`,
  `in_use` `pinned_by`), D-012.
- **Settlements:** **Q-A** (`check` runs `check_tree`, which accepts pass-through names);
  Q-005 (`delete --force` never overrides a workflow-file reference); Q-002 is read only
  (promote uses the run records s5 writes).
- **Inputs:** `composition`, `mermaid_subroutine`; soft: `drawing` (signature in §7.1).
  **Output:** `store_rules`.
- **Requires:** s1, s2. Soft: s7.
- **Writes:**
  - `src/orca_planner/bounded_context/workflow/application/handlers/workflow_handlers.py`
  - `src/orca_planner/bounded_context/workflow/application/dtos/workflow_dto.py`
  - `src/orca_planner/bounded_context/workflow/infrastructure/outbound/yaml_steps.py` (new
    usage classes only)
- **Done when:**
  1. `WorkflowService` has the §6.2 methods with the contract signatures; `promote`,
     `delete` and `export` raise or return the §10 metadata (`drafts`, `pinned_by` keyed
     `inner@1`, `BundleDto.workflows`).
  2. `yaml_steps.py`'s existing `_USES` pattern is unchanged and the new classes match only
     `uses: workflow:ID@V`; the existing step-usage tests pass.
  3. ruff and `uv run mypy --strict` are clean on the written files once merged with s7's
     branch (before that, the only allowed mypy error is the unresolved `drawing` import);
     `uv run lint-imports` keeps every contract.
- **Test designs:** T3a, T3b (validate), T5, T6a, T6c, T7b (refusals surface through
  `check`), T8b (`needs_human`), T9a, T9b (`workflow show` paths), T10a, T10c, T10d.
- **Why split:** it owns `workflow_handlers.py` and `workflow_dto.py` as a whole (§0 item 8:
  `entry`, `show` and `render_mermaid` change together). It is split from s7 so drawing stays
  in a new domain module and the two share no file.

### s7. Drawing

- **Bounded contexts:** `workflow` and `planning`. **Layers:** workflow domain service,
  planning application (query handler, DTO).
- **Objective:** build collapsed/expandable drawings of a workflow tree and of a composed task
  with statuses, and return them from `ShowTaskHandler`.
- **Contract:** §7.1 (`draw_workflow`), §7.2 (`draw_task`, `aggregate`, `ShowTask.expand`,
  `ShowTaskHandler`, `TaskDto.pins/instances/mermaid/paths`), §1.2-§1.4 (the caller side),
  D-016.
- **Settlements:** Q-004 (flat tasks keep `pins`, `instances`, `mermaid`, `paths` empty);
  Q-008 (planning application imports only `shared.mermaid_draw`).
- **Inputs:** `mermaid_subroutine`, `composition`; soft: `task_bindings` (`WorkflowPin.instances`
  and `refs()` for `TaskDto.from_task`). **Output:** `drawing`.
- **Requires:** s1, s2. Soft: s5.
- **Writes:**
  - `src/orca_planner/bounded_context/workflow/domain/services/drawing.py` (**new**)
  - `src/orca_planner/bounded_context/planning/application/handlers/queries/task_drawing_handler.py`
    (**new**)
  - `src/orca_planner/bounded_context/planning/application/handlers/queries/show_task_handler.py`
  - `src/orca_planner/bounded_context/planning/application/dtos/task_dto.py`
- **Done when:**
  1. `draw_workflow`, `draw_task`, `aggregate`, `ShowTask(id, expand)` exist with the §7
     signatures, and every new `TaskDto` field has a default (every existing construction
     site still type-checks).
  2. `task_drawing_handler.py` imports `shared.mermaid_draw` and planning DTOs only (no
     `shared.mermaid`, no `yaml`, no workflow module); `uv run lint-imports` keeps every
     contract.
  3. A task with no instances returns the DTO unchanged (`mermaid == ""`, `paths == ()`); ruff
     and `uv run mypy --strict` are clean on the written files once merged with s5.
- **Test designs:** T9a, T9b (workflow drawing), T9c, T9d, T9e (task drawing), T1 and T2a
  (`pins` in `task show`).
- **Why split:** both drawings read only the structure and the s1 primitives; they share no
  file with s3, s4 or s6, so they run in parallel with them. The workflow and planning halves
  stay in one step because they produce one output format (`Drawing`) and must agree on
  group titles and labels (§1.4).

### s8. Plan outputs

- **Bounded context:** `planning`. **Layers:** domain (one line in a domain service),
  application (command handler).
- **Objective:** let plan edges see only global-context outputs, through `Task.exports`,
  and pin every nested workflow version of a plan task.
- **Contract:** §8 (`plan_readiness.py` line 187, `compile_plan_handler.py` changes),
  §10 (`invalid_plan` reuses `"<ref> declares no output 'x'"`), D-004.
- **Settlements:** **Q-003** (an import feeds an inner step definition only through the top workflow's
  `inputs:`; pass-through under Q-A does not change this).
- **Inputs:** `expansion`, `task_bindings`. **Output:** `plan_outputs`.
- **Requires:** s4, s5.
- **Writes:**
  - `src/orca_planner/bounded_context/planning/application/handlers/commands/compile_plan_handler.py`
  - `src/orca_planner/bounded_context/planning/domain/services/plan_readiness.py` (one line)
- **Done when:**
  1. `plan_readiness.py` differs from `main` by the single §8 line (`git diff` shows one
     changed line).
  2. `CompilePlanHandler` builds `WorkflowPin(instances=...)`, calls `compile(...,
     exports=compiled.exported())` and pins every `task.workflow.refs()`.
  3. The existing plan tests pass; ruff, `uv run mypy --strict` and `uv run lint-imports`
     are clean.
- **Test designs:** none of T1-T11 directly (the spec's AC table has no plan case); T12b
  (the existing plan suite runs unchanged).
- **Why split:** it touches only the plan compile handler and one line of readiness, and
  needs the expansion result, not the CLI; it runs in parallel with s3, s6 and s7.

### s9. CLI

- **Bounded context:** interface (`interfaces/cli`). **Layer:** interface (inbound adapter,
  composition root).
- **Objective:** expose `--expand` and `--mermaid`, validate expand paths, carry the new
  fields in JSON responses, and wire the new usage adapters.
- **Contract:** §9.1 (flags, `InvalidUsage` with `valid`, text mode), §9.2 (JSON fields of
  `workflow show`, `task show`, `step brief`), §9.3 (`build_workflows` wiring), §10
  (`invalid_usage`), D-015.
- **Settlements:** Q-004 (no `Pins:` line or diagram for flat tasks). Q-A is visible here only
  as `definition.bindings` in `task show --json`.
- **Inputs:** `workflow_codec`, `expansion`, `store_rules`, `drawing`, `plan_outputs`
  (and transitively `mermaid_subroutine`, `composition`, `task_bindings`). **Output:**
  `sub_workflow_cli`.
- **Requires:** s1, s2, s3, s4, s5, s6, s7, s8.
- **Writes:**
  - `src/orca_planner/interfaces/cli/commands/workflow_commands.py`
  - `src/orca_planner/interfaces/cli/commands/task_commands.py`
  - `src/orca_planner/interfaces/cli/responses/workflow_response.py`
  - `src/orca_planner/interfaces/cli/responses/task_response.py`
  - `src/orca_planner/interfaces/cli/responses/brief_response.py` (added, Problem P5)
  - `src/orca_planner/interfaces/cli/bootstrap.py`
- **Done when:**
  1. `workflow show REF --expand nope` and `task show P --expand nope` exit 2 with
     `invalid_usage` and `valid`; `grep -rn InvalidUsage src/orca_planner/bounded_context`
     finds nothing.
  2. Responses are built from DTOs (`model_validate(dto)` or a `to_<destination>` mapper),
     and `task show --json` carries `pins`, `instances`, `paths`, `mermaid`; `step brief
     --json` carries `instance`.
  3. `uv run lint-imports` keeps every contract ("CLI commands only use the composition
     root"); ruff and `uv run mypy --strict` are clean; the existing suite passes.
- **Test designs:** every T through the CLI; directly T9a-T9e (flags, `invalid_usage`), T2a
  (`pins` JSON), T4a (`inputs` in brief JSON), T10d (`in_use` metadata), T12a.
- **Why split:** every CLI file depends on s3, s4, s6, s7 and s8 at once; splitting it would
  give each CLI child the same five dependencies and shared `bootstrap.py`.

## Write-set check: no two steps that may run at once share a path

Two children may run at once when neither is an ancestor of the other in the DAG (hard edges
only; a soft edge does not order them, so s5/s7 and s6/s7 are listed). Every path was checked
on disk (existing paths exist; the four **new** ones do not) and the sets were intersected by
script: 29 written paths, no path in two steps.

| Pair that may run at once | Paths written by the first | Paths written by the second | Shared |
| --- | --- | --- | --- |
| s1 ∥ s2 | 2 | 3 | none |
| s1 ∥ s4 | 2 | 3 | none |
| s1 ∥ s5 | 2 | 5 | none |
| s1 ∥ s8 | 2 | 2 | none |
| s2 ∥ s5 | 3 | 5 | none |
| s3 ∥ s4 | 1 | 3 | none |
| s3 ∥ s5 | 1 | 5 | none |
| s3 ∥ s6 | 1 | 3 | none |
| s3 ∥ s7 | 1 | 4 | none |
| s3 ∥ s8 | 1 | 2 | none |
| s4 ∥ s6 | 3 | 3 | none |
| s4 ∥ s7 | 3 | 4 | none |
| s5 ∥ s6 | 5 | 3 | none |
| s5 ∥ s7 | 5 | 4 | none |
| s6 ∥ s7 | 3 | 4 | none |
| s6 ∥ s8 | 3 | 2 | none |
| s7 ∥ s8 | 4 | 2 | none |
| any child ∥ `tests` | `src/**` | `tests/**` | none |

Near misses checked by hand:

- `planning/application/dtos/`: s5 writes `step_dto.py` and `brief_dto.py`, s7 writes
  `task_dto.py`. Different files.
- `planning/application/handlers/commands/`: s4 `create_task_handler.py`, s5
  `workflow_handler.py` (planning, singular), s8 `compile_plan_handler.py`. s6 writes
  `workflow/application/handlers/workflow_handlers.py` (workflow context, plural), a
  different file.
- `workflow/domain/services/`: s2 `composition.py`, s7 `drawing.py`; `brief.py` is written by
  nobody (§0 item 7; the brief title is in `WorkflowBriefRenderer`, inside s4's
  `workflow_adapter.py`).
- `planning/infrastructure/outbound/persistence/*` and `pyproject.toml` are written by no
  child (§0 item 6; Problem P1).

## Problems

**P1. `pyproject.toml` is outside `impl`'s `src/**`.** Contract §0 gives s1 the new
import-linter contract (§13), but every child inherits `writes: src/**`. Proposal: s1
verifies the contract without writing `pyproject.toml`, with a scratch config outside the
repo holding `[tool.importlinter]` (`root_package = "orca_planner"`,
`include_external_packages = true`) and only the §13 contract, run as
`uv run lint-imports <scratch>.toml`. The **`integrate`** step definition adds the exact §13 TOML block
to `pyproject.toml` after merging, then runs `uv run lint-imports` and expects 8 contracts
kept. Not s9: s9 is also limited to `src/**`.

**P2. s6 and s7 also need s1.** The §0 summary says "S6 and S7 need S2", but §0 also says the
`decomposition.md` DAG (which has `S1 --> S7`) is unchanged, §7.1 builds
`shared.mermaid_draw.Drawing`, and §6.2's `render_mermaid` calls `mermaid_draw.render`.
Neither step can type-check without `mermaid_draw.py`. Both get `requires: s1`. No width is
lost: s1 runs in the first wave and is small.

**P3. Soft edges s7 -> s6 and s5 -> s7.** s6 calls `drawing.draw_workflow` (§0 calls this
edge soft); s7's `TaskDto.from_task` reads `WorkflowPin.instances` and `refs()` from s5
(§7.2), which the contract does not list. Following §0, both stay soft: the child codes
against the contract signature and merges the sibling's branch if it has finished. Its mypy
check then passes only after that merge, and `integrate` re-runs it. Recommendation: make
both hard (`s6 requires s7`, `s7 requires s5`). Neither step is on the critical path
(s2/s5 -> s4 -> s8 -> s9), so the cost is low, and each child can then prove its own
done-when checks.

**P4. Worktrees "made from `main`" lack the code they require.** Each child gets its own
branch `sub-workflows-impl/<step>` from `main`, but s3 cannot compile without s1 and s2.
Proposal: create the child's branch from `main`, then `git merge` (no rebase, no force) the
branch of each `requires` sibling, and of each soft sibling that has finished, before coding.
`integrate` merges all nine branches plus `tests`. The write sets are disjoint, so these
merges cannot conflict on content.

**P5. `responses/brief_response.py` is missing from s9's write set.** §9.2 says the brief
response gains `instance`, but `BriefResponse` is a pydantic model with the default
`extra="ignore"`, so `instance` from `BriefDto` is dropped unless the field is added there.
It is added to s9's writes. s9 runs last, so this adds no conflict. Record it in
`impl/contract-amendments.md` (see P7).

**P6. The `docs` step cannot write everything S10 needs.** The workflow's `docs` step has
`writes: docs/**, README.md`, but S10 also writes:
- `examples/**` (a new `examples/jira-workflow/` using `feature-tdd`; `examples/feature-tdd/`
  must stay unchanged);
- the CLI guide. The request names `src/orca_planner/interfaces/cli/guides/orca-planner.md`,
  which **does not exist**. The guide is `skill_guides/orca-planner.md` (repo root), with
  `skill_guides/orca-planner/references/*.md` (`tasks.md`, `diagrams.md`, `store.md`).

Proposal: extend `docs` to `writes: docs/**, README.md, examples/**, skill_guides/**`. It
runs after `approve`, so it overlaps no child.

**P7. Contract amendments live under `docs/`.** The working rules say to record an amendment in
`docs/design/sub-workflows/impl/contract-amendments.md`, but children write only `src/**`.
Proposal: a child that finds a gap stops and reports it to the coordinator, who records the
amendment (or the workflow's `contract` step definition owns the file). P5 is the first entry.
