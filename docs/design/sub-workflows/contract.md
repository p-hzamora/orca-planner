# Contract: sub-workflows

> Since dispatch-model-flag, the `agent` and `coordinator_agent` settings are `model` and `coordinator_model`; see `skill_guides/orca-planner/references/orca.md`.

Status: proposed. Q-001 settled: T11 in test-designs.md corrected to generation 2 / 1. Once sealed it changes only by reopening the `contract` step definition.

Inputs: `request.md`, `spec.md`, `test-designs.md`, `decomposition.md`, and the code (`Workflow`, `WorkflowNode`, `StepRef`, `YamlWorkflowCodec`, `WorkflowService`, `WorkflowCatalog.compile`, `Task`, `StepDefinition`, `DefinitionDto`, `CreateTaskHandler`, `CompilePlanHandler`, `WorkflowHandler`, `plan_readiness`, `shared/mermaid.py`, both persistence adapters, `pyproject.toml`).

Conventions:
- A "path" is the dotted node path of a workflow instance: `""` is the top workflow, `build` and `build.review` are nested instances.
- A flat ID is `path.key`; top-level IDs are unchanged.
- Signatures are Python 3.14, mypy strict.
- "Composed" means the workflow tree contains at least one workflow node.
- A flat (non-composed) workflow produces exactly today's task, byte for byte.

## 0. Decomposition reconciliation (read first; this section wins over decomposition.md)

Real conflicts found in the code, and what they change:

1. **`Task.producers`, `Task.importers` and `plan_readiness` assume a step's declared output name is the plan-level name.**
   - With renames (`outputs: {y: y_a}`) and private inner outputs this is wrong. Plans would see inner private outputs, and `delivery(step)[name]` would look up the wrong name.
   - So `Task` stores `exports` (global-context name -> producer binding) and `plan_readiness.py` changes one line (section 8).
2. **`Task.verified` tests `step_id == "verify"`, but the spec and T10 say "verify-profile step"** (`check` has profile `verify`). Resolved in section 4.5 and Q-002.
3. **`task show` has no Mermaid and no pins today.** Task drawing is new output, not a change to existing output (section 7).
4. **`shared/mermaid.py` imports `yaml`.** The contract "Domain and application do not import ... yaml" is checked indirectly too. Planning application cannot import `shared.mermaid` to draw. So the drawing primitives go in a new yaml-free module `shared/mermaid_draw.py`. This is a deviation from "Mermaid syntax only in shared/mermaid.py" (D-014, Q-008).
5. **`InvalidUsage` is an interface exception.** Application code cannot raise it, so `--expand` validation happens in the CLI against a `paths` list the DTOs carry (section 9).
6. **Persistence adapters need no code change.** Both use `TypeAdapter(Task)` and JSON, and every new field defaults. `persistence/*` leaves S5's write set; tests only.
7. **`brief.py` leaves S9.** The brief title is built in `WorkflowBriefRenderer` (planning infrastructure).
8. **`workflow_handlers.py` and `workflow_dto.py` all move to S6.** `entry()`, `show()` and `render_mermaid` change together, so one step must own them. S9 then only does CLI files.
9. **`test-designs.md` T11 generation numbers are wrong for the code** (Q-001).

Final write sets (paths relative to `src/orca_planner/` unless `docs/`, `tests/` or `pyproject.toml`). The DAG is unchanged except one soft edge: S6 codes against S7's signature in section 7, and only integration needs S7's implementation.

| Step | Writes |
| --- | --- |
| S1 | `shared/mermaid.py`; **new** `shared/mermaid_draw.py`; `pyproject.toml` (one contract, section 13) |
| S2 | `bounded_context/workflow/domain/entities/workflow.py`; `.../entities/step.py` (the `workflow:` prefix helper only); **new** `.../domain/services/composition.py` |
| S3 | `bounded_context/workflow/infrastructure/outbound/yaml_workflows.py` |
| S5 | `bounded_context/planning/domain/entities/step.py`; `.../entities/task.py`; `.../application/dtos/step_dto.py`; `.../application/dtos/brief_dto.py`; `.../application/handlers/commands/workflow_handler.py` (per-instance run records only) |
| S4 | `bounded_context/planning/infrastructure/outbound/workflow/workflow_adapter.py`; `.../application/ports/i_workflows.py`; `.../application/handlers/commands/create_task_handler.py` |
| S6 | `bounded_context/workflow/application/handlers/workflow_handlers.py`; `.../application/dtos/workflow_dto.py`; `bounded_context/workflow/infrastructure/outbound/yaml_steps.py` (new usage classes) |
| S7 | **new** `bounded_context/workflow/domain/services/drawing.py`; **new** `bounded_context/planning/application/handlers/queries/task_drawing_handler.py`; `.../queries/show_task_handler.py`; `.../application/dtos/task_dto.py` |
| S8 | `bounded_context/planning/application/handlers/commands/compile_plan_handler.py`; `bounded_context/planning/domain/services/plan_readiness.py` (one line) |
| S9 | `interfaces/cli/commands/workflow_commands.py`; `.../commands/task_commands.py`; `.../responses/workflow_response.py`; `.../responses/task_response.py`; `interfaces/cli/bootstrap.py` |
| S10 | unchanged |

Order of dependence: S1, S2, S5 start together. S3 needs S1+S2. S4 needs S2+S5. S6 and S7 need S2 (S6 also codes against S7's signatures). S8 needs S4+S5. S9 needs all.

## 1. Shared Mermaid (S1)

### 1.1 Parsing (`shared/mermaid.py`)

```python
_NODE = re.compile(r"\s*([A-Za-z][\w-]*)(\[\[[^\]]*\]\]|\(\([^()]*\)\)|\[[^\]]*\]|\{[^}]*\})?")
```

- A shape starting `[[` gives kind `"workflow"`, inner text `shape[2:-2]`. The `[[` alternative comes first. Other shapes are unchanged.
- `parse_flowchart(diagram: str, offset: int, report: Report, *, workflows: bool = False) -> Graph`.
  - With `workflows=False`, a `[[...]]` node adds the error `"workflow nodes ([[...]]) are only allowed in workflows"` (node=key).
  - Harness and plan parsers keep the default, so they refuse the shape with no change to their files.
  - Only `YamlWorkflowCodec` passes `workflows=True`.
- `check_branches` already reports "a workflow node cannot have labelled branches" through its generic `kind != "decision"` branch. `check_cycles(loops=True)` is unchanged.

### 1.2 Drawing primitives (new `shared/mermaid_draw.py`)

It imports no yaml and does not import `shared.mermaid` (otherwise the yaml contract is violated indirectly).

```python
NodeKind = Literal["step", "decision", "approval"]


@dataclass(frozen=True, slots=True)
class DrawNode:
    id: str  # unique dotted path, or the plain key at top level
    kind: NodeKind
    text: tuple[str, ...]  # lines, joined with <br/>
    parent: str | None = None  # path of the group that contains it


@dataclass(frozen=True, slots=True)
class DrawGroup:  # a workflow node
    id: str  # dotted path of the node
    title: str  # "inner@1": subgraph title
    text: tuple[str, ...]  # collapsed lines, e.g. ("Build", "inner@1", "1/5 completed")
    parent: str | None = None


@dataclass(frozen=True, slots=True)
class DrawEdge:
    source: str
    target: str
    label: str | None = None


@dataclass(frozen=True, slots=True)
class Drawing:
    direction: str  # "TD" or "LR"
    nodes: tuple[DrawNode, ...]
    groups: tuple[DrawGroup, ...]
    edges: tuple[DrawEdge, ...]


def group_paths(drawing: Drawing) -> tuple[str, ...]:
    """Every expandable path, parents before children, in drawing order."""


def normalize_expand(requested: Iterable[str], drawing: Drawing) -> frozenset[str]:
    """'all' -> every group path; a nested path also opens its parents.
    Unknown paths are ignored here; the caller reports them (section 9)."""


def mermaid_ids(ids: Sequence[str]) -> dict[str, str]:
    """Mermaid-safe IDs, see 1.3."""


def render(drawing: Drawing, expand: AbstractSet[str]) -> str: ...
```

Output format:
- First line `flowchart TD` or `flowchart LR`; every other line has a two-space indent.
- Shapes: step `id["text"]`, decision `id{"text"}`, approval `id(("text"))`, collapsed group `id[["text"]]`. Double quotes inside text become `'`.
- An expanded group is `subgraph ID ["title"]` ... `end`, containing its visible children.
- Edges: `  S --> T` or `  S -->|label| T`.
- Collapsed text example: `build[["Build<br/>inner@1"]]`. Expanded example: `subgraph build ["inner@1"]`.

Edge mapping is generic. Take the flat edge list. `rep(x)` is the outermost collapsed group containing `x`, or `x` itself. Draw `rep(s) -> rep(t)`; drop it when `rep(s) == rep(t)`; deduplicate on (source, target, label). A group is collapsed unless it is in `expand` and every ancestor group is in `expand`.

### 1.3 Mermaid ID mapping and collisions

- `.` is not allowed in a Mermaid ID. Candidate ID = `path.replace(".", "__")`.
- `mermaid_ids` assigns in two passes:
  1. Every ID without a `.` keeps itself, reserved first.
  2. Dotted paths, in drawing order, take their candidate; if it is already used, append `_2`, `_3`, ... until free.
- Subgraph IDs share this namespace.
- Example: a top-level node literally named `build__spec` keeps its ID, and `build.spec` is drawn as `build__spec_2`. The label keeps the true dotted path (1.4).
- Existing `NODE_ID` allows `__`, so this is a drawing rule and not a new validation (workflow files stay valid; AC13).

### 1.4 Labels

- Workflow drawing leaf: `Label<br/>uses`, plus a third line `path` when the path contains a dot.
- Task drawing leaf: `id<br/>status`.
- Collapsed group in a workflow: `Label<br/>id@v`; in a task: `lastsegment<br/>id@v<br/>aggregate`.

## 2. Workflow domain (S2)

### 2.1 Entities (`workflow.py`, `step definition.py`)

```python
# step definition.py
WORKFLOW_PREFIX = "workflow:"


def parse_uses(text: str) -> tuple[Literal["step definition", "workflow"], StepRef]:
    """'workflow:ID@V' -> ('workflow', ref); anything else -> ('step definition', StepRef.parse(text))."""
```

```python
# workflow.py
NodeKind = Literal["step", "decision", "approval", "workflow"]

@dataclass(frozen=True, slots=True, kw_only=True)
class WorkflowNode:
    key: str
    kind: NodeKind                              # was StepKind; Step definition.kind stays StepKind
    label: str
    uses: StepRef                               # a step definition or, when kind == "workflow", a workflow
    with_: Mapping[str, str] = field(default_factory=dict)
    resolve: Resolve | None = None
    decider: Literal["person", "agent"] | None = None
    when: Mapping[str, str] = field(default_factory=dict)
    max_loops: int | None = None
    outputs: Mapping[str, str] = field(default_factory=dict)   # INNER -> OUTER; workflow nodes only

    @property
    def reference(self) -> str:
        """'workflow:id@v' for a workflow node, else str(uses). Used by encode, DTOs, drawings."""

@dataclass(frozen=True, slots=True, kw_only=True)
class Workflow:
    ...                                          # existing fields unchanged
    inputs: tuple[str, ...] = ()                 # names needed from the enclosing context
    outputs: tuple[str, ...] = ()                # names published to the enclosing context

    def has_workflows(self) -> bool: ...
    def problems(
        self,
        lookup: Callable[[StepRef], Step definition | None],
        flows: Callable[[StepRef], Workflow | None] | None = None,
    ) -> list[Problem]: ...
```

Changes inside `Workflow`:
- `_steps()` skips workflow nodes. A workflow node must never be looked up as a step definition.
- `missing_inputs`: `produced = {"request", *self.inputs}`. `problems()` skips `missing_inputs` when `has_workflows()`, because composition (2.3) owns input resolution for composed workflows.
- Node-local problems for kind `"workflow"` (all reported with the node key):
  - version not pinned: `pin a workflow version: uses workflow:ID@VERSION`.
  - target unknown when `flows` is given: `uses unknown workflow ID@V`.
  - `resolve`, `by`, `when`, `max_loops` set: `a workflow node allows only uses, with and outputs`.
  - `with` key not in the target's params: `sets parameters [...] that ID@V does not declare`.
  - `with` value `params.X`: X must be in this workflow's params with the same type, else `params.X is not a parameter of this workflow` or `forwards str parameter 'x' into bool parameter 'y'`.
  - `with` literal for a bool param: not `true` or `false` gives `parameter 'x' must be true or false`.
  - `outputs` key not in the target's `outputs`: `renames output 'nope' that ID@V does not publish`.
  - `outputs` value not matching `ARTIFACT`.
  - two keys renamed to one value.
- Workflow-level problems added:
  - `inputs` and `outputs` entries must match `ARTIFACT` and be unique.
  - `inputs` and `outputs` must not overlap (mirrors `Step definition`).
- A step definition node with `outputs` set is a problem: `outputs is only for workflow nodes`.
- `unresolved_decisions()` is unchanged (this workflow only). The path-aware variant is `composition.unresolved_decisions(tree)`.

### 2.2 Instance tree (`domain/services/composition.py`, new, pure, no I/O)

```python
StepLookup = Callable[[StepRef], Step definition | None]
FlowLookup = Callable[[StepRef], Workflow | None]

@dataclass(frozen=True, slots=True)
class Binding:
    step: str                                    # flat ID of the producing step
    output: str                                  # the producer's own output name

@dataclass(frozen=True, slots=True)
class Instance:
    path: str                                    # "" for the top workflow
    workflow: Workflow
    using: WorkflowNode | None                   # the node in the parent; None for the top
    step definitions: Mapping[str, Step definition]                    # node key -> resolved step definition (step definition nodes only)
    children: Mapping[str, Instance]             # node key -> nested instance
    parent: str | None = None                    # parent path; None for the top

    @property
    def ref(self) -> str: ...                    # "id@version"
    def walk(self) -> Iterator[Instance]: ...    # self first, then depth first in node order
    def at(self, path: str) -> Instance: ...     # KeyError when unknown
    def child_path(self, key: str) -> str: ...

def build_tree(root: Workflow, flows: FlowLookup, step definitions: StepLookup) -> tuple[Instance, list[Problem]]:
    """Builds as much of the tree as resolves. Unknown or cyclic workflow nodes are reported
    and left out of `children`."""

def paths(tree: Instance) -> tuple[str, ...]:
    """Every nested path, parents before children, in node order: ('wrap', 'wrap.review')."""

def unresolved_decisions(tree: Instance) -> tuple[str, ...]:
    """Decision nodes with no resolve rule and no `by: agent`, at any depth, as full paths
    ('build.choose'), in tree order. Missing children are skipped."""
```

Cycle rule: the chain of workflow IDs is kept on a stack. A node that uses a workflow whose ID is already on the stack (any version) is refused with node = the using node key in the instance, and the message `workflow cycle: a@1 -> b@1 -> a@1`. The chain starts at the validated workflow's own `id@version` and lists every workflow in the cycle. Q-006.

### 2.3 Validation (`composition.py`)

```python
def check_tree(tree: Instance) -> list[Problem]:
    """Tree-level problems. Node = the full dotted path of the node concerned."""
```

Runs for every workflow, including flat ones. For a flat workflow it only checks the declared `outputs` (rule 1), so AC13 holds.

1. **Declared outputs.** Each name in an instance's `workflow.outputs` must have exactly one producer in that instance's own context.
   - Producers: a step definition node's `outputs`, or a child instance's published names after rename.
   - Zero producers: problem on the using node (node=path, or None for the top) `workflow ID@V declares output 'y' that none of its nodes produces`.
   - More than one producer: refused with the clash message of rule 2.
2. **Clash.** In one instance's context, if a name has two or more producers and at least one is a workflow node, the problem is on the second producer: `output 'y' is produced by both 'a' and 'b'; rename one with outputs: {y: NEW}`. Step definition vs step definition stays legal, as today (D-009).
3. **Published names of a child.** For name `n` in `child.workflow.outputs`, the outer name is `using.outputs.get(n, n)`, and it maps to the Binding of the inner producer (recursively).
4. **Inputs.** For each step definition node, for each input `name`, run `resolve_input(instance, key, name)` (algorithm in 2.4). Unresolved gives:
   - in the top instance: `needs inputs ['x'] that no earlier node produces`. This is the existing wording, which `WorkflowCatalog.compile` tolerates for plan imports.
   - in a nested instance: `needs inputs ['ticket'] that no enclosing context provides`. Node = flat path such as `build.spec`.
5. **Forwarding.** Params are checked in the entity (2.1). Composition additionally refuses an unset param with no default and no `with:` value: `needs a value for parameter 'x'` on the using node.

### 2.4 Context resolution (the algorithm, exact)

```python
def resolve_input(instance: Instance, key: str, name: str) -> Binding | Literal["request", "open", "missing"]:
```

1. Within `instance.workflow`, search the graph ancestors of `key` breadth first (nearest first, as `Task.artifacts` does today). The first ancestor that produces `name` wins:
   - a step definition node produces `step definition.outputs`, giving `Binding(flat id of that node, name)`;
   - a workflow node produces its published names (rule 3), giving the Binding of the inner producer.
2. Not found and `name == "request"`: return `"request"` (the task request; no binding).
3. Not found, the instance is nested, and `name` is in `instance.workflow.inputs`: repeat step definition 1 in `instance.parent`, starting from the using node, then continue outward (step definitions 1 to 3 again). A hop outward is allowed only if the name is declared in `inputs` at that level.
4. Not found at the top instance and `name` is in the top workflow's `inputs`: return `"open"`. The name is supplied only by a plan import; there is no binding.
5. Otherwise `"missing"` (a validation error).

Properties:
- Nearest wins: an inner producer shadows an outer one (T4 shadowing).
- Only declared outputs are published: a private inner output is never visible outside (AC6).
- Step definition inputs of an instance that are not listed in its `inputs` (and are not `request` or produced internally) are not resolved outward. They stay `"missing"` (spec behaviour 2).

### 2.5 Flat expansion (`composition.py`)

```python
@dataclass(frozen=True, slots=True, kw_only=True)
class FlatNode:
    id: str                                      # flat ID: "build.spec"
    path: str                                    # instance path ("" = top)
    key: str                                     # key inside its workflow
    node: WorkflowNode                           # kind is step, decision or approval
    step definition: Step definition
    requires: tuple[str, ...]
    params: Mapping[str, str]                    # the instance's resolved params
    branches: Mapping[str, tuple[str, ...]]      # label -> flat target IDs
    loops: Mapping[str, tuple[str, ...]]         # label -> flat target IDs
    bindings: Mapping[str, Binding] | None       # None unless the tree is composed

@dataclass(frozen=True, slots=True)
class Expansion:
    nodes: tuple[FlatNode, ...]                  # tree order; a workflow node is replaced in place
    instances: Mapping[str, str]                 # path -> "id@v"; empty unless composed; "" is the top
    exports: Mapping[str, tuple[Binding, ...]] | None   # global-context names; None unless composed
    composed: bool

    def edges(self) -> tuple[tuple[str, str, str | None], ...]:
        """(source, target, label): requires edges plus labelled loop edges."""

def expand(tree: Instance, values: Mapping[str, str] | None = None) -> Expansion:
    """`values` are the top workflow's resolved params. None means structure only
    (drawing); then every `params` mapping is empty."""
```

Rules:
- **Instance params:** `values(child) = defaults(child) | {k: literal-or-forwarded}`, where a forwarded `params.X` takes `values(parent)[X]`. Inner `resolve` rules are evaluated by the caller against `FlatNode.params`.
- **Entries** of a workflow node = flat entries of the child's nodes with no non-loop predecessor. **Exits** = nodes with no non-loop successor. Both are recursive when an entry or exit is itself a workflow node.
- **`requires`:**
  - a node with inner predecessors takes the flat exits of those predecessors (deduplicated, in order);
  - a node with no inner predecessor (an entry) takes the `requires` of its using node in the parent, recursively outward.
- **`branches` and `loops`:** the workflow's `branches(key)` and `loop_branches(key)` target keys are mapped to flat IDs. A workflow-node target maps to its entries. A step-node target maps to its own flat ID.
- **Bindings:** only when composed, every step definition node gets `bindings`, built from `resolve_input` for each of its step definition inputs.
  - A `Binding` result is stored.
  - `"request"` and `"open"` are omitted.
  - Gates have no bindings.
- **Exports** (top context): every top-level step definition node's outputs, plus the published names of top-level workflow nodes. The value is a tuple of Bindings so legacy duplicate producers are still detected as ambiguous.
- **IDs:** `path.key`. A workflow node never becomes a step, so it never has an ID. Collisions are impossible by construction (section 12). `expand` asserts uniqueness.

## 3. YAML codec (S3)

`yaml_workflows.py`:

```python
FIELDS = {
    "id",
    "version",
    "status",
    "description",
    "params",
    "inputs",
    "outputs",
    "diagram",
    "nodes",
}
NODE_FIELDS = {"uses", "with", "resolve", "by", "when", "max_loops", "outputs"}
```

- Decode calls `parse_flowchart(..., workflows=True)`.
- A node's `uses` goes through `parse_uses`.
- Shape/`uses` consistency, both reported on the node:
  - kind `workflow` but `uses` is not `workflow:...`: `is drawn [[...]] but uses a step definition; use workflow:ID@V`.
  - `workflow:` in `uses` but the node is not drawn `[[...]]`: `uses a workflow, so draw it [[Label]]`.
- Workflow nodes allow only `uses`, `with` and `outputs`. `outputs` must be a map of text to text. Step definition nodes refuse `outputs`.
- Top-level `inputs` and `outputs` are lists of text. A malformed value is `inputs must be a list of names`.
- Encode order: `id`, `version`, `status`, `description`, `params`, `inputs`, `outputs`, `diagram`, `nodes`. Empty lists are omitted. A node emits `uses: <reference>`, then `with`, then `outputs` (only when non-empty).
- `YamlBundleCodec` is unchanged.

## 4. Planning domain (S5)

### 4.1 Binding and definition (`step.py`)

```python
@dataclass(frozen=True, slots=True)
class Binding:
    step: str  # producing step ID
    output: str  # the producer's own output name

    # StepDefinition gains, after `profile`:
    # None: the nearest-upstream lookup of today. A dict: every input is read through it.
    # An input absent from the dict is `request` or comes from a plan import.
    bindings: dict[str, Binding] | None = None
```

### 4.2 `Task` (`task.py`)

```python
@dataclass(frozen=True, slots=True, kw_only=True)
class WorkflowPin:
    ref: str
    params: dict[str, str] = field(default_factory=dict)
    instances: dict[str, str] = field(
        default_factory=dict
    )  # path -> "id@v"; "" is the top; empty if flat

    def refs(self) -> tuple[str, ...]:
        """Distinct workflow versions: the top ref first, then each instance in path order."""


@dataclass
class Task:
    ...
    exports: dict[str, tuple[Binding, ...]] | None = (
        None  # None: legacy, every step output is global
    )
```

Changed and new methods:

```python
def compile(self, definitions, gates, imports=(), exports: dict[str, tuple[Binding, ...]] | None = None) -> bool:
    """As today. A sealed task compared with the same harness also compares `exports`."""

def artifacts(self, key: str) -> dict[str, str]:
    """When definition.bindings is not None:
    - for each input: a binding gives the producer's delivered[binding.output] when it has delivered;
      a producer that is skipped or has not delivered leaves the input out;
    - `request` without a binding falls back to the task request;
    - any other input without a binding is left out (the plan import fills it);
    - nothing is searched upstream.
    When bindings is None: today's breadth-first lookup."""

def producers(self, output: str) -> tuple[str, ...]:
    """exports is None: as today. Otherwise the producing step IDs of exports.get(output, ())."""

def exported_name(self, output: str) -> str:
    """The producing step's own output name for a global name (the Binding.output); `output` when exports is None."""

def importers(self, name: str) -> tuple[str, ...]:
    """For a step with bindings: it imports `name` when it is a step definition input, `name != "request"`, and `name` is not in its bindings. Steps without bindings: as today."""

def _missing_inputs(...):
    """A step with bindings is missing an input when it is not `request`, not in its bindings, and not in self.imports."""

# seal(): one added invariant, raised as WorkflowGate({"bad_bindings": ...}):
#   every Binding of a step, and every export, names an existing step that is an ancestor
#   of the consumer (not required for exports) and declares binding.output.

def _child(parent, child):
    """bindings = child.bindings if child.bindings is not None else parent.bindings."""

def scope(self, path: str) -> tuple[str, ...]:
    """Step IDs under the instance path ('' = all). A split child counts under its origin
    step's path (follow split_from)."""

def instance_of(self, key: str) -> str | None:
    """The 'id@v' of the nested instance a step or gate belongs to, from the key prefix and
    workflow.instances; None for a top-level node or a flat task."""

def verified_in(self, path: str) -> bool:
    """A step in scope(path) with step definition id `verify` or profile `verify` completed."""

def finished_in(self, path: str) -> bool:
    """Every step in scope(path) is completed or skipped."""

def failed_attempts_in(self, path: str) -> int: ...

@property
def verified(self) -> bool:
    """Flat task (no instances): today's rule (step definition id 'verify'). Composed task: verified_in('')."""
```

`Task.compile` is the only place `exports` is set. `Task.blockers`, `skipped`, `_reopen`, `ready` and gates are unchanged: they already work on `requires`.

### 4.3 DTOs (`step_dto.py`, `brief_dto.py`)

```python
class BindingDto(FrozenObject):
    step: str
    output: str


class DefinitionDto(FrozenObject):
    ...
    bindings: dict[str, BindingDto] | None = None

    def definition(self) -> StepDefinition:
        """model_dump(exclude={"optional", "bindings"}); bindings converted to Binding objects."""


class BriefDto(FrozenObject):
    ...
    instance: str | None = None  # 'inner@1' for a step inside a sub-workflow
    # from_task: instance=task.instance_of(key)


class DecisionBriefDto(FrozenObject):
    ...
    instance: str | None = None  # same, from task.instance_of(node)
```

### 4.4 Run records (`workflow_handler.py`)

After a command that leaves the task finished, the handler records one run per distinct workflow version:
- When `task.workflow.instances` is empty: the existing single `RunDto` for `task.workflow.ref`, unchanged.
- Otherwise, for each ref in `task.workflow.refs()`, over every instance path with that ref:
  - `finished` = all of `task.finished_in(path)`;
  - `verified` = any of `task.verified_in(path)`;
  - `failed_attempts` = sum of `task.failed_attempts_in(path)`;
  - then `catalog.record_run(ref, RunDto(...))`.
- `RunDto` is unchanged. One record per (ref, task) overwrites the previous one, as today (the filename is the task ID). Q-009.

### 4.5 Verification widening

For composed tasks only, `verified_in` counts a step as a verify step when its step definition id is `verify` or its profile is `verify`. T10 depends on this: `check` is a profile-verify step definition with a different step definition ID. Flat tasks keep the old rule so AC13 holds. Q-002.

## 5. Expansion (S4)

### 5.1 Port (`i_workflows.py`)

```python
class CompiledWorkflowDto(FrozenObject):
    ref: str
    params: dict[str, str]
    steps: tuple[DefinitionDto, ...]
    gates: dict[str, GateSpecDto]
    instances: dict[str, str] = {}  # path -> "id@v"; empty unless composed
    exports: dict[str, tuple[BindingDto, ...]] | None = None  # None unless composed

    def pins(self) -> tuple[str, ...]:
        """Top ref first, then every distinct nested ref, in path order."""

    def exported(self) -> dict[str, tuple[Binding, ...]] | None:
        """exports converted to domain Bindings."""
```

`IWorkflowCatalog` methods (`compile`, `pin`, `record_run`) are unchanged.

### 5.2 `WorkflowCatalog.compile(ref, params)`

1. Resolve the top workflow; `self.workflows.check(workflow)`, with today's tolerance. It still tolerates only errors whose messages all contain `"that no earlier node produces"`.
2. Build the param values as today (unknown, missing, bool checks) for the top workflow.
3. `tree, _ = composition.build_tree(workflow, flows, step definitions)`; `expansion = composition.expand(tree, resolved)`.
4. For each `FlatNode`:
   - a step node maps to `DefinitionDto` with `id=node.id`, `requires=node.requires`, `params=resolve_params(step definition, node.node.with_)`, `bindings=` the Binding map converted to `BindingDto` (None when not composed), and every other field exactly as today.
   - a gate maps to `GateSpecDto` with prefixed `requires`, `branches`, `loops`; `resolution = node.node.resolve.choose(node.params)` (the instance's params); every other field as today.
5. Return `instances=dict(expansion.instances)`, `exports` from the expansion.
6. Flat workflows produce a `CompiledWorkflowDto` identical to today (`instances={}`, `exports=None`, `bindings=None`).

Renderer: `WorkflowBriefRenderer` titles a brief `f"{step.id} ({step.step definition}, in {brief.instance})"` when `brief.instance` is set, otherwise as today. The decision brief title does the same: `build.ok (ok@1, in inner@1)`.

### 5.3 `CreateTaskHandler`

```python
pin = WorkflowPin(ref=compiled.ref, params=dict(compiled.params), instances=dict(compiled.instances))
task.compile([...], {...gates}, exports=compiled.exported())
...
for ref in pin.refs():
    self.catalog.pin(ref, task.id)      # before saving, as today
```

The idempotency check `(request, hitl, workflow)` already covers `instances`.

## 6. Store rules (S6)

### 6.1 Ports (unchanged protocols)

`IWorkflowUsage.pinned_by` now returns tasks and workflow references: `task:ID` entries first, then `workflow:NAME@V` entries. New adapter classes in `yaml_steps.py`:

```python
_WORKFLOW_USES = re.compile(r"""uses:\s*["']?workflow:([a-z][a-z0-9-]*)@([1-9][0-9]*)""")


class WorkflowReferenceUsage:
    """Scans workflow files for `uses: workflow:ID@V`; same roots and registered projects as
    WorkflowStepUsage. pinned_by(id, v) -> ('workflow:outer@1', ...)."""

    def __init__(self, project: Path, user: Path) -> None: ...
    def pinned_by(self, workflow_id: str, version: int) -> tuple[str, ...]: ...


class WorkflowUsage:
    """IWorkflowUsage for workflows: task pins (PinRegistry) then workflow references.
    pin and forget delegate to the registry."""

    def __init__(self, pins: PinRegistry, references: WorkflowReferenceUsage) -> None: ...
```

The existing `_USES` pattern does not match `uses: workflow:...` (a step definition ID is followed by `@`, not `:`), so a workflow reference never counts as a step definition pin.

### 6.2 `WorkflowService`

```python
def workflow_lookup(self, ref: StepRef) -> Workflow | None: ...  # UnknownWorkflow -> None
def check(self, workflow: Workflow) -> None:
    """problems = workflow.problems(self._lookup, self.workflow_lookup)
    + composition.check_tree(build_tree(...)[0]) + the tree's own problems.
    Raises InvalidWorkflow as today; each error has node (a flat path for nested nodes)."""


def tree(self, workflow: Workflow) -> Instance: ...
def show(self, ref: str, expand: tuple[str, ...] = ()) -> WorkflowEntryDto: ...
def entry(self, workflow, layer, outcome, expand: tuple[str, ...] = ()) -> WorkflowEntryDto: ...
def export(self, ref: str) -> BundleDto: ...
def promote(self, ref: str) -> WorkflowEntryDto: ...
def delete(self, command: DeleteWorkflow) -> DeletedDto: ...
```

- `entry`:
  - `needs_human = composition.unresolved_decisions(tree)`;
  - skills, agents and capability warnings walk `tree.walk()` over every instance's step definition nodes (the old loop treated a workflow node as a step definition lookup);
  - `mermaid = render_mermaid(workflow, tree, expand)`;
  - `paths = composition.paths(tree)`.
- `render_mermaid(workflow: Workflow, tree: Instance | None = None, expand: Collection[str] = ()) -> str` stays in this module. It delegates to S7's `drawing.draw_workflow` and `mermaid_draw.render`. With no tree or an empty `expand` it draws collapsed.
- **`edit`:** `editable` already uses `usage.pinned_by`. A workflow referenced by another workflow, or pinned by a task, now always becomes a new version.
- **`delete`:**
  - when any entry of `pinned_by` starts with `workflow:`, raise `ItemInUse` regardless of `--force`, because the referencing workflow file would break;
  - otherwise task pins behave as today (`--force` overrides, pins and runs are forgotten);
  - `ItemInUse` metadata `{"pinned_by": {"inner@1": ["workflow:outer@1", "task:p"]}}`;
  - message names which kind blocks the delete. Q-005.
- **`promote`:** before the run check, walk the tree; every nested workflow version at any depth whose status is not `tested` is collected in tree order. If any, raise `PromotionRefused("workflow ID@V uses sub-workflows that are not tested: [...]", {"drafts": ["inner@1"]})`. Then the run check as today.
- **`export`:** collects workflows depth first, in tree order, unique by `id@v` (the root first), and step definitions from every collected workflow's step definition nodes. `BundleDto.workflows = ("outer@1", "inner@1")` and `step definitions` lists all distinct step definition versions. The bundle `content` encodes all of them.
- **`import_bundle`:** the `flows` lookup for `problems` and `check_tree` consults the bundle's incoming workflows first, then the store, so a bundle that contains both outer and inner validates. All or nothing, as today.
- **`validate`, `create`, `edit`:** call `check`, so unknown or cyclic references surface as `invalid_workflow`.

### 6.3 DTOs (`workflow_dto.py`)

```python
class WorkflowNodeDto(FrozenObject):
    kind: Literal["step", "decision", "approval", "workflow"]
    ...
    outputs: dict[str, str] = {}  # rename map of a workflow node


class WorkflowDto(FrozenObject):
    ...
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()


class WorkflowEntryDto(FrozenObject):
    ...
    paths: tuple[str, ...] = ()  # expandable paths, parents first
```

`WorkflowNodeDto.uses` is the node's `reference` (`workflow:inner@1` for a workflow node).

## 7. Drawing (S7)

### 7.1 Workflow (`workflow/domain/services/drawing.py`)

```python
def draw_workflow(workflow: Workflow, tree: Instance | None) -> Drawing:
    """Nodes and groups from the flat structure (`expand(tree, None)`); edges from
    `Expansion.edges()`. With no tree, every workflow node is a group that cannot be expanded."""
```

An unresolvable workflow node is drawn as a collapsed `[[ ]]` node and is left out of `paths`. Direction comes from the diagram header (`TD` default). Leaf text follows 1.4.

### 7.2 Task (`planning/application/handlers/queries/task_drawing_handler.py`)

```python
def draw_task(task: TaskDto) -> Drawing:
    """Uses task.instances for groups (title = the 'id@v'), the id prefix for membership,
    StepDto.status and GateDto resolution for text, StepDto.definition.requires plus gate
    branches and loops for edges. Split children are not drawn (the parent shows `split`)."""


def aggregate(statuses: Sequence[str]) -> str:
    """Skipped steps do not count. 'k/N completed'; with failures 'k/N completed, F failed'."""
```

The collapsed group text includes the aggregate over every step under the path, for example `1/5 completed`. Gates are not counted.

```python
@dataclass(frozen=True)
class ShowTask:
    id: str
    expand: tuple[str, ...] = ()


# ShowTaskHandler.handle: dto = await repository.show(id); when dto.instances is non-empty,
#   drawing = draw_task(dto); paths = group_paths(drawing);
#   return dataclasses.replace(dto, mermaid=render(drawing, normalize_expand(expand, drawing)), paths=paths)
#   Otherwise return dto unchanged (mermaid "", paths ()).
```

`TaskDto` gains (all with defaults, so every construction site still works):

```python
pins: tuple[str, ...] = ()  # task.workflow.refs() when instances is non-empty, else ()
instances: dict[str, str] = field(default_factory=dict)
mermaid: str = ""
paths: tuple[str, ...] = ()
```

Flat tasks keep pins, instances, mermaid and paths empty (Q-004).

## 8. Plans (S8)

- `Plan.check_outputs`, `importers` and `producers` need no change in `plan.py`: they already call `Task.producers`, `Task.importers` and `Task.conditional`, which now respect `exports` and bindings.
  - A private inner output is not in `exports`, so `Task.producers` returns `()` and the existing `"<ref> declares no output 'x'"` issue is raised. That is the spec's "not declared".
  - A renamed published output links by its outer name.
- `plan_readiness.py`, line 187 only:
  `found[name] = ImportedInput(name, source, delivered[tasks[source.task].exported_name(name)])`.
- `compile_plan_handler.py`:
  - `WorkflowPin(ref=compiled.ref, params=dict(compiled.params), instances=dict(compiled.instances))`;
  - `task.compile(..., imports=plan.imports_of(item.id), exports=compiled.exported())`;
  - `for ref in task.workflow.refs(): self.catalog.pin(ref, task.id)`;
  - `_inputs` already compares `task.workflow` (so instances).
- A plan task whose inner step definition needs an import must have the top workflow declare that name in `inputs:` (Q-003).

## 9. CLI (S9)

### 9.1 Flags

| Command | New | Notes |
| --- | --- | --- |
| `workflow show REF` | `--expand PATH` (repeatable, or `all`) | `--mermaid` prints only the diagram (text mode, as today). |
| `task show TASK_ID` | `--expand PATH`, `--mermaid` | Same semantics. |

- The command calls the handler with `expand`, then checks each requested value (other than `all`) against the returned `paths`.
- An unknown path raises `InvalidUsage("No workflow node 'nope' to expand.", {"valid": [...]})`. Exit 2, code `invalid_usage`. For a task or workflow with no sub-workflows, `valid` is `[]`.
- Text mode of `task show` appends the diagram when `mermaid` is non-empty, and a `Pins: a@1, b@1` line when `pins` is non-empty.

### 9.2 JSON results

`workflow show --json`: `WorkflowEntryResponse` adds `paths` and carries `inputs`, `outputs` (workflow) and node `outputs`. `needs_human` holds full paths (`["build.choose"]`). `mermaid` is the expanded drawing. Node `kind` may be `"workflow"` and `uses` is `workflow:inner@1`.

`task show --json`: `TaskResponse` adds `pins`, `instances`, `paths`, `mermaid`. Example for T2: `"pins": ["deep@1", "mid@1", "inner@1"]`. Step entries carry `definition.bindings` (`{"ticket": {"step": "intake", "output": "ticket"}}`) or null.

`step brief --json`: `inputs` resolves through bindings, so `inputs["ticket"]` is the archived copy of `intake`'s `ticket` (T4). The brief response gains `instance` (string or null).

`decision resolve TASK build.ok approved --yes` needs no change: gate IDs are strings.

### 9.3 Bootstrap

`build_workflows()` uses `usage=WorkflowUsage(PinRegistry(layers), WorkflowReferenceUsage(layers[0].root, layers[1].root))`. `build_steps()` is unchanged.

## 10. Errors and metadata (all existing codes; no new classes)

| Code | When | Metadata |
| --- | --- | --- |
| `invalid_workflow` | unknown workflow or version, cycle, bad `with`, rename, clash, unresolved input, shape/`uses` mismatch | `{"errors": [{"node", "line", "message"}]}`; `node` is the flat path for nested nodes (`build.spec`), `None` for workflow-level problems |
| `invalid_workflow` (T3 cycle) | a@1 uses b@1 uses a@1 | message contains `a@1 -> b@1 -> a@1`; node is the using node (`n`) |
| `promotion_refused` | a sub-workflow is not tested | `{"drafts": ["inner@1"]}` |
| `in_use` | a workflow file or a task pins the version | `{"pinned_by": {"inner@1": ["workflow:outer@1", "task:p"]}}` |
| `invalid_usage` | unknown `--expand` path | `{"valid": [...]}` |
| `invalid_plan` | a plan edge names a private inner output | existing issue `"<ref> declares no output 'x'"` |
| `workflow_gate` (existing) | `plan create --no-hitl` with an open inner decision | `{"decisions": ["build.choose"]}` |

## 11. Storage

- **Bindings and new task fields** live in the task document as JSON through `TypeAdapter(Task)`, in both the file backend (`task.json`) and SQLite (`tasks.document`). No schema or table changes.
- New fields: `StepDefinition.bindings`, `Task.exports`, `WorkflowPin.instances`. All default (None, None, `{}`).
- **Old records:** a document without these keys validates to the defaults, so an old task loads and briefs exactly as before (T12). A flat task created after this change writes the keys as null or `{}` and behaves identically.
- A record written by the new code is readable by older code, because stdlib-dataclass validation ignores unknown keys (rollback safe, not required).
- The pin and run registries keep their layout: one pin file and one run file per workflow version and task.

## 12. Edge cases (rules)

| Case | Rule |
| --- | --- |
| Published output whose producer sits on a skipped branch | No new validation. The binding stays; `artifacts()` omits the input when the producer has not delivered; the brief shows `(not provided)`, as today for branch-conditional producers (D-010). Plans already refuse a conditional producer. |
| Exit on a skipped branch | The outer successor `requires` every exit. `Task._unfinished` ignores skipped dependencies, and `skipped` needs every dependency skipped, so the successor runs once any exit is done. At least one exit is never skipped (every branch reaches an exit). |
| Workflow node on a skipped outer branch | The outer gate's `branches` map to the node's entries, so `drops` plus transitive `requires` skip every inner node and gate. |
| Workflow node as loop target | The loop targets map to its entries. `_reopen` follows `requires` successors, so every inner node and gate is reopened (T11). |
| Inner loop | Targets are inner flat IDs; reopening stays inside the instance. The outer nodes keep their generation. |
| Sub-workflow whose entry is a gate | The entry gate's `requires` is the node's outer `requires`; labelled outer branches target it. Under `--no-hitl` an approval entry passes through `settle`; a decision entry follows the normal open-decision rule. |
| Prefix collision | Impossible by construction: `NODE_ID` forbids `.` in node keys, so a dotted ID cannot equal a top-level key, a workflow node never becomes a step, and each instance path is unique. `expand` asserts ID uniqueness. Split children are checked by `Task.split` against existing IDs. |
| Mermaid ID collision (`build__spec` literally) | Section 1.3: literal IDs are reserved first; the dotted path gets `build__spec_2`. |
| Same sub-workflow twice | Clash error naming the output and both nodes; renames `outputs: {y: y_a}` and `{y: y_b}` fix it. Steps `a.use` and `b.use`; a step definition reading `y_a` is bound to `Binding("a.use", "y")`. |
| Rename of a name the sub-workflow does not publish | `invalid_workflow` naming it (T6). |
| Param forwarding | `params.X` needs X in the enclosing workflow with the same type. A literal such as the text `params.x` cannot be used as a str value (Q-007). |

## 13. Import-linter

No new cross-context import is needed.
- `composition.py` and `drawing.py` (workflow domain) import only workflow entities and `shared` modules.
- `workflow_adapter.py` (planning infrastructure) already imports `workflow.application` and `workflow.domain.services.brief`; it now also imports `workflow.domain.services.composition`. No contract forbids it.
- `task_drawing_handler.py` (planning application) imports only `shared.mermaid_draw`, which is yaml-free.
- The CLI commands import only application handlers and DTOs.

One contract is added to `pyproject.toml` (S1) so the drawing module stays yaml-free:

```toml
[[tool.importlinter.contracts]]
name = "Drawing primitives are independent of yaml and the diagram parser"
type = "forbidden"
source_modules = ["orca_planner.shared.mermaid_draw"]
forbidden_modules = ["yaml", "orca_planner.shared.mermaid"]
```

The existing "task aggregate does not know plans" contract still holds: `task.py` adds `Binding` (from `step.py`) and nothing from `plan.py`.

## 14. Decisions and alternatives rejected

| ID | Decision | Rejected alternative and why |
| --- | --- | --- |
| D-001 | Expansion lives in `WorkflowCatalog.compile`, driven by a pure domain service `composition.py` in the workflow context; the task stays flat. | Nested tasks or runtime knowledge of nesting: the spec says the task is flat, and every task rule (`requires`, skip, reopen) already works on flat IDs. Doing it in the planning domain: it would import workflow concepts. |
| D-002 | Static `bindings` (input -> producer step + producer output name), computed once and stored on `StepDefinition`; `None` means today's lookup. Only composed workflows get bindings. | Recomputing contexts at brief time: needs the workflow store at read time and breaks when versions are deleted. Binding every flat task: changes every stored record and risks AC13. |
| D-003 | An input absent from `bindings` means `request` or a plan import. No "import" binding kind. | An explicit import binding: needs plan knowledge at compile time, which `catalog.compile` does not have. |
| D-004 | `Task.exports` stores global-context names as tuples of Bindings; `None` is legacy. | Deriving exports from step `outputs`: wrong under renames and private outputs. A single Binding per name: loses today's ambiguous-producer detection. |
| D-005 | `WorkflowPin.instances` (path -> `id@v`) is the one stored record of nesting. It gives pins, drawing groups, brief titles and run records. | A separate instance table or task field: more state for the same information. Deriving from step IDs alone: cannot know which workflow produced a subgraph. |
| D-006 | The node kind `workflow` is added to `WorkflowNode.kind` only (new `NodeKind`); `Step definition.kind` stays `StepKind`. `uses` stays a `StepRef`, `reference` gives the text form. | Adding `workflow` to `StepKind` (lets a step definition be a workflow). A separate `WorkflowRef` type threaded everywhere: more churn for no benefit. |
| D-007 | Inputs resolve outward only for names an instance declares in `inputs`; nearest context wins; `request` falls through to the task. | Letting an inner step definition see the whole outer context: no interface, and an undeclared dependency would break silently when the outer changes. |
| D-008 | Only a published output with the clash rule (at least one workflow-node producer) is refused; step definition vs step definition stays legal. | Refusing every duplicate: breaks existing workflows (AC13). |
| D-009 | Validation is split: node-local rules in `Workflow.problems` (with an optional `flows` lookup), tree-wide rules in `composition.check_tree`. `missing_inputs` is skipped for composed workflows. | One big method in the entity: the entity cannot see other workflows. All in the service: loses the existing standalone entity checks. |
| D-010 | No new validation for a published output produced on a conditional branch; the input is omitted at run time as today. | Refusing it at validate time: today's workflows already allow branch-conditional producers, and it would change AC13. |
| D-011 | Cycle detection is by workflow ID on the chain, any version. | Detecting only exact `id@v` repeats: allows `a@2` using `a@1`, which the spec's "any version" excludes. |
| D-012 | `delete` of a version referenced by a workflow file always refuses (not overridable by `--force`); task pins stay overridable. | `--force` overriding both: leaves dangling references in workflow files. Making task pins non-overridable: changes existing behaviour. |
| D-013 | Run records are per distinct workflow version, aggregated over instances (finished = all, verified = any), recorded when the task finishes. | A record per instance path: the registry filename is the task ID, so instances would overwrite each other. |
| D-014 | Drawing primitives live in new `shared/mermaid_draw.py`; parsing stays in `shared/mermaid.py`. | Putting rendering in `mermaid.py`: it imports yaml, so planning application importing it breaks the yaml contract indirectly. Moving `diagram_start` out of `mermaid.py`: touches three parsers for no gain (Q-008). |
| D-015 | The CLI validates `--expand` against `paths` returned by the DTO. | Raising `invalid_usage` from application code: `InvalidUsage` is an interface exception. |
| D-016 | `task show` draws only tasks with nested instances (`mermaid`, `pins`, `instances`, `paths` empty otherwise). | Drawing every task: a new output for manual tasks, with split children and harness nodes to design. |
| D-017 | Mermaid ID collisions are resolved at draw time (literal IDs first, `_2` suffix for the dotted path). | Forbidding `__` in node keys: breaks existing workflows. Escaping real `__`: changes IDs people already read in drawings. |
| D-018 | `[[...]]` is refused in harness and plan parsers through a default `workflows=False` flag in `parse_flowchart`. | Editing both parsers: more files for the same error. |
| D-019 | `Task.seal` verifies that every binding and export names an ancestor step declaring that output. | Trusting the compiler: a hand-written or corrupt harness could bind to a non-upstream step. |
| D-020 | `verified_in` counts step definition id `verify` or profile `verify`, for composed tasks only; flat tasks keep the old rule. | Widening everywhere: changes run statistics of existing workflows (AC13). Keeping the old rule: T10 cannot pass. |

## 15. Architecture checks

| Decision | Skill rule (reference file) | Evidence |
| --- | --- | --- |
| D-001 | Layers / hexagonal: domain logic independent of infrastructure | `composition.py` imports only workflow entities and `shared`; no `yaml`, no `planning`; `workflow_adapter.py` only maps `Expansion` to DTOs. |
| D-002, D-003 | Tactical patterns: aggregate keeps its own invariants | `Task.artifacts`, `_missing_inputs`, `seal` read `definition.bindings`; `task.py` imports no workflow module. |
| D-004, D-005 | Bounded contexts: cross-context links by contracts/DTOs | `Binding` exists in both contexts as separate dataclasses; the adapter converts; no planning-to-workflow domain import except in infrastructure. |
| D-006, D-009 | Layers: entity vs service | `Workflow.problems` has no import of `composition`; `check_tree` is called only from `WorkflowService.check`. |
| D-012 | Error model: typed errors and metadata | `ItemInUse` with `pinned_by` keyed `inner@1`; test T10. |
| D-014 | Project topology: shared kernel stays small | `shared/mermaid_draw.py` has only drawing types and `render`; import-linter contract in section 13 passes. |
| D-015 | Interface adapter contract: interface errors stay at the edge | `InvalidUsage` raised only in `interfaces/cli/commands/*`; `grep InvalidUsage` finds no application or domain use. |
| D-016 | Interface adapter contract: DTOs for output | `ShowTaskHandler` returns `TaskDto`; the CLI builds `TaskResponse` from it. |
| D-018 | Review | `parse_flowchart` default refuses `[[`; harness and plan parser files unchanged. |
| Persistence | Tactical patterns: repositories hide storage | No change in `persistence/*`; test: old JSON without the new keys loads. |
| Import-linter | Layers | `lint-imports` passes with the added contract; no new forbidden import. |
| Not applicable | Review checklist items about deployment shape, FastAPI, telemetry | Single CLI service; no HTTP, worker or telemetry change. |

## 16. Test traceability (what makes each assertion possible)

- **T1, T2:** `Expansion` entry/exit wiring, flat IDs, `WorkflowPin.instances`, `TaskDto.pins`.
- **T3:** `build_tree` cycle rule, `check` unknown workflow or version, node = using node key.
- **T4:** `resolve_input` plus bindings plus `Task.artifacts`; shadowing from step definition 1 of 2.4.
- **T5:** step definition 4 of 2.3 with the private-output rule.
- **T6:** clash rule, rename validation, `Binding(step, output)`.
- **T7:** `values(child)` forwarding and `FlatNode.params` for `resolve`.
- **T8:** gate IDs with dots; `composition.unresolved_decisions`; `Task.seal` decisions metadata.
- **T9:** `render` with `expand`, `mermaid_ids`, `paths`, `aggregate`, `InvalidUsage` metadata `valid`.
- **T10:** `drafts` check, tree export, `WorkflowUsage`, `verified_in`.
- **T11:** unchanged `_reopen`; see Q-001 for the generation numbers.
- **T12:** all new fields default; flat workflows compile identically.

## 17. Open questions

- **Q-001 (conflicts with test-designs.md T11).** `Step.generation` starts at 1 and `_reopen` adds 1. After one outer loop, reopened steps have generation 2 (not 1), and an untouched outer `intake` stays at 1 (not 0). Please correct T11, or confirm that the tests read a different value.
- **Q-002 (conflicts with existing code).** `Task.verified` uses step definition id `verify`, but T10's `check` step definition has profile `verify` and a different ID. I widened the rule to step definition id or profile, for composed tasks only (D-020). Confirm, or confirm a wider change for all tasks.
- **Q-003.** A plan import can feed an inner step definition only if the top workflow declares that name in `inputs:`; the compile tolerance applies to top-level step definitions only (the old error wording). Confirm, or allow any unresolved nested input to be a plan import.
- **Q-004.** `pins`, `instances`, `mermaid` and `paths` are empty for flat tasks, so existing `task show` output is unchanged. Confirm that a task without sub-workflows needs no drawing.
- **Q-005.** `workflow delete --force` overrides task pins but not a referencing workflow file. Confirm.
- **Q-006.** Cycle detection is by workflow ID, so `a@2` using `a@1` is refused. Confirm.
- **Q-007.** A `with:` value is a forwarded param whenever it starts `params.`; there is no escape for a literal str with that text. Step definition nodes keep literal-only `with:`. Confirm both.
- **Q-008.** The new `shared/mermaid_draw.py` departs from "Mermaid syntax only in `shared/mermaid.py`" because `mermaid.py` imports yaml. Confirm, or choose moving `diagram_start` out of `mermaid.py` so one module can hold both.
- **Q-009.** Run records aggregate over repeated instances of one version (finished = all, verified = any), and only when the whole task finishes. A sub-workflow whose instance is entirely on a skipped branch can therefore never pass. Confirm.