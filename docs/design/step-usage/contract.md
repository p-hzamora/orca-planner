# Contract: step definition usage across projects (sealed; by python-suite:ddd-architect)

## §0 Write sets
- tests: `tests/test_step_usage.py` only.
- impl: `src/orca_planner/bounded_context/workflow/infrastructure/outbound/yaml_steps.py`,
  `src/orca_planner/interfaces/cli/bootstrap.py`. `yaml_workflows.py` does not change (D-3).
  Update every `WorkflowStepUsage(` call site.

## §1 Signatures (all in yaml_steps.py; Layer and YamlVersionedStore unchanged)
```python
class ProjectRegistry:
    """<user_root>/projects/<tag>: one file per project that saved a workflow."""

    def __init__(self, user_root: Path, project_root: Path) -> None: ...
    def register(self) -> None: ...  # idempotent, best-effort (§3)
    def others(self) -> tuple[Path, ...]: ...  # registered roots, minus current and user root


class RegisteringStore[T: _Item]:
    """Decorator over YamlVersionedStore[T]: the 7 IVersionedStore methods, delegating;
    save() delegates first, then registry.register() when layer == project_layer."""

    def __init__(
        self,
        inner: YamlVersionedStore[T],
        registry: ProjectRegistry,
        project_layer: str = "project",
    ) -> None: ...


class WorkflowStepUsage:
    def __init__(self, project: Path, user: Path) -> None: ...  # replaces roots: list[Path]
    def pinned_by(self, step_id: str, version: int) -> tuple[str, ...]: ...
```
Bootstrap: `build_workflows` wraps `workflow_store(layers)` in
`RegisteringStore(..., ProjectRegistry(user, project))`; `build_steps` uses
`WorkflowStepUsage(project, user)`. Ports unchanged.

## §2 Data shapes
- Registry file `<user>/projects/<tag>`, `tag = sha1(str(project.resolve()).encode()).hexdigest()[:8]`,
  content `str(project.resolve()) + "\n"`; no-op if identical, else mkstemp + os.replace.
- Labels: `workflow:W@V` (current project, user store); `workflow:W@V (<registered path>)`
  (other project).
- `pinned_by` order: current project, user store, other projects sorted by path; files
  `sorted(rglob("*.yaml"))` within each.

## §3 Errors
`register` swallows OSError. `others` skips missing dir, unreadable/blank files, non-directory
paths. The scan guards listing and reading with OSError/UnicodeError. No new error codes.

## §4 Edge cases
Current project excluded from `others()` (resolved compare). Project root == user root:
`register` no-op, roots deduped. Symlinks resolved. `ORCA_PLANNER_HOME` unset: user root from
`store_layers()`. Saving to the user layer does not register. Step definition store never registers.

## §5 Decisions
- D-1 registry is one file per project in the user store (no lock, PinRegistry style).
- D-2 usage read from real files every call, never cached.
- D-3 save hook is a `RegisteringStore` decorator composed in bootstrap, not a change to
  `YamlVersionedStore` or `workflow_store`. Verified: WorkflowService only calls the 7
  protocol methods (layers, writable, ids, versions, load, save, delete).
- D-4 tag = sha1 of resolved path, 8 hex (same as `_LayeredRecords`).
- D-5 registration after save, best-effort: a read-only user store silently gives no
  cross-project protection; failing after the workflow is on disk would mislead.
- D-6 `WorkflowStepUsage(project, user)` replaces the roots list (fixed scan order).
- D-7 no pruning; stale entries cost one `is_dir` check.
