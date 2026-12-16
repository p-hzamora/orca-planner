# Implementation contract: sub-workflows

This document amends `docs/design/sub-workflows/contract.md`. The two together are the contract. Precedence: `settlements.md` > this file > `contract.md` > `test-designs.md` > `spec.md` > `decomposition.md`. Paths are relative to `src/orca_planner/` unless they start with `docs/`, `tests/` or `pyproject.toml`. "§" means a `contract.md` section.

I read `contract.md`, `settlements.md`, `impl/spec.md`, `impl/test-designs.md`, `impl/decomposition.md`, and the real code. The code covered `workflow.py`, `step definition.py`, `task.py`, `step.py`, `transitions.py`, `task_dto.py`, `brief_dto.py`, `workflow_adapter.py`, `workflow_handlers.py`, the CLI responses and the import-linter block of `pyproject.toml`. Nothing is implemented here.

## 0. Final write sets

| Child | Writes | Requires |
| --- | --- | --- |
| s1 | `shared/mermaid.py`; new `shared/mermaid_draw.py` | none |
| s2 | `bounded_context/workflow/domain/entities/workflow.py`; `.../entities/step.py` (`WORKFLOW_PREFIX`, `parse_uses` only); new `.../domain/services/composition.py` | none |
| s5 | `bounded_context/planning/domain/entities/step.py`; `.../entities/task.py`; `.../application/dtos/step_dto.py`; `.../application/dtos/brief_dto.py`; `.../application/handlers/commands/workflow_handler.py` | none |
| s3 | `bounded_context/workflow/infrastructure/outbound/yaml_workflows.py` | s1, s2 |
| s4 | `bounded_context/planning/infrastructure/outbound/workflow/workflow_adapter.py`; `.../application/ports/i_workflows.py`; `.../application/handlers/commands/create_task_handler.py` | s2, s5 |
| s7 | new `bounded_context/workflow/domain/services/drawing.py`; new package `bounded_context/planning/application/projections/` (`__init__.py` and `task_drawing.py`, replacing §7.2's `handlers/queries/task_drawing_handler.py`, A-17); `.../application/handlers/queries/show_task_handler.py`; `.../application/dtos/task_dto.py` | s1, s2, s5 |
| s6 | `bounded_context/workflow/application/handlers/workflow_handlers.py`; `.../application/dtos/workflow_dto.py`; `bounded_context/workflow/infrastructure/outbound/yaml_steps.py` (new usage classes only) | s1, s2, s7 |
| s8 | `bounded_context/planning/application/handlers/commands/compile_plan_handler.py`; `bounded_context/planning/domain/services/plan_readiness.py` (one line) | s4, s5 |
| s9 | `interfaces/cli/commands/workflow_commands.py`; `.../commands/task_commands.py`; `.../responses/workflow_response.py`; `.../responses/task_response.py`; `.../responses/brief_response.py` (P5); `interfaces/cli/bootstrap.py` | s1 to s8 |
| integrate | `pyproject.toml` (the §13 import-linter contract plus the two contracts in P1) | all |

- **P1.** `pyproject.toml` is written only by `integrate`. s1 proves the §13 contract with a scratch TOML outside the repo (`[tool.importlinter]` with `root_package = "orca_planner"` and `include_external_packages = true`, plus only the §13 contract), run as `uv run lint-imports <scratch>.toml`. `integrate` appends the §13 contract and the two contracts below (R-5). After the merge, `uv run lint-imports` must keep **10 contracts** (7 existing, the §13 drawing contract, and these two).

```toml
[[tool.importlinter.contracts]]
name = "Planning domain and application do not import the workflow context"
type = "forbidden"
source_modules = [
    "orca_planner.bounded_context.planning.domain",
    "orca_planner.bounded_context.planning.application",
]
forbidden_modules = ["orca_planner.bounded_context.workflow"]

[[tool.importlinter.contracts]]
name = "Only the planning workflow adapter imports workflow domain services"
type = "forbidden"
source_modules = ["orca_planner.bounded_context.planning"]
forbidden_modules = ["orca_planner.bounded_context.workflow.domain.services"]
allow_indirect_imports = true
ignore_imports = [
    "orca_planner.bounded_context.planning.infrastructure.outbound.workflow.workflow_adapter -> orca_planner.bounded_context.workflow.domain.services.**",
]
```

  - Verified on main (5982f39) with a scratch TOML holding the 7 existing contracts plus these two: `Contracts: 9 kept, 0 broken`, the second with 1 ignored import (`workflow_adapter -> workflow.domain.services.brief`). The §13 contract could not be run then, because `shared/mermaid_draw.py` does not exist before s1.
  - `allow_indirect_imports = true` is required on the second contract. Without it the contract breaks on main through the legitimate chain `workflow_adapter -> workflow.application.handlers.workflow_handlers -> step_handlers -> workflow.domain.services.brief`: the workflow application may use its own domain services, and the contract fences only direct imports from planning. The first contract needs no narrowing: planning domain and application import nothing from the workflow context today.
- **P2.** s6 and s7 require s1, because `render_mermaid` and `drawing.py` import `shared.mermaid_draw`.
- **P3.** Both soft edges become hard:
  - s6 requires s7, because `render_mermaid` imports `drawing.draw_workflow`.
  - s7 requires s5, because `TaskDto.from_task` calls `WorkflowPin.refs()` and reads `.instances`.
  - Each child can then pass its own mypy done-when.
  - Neither edge is on the critical path, which stays s2 or s5, then s4, then s8, then s9.
- **s4 does not require s6.** A-16 makes the adapter build its lookups from the existing public `WorkflowService.resolve` and `step definitions.resolve`, and call `composition.compose` (s2) directly. `WorkflowService` exposes no lookup or tree to the ACL (A-14), so s4 waits on nothing in s6, and the chain s5, s7, s6, s4, s8, s9 is avoided.
- **Write-set disjointness.** Only `handlers/queries/task_drawing_handler.py` became `projections/task_drawing.py`. No path is in two children. `persistence/*`, `brief.py` and `pyproject.toml` are written by no child.
- **Waves.**
  - Wave 1: s1, s2, s5.
  - Wave 2: s3, s4 and s7.
  - Wave 3: s6 and s8.
  - Last: s9.

## 1. Amendments to contract.md

Each amendment gives: section, old, new (exact), layer, bounded context (BC), reason.

### A-1. §2.4 resolution algorithm: Q-A pass-through (replaces §2.4 step definition 3 and D-007)

- **Section / old:** §2.4. `resolve_input(instance, key, name)` took no tree, and step definition 3 allowed a hop only when the name was declared at each level.
- **BC / layer:** `workflow`, domain service `composition.py`.
- **New, exact signature and algorithm:**

```python
class Unbound(StrEnum):
    REQUEST = "request"
    OPEN = "open"
    MISSING = "missing"


type Resolution = Binding | Unbound


def resolve_input(tree: Instance, path: str, key: str, name: str) -> Resolution:
    """`path` is the instance that owns step definition node `key`. `tree` is the root."""
    start = tree.at(path)
    declared = name in start.workflow.inputs  # only the instance owning the step definition decides
    here, origin = start, key
    while True:
        hit = _nearest_producer(here, origin, name)  # step definition 1
        if hit is not None:
            return hit
        if name == "request":  # step definition 2
            return Unbound.REQUEST
        if here.parent is None:  # step definition 4 (top only)
            return Unbound.OPEN if name in here.workflow.inputs else Unbound.MISSING
        if not declared:  # step definition 3 gate
            return Unbound.MISSING
        assert here.using is not None
        origin, here = here.using.key, tree.at(here.parent)  # hop outward, from the using node
```

- Callers match the result with `match` (`case Binding():`, `case Unbound.MISSING:`, ...), never by comparing text (R-8).
- **Step definition 1, `_nearest_producer(instance, key, name) -> Binding | None`:**
  - Breadth-first over `instance.workflow.predecessors`, nearest first, never the node itself. This is the same order as today's `Task.artifacts`.
  - Within a level the order is the `predecessors` order, and the first hit wins.
  - A step definition node in `instance.step definitions` whose `step definition.outputs` contain `name` gives `Binding(flat_id(instance.path, node_key), name)`.
  - A workflow node with a resolved child gives `published(child, n)` for the child's declared output `n` whose outer name `using.outputs.get(n, n)` equals `name`.
  - `published(child, n)` is the first producer of `n` in the child's whole context, in node order: a step definition node's outputs, or a grandchild's `published`. It is recursive.
- **Reading of Q-A:** "declared in the instance or any nested instance resolving it" reduces to "the instance that owns the step definition declares the name". To reach any outer level, the starting instance must have reached it, so the clause is always true after the first hop. The hop is then unconditional through every enclosing level.
  - Intermediate workflows need no declaration.
  - A name the starting instance does not declare stays `Unbound.MISSING` (spec behaviour 2).
  - A top-level step definition (`path == ""`) keeps today's rule: `Unbound.OPEN` only if the name is in the top `inputs`.
- **Step definition 2:** `request` returns `Unbound.REQUEST` right after the first failed step definition 1, with no outward search, as in §2.4. A plan-level `request` is never rebound to an outer producer.
- **Reason:** the §2.4 text could not be implemented. The old signature gave no way to reach `instance.parent`, which was only a path string.

### A-2. §2.3 rule 4 and the pass-through validation rule (Q-A)

- **Section / old:** §2.3 rule 4. Unresolved inputs gave two messages by instance, and intermediate workflows were not covered.
- **BC / layer:** `workflow`, domain service `composition.py`.
- **New rule 4.** For each step definition node of each instance in `tree.walk()`, with `path = instance.path`, run `resolve_input(tree, path, key, name)` for every input of its step definition. Collect all `Unbound.MISSING` names per node, in the step definition's input order.
  - Node = flat ID: `key` at the top, otherwise `path.key`.
  - If `path == ""`, the message is `needs inputs ['x'] that no earlier node produces` (existing wording, tolerated by compile for plan imports).
  - Otherwise the message is `needs inputs ['ticket'] that no enclosing context provides`. This holds even when the failure surfaced at the top after passing through intermediates.
  - `Unbound.OPEN` and `Unbound.REQUEST` give no error.
- **Pass-through validation.** There is no separate rule for intermediate workflows. A name passes outward from the declaring instance through every level automatically (A-1). Validating `deep@1` therefore validates the intermediate `mid@1` with no `inputs:` on `mid`.
  - Standalone validation of `mid@1` treats `mid` as the top. `ticket` is declared by `inner` but not by `mid` and nothing in `mid` produces it, so it is `Unbound.MISSING` and `workflow validate mid@1` is refused. Decided by the user (Q-I-001, `settlements.md`); see the T2b change in section 1.1.
- **New rule 0 (nested node-local problems).**
  - `check_tree` also runs `instance.workflow.problems(lookup, flows)` for every nested instance and re-reports each problem.
  - The `missing_inputs` check is skipped for these, because composition owns it.
  - The node becomes `child_path(node_key)`. A workflow-level problem (node `None`) gets the instance path as its node.
  - Without this, a nested workflow with an unknown step definition would crash `expand`.
- **Single composition entry (R-6).** Rules 0 to 5 run inside one pure function in `composition.py`, used by both `WorkflowService.check` (A-14) and `WorkflowCatalog.compile` (A-16):

```python
@dataclass(frozen=True, slots=True)
class Composition:
    tree: Instance
    problems: tuple[Problem, ...]          # Problem from entities/workflow.py: (node | None, message)

def compose(
    workflow: Workflow,
    flows: Callable[[StepRef], Workflow | None],
    step definitions: Callable[[StepRef], Step definition | None],
) -> Composition:
    """build_tree, then check_tree: the one way to compose and validate a workflow."""
```

  - `build_tree` and `check_tree` stay module functions but are called from outside `composition.py` only through `compose`. `expand(tree, values)` still takes `Composition.tree`.
  - Both callers therefore build the same tree and refuse with the same messages.
- **Reason:** removes the open conflict between settlement Q-A and AC5 (resolved by the user, Q-I-001), and defines the exact messages T2c, T4c and T5 assert.

### A-3. §2.3 rule 5 and rule 2: exact text and ordering

- **New rule 5.** For each workflow node at any depth (node = the full path of the using node), for each of the target's params with `default is None` that has no `with:` entry, report `needs a value for parameter 'level'`.
  - A forward (`params.X`) counts as a value.
  - The top workflow's own required params are not checked here (`plan create` requires them).
- **Rule 2 clarified.**
  - The "second producer" is the later one in `workflow.nodes` order.
  - The message is `output 'y' is produced by both 'a' and 'b'; rename one with outputs: {y: NEW}` on the second node, where `a` is the earlier node and `b` the later (T6a).
  - The rule applies to every pair of producers in one instance's context, whether or not they are graph-related.
- **BC / layer:** `workflow`, domain.
- **Reason:** T7b's required-param row and T6a depend on the message and on which node carries it.

### A-4. §2.1 and §3: message ownership (entity, not codec)

- **Old:** §3 said the codec refuses `resolve`, `by`, `when` and `max_loops` on a workflow node, and `outputs` on a step definition node. §2.1 said the entity does.
- **New:**
  - The codec decodes every field in `NODE_FIELDS` for every node. `outputs` must be a map of text to text, else `outputs must be a map of names`.
  - The entity owns these rules.
  - The codec reports only the two shape/`uses` messages, the `inputs`/`outputs` list type errors, and the `outputs` map type error.
- **BC / layer:** `workflow`; codec in infrastructure, rules in the domain entity.
- **Reason:** otherwise T3b rows 6 and 7 would get a different message from the codec.
- **Exact entity messages** (`Workflow._node_problems`, kind `"workflow"`, node = the node key):

| Rule | Message |
| --- | --- |
| no version | `pin a workflow version: uses workflow:ID@VERSION` (ID = the node's workflow id) |
| unknown, `flows` given | `uses unknown workflow ID@V` |
| `resolve`, `by`, `when` or `max_loops` set | `a workflow node allows only uses, with and outputs` |
| unknown `with` key | `sets parameters ['k'] that ID@V does not declare` (sorted list) |
| `params.X`, X not a param | `params.X is not a parameter of this workflow` |
| type mismatch | `forwards str parameter 'mode' into bool parameter 'fast'` |
| bool literal | `parameter 'fast' must be true or false` |
| rename of a name not published | `renames output 'nope' that ID@V does not publish` |
| rename value not matching `ARTIFACT` | `output name 'Q' must match [a-z][a-z0-9_]*` |
| two keys renamed to one value | `renames two outputs to 'q'` |
| step definition node with `outputs` | `outputs is only for workflow nodes` |

- **Unpinned node.** `parse_uses("workflow:inner")` returns a `StepRef` with `version=None`. The unpinned node reports only the "pin" message. `build_tree` skips unpinned and unknown nodes, so no further error cascades.
- **Cycle reporting (T3a).**
  - The chain starts at the validated workflow's own `id@version`. A node whose target ID is already on the chain gives the message `workflow cycle: <chain refs joined by ' -> '> -> <target ref>`. The chain is the stack, and the target is the offending ref.
  - Examples: `a@1 -> b@1 -> a@1` and `a@2 -> a@1`.
  - The error is reported once, on the first path segment of the top instance, i.e. the top-level node whose subtree contains the cycle. This matches T3a (`node == "n"`) and §10.
  - `build_tree` does not descend further below that node.

### A-5. §2.5 `Expansion.edges()` exact rule (keeps branch labels)

- **Old:** "requires edges plus labelled loop edges" lost decision branch labels that today's flat drawing shows.
- **New:** `edges()` returns `(source, target, label)` built as follows, then deduplicated with order preserved:
  - For each `FlatNode` n and each `r` in `n.requires`: if `r` is a gate node and its `branches` map a label `L` to a target set containing `n.id`, yield `(r, n.id, L)` once per label. Otherwise yield `(r, n.id, None)`.
  - For each gate node and each `(label, targets)` in `loops`, yield `(gate.id, t, label)` for every flat target.
- **BC / layer:** `workflow`, domain.
- **Reason:** the flat drawing of a workflow with decisions must keep its labels. T9 and AC13 cover flat drawings.

### A-6. §2.5 `FlatNode.step definition` is optional in structure mode

- **New:** `FlatNode.step definition: Step definition | None`.
- **Rule:** `expand(tree, None)` (drawing) leaves `step definition=None` for a node whose step definition does not resolve. It never raises.
  - `expand(tree, values)` with `values` not `None` is called only after `check` passed, and every `step definition` is set.
  - `WorkflowCatalog.compile` asserts `node.step definition is not None`.
- **Instances order.** `Expansion.instances` is built in tree pre-order: `""`, then each child path in node order. `WorkflowPin.instances` keeps that dict order through JSON, and `refs()` depends on it.
- **BC / layer:** `workflow`, domain.
- **Reason:** `workflow show` of a stored but invalid workflow must still draw, as `render_mermaid(workflow)` does today.

### A-7. §2.2 `Instance`

- **Section / old:** §2.2 gave `Instance.parent` as a path string only.
- **New:** keep `parent: str | None` and `using: WorkflowNode | None`. The root passed to every tree function is the top `Instance`. `Instance.at(path)` is the only way up, and `resolve_input` (A-1) takes the root.
- **BC / layer:** `workflow`, domain.

### A-8. §4.5 and Q-002: `verified` and `verified_in` exact

- **Section / old:** §4.5. The name `verified_in` is kept. Q-002 is made exact.
- **BC / layer:** `planning`, domain, `Task`.
- **New:**

```python
@property
def composed(self) -> bool:
    return bool(self.workflow and self.workflow.instances)


def _is_verify(self, key: str) -> bool:
    d = self.steps[key].definition
    return d.step_id == "verify" or (self.composed and d.profile == "verify")


def verified_in(self, path: str) -> bool:
    return any(self.status(k) == "completed" and self._is_verify(k) for k in self.scope(path))


@property
def verified(self) -> bool:
    return self.verified_in("")
```

- For a flat task (`composed` false), `_is_verify` is exactly today's rule, so `verified` is unchanged. T10b stays a guard.
- For a composed task, `check` (profile `verify`, step definition id `check`) counts, as T10a needs.
- **Reason:** makes Q-002 exact and keeps AC13.

### A-9. §4.2 scope, instance and run helpers: exact definitions

- **BC / layer:** `planning`, domain, `Task` and `WorkflowPin`.
- **New:**

```python
class WorkflowPin:
    def refs(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys([self.ref, *self.instances.values()]))  # flat task: (ref,)


def _origin(self, key: str) -> str:
    while (t := self.steps.get(key)) is not None and t.definition.split_from:
        key = t.definition.split_from
    return key


def instance_path(self, key: str) -> str:  # '' for a top-level node
    return self._origin(key).rpartition(".")[0]


def instance_of(self, key: str) -> str | None:
    path = self.instance_path(key)
    return self.workflow.instances.get(path) if self.workflow and path else None


def scope(self, path: str) -> tuple[str, ...]:  # step IDs only; '' = all steps
    return tuple(
        k
        for k in self.steps
        if path == "" or (p := self.instance_path(k)) == path or p.startswith(path + ".")
    )


def finished_in(self, path: str) -> bool:
    return all(self.status(k) in {"completed", "skipped"} for k in self.scope(path))


def failed_attempts_in(self, path: str) -> int:
    return sum(a.failure is not None for k in self.scope(path) for a in self.steps[k].attempts)
```

- `instance_of` returns `None` for a flat task, since `instances` is empty.
- A split child counts under the instance of its origin step.
- **Reason:** §4.2 gave only docstrings for these methods.

### A-10. §4.2 `seal` invariant: exact exception

- **Old:** "raised as `WorkflowGate({"bad_bindings": ...})`". The real signature is `WorkflowGate(message, metadata)` (`task.py`).
- **New:** in `Task.seal`, after the cycle check and before `_missing_inputs`:

```python
raise WorkflowGate(
    "Some bindings name a step that is not an upstream producer: ...",
    {"bad_bindings": {"<step>": ["<input>", ...]}, "bad_exports": ["<name>", ...]},
)
```

- A binding of step `key` for input `name` is valid only if all of these hold:
  - `name in definition.inputs`;
  - `b.step in self.steps`;
  - `b.step in self.ancestors(key)`;
  - `b.output in self.steps[b.step].definition.outputs`.
- An export `(name, (b, ...))` is valid when each `b.step` exists and declares `b.output`. Ancestry is not required for exports.
- Empty keys are omitted from the metadata.
- **BC / layer:** `planning`, domain.

### A-11. §7.2 `TaskDto.from_task`: reading `WorkflowPin.instances`

- **BC / layer:** `planning`, application DTO (s7).
- **New:** after `warnings`, add the fields with defaults `pins: tuple[str, ...] = ()`, `instances: dict[str, str] = field(default_factory=dict)`, `mermaid: str = ""`, `paths: tuple[str, ...] = ()`. In `from_task`:

```python
instances = dict(task.workflow.instances) if task.workflow else {}
# pins=task.workflow.refs() if instances else (), instances=instances; mermaid and paths stay defaults
```

- A flat task keeps `pins=()` and `instances={}` (Q-004). `ShowTaskHandler` fills `mermaid` and `paths` only when `instances` is non-empty.
- **Reason:** `from_task` appends positionally, so new fields must come last and default.

### A-12. §4.3 and §9.2: `instance` on briefs, and P5 `BriefResponse`

- **BC / layer:** `planning` application DTOs (s5) and `interfaces` responses (s9).
- **New:**
  - `BriefDto.from_task` sets `instance=task.instance_of(key)`. `DecisionBriefDto.from_task` does the same.
  - `BriefResponse` gains `instance: str | None = None`, and so does `DecisionBriefResponse`. `Response` ignores unknown keys (`ConfigDict(frozen=True, from_attributes=True)`), so without the field `instance` is silently dropped.
  - The renderer titles follow §5.2, with two details:
    - `WorkflowBriefRenderer.render`: when `step.step definition` and `brief.instance`, the title is `f"{step.id} ({step.step definition}, in {brief.instance})"`. Otherwise it is unchanged.
    - `render_decision`: when `brief.step definition` and `brief.instance`, the title is `f"{node} ({brief.step definition}, in {brief.instance})"`. When there is no step definition it is `f"{node} (in {brief.instance})"`. Otherwise it is unchanged.
- **Reason:** T2b and T4a assert `brief["instance"]`. T4a and T8a assert the titles.

### A-13. §9.2 response fields (exact)

- **BC / layer:** `interfaces`, responses (s9).
- **Section / old:** §9.2 listed these only in prose. `DefinitionResponse` had no `bindings`, so T1, T2 and T4 could not see them.
- **New:**

```python
# task_response.py
class BindingResponse(Response):
    step: str
    output: str


class DefinitionResponse(Response):
    ...
    bindings: dict[str, BindingResponse] | None = None


class TaskResponse(Response):
    ...
    pins: tuple[str, ...] = ()
    instances: dict[str, str] = {}
    mermaid: str = ""
    paths: tuple[str, ...] = ()


# workflow_response.py
class WorkflowNodeResponse(Response):
    kind: Literal["step", "decision", "approval", "workflow"]
    ...
    outputs: dict[str, str] = {}


class WorkflowResponse(Response):
    ...
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()


class WorkflowEntryResponse(Response):
    ...
    paths: tuple[str, ...] = ()
```

- The DTO counterparts keep §6.3 and §4.3 names. `BindingDto`, `DefinitionDto.bindings`, `WorkflowNodeDto.outputs`, `WorkflowDto.inputs/outputs` and `WorkflowEntryDto.paths` all use the same names and defaults. Because `from_attributes=True`, `model_validate(dto)` carries them, so no new mapping code is needed.

### A-14. §6.2 `WorkflowService` signatures: exact

- **BC / layer:** `workflow`, application (`WorkflowService` is a handler-style application service).
- **New:**

```python
def check(
    self, workflow: Workflow, extra: Mapping[tuple[str, int], Workflow] | None = None
) -> None: ...
def entry(
    self, workflow: Workflow, layer: str, outcome: str, expand: Collection[str] = ()
) -> WorkflowEntryDto: ...
def show(self, ref: str, expand: Collection[str] = ()) -> WorkflowEntryDto: ...
```

- Private helpers, not part of the application's public surface (R-4): `_workflow_lookup(self, ref: StepRef, extra=None) -> Workflow | None` (`UnknownWorkflow` -> `None`; `extra` consulted first) and `_tree(self, workflow: Workflow) -> Instance` (`composition.compose(workflow, self._workflow_lookup, step_lookup).tree`). No public method returns a workflow entity or an `Instance`; the planning ACL builds its own lookups (A-16).
- `check` calls `composition.compose(...)` and raises `InvalidWorkflow` from `Composition.problems`, with today's message format (R-6).
- `extra` is for `import_bundle`. Incoming workflows are consulted before the store.
- The existing `entry(workflow, layer, outcome)` call sites keep working through the default.
- The entry DTO's `paths` is `composition.paths(self._tree(workflow))`.
- `render_mermaid(workflow, tree=None, expand=())` in the same module delegates to `drawing.draw_workflow` and `mermaid_draw.render`. A mis-shaped or unresolvable workflow node is drawn collapsed.
- **Documented exception (R-10).** Mermaid text is built in the workflow application and carried in DTOs, as today: `render_mermaid` lives in `workflow/application/handlers/workflow_handlers.py:44` and fills `"mermaid"` at `:166`; `WorkflowEntryDto.mermaid: str` is at `workflow/application/dtos/workflow_dto.py:67`, `WorkflowEntryResponse.mermaid` at `interfaces/cli/responses/workflow_response.py:64`, and the CLI prints it at `interfaces/cli/commands/workflow_commands.py:134`. `TaskDto.mermaid` (A-11) follows the same pattern. Moving rendering to the CLI is a follow-up, outside this feature.

### A-15. Adapter suffix on new infrastructure classes

- **BC / layer:** `workflow`, infrastructure, `yaml_steps.py` (s6).
- **Old:** §6.1 named `WorkflowReferenceUsage` and `WorkflowUsage`.
- **New:** `WorkflowReferenceUsageAdapter` and `WorkflowUsageAdapter`. They keep the §6.1 constructors and the `IWorkflowUsage` protocol. `bootstrap.build_workflows()` uses `usage=WorkflowUsageAdapter(PinRegistry(layers), WorkflowReferenceUsageAdapter(layers[0].root, layers[1].root))`.
- **Reason:** the rule is that infrastructure classes end in `Adapter`. Existing siblings (`WorkflowStepUsage`, `WorkflowCatalog`, `PinRegistry`) predate the rule. They are not renamed here, to avoid churn outside this feature.

### A-16. §5.2 `WorkflowCatalog.compile`: lookups without depending on s6

- **BC / layer:** `planning`, infrastructure ACL (`workflow_adapter.py`).
- **New:** `compile` builds its own lookups from public, existing API:
  - `flows(ref)` calls `self.workflows.resolve(ref.id, ref.version)[0]` and returns `None` on `UnknownWorkflow`.
  - `step definitions(ref)` calls `self.workflows.step definitions.resolve(ref)[0]` and returns `None` on `UnknownStep`.
  - It then calls `composition.compose(workflow, flows, step definitions)` (A-2, R-6) and `composition.expand(composed.tree, resolved)`.
- `self.workflows.check(workflow)` keeps its tolerance, which applies only to errors whose messages all contain `that no earlier node produces`. s6 makes `check` run `check_tree`. s4 depends only on `check(workflow) -> None`, whose signature is unchanged. Because `check` and `compile` both go through `compose`, `workflow validate` and `plan create` refuse a workflow with the same messages.
- **Reason:** removes a hidden hard dependency of s4 on s6.

### A-17. §7.2 task drawing: module name and gate text

- **BC / layer:** `planning`, application (s7).
- **Section / old:** §7.2.
- **New:**
  - The module is `planning/application/projections/task_drawing.py` in a new package `planning/application/projections/` (with `__init__.py`, both in s7's write set), not `handlers/queries/task_drawing_handler.py` (R-3). It holds pure projection functions `draw_task(task: TaskDto) -> Drawing` and `aggregate(statuses: Sequence[str]) -> str`. It is not a handler and not a port, so it does not live under `handlers/`, which holds only inbound handlers. `ShowTaskHandler` imports it.
  - Gate leaf text in a task drawing: `id<br/>state`, where state is `skipped` if `GateDto.skipped`, the resolution if set, else `pending`. Approvals use `(( ))` and decisions `{ }`.
  - Group, step and aggregate texts are as §1.4. A collapsed group is `lastsegment<br/>id@v<br/>aggregate`.
  - The aggregate counts only steps under the path, skipped steps excluded, gates excluded.
- **Reason:** the file name and location conflicted with the handler convention (handlers are the application's inbound actions), and gate text was undefined.

### A-18. Mapper names and the `exports` DTOs

- **BC / layer:** `planning`, application (s4, s5).
- **Old:** `CompiledWorkflowDto.exported()`, and `BindingDto` with no mapper.
- **New:**
  - `BindingDto.to_binding() -> Binding` (domain).
  - `CompiledWorkflowDto.to_exports() -> dict[str, tuple[Binding, ...]] | None`.
  - `DefinitionDto.definition()` keeps its existing name and now also converts `bindings`.
  - The adapter converts a workflow-context `Binding` to a `BindingDto` with a module-level mapper `to_binding_dto(binding: Binding) -> BindingDto` in `workflow_adapter.py` (R-9).
  - Call sites in §5.3 and §8 use `compiled.to_exports()`.
- **Reason:** mappers are named `to_<destination>`.
- **Also:** `CompiledWorkflowDto.pins()` is `tuple(dict.fromkeys([self.ref, *self.instances.values()]))`, and `WorkflowPin.refs()` equals it.

### A-19. §4.4 run records: exact

- **BC / layer:** `planning`, application (`workflow_handler.py`, s5).
- **New:** when `task.workflow.instances` is empty the handler is unchanged. Otherwise, after the task finishes, for each ref in `task.workflow.refs()` with `paths = [p for p, r in instances.items() if r == ref]`:

```python
finished = all(task.finished_in(p) for p in paths)
verified = any(task.verified_in(p) for p in paths)
failed_attempts = sum(task.failed_attempts_in(p) for p in paths)
```

- It then calls `catalog.record_run(ref, RunDto(...))`. `RunDto` is unchanged.
- This gives `stats == {started: 1, finished: 1, passed: 1, failed_attempts: 0}` for both `outer@1` (path `""`) and `inner@1` (path `build`) in T10a.

### A-20. T11 generation (confirmed against the code, no code amendment)

- `Step.generation` starts at 1 (`step.py`).
- `_reopen` adds 1 only to steps with `current is not None` (`task.py`).
- `transitions.py` emits a `reopened` event with `detail={"generation": str(step.generation)}`, or `retried` after a failure.
- `AttemptResponse.generation` already exposes the attempt generation, and `EventResponse` carries `node` and `detail`.

So T11a and T11b are producible as written: the six reopened steps get generation `"2"`, `close` never ran so it gets no event, and untouched ones stay at 1. The tests read `task events` and `attempts[-1]["generation"]`. No `StepDto` change is needed.

### 1.1 Test-design status

| Test | Status |
| --- | --- |
| T11a, T11b | Producible as written (A-20). |
| T3b | Producible. All seven messages are defined exactly in A-4. The `pin a workflow version` row matches the message prefix. Row 6 (`a workflow node allows only uses, with and outputs`) is owned by the entity, not the codec. |
| T7b | Producible. All four message rows are in A-4. The required-param row is A-3 rule 5. |
| T9c | Producible. Group and leaf labels follow §1.4. The aggregate and gate text follow A-17. T9c is a CLI test and imports no module path, so the R-3 move needs no change. |
| T3a | Producible with the A-4 reporting rule (node = the top-level node). **Extra assertion (R-6, to add when the test is written):** the `plan create c ... --workflow a@1` refusal's `error["message"]` and `error["metadata"]["errors"]` equal those of `workflow validate a@1`. |
| T7b | **Extra assertion (R-6, to add when the test is written):** `plan create q request.md --workflow outer-req@1 --no-hitl --yes` exits 1 with `invalid_workflow`, and its `error["metadata"]["errors"]` equal those of `workflow validate outer-req@1`. |
| T2b | **Changed** in `impl/test-designs.md` (Q-I-001, decided by the user). The first assertion is now: `workflow validate deep@1` exits 0 with `needs_human == []`; `workflow validate mid@1` exits 1 with `invalid_workflow` and the pair `("review.spec", "needs inputs ['ticket'] that no enclosing context provides")` among the errors. The task, bindings and brief assertions stay. T2b's setup (mid@1 without `inputs:`) stays. |

## 2. Conformance check

| Rule | Result |
| --- | --- |
| Dependencies point inward: the domain imports no framework or I/O, and application imports only the domain. | Pass, with A-16 and A-17. `composition.py` and `drawing.py` import only workflow entities, the standard library and `shared.mermaid_draw`. They must not import `shared.mermaid`, which imports yaml; the existing contract "Workflow core is independent of frameworks, YAML and planning" catches it indirectly. `projections/task_drawing.py` imports `shared.mermaid_draw` and planning DTOs only. The planning domain and application import no workflow module, and only `workflow_adapter.py` (infrastructure ACL) imports `workflow.domain.services.*`; both are enforced by the two import-linter contracts in P1 (R-5), not by review alone. |
| Handlers are the inbound ports; a handler never exposes an entity. | Pass. `WorkflowService`, `ShowTaskHandler`, `CreateTaskHandler`, `CompilePlanHandler` and `WorkflowHandler` stay the entry points. A-17 moves the drawing projection out of `handlers/` into `application/projections/`. A-14 keeps `_tree` and `_workflow_lookup` private, so no public application method returns a workflow entity or `Instance`. |
| `application/ports` holds outbound contracts only; the write repository is in the domain; the read repository is in application ports; one repository per aggregate. | Pass. No repository, port protocol or adapter contract is added or changed. `IWorkflowCatalog` and `IWorkflowUsage` keep their protocols. `CompiledWorkflowDto` is a DTO. |
| Infrastructure classes end in `Adapter`, never `Service`. | Grandfathered: `WorkflowCatalog`, `WorkflowBriefRenderer`, `PinRegistry`, `WorkflowStepUsage`; new classes use Adapter (A-15). Follow-up: rename in a separate change. |
| Responses are built from DTOs, never entities; mappers are named `to_<destination>`. | Pass (A-13, A-18). Responses use `model_validate(dto)` with new defaulted fields and never an entity. New mappers are `to_binding`, `to_exports` and the adapter's module-level `to_binding_dto` (A-18). Existing `from_task` constructors on DTOs and `definition()` keep their names. |
| Cross-context references go through DTOs or ids. | Pass. `Binding` is duplicated per context and converted in the adapter. Planning stores flat IDs, `id@v` strings and DTOs. |
| import-linter contracts hold. | Pass. The seven existing contracts are unaffected. `integrate` adds "Drawing primitives are independent of yaml and the diagram parser" (§13) and the two contracts in P1 (R-5). The two P1 contracts were run on main: 9 kept, 0 broken. After merge `uv run lint-imports` must keep 10 contracts. |
| Presentation text stays out of application DTOs. | Documented exception (R-10, A-14): Mermaid text is built in the workflow application and carried in DTOs, as the existing code already does. |

Review-checklist items that do not apply: FastAPI or HTTP delivery, telemetry and worker concerns. This is a single CLI service.

## 3. Open questions

- **Q-I-001 (decided by the user, 2026-12-09; recorded in `settlements.md`, last section).** The settlement says "Validation of an intermediate workflow treats pass-through names as open, so `mid@1` validates without `inputs: [ticket]`". T2b asserts `workflow validate mid@1` exits 0. T4c and T2c assert the structurally identical `outer-bad@1` and `deep-bad@1` are refused with `no enclosing context provides`, which is AC5. No structural rule can accept the first and refuse the second: in both, an inner `ticket` reaches a top that does not produce or declare it.
  - **Decision (user; A-1, A-2):** pass-through happens when `mid` is validated as part of `deep@1`, so `deep@1` validates with `mid@1` having no `inputs:`. A standalone `workflow validate mid@1` is refused. This keeps AC5, T2c and T4c as written and changes only T2b's first assertion, now applied in `impl/test-designs.md`. `settlements.md` wins by precedence and agrees.
  - **The rejected choice:** if the user wants `workflow validate mid@1` to pass standalone, then T4c, T2c and AC5's "refused at validate time" must be relaxed (unresolved names at a top become open), and `plan create` would refuse later at seal time with `workflow_gate`, not `invalid_workflow`.
- **Design-review round.** The `python-suite:ddd-reviewer` round was run (`impl/contract-review.md`, verdict: approve with changes). Its findings are resolved in section 4.

## 4. Design review resolution

Findings from `impl/contract-review.md`.

| Finding | Decision | Where applied | Reason |
| --- | --- | --- | --- |
| R-1 (blocker) A-2 vs settlement Q-A on standalone validation | Resolved by the user | §3 Q-I-001; A-2; §1.1 T2b; `impl/test-designs.md` T2b; `settlements.md` Q-I-001 | The user chose to refuse a standalone `workflow validate mid@1`; pass-through applies only inside an enclosing workflow. AC5, T2c and T4c stay. |
| R-2 Adapter suffix marked Pass by grandfathering | Partial | §2 conformance row; A-15 | Existing classes are not renamed (surgical change): renames ripple through `bootstrap.py` and existing tests outside this feature. The row now lists them as grandfathered; new classes use `Adapter`. Follow-up: rename in a separate change. |
| R-3 projection module under `handlers/queries/` | Accepted | §0 s7 row and write-set bullet; A-17; §2 | Pure projection functions are not inbound handlers. New package `planning/application/projections/` with `__init__.py`. T9c has no import path to change. |
| R-4 public `tree` / `workflow_lookup` expose entities | Accepted | A-14; §0 "s4 does not require s6"; §2 | `tree` became private `_tree`; public `workflow_lookup` dropped, kept as private `_workflow_lookup` for `check`/`_tree`. A-16 means the ACL never needed them. |
| R-5 ACL rule enforced only by review | Accepted | P1 (TOML block, count 10); §0 integrate row; §2 | Two forbidden contracts added. Verified on main: 9 kept, 0 broken. The second needs `allow_indirect_imports = true` because of the legitimate indirect chain through `workflow.application`. |
| R-6 two composition paths | Accepted | A-2 (`compose`, `Composition`); A-14; A-16; §1.1 T3a and T7b extra assertions | One pure entry `composition.compose(workflow, flows, step definitions) -> Composition` is used by both `WorkflowService.check` and `WorkflowCatalog.compile`, so `workflow validate` and `plan create` refuse with the same messages. |
| R-7 entity holds syntax and user-facing text | Rejected (follow-up) | none | The existing `Workflow.problems` already returns message-bearing `Problem` values (`workflow/domain/entities/workflow.py:210`, `Problem = tuple[str \| None, str]` at `:93`), consumed by the codec and CLI. Moving to typed codes changes existing behaviour outside this feature. |
| R-8 stringly non-binding outcomes | Accepted | A-1; A-2 | `class Unbound(StrEnum): REQUEST, OPEN, MISSING`; `type Resolution = Binding \| Unbound`, matched with `match`. |
| R-9 private `_to_binding_dto` | Accepted | A-18; §2 | Module-level `to_binding_dto(binding: Binding) -> BindingDto` in `workflow_adapter.py`, consistent with `to_binding` / `to_exports`. |
| R-10 Mermaid text in application DTOs | Kept as documented exception | A-14; §2 | Consistent with existing code: `render_mermaid` at `workflow_handlers.py:44`, filled at `:166`; `WorkflowEntryDto.mermaid` at `workflow_dto.py:67`. Changing it reshapes an existing output path outside this feature. |
