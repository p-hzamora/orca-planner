# Contract amendments found during implementation

Each entry: step that found it, what changed against impl/contract.md, who must follow it.

- **AM-1 (s2), `check_tree(tree, flows=None, step definitions=None)`.** Rule 0 re-runs each nested
  workflow's own `problems()` and needs the real lookups; with the defaults rule 0 is
  skipped. `compose(workflow, flows, step definitions)` passes them. Callers use `compose`.
- **AM-2 (s2), `Workflow.problems(lookup, flows=None, *, check_inputs=True)`.** Nested
  workflows are checked with `check_inputs=False` (composition owns missing inputs); also
  skipped when `has_workflows()`.
- **AM-3 (s2), who reports what.** `compose` reports cycles, nested and tree problems.
  Top-level node-local problems (unknown or unpinned workflow, param rules) come from
  `Workflow.problems(lookup, flows)`. **s6 `WorkflowService.check` and s4
  `WorkflowCatalog.compile` must call both** and report the union.
- **AM-4 (s2), gate bindings.** `FlatNode.bindings` is `None` for gates and for every node of
  a flat tree; steps of a composed tree get a mapping. s4 reads bindings for steps only.
- **AM-5 (s2 to s6).** `WorkflowNode.kind` now includes `"workflow"`; `WorkflowNodeDto.kind`
  (s6, `workflow_dto.py`) must add it (mypy error at `workflow_handlers.py:140` until then).
- **AM-6 (s5 to s4).** `CompiledWorkflowDto.to_exports()` lives in `i_workflows.py` (s4).
  `BindingDto.to_binding()` is in `step_dto.py` (s5). `CompileHarness.apply` passes no
  exports (harness tasks are flat).
- **AM-7 (s7 to s6).** `draw_workflow` draws an unresolvable workflow node (or every workflow
  node when `tree` is None) as a childless `DrawGroup`, so `mermaid_draw.group_paths` lists
  it. `WorkflowEntryDto.paths` must come from `composition.paths(tree)` (A-14), not from the
  drawing, so unresolved nodes stay out of `--expand` paths.
- **AM-8 (s6 to s9).** `bootstrap.build_workflows()` must pass
  `usage=WorkflowUsageAdapter(PinRegistry(layers), WorkflowReferenceUsageAdapter(layers[0].root, layers[1].root))`;
  until then delete, edit and promote cannot see workflow-to-workflow references.
  `render_mermaid` ignores unknown `--expand` paths: the CLI raises `invalid_usage` with
  `{"valid": [...]}` from `entry.paths` (and `TaskDto.paths`). `WorkflowUsageAdapter` takes a
  structural `_PinLog` protocol (import cycle `yaml_workflows` -> `yaml_steps`).
