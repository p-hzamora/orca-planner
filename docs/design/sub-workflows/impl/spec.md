# Implementation specification: sub-workflows

Request: `impl/request.md`. Acceptance criteria: `impl/acceptance.md` (AC1-AC14, verbatim).
Design: `docs/design/sub-workflows/` at 5982f39. Precedence when files disagree:
`settlements.md` > `contract.md` > `test-designs.md` > `spec.md` > `decomposition.md`.
This file does not redesign; it frames the design in DDD terms and fixes the verification.

Quoted text ("...") is the user's wording, from `spec.md` behaviour 1-11 or the request.
"§" refers to a `contract.md` section.

## 1. Ubiquitous language (and terms that mean two things)

| Term | Meaning here | Clash to watch |
| --- | --- | --- |
| sub-workflow node | a workflow node with `uses: workflow:ID@V`, kind `workflow`, drawn `[[Label]]` | not a step definition; never becomes a task step |
| instance | one use of a workflow in the tree (`Instance`), addressed by its **path** | a workflow *version* (`inner@1`) can have several instances (`a`, `b`) |
| path | dotted instance path: `""` top, `build`, `build.review` | a filesystem path (`shared/paths.py`) |
| flat ID | `path.key` of a step or gate (`build.spec`); top-level IDs unchanged | Mermaid ID (`build__spec`, §1.3) is a drawing ID, not a step ID |
| inputs / outputs (step definition) | artifacts a `Step definition` reads / delivers | **workflow** `inputs`/`outputs` are the interface of a whole workflow to its enclosing context; **node** `outputs:` is a rename map `{INNER: OUTER}` |
| context | names visible to an instance: its own nodes' outputs plus published child outputs; the top is the "global context" | **bounded context** (`workflow`, `planning`) is a DDD module boundary; never shorten either to "context" in code comments |
| publish / export | a child's declared `outputs` reaching its parent; `Task.exports` = global-context names | "export" also means `workflow export` (bundle to file) |
| node / step / gate | node: a key in a `Workflow` diagram (workflow BC); step / gate: a flat task item (planning BC) | a workflow node is expanded away; a gate is a decision/approval node after expansion |
| binding | input name -> (producer step ID, producer's own output name) | two separate `Binding` dataclasses exist, one per BC (§2.2, §4.1); the adapter converts |
| pin | `WorkflowPin` on a task, and the pin registry entry `task:ID` | `pinned_by` now also lists `workflow:ID@V` file references (§6.1) |
| params | `WorkflowParam` of a workflow; `with:` values on a node | `params.X` in `with:` is a forward of the *enclosing* workflow's param, not a literal |
| composed | a workflow tree with at least one workflow node | "flat task" = a task from a non-composed workflow (byte-identical to today) |
| verify step | composed tasks: step definition id `verify` **or** profile `verify`; flat tasks: step definition id `verify` (Q-002) | profile vs step definition id |

## 2. Requirements

Format: wording, then **BC** (bounded context), **Layer**, **Model** (aggregates, entities,
value objects, domain services, handlers, adapters touched), **Contract**.

**R1. Node form.** "A workflow node may use a whole workflow, `uses: workflow:ID@V`." "The
diagram draws the node with the Mermaid subroutine shape `id[[Label]]` ... A node drawn
`[[...]]` must use `workflow:...`, and a `workflow:` node must be drawn `[[...]]`. Allowed
fields: `uses`, `with`, `outputs`. `resolve`, `by`, `when` and `max_loops` are refused on a
workflow node. The version must be pinned (`@V`), like a step definition."
- BC `shared` (parsing) + `workflow`. Layer: shared kernel; domain; infrastructure (codec).
- Model: `parse_flowchart(..., workflows=True)` in `shared/mermaid.py`; `WorkflowNode` (entity
  part of the `Workflow` aggregate) gains `NodeKind` `"workflow"`, `outputs`, `reference`;
  `StepRef` (VO) reused as the target ref; `parse_uses`, `WORKFLOW_PREFIX` in `step definition.py`;
  `YamlWorkflowCodec` (`yaml_workflows.py`). Contract §1.1, §2.1, §3.

**R2. Interface.** "A workflow may declare two new optional top-level lists: `inputs: [NAME,
...]` ... `outputs: [NAME, ...]` ... Each must be produced by exactly one inner node ... A
workflow without these lists behaves exactly as today and publishes nothing."
- BC `workflow`. Layer: domain (+ codec in infrastructure).
- Model: `Workflow` aggregate root fields `inputs`, `outputs`; `Workflow.problems`;
  `composition.check_tree` rule 1. Contract §2.1, §2.3, §3.
- Settlement Q-A: an intermediate workflow need not list a pass-through name (see R3).

**R3. Contexts.** "A step definition's input resolves from its own context, then each enclosing
context, then the global one. An input that no context provides is refused at validate time
with the node path and the input name. A name declared only in the innermost `inputs:`
passes through intermediate levels that do not declare it (Q-A)." "Nearest wins: an inner
output shadows an outer one with the same name." "Two producers of the same name in one
context (a step definition and a sub-workflow, or two sub-workflow nodes) are refused, naming the
output and both nodes."
- BC `workflow`. Layer: domain (pure domain service).
- Model: `composition.py`: `Instance` (VO tree), `Binding` (VO), `resolve_input`,
  `check_tree` rules 2-4. Contract §2.2-§2.4 **with §2.4 step definition 3 replaced by Q-A**: not found,
  the instance is nested, and `name` is in the `inputs:` of the instance or of any nested
  instance resolving it -> repeat step definition 1 in the parent from the using node, continue
  outward. Validation of an intermediate workflow treats pass-through names as open. D-007
  is superseded. Plan imports still need the **top** workflow's `inputs:` (Q-003).

**R4. Published outputs.** "Only a sub-workflow's declared `outputs` reach the enclosing
context. An outer step definition that needs an undeclared inner output is refused at validate time."
"The using node may rename published outputs: `outputs: {INNER: OUTER}` ... Renaming a name
the sub-workflow does not publish is refused."
- BC `workflow`. Layer: domain. Model: `WorkflowNode.outputs`, `Workflow.problems`
  (rename checks), `composition.check_tree` rule 3. Contract §2.1, §2.3, §12.

**R5. Parameters.** "`with:` sets inner params; `params.X` forwards the outer param; an
unknown param or a value of the wrong type is refused." "Unset params take the inner
default; an unset param without default is refused."
- BC `workflow` (validation, instance params) + `planning` (resolution at compile).
- Layer: domain (`Workflow.problems`, `composition.expand` instance params, `FlatNode.params`);
  infrastructure (`WorkflowCatalog.compile` evaluates inner `Resolve.choose` with them).
- Model: `WorkflowParam` (VO), `Resolve` (VO). Contract §2.1, §2.3 rule 5, §2.5, §5.2; Q-007.

**R6. Expansion (`plan create`).** "`plan create` expands a sub-workflow node into its inner
steps and gates, with IDs prefixed by the node path (`build.specify`; nested:
`build.review.check`)." "Edges into a sub-workflow node lead to its entry nodes (no inner
predecessor); edges out of it leave from its exit nodes (no inner successor). Parallelism
inside is unchanged." "Each step definition step gets **bindings** ... computed once ... and stored in
the step definition."
- BC `workflow` (expansion) -> `planning` (adapter, handler, aggregate). Expansion happens
  once, in `WorkflowCatalog.compile`; the task stays flat.
- Layer: domain service `composition.expand` -> `Expansion`, `FlatNode`; infrastructure
  `WorkflowCatalog.compile` (`workflow_adapter.py`) maps to `CompiledWorkflowDto`,
  `DefinitionDto`, `GateSpecDto`, `BindingDto` (port `i_workflows.py`); application
  `CreateTaskHandler` builds `WorkflowPin(instances=...)`, calls `Task.compile(...,
  exports=...)`, pins every `pin.refs()`.
- Model (planning): `Task` aggregate root (`exports`, `compile`, `seal` `bad_bindings`
  invariant, D-019), `StepDefinition` (VO) `bindings`, `Binding` (VO), `WorkflowPin` (VO)
  `instances`. Contract §2.5, §4.1, §4.2, §4.3, §5.1-§5.3.

**R7. Briefs read bindings.** "The brief reads inputs through the bindings; a step without
bindings (every existing task, harness steps) keeps today's nearest-upstream lookup." "A
step inside a sub-workflow shows its path and the workflow it came from in the title:
`build.specify (specify@1, in feature-tdd@2)`."
- BC `planning`. Layer: domain (`Task.artifacts`, `importers`, `_missing_inputs`,
  `instance_of`); application (`BriefDto.instance`, `DecisionBriefDto.instance`);
  infrastructure (`WorkflowBriefRenderer` title). Contract §4.2, §4.3, §5.2.

**R8. Gates.** "Inner approvals and decisions are task gates named by node path. Under
`--no-hitl`, an inner decision without a `resolve` rule or `by: agent` refuses `task
create`, and `workflow show` lists it in `needs_human` by node path."
- BC `workflow` (`composition.unresolved_decisions`, `WorkflowService.entry`) + `planning`
  (`Gate` entity under prefixed IDs; `Task.seal` raises existing `WorkflowGate`
  `{"decisions": [...]}`). Layer: domain + application. Contract §2.2, §6.2, §10, §12.

**R9. Loops.** "An outer loop back to a node before a sub-workflow reopens every inner node
that already ran; an inner loop stays inside its sub-workflow."
- BC `workflow` (loop targets mapped to entries / inner flat IDs in `expand`) + `planning`
  (`Task._reopen` unchanged; `Step.generation` starts at 1, Q-001). Layer: domain.
  Contract §2.5, §12.

**R10. Drawing (zoom-in).** "`workflow show` and `task show` draw sub-workflows collapsed;
`--expand NODE` and `--expand all` draw them as subgraphs; `task show` shows inner step
statuses." "An unknown path is refused with `invalid_usage`, listing the valid paths."
- BC `shared` (`mermaid_draw.py`: `Drawing`, `DrawNode`, `DrawGroup`, `DrawEdge`, `render`,
  `group_paths`, `normalize_expand`, `mermaid_ids`) + `workflow` (domain service
  `drawing.draw_workflow`; application `render_mermaid`, `WorkflowEntryDto.paths`) +
  `planning` (application `task_drawing_handler.draw_task`, `aggregate`; `ShowTask`,
  `ShowTaskHandler`; `TaskDto.pins/instances/mermaid/paths`) + `interfaces` (CLI flags,
  `InvalidUsage` raised only in `interfaces/cli/commands/*`, D-015).
- Flat tasks: `mermaid`, `pins`, `instances`, `paths` empty (Q-004). Contract §1.2-§1.4, §7,
  §9.1, §9.2.

**R11. Versions and the store.** "`workflow validate` accepts a node `uses: workflow:ID@V`
and refuses an unknown workflow or version with `invalid_workflow`, naming the node." "A
cycle of workflows (A uses B uses A) is refused, naming every workflow in the cycle."
"`promote` refuses a workflow that uses a `draft` sub-workflow. `export` bundles every
sub-workflow and every step definition it pins. `delete` of a sub-workflow version a workflow or task
pins is refused with `in_use`."
- BC `workflow` (+ `planning` for run records). Layer: domain (`composition.build_tree`
  cycle rule by ID, any version, Q-006); application (`WorkflowService.check`,
  `workflow_lookup`, `tree`, `promote`, `export`, `import_bundle`, `delete`, `edit`);
  infrastructure (`WorkflowReferenceUsage`, `WorkflowUsage` in `yaml_steps.py`; port
  `IWorkflowUsage` unchanged); interface (`bootstrap.build_workflows` wiring).
- Run records: `WorkflowHandler` records one `RunDto` per distinct version
  (`Task.finished_in`, `verified_in`, `failed_attempts_in`, `scope`); `verified_in` per Q-002.
- `delete --force` overrides task pins but never a workflow-file reference (Q-005).
  Contract §2.2, §4.4, §4.5, §6.1-§6.3, §9.3, §10.

**R12. Plans.** "A plan edge may only name outputs in the task's global context (top
level outputs and published ones). Inner private outputs are refused as 'not declared'."
- BC `planning`. Layer: domain (`Task.producers`, `exported_name`; `plan_readiness.py`
  one line; `Plan` unchanged); application (`CompilePlanHandler`). Contract §8.

**R13. Nothing changes for existing data.** "Existing workflows and tasks behave exactly as
before: a task record written before this change (no `bindings`) loads and its briefs
resolve inputs as today."
- BC `planning` + `workflow`. Layer: domain (all new fields default: `StepDefinition.bindings
  = None`, `Task.exports = None`, `WorkflowPin.instances = {}`); infrastructure (file and
  SQLite adapters unchanged, `TypeAdapter(Task)`). Contract §11, §2.5 ("flat workflow
  produces exactly today's task, byte for byte").

## 3. Constraints

- **DDD dependency rule.** Dependencies point inward. `composition.py` and `drawing.py` are
  pure domain services: no I/O, no yaml, no framework, no `planning` import. Application
  imports only its domain and its own ports. Handlers are the inbound ports;
  `application/ports` holds outbound contracts only. Responses are built from DTOs, never
  entities; mappers are named `to_<destination>`.
- **Cross-context.** Planning never imports the workflow domain except
  `workflow_adapter.py` (planning infrastructure, ACL) importing
  `workflow.domain.services.composition` (§13). `Binding` is duplicated per BC, not shared.
- **import-linter.** The seven existing contracts in `pyproject.toml` pass, plus the new
  "Drawing primitives are independent of yaml and the diagram parser" (§13). `lint-imports`.
- **No new exception classes.** Only `InvalidWorkflow`, `UnknownWorkflow`,
  `PromotionRefused`, `ItemInUse`, `WorkflowGate`, `InvalidPlan` (`exceptions/`) and
  `InvalidUsage` (`interfaces/cli/errors.py`), with metadata exactly as §10.
- **Old task records load** unchanged on both storage backends (file `task.json`, SQLite
  `tasks.document`); no schema or table change (§11).
- **Both storage backends** run every test via the existing autouse fixture.
- **Mermaid syntax** only in `shared/mermaid.py` (parsing) and `shared/mermaid_draw.py`
  (drawing, yaml-free) (D-014, Q-008). `[[...]]` refused in harness and plan parsers.
- **Write sets** come from `contract.md` §0, not `decomposition.md` (S-0). Persistence
  adapters, `brief.py`, harness and plan parsers are not edited.
- **Process.** Test-first with `feature-tdd@3` under `--no-hitl`; tests step never reads
  implementation files; implementation steps never edit tests; a contract gap is recorded in
  `impl/contract-amendments.md` before coding around it. A `python-suite:ddd-reviewer`
  design-review round on the contract runs before any code, findings recorded. Each
  source-changing step gets its own worktree `sub-workflows-impl/<step>` from `main`.
- No new runtime dependency; Python 3.14, `mypy --strict`, ruff.
- Prior knowledge (noesis): "orca-planner features are implemented with feature-tdd@3 and
  the DDD hexagonal skill" - consistent with the process above.

## 4. Out of scope

- Choosing a sub-workflow at run time (a decision that picks a workflow).
- Sub-workflows in hand-written harness diagrams (`diagram compile`, `step put`).
- A different `hitl` per sub-workflow: the task's setting applies to every level.
- A graphical or HTML zoom viewer; only the CLI `--expand` flags.
- Unpinned sub-workflow references (`workflow:ID` without `@V`).
- A depth limit; cycles are refused, depth is otherwise free.
- Drawings for flat tasks (`task show` unchanged without sub-workflows, Q-004).
- Plans: running many tasks side by side is a different feature and stays as is; the
  plans file format does not change.
- The `library` context; any change to existing step definition or workflow YAML in the stores.
- An escape for a literal str value starting `params.` (Q-007).

## 5. Verification of each acceptance criterion

All tests: `tests/test_sub_workflows.py`, one shared fixture, CLI through
`orca_planner.interfaces.cli.app.run --json`, both backends, run with `uv run pytest`.
T1-T11 are `new` (fail before the change); T12 is `guard` (passes today).

| AC | Requirement | Verified by |
| --- | --- | --- |
| AC1 | R1, R11 | T3: `workflow validate` passes with `workflow:inner@1`; `workflow:nope@1` and `workflow:inner@9` exit 1 with `invalid_workflow`, error `node` = the using node |
| AC2 | R11 | T3: a@1 uses b@1 uses a@1 refused; message contains `a@1 -> b@1 -> a@1` |
| AC3 | R6 | T1 (`build.spec` ... in `task show` step IDs), T2 (`wrap.review.*`, `pins` `["deep@1","mid@1","inner@1"]`) |
| AC4 | R6 | T1: inner entry `requires` the outer predecessor; outer successor requires every exit (`ok`, `side`); `mk` and `side` ready together |
| AC5 | R3, R7 | T4 (outer producer bound in brief; inner shadows outer; unprovided input refused with node path + name); T2 Q-A case (`mid@1` without `inputs:` validates; `wrap.review.spec` binds `ticket` to `start`) |
| AC6 | R4 | T5: outer step definition needing an unpublished inner output refused at `workflow validate` |
| AC7 | R4, R3 | T6: same sub-workflow twice refused naming the output; validates with `outputs: {y: y_a}` / `{y: y_b}`; unknown rename refused |
| AC8 | R5 | T7: `with: {flag: params.flag}` forwards; unknown param, unknown `params.y`, `flag: maybe`, type mismatch refused |
| AC9 | R8 | T8: `decision resolve P build.ok approved --yes` resolves the inner gate; inner open decision under `--no-hitl` refuses `plan create` (`workflow_gate`, `decisions`); `workflow show outer-open@1` `needs_human == ["build.choose"]` |
| AC10 | R10 | T9: collapsed contains `[[`; `--expand build` contains `subgraph build`; `--expand all` opens nested; `task show --expand build` labels carry statuses, collapsed `1/5 completed`; unknown path exit 2 `invalid_usage` with `valid` |
| AC11 | R11 | T10: promote with draft inner -> `promotion_refused` `drafts`; export bundle lists inner workflows and their step definitions; delete of used inner -> `in_use` with `workflow:outer@1`; `inner@1` promotable after a run where profile-verify `check` completed (Q-002) |
| AC12 | R9 | T11: outer loop reopens inner completed steps at generation 2, untouched stay 1 (Q-001); inner loop reopens only inner nodes |
| AC13 | R13 | T12 (old task JSON without `bindings`/`exports`/`instances` loads and briefs as before, both backends) + the existing suite unchanged |
| AC14 | constraints | commands: `uv run pytest` (both backends via the autouse fixture), `uv run ruff format --check`, `uv run ruff check`, `uv run mypy --strict` (project config), `uv run lint-imports` (8 contracts) |
