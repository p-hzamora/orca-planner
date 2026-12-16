# Contract: plans

Status: proposed. Once sealed it changes only by reopening the `contract` step definition.

Inputs: `request.md`, `spec.md`, `decomposition.md`, `test-designs.md`, and the existing `planning` code (`Task`, `CreateTaskHandler`, `WorkflowHandler`, `IWorkflowCatalog`, `IPlanningUnitOfWork`, `build()` in the instructions handler, `StepBriefHandler`, `shared.mermaid`, both persistence adapters, `pyproject.toml` contracts).

Conventions used below:
- A step reference is `task:step`, for example `api:contract`.
- A whole-plan reference is `task:*`, which means the task has not reached review yet.
- Step and node IDs never contain `:`.
- Signatures are Python 3.14.

## 0. Decomposition reconciliation (read first)

Three things in `decomposition.md` cannot hold as written. The step IDs and the DAG stay the same, but the write paths change.

1. **`Task` must change.** `Task.seal()` refuses any step definition input that no earlier step produces. A consumer task's imported input would therefore fail to compile. A `Task` needs an `imports` field and a few public read helpers (section 1.1). `task.py` is in no step's write set today.
2. **`InvalidPlan` is raised by P1.** P1 writes the domain model, so it needs the error class. P6 currently owns `exceptions/planning_errors.py`.
3. **Ports and DTOs have no owner.** The repository protocols, the unit-of-work type, the DTOs, the parser port and the bootstrap wiring are not in any step.

Corrected write sets. The signatures in this document are sealed, so P2, P3, P5 and P6 can be coded against them while P4 is still in progress. Only their integration tests need P4's implementation.

| Step | Writes (additions marked +) |
| --- | --- |
| P1 | `planning/domain/entities/plan.py`; **+** `planning/domain/entities/task.py`; **+** `planning/domain/repositories/i_plan_repository.py`; **+** `planning/domain/repositories/i_planning_repository.py`; **+** `planning/application/ports/transactions/i_planning_unit_of_work.py`; **+** `exceptions/planning_errors.py`; **+** `pyproject.toml` (one import-linter contract) |
| P2 | `…/commands/compile_plan_handler.py`; `…/inbound/plan_parser.py`; **+** `…/application/ports/i_plan_parser.py`; **+** `…/application/dtos/plan_dto.py` |
| P3 | `…/outbound/persistence/*` (both adapters, plan storage and read side); **+** `…/application/ports/read_repositories/i_plan_read_repository.py` and `read_repositories/__init__.py` |
| P4 | `…/domain/services/plan_readiness.py`; `…/commands/workflow_handler.py` |
| P5 | `…/queries/step_brief_handler.py`; **+** `…/application/dtos/brief_dto.py` |
| P6 | `interfaces/cli/commands/plan_commands.py`, `instructions_commands.py`, `responses/*` (`plan_response.py` new, `instructions_response.py` and `brief_response.py` changed); **+** `…/queries/show_plan_handler.py`, `plan_instructions_handler.py`, `instructions_handler.py`; **+** `…/application/dtos/instructions_dto.py`; **+** `interfaces/cli/bootstrap.py`, `interfaces/cli/app.py` |

`shared/mermaid.py` is **not** changed (see section 5).

## 1. Domain

All of it lives under `src/orca_planner/bounded_context/planning/domain/`. It imports no library code, no `yaml` and no Typer.

### 1.1 Additions to `Task` (`entities/task.py`, P1)

`Task` still never reads another task. It only learns the names of inputs that something outside it supplies.

```python
@dataclass
class Task:
    ...  # existing fields unchanged
    # Step definition inputs another task hands over through a plan link. No step of this task
    # produces them. Sorted and unique. Empty for every task outside a plan.
    imports: tuple[str, ...] = ()

    def compile(
        self,
        definitions: list[StepDefinition],
        gates: dict[str, Gate],
        imports: tuple[str, ...] = (),
    ) -> bool:
        """As today, with `imports` stored before sealing. Same harness and same imports
        again returns False; the same harness with different imports raises WorkflowGate."""

    # _missing_inputs: `produced` starts as {"request", *self.imports}.

    def producers(self, output: str) -> tuple[str, ...]:
        """Workflow-defined steps (split_from is None) that declare `output`, in step order."""

    def importers(self, name: str) -> tuple[str, ...]:
        """Leaf steps (no children) that need imported input `name`.

        A step needs it when `name` is in its step definition inputs, or in the inputs of any step in
        its `split_from` chain, and no in-plan ancestor of the step produces `name`.
        """

    def delivery(self, key: str) -> dict[str, str] | None:
        """Outputs a step delivered (children merged for a split parent); None until then."""

    def order(self) -> list[str]:
        """Public form of `_order`: every node in dependency order."""

    def ancestors(self, key: str) -> frozenset[str]:
        """Public form of `_ancestors`."""

    def conditional(self, key: str) -> bool:
        """True when the node is skipped, or has an unresolved decision gate among its
        ancestors, so it may never run."""
```

Invariant added: `imports` is fixed when the task is sealed. A sealed task never changes its imports.

### 1.2 Value objects and aggregate (`entities/plan.py`, P1)

```python
PLAN_ID = TASK_ID  # same grammar as task IDs: lowercase, 1-64, path-safe


@dataclass(frozen=True, slots=True, kw_only=True)
class Link:
    """Task `consumer` takes `output` of task `producer`; output None means the whole task."""

    producer: str
    consumer: str
    output: str | None = None

    @property
    def whole_task(self) -> bool:
        """An unlabeled edge: the consumer starts only after the producer reaches review."""


@dataclass(frozen=True, slots=True, kw_only=True)
class PlanIssue:
    """One problem found while validating a plan. Never raised alone."""

    message: str
    task: str | None = None
    node: str | None = None  # a decision or step node inside the task
    output: str | None = None

    def as_error(self) -> dict[str, object]:
        """{"task", "node", "output", "line": None, "message"}; the parser adds `line`."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Plan:
    """A sealed set of tasks linked by outputs. Immutable: a change means a new plan."""

    id: str
    hitl: bool  # one value for every task in the plan
    tasks: tuple[str, ...]  # task IDs in file order (first appearance in the diagram)
    links: tuple[Link, ...]  # deduplicated, in file order; one link per output

    @classmethod
    def check(cls, tasks: Sequence[str], links: Sequence[Link]) -> list[PlanIssue]:
        """Structural issues, all of them."""

    @classmethod
    def create(
        cls, plan_id: str, *, hitl: bool, tasks: Sequence[str], links: Sequence[Link]
    ) -> Plan:
        """Validate the ID, then `check`; raise InvalidPlan listing every issue."""

    def check_outputs(self, tasks: Mapping[str, Task]) -> list[PlanIssue]:
        """Link issues against tasks compiled with this plan's imports."""

    def order(self) -> tuple[str, ...]:
        """Topological order of tasks, ties broken by position in `tasks`."""

    def imports_of(self, task: str) -> tuple[str, ...]:
        """Sorted unique outputs the task consumes; the value for `Task.imports`."""

    def links_into(self, task: str) -> tuple[Link, ...]: ...

    def same_as(self, other: Plan) -> bool:
        """Same id, hitl and tasks in the same order, and the same set of links."""
```

**Invariants.**

`Plan.create` raises `EmptyDocument` or `InvalidIdentifier` for the ID, as `Task.create` does. `Plan.check` reports every one of these:
1. At least one task.
2. Every task ID matches `TASK_ID` and is unique.
3. Every link endpoint is a listed task. A link from a task to itself is refused.
4. A labeled link has a nonblank output.
5. The task graph (all links, labeled or not) has no cycle. **Every task on a cycle** gets one issue, `"is part of a dependency cycle"`, so a three-plan cycle names a, b and c.

`Plan.check_outputs` reports, per link with an output, using `Task.producers`, `Task.importers`, `Task.conditional` and `Task.workflow.ref`:
- **Unknown output.** The producer has no step declaring it. Issue: `task=producer`, `output=…`, message `"<workflow ref> declares no output '<output>'"`. For example `"producer@1 declares no output 'nope'"`. No further checks run for this link.
- **Ambiguous output.** More than one producer step. Message: `"output 'x' is declared by steps [...] of <ref>; a link needs exactly one producing step"`.
- **Unreliable producer.** The one producer step is `conditional`. Message: `"output 'x' comes from step 't', which may not run (skipped branch or open decision)"`.
- **Unused link.** `tasks[consumer].importers(output)` is empty. Issue: `task=consumer`, message `"no step takes input 'x'"`.

A plan is valid only if all of these hold, so a sealed `Plan` can never contain a cycle.

## 2. Domain service: cross-plan readiness

File: `domain/services/plan_readiness.py` (P4). Pure functions with no I/O and no mutation.

```python
@dataclass(frozen=True, slots=True)
class StepRef:
    task: str
    step: str  # "*" means the whole task

    def __str__(self) -> str: ...  # "task:step"
    @classmethod
    def parse(cls, text: str) -> StepRef: ...


@dataclass(frozen=True, slots=True)
class ImportedInput:
    name: str
    source: StepRef  # the producing step
    reference: str  # that step's archived output from its completed attempt


def cross_blockers(plan: Plan, tasks: Mapping[str, Task]) -> dict[str, tuple[str, ...]]:
    """For every pending leaf step `task:step` with cross-plan blockers, the refs it waits for.

    `tasks` holds every task of the plan as read. Steps with no cross-plan blocker are
    absent. Skipped, split-parent, claimed, failed and completed steps are absent.
    """


def cross_blockers_of(
    plan: Plan, tasks: Mapping[str, Task], task_id: str, step_id: str
) -> tuple[str, ...]: ...


def plan_ready(plan: Plan, tasks: Mapping[str, Task]) -> tuple[str, ...]:
    """`task:step` of every step that is locally ready and has no cross-plan blocker,
    in plan order."""


def imported_inputs(
    plan: Plan, tasks: Mapping[str, Task], task_id: str, step_id: str
) -> dict[str, ImportedInput]:
    """The step's imported inputs, each resolved to the producing step's archived output.

    Raises WorkflowGate("Step 't' is waiting on [...]") when a producer has not completed.
    """
```

**Precondition.** Every task listed by the plan is in `tasks`. The adapter loading them raises `InvalidTask` if one is missing; the service does not check.

### 2.1 Blockers

For a pending leaf step T in task P, the cross-plan blockers are the union of three groups, listed in this order and without duplicates.

1. **Imports.** For each `Link(a, P, out)` with `out` not None, in `plan.links` order: if T is in `tasks[P].importers(out)`, or inherits the import from a split parent, then the producer is the single step `p = tasks[a].producers(out)[0]`. The blocker `a:p` stands until `tasks[a].status(p) == "completed"`. A split child inherits the waits of every step in its `split_from` chain.
2. **Whole-plan links.** For each `Link(a, P, None)`, in plan order: the blocker `a:*` stands until `tasks[a].finished`. It applies to **every** step of P. Gates of P are not blocked.
3. **Write conflicts across tasks**, in plan order (rule below).

### 2.2 Plan order and the write-conflict rule

**Order key.** `key(P, t) = (plan.order().index(P), tasks[P].order().index(t))`.

**The graph G.** Its nodes are `(task, node)` pairs. Its edges, always from a step to what it must wait for, are:
- (a) the in-plan `requires` of steps and gates;
- (b) an import edge from each importer to the producing step of that link;
- (c) for each whole-plan link `a -> P`, an edge from every step of P to every step of a.

`ancestors_G(x)` is everything reachable from `x` along these edges.

**The rule.** T in P with non-empty `writes` waits for U in Q ≠ P when all of the following hold:
1. U is a leaf step, not skipped, with `writes` that overlap T's under `shared.paths.conflicts`.
2. `key(U) < key(T)`.
3. U is not in `ancestors_G(T)` and T is not in `ancestors_G(U)`, so no link already orders them.
4. `tasks[Q].status(U) != "completed"`.

The blocker is the ref `Q:U`. A failed U is not completed, so it keeps blocking.

**No cycles.** Every wait edge in groups 1 to 3, and every in-plan wait, points to a strictly smaller `key`. Imports and whole-plan links point to an earlier task in `plan.order()`. Conflict waits point to an earlier key by rule 2. In-plan waits point to an earlier node in `Task.order()`. A relation that strictly decreases a total order cannot contain a cycle.

### 2.3 Failure propagation

There is no special case. A failed step is unfinished, so the rules above give:
- A failed producer of `contract` keeps `api:contract` in the blockers of each importer of `contract`.
- Every later step of that consumer task waits on its predecessor through in-plan `requires`, so the block reaches the consumer task's downstream steps transitively.
- Tasks that neither import from the failed step nor conflict with it by write overlap are unaffected. That is AC6.
- A write-conflict wait on a failed step blocks the later step exactly as the in-plan rule does today. The spec says "exactly the steps that consume its outputs". This also blocks conflict-ordered successors, which are ordered rather than consuming (see D-009).

`retry` followed by `complete` clears the blockers. The next read reflects it, because no state is cached.

## 3. Application

All of it lives under `planning/application/`.

### 3.1 Commands and queries

```python
# handlers/commands/compile_plan_handler.py
@dataclass(frozen=True)
class CompilePlan:
    text: str  # the plan file's contents
    base: Path  # the plan file's directory; relative request paths resolve against it


@dataclass
class CompilePlanHandler:
    uow: IPlanningUnitOfWork
    catalog: IWorkflowCatalog
    parser: IPlanParser

    async def handle(self, command: CompilePlan) -> PlanDto: ...
```

`CompilePlanHandler.handle` runs in this order:

1. `spec = parser.parse(text, base)`. Syntax problems raise `InvalidPlan`.
2. Structural issues from `Plan.check(...)`, collected. Nothing raises yet.
3. For each task: `catalog.compile(ref, params)`, then `Task.create(id, request, hitl=spec.hitl, workflow=WorkflowPin(...))`, then `task.compile(defs, gates, imports=plan_imports)`.
   - Any `PlannerError` raised for a task becomes an issue with `task=<id>`.
   - A `WorkflowGate` whose metadata has `decisions` becomes one issue per decision, with `task` and `node` set. This enforces the HITL rule: with `hitl: false`, an open decision refuses the whole plan.
4. `plan.check_outputs(tasks)`, collected.
5. If any issue exists, raise `InvalidPlan` once. Nothing was written. Each issue gets its `line` from the parser's node or link lines when known.
6. Open `uow.write(create=True)` and do the following inside it:
   - **Existing plan.** `find_plan(id)`: if it exists, compare with `Plan.same_as` and, for each task, the tuple `(request, hitl, workflow, imports)` as `CreateTaskHandler` does. If all match, return the `PlanDto` with outcome `"unchanged"`. Otherwise raise `PlanExists`.
   - **Task ID collisions.** For each task ID, check `find` and `plan_of`:
     - A task that belongs to another plan is an issue: `"task 'x' already belongs to plan 'y'"`.
     - A task with different inputs is an issue: `"task 'x' already exists with different inputs"`.
     - A task with equal inputs and no plan is **adopted**: it is not overwritten. This makes a compile retry safe after a crash between task writes and the plan write (section 8).
   - Raise one `InvalidPlan` if any collision issue exists.
   - `catalog.pin(ref, task_id)` for each new task, before saving, as `CreateTaskHandler` does.
   - For each new task: `save(task)` and `log(task.id, transitions(None, task))`.
   - `save_plan(plan)`.
   - Return `PlanDto.from_plan(plan, tasks, "saved")`.

```python
# handlers/queries/show_plan_handler.py
class ShowPlan(FrozenObject):
    plan_id: str


@dataclass
class ShowPlanHandler:
    repository: IPlanReadRepository

    async def handle(self, query: ShowPlan) -> PlanDto: ...  # raises UnknownPlan


# handlers/queries/plan_instructions_handler.py
class PlanInstructions(FrozenObject):
    plan_id: str


PLAN_PROTOCOL: tuple[str, ...]  # PROTOCOL with `instructions --plan PLAN`; one extra
# rule: each step definition names its `task`, and every command
# already carries that task's ID


@dataclass
class PlanInstructionsHandler:
    repository: IPlanReadRepository

    async def handle(self, query: PlanInstructions) -> PlanInstructionsDto: ...
```

`PlanInstructionsHandler.handle` does the following:
1. `dto = await repository.plan(id)`. Its per-plan blockers are already merged and qualified (see 3.2).
2. For each task in plan order, `build(dto.tasks[p], done=False)`.
3. Set `task=p` on every step definition and every blocked entry.
4. Qualify any `waiting_for` entry that has no `:` as `p:<entry>`.
5. Concatenate the results.
6. If no step definitions and no blocked entries remain, add one step definition `StepDto(kind="done", task=None, node=None, title="Plan complete", commands=("orca-planner plan show <id> --json",), options={}, blocked_by=())`.

`build` in `queries/instructions_handler.py` changes to `def build(task: TaskDto, *, done: bool = True) -> InstructionsDto`. With `done=False` it never emits the per-plan `done` step definition. The single-plan path is unchanged.

`TaskInstructionsHandler`, `task show` and `step brief` for a task inside a plan stay plan-local. They may list as ready a step that `claim` will refuse (see D-007).

### 3.2 DTOs

```python
# dtos/plan_dto.py
@dataclass(frozen=True)
class LinkDto:
    producer: str
    consumer: str
    output: str | None
    line: int | None = None  # set by the parser only; None in stored views


class TaskSpecDto(FrozenObject):
    id: str
    request: str  # the request text, already read from its file
    workflow: str  # NAME or NAME@VERSION
    params: dict[str, str] = {}
    line: int | None = None


class PlanSpecDto(FrozenObject):
    id: str
    hitl: bool
    tasks: tuple[TaskSpecDto, ...]  # diagram order
    links: tuple[LinkDto, ...]  # one per output; `output=None` for an unlabeled edge


@dataclass(frozen=True)
class PlanDto:
    id: str
    hitl: bool
    order: tuple[str, ...]  # plan order
    links: tuple[LinkDto, ...]
    tasks: dict[str, TaskDto]  # keyed in plan order (see note)
    ready: tuple[str, ...]  # "task:step", plan order
    blocked: dict[str, tuple[str, ...]]  # "task:step" -> every blocker, qualified
    done: bool  # every task finished
    outcome: Literal["saved", "unchanged", "current"]

    @classmethod
    def from_plan(
        cls,
        plan: Plan,
        tasks: Mapping[str, Task],
        outcome: Literal["saved", "unchanged", "current"],
    ) -> Self: ...
```

Note on `PlanDto.tasks`: each value is a `TaskDto` built with `TaskDto.from_task(task, "current")` and then adjusted.
- `StepDto.blockers` holds the in-plan blockers plus the cross-plan blockers, **all qualified** as `task:node`.
- `TaskDto.ready` holds the plan-ready bare step IDs.

```python
# dtos/instructions_dto.py (additions)
class StepDto(FrozenObject):
    ...
    task: str | None = None        # set only in plan instructions

class BlockedDto(FrozenObject):
    ...
    task: str | None = None

class PlanInstructionsDto(FrozenObject):
    plan_id: str
    protocol: tuple[str, ...]
    step definitions: tuple[StepDto, ...]
    blocked: tuple[BlockedDto, ...]

# dtos/brief_dto.py (additions; P5)
class BriefDto(FrozenObject):
    ...
    imports: dict[str, str] = {}   # input name -> "task:step" that produced it

class ImportedInputsDto(FrozenObject):
    inputs: dict[str, str]         # input name -> archived output reference
    sources: dict[str, str]        # input name -> "task:step"
```

## 4. Ports

### 4.1 Repositories and unit of work (domain and application)

```python
# domain/repositories/i_plan_repository.py
class IPlanRepository(Protocol):
    async def find_plan(self, plan_id: str) -> Plan | None: ...
    async def save_plan(self, plan: Plan) -> None: ...
    async def plan_of(self, task_id: str) -> Plan | None:
        """The plan the task belongs to, if any."""


# domain/repositories/i_planning_repository.py
class IPlanningRepository(ITaskRepository, IPlanRepository, Protocol): ...


# application/ports/transactions/i_planning_unit_of_work.py
class IPlanningUnitOfWork(Protocol):
    def write(
        self, *, create: bool = False
    ) -> AbstractAsyncContextManager[IPlanningRepository]: ...
```

`ITaskRepository` is unchanged. The existing handlers use only `find`, `save` and `log`, so they keep working with the combined type.

### 4.2 Plan read repository (application)

```python
# application/ports/read_repositories/i_plan_read_repository.py
class IPlanReadRepository(Protocol):
    async def plan(self, plan_id: str) -> PlanDto:
        """The plan, its tasks as read, and cross-plan readiness. Raises UnknownPlan."""

    async def imports(self, task_id: str, step_id: str) -> ImportedInputsDto:
        """Imported inputs of a step. Empty when the task is outside a plan or the step
        imports nothing. Raises WorkflowGate when a producer has not completed."""
```

The method name `plan` (not `show`) avoids a clash with `show` on the same adapter classes.

### 4.3 How claim and dispatch consult cross-plan blockers

Where: `WorkflowHandler.handle` in P4. `OrcaDispatchHandler` already calls it through `ReserveDispatch`, so dispatch is covered with no change.

Inside the existing `uow.write()` block, after `before = deepcopy(task)`:
1. `fresh = command.apply(task)` runs exactly as today.
2. If `fresh` is True and the command is `ClaimStep` or `ReserveDispatch`:
   - `plan = await repository.plan_of(task_id)`.
   - If `plan` is not None, load every other task of the plan with `repository.find`. A missing task raises `InvalidTask`.
   - Compute `blockers = cross_blockers_of(plan, {**others, task_id: before}, task_id, command.key)`. The pre-claim state `before` is used because only pending steps are evaluated.
   - If `blockers` is not empty, raise `WorkflowGate(f"Step {key!r} is waiting on {list(blockers)} in plan {plan.id!r}.", {"waiting_for": list(blockers), "plan": plan.id})`.
3. Nothing is saved when it raises: the file adapter buffers saves until commit, and SQLite rolls back.

The `before` state keeps replays idempotent. A repeated claim with the same assignment and worker returns `fresh=False` from `Task.claim`, so the cross check never runs for it. The `Task` aggregate never sees any other task. The lookup and loading happen on the repository, inside the same write lock or transaction, so the snapshot cannot change mid-check.

Cost: one plan lookup plus loading the plan's tasks per **fresh** claim.

For briefs, `StepBriefHandler` (P5) gains `plans: IPlanReadRepository | None = None`:

```python
brief = await self.repository.brief(task_id, step_id)
if self.plans is not None:
    imported = await self.plans.imports(task_id, step_id)
    brief = brief.model_copy(
        update={
            "inputs": {**brief.inputs, **imported.inputs},
            "imports": imported.sources,
        }
    )
```

This runs before the renderer, so the rendered brief shows imported inputs. AC8 follows from `ImportedInputsDto.inputs[name] = tasks[a].delivery(p)[name]`. That value is the archived path recorded in the completed attempt's evidence, so it is the exact producing attempt.

## 5. Plan file format and parser port

### 5.1 Port

```python
# application/ports/i_plan_parser.py
class IPlanParser(Protocol):
    def parse(self, text: str, base: Path) -> PlanSpecDto:
        """Raise InvalidPlan listing every syntax error. Reads each task's request file."""
```

Adapter: `infrastructure/inbound/plan_parser.py`, class `PlanParser`. It uses `yaml` and `shared.mermaid.parse_flowchart` and `diagram_start`. It does **not** call `check_branches`, which rejects labels on non-decision nodes. It does **not** call `check_cycles`, because cycles are reported by `Plan.check`. `shared/mermaid.py` is unchanged: the existing `_ARROW` regex already captures a label such as `contract, schema` as one string.

The parser maps each `Report` error from `node` to `task` and fills the `{task, node, output, line, message}` shape.

### 5.2 File

```yaml
version: 1              # optional; if present it must be 1
id: svc                 # PLAN_ID
hitl: false             # required boolean, for the whole plan
diagram: |
  flowchart TD
    api[API]
    backend[Backend]
    frontend[Frontend]
    api -->|contract| backend
    api -->|contract, schema| frontend
tasks:
  api:
    request: requests/api.md     # path, relative to the plan file's directory
    workflow: producer@1         # NAME or NAME@VERSION; required
    params: {}                   # optional; every value must be a string
```

Rules:
- Allowed top-level keys: `version`, `id`, `hitl`, `diagram`, `tasks`. Any other key is an error.
- Allowed keys per task: `request`, `workflow`, `params`. `request` and `workflow` are required.
- Every diagram node must have a `tasks` entry and every `tasks` entry must have a node.
- A task's workflow must be library-backed. Manual-decomposition tasks cannot join a plan, because links need declared outputs.
- Node IDs match `NODE_ID` (`[a-z][a-z0-9_-]*`). The node ID is the task ID.
- Only the `[label]` shape is allowed. `{...}` and `((...))` give the error `"task nodes use [label]"`.

### 5.3 Edge grammar

```
edge     := NODE "-->" [ "|" outputs "|" ] NODE          (chains allowed: a -->|x| b -->|y| c)
outputs  := output ( "," output )*                       (whitespace around each output is trimmed)
output   := [A-Za-z0-9_.-]+
```

- An unlabeled `a --> b` makes one `Link(a, b, None)`: b starts after the whole of a reaches review.
- `a -->|x, y| b` makes `Link(a, b, "x")` and `Link(a, b, "y")`.
- The same triple written twice collapses to one link.
- An empty piece (`x,,y` or a trailing comma) is the error `"empty output name"`. An output outside the grammar is the error `"invalid output name"`. An empty `||` label is the existing `"has an empty branch label"`.
- Both a labeled and an unlabeled edge between the same pair are kept as separate links.

## 6. CLI surface

Everything in `interfaces/cli/commands/` imports only application handlers and DTOs. Global options (`--store`, `--backend`, `--env-file`) are unchanged.

### 6.1 Commands

| Command | Arguments and flags | Effect |
| --- | --- | --- |
| `orca-planner plan compile FILE --yes [--json]` | `FILE`: the plan file. `--yes` is the same `YesOption` as `plan create`. There is no `--hitl`: the file decides. | `CompilePlan(text, base=FILE.parent)`; outcome `saved` or `unchanged` |
| `orca-planner plan show PLAN_ID [--json]` | | `ShowPlan` |
| `orca-planner instructions [TASK_ID] [--plan PLAN_ID] [--json]` | Exactly one of `TASK_ID` or `--plan`. Both or neither raises `InvalidUsage`. | `TaskInstructions` or `PlanInstructions` |

Reading `FILE` uses the existing `document(path)` helper, so an unreadable file raises `UnreadableDocument`.

### 6.2 JSON results

All results use the existing envelope `{"ok": true, "result": {...}}`.

`plan compile` and `plan show` (`PlanResponse`):

```json
{
  "id": "svc",
  "outcome": "saved",
  "hitl": false,
  "order": ["api", "backend", "frontend"],
  "links": [{"producer": "api", "consumer": "backend", "output": "contract"}],
  "done": false,
  "ready": ["api:contract"],
  "blocked": {"api:rest": ["api:contract"], "backend:use": ["api:contract"]},
  "tasks": {
    "api": {
      "next_step": "execution",
      "workflow": "producer@1",
      "finished": false,
      "ready": ["contract"],
      "steps": {"contract": {"status": "pending", "blockers": []}}
    }
  }
}
```

- `ready` and `blocked` keys are `task:step`. `blocked` lists every blocker of a pending leaf step, in-plan and cross-plan, qualified.
- `tasks[*].ready` holds bare step IDs that are plan-ready.
- `tasks[*].steps[*].blockers` is qualified.

`instructions --plan` (`PlanInstructionsResponse`):

```json
{
  "plan_id": "svc",
  "protocol": ["..."],
  "step definitions": [
    {"task": "api", "kind": "dispatch", "node": "rest", "title": "...", "commands": ["..."], "options": {}, "blocked_by": []},
    {"task": "backend", "kind": "dispatch", "node": "use", "title": "...", "commands": ["..."], "options": {}, "blocked_by": []}
  ],
  "blocked": [{"task": "backend", "node": "finish", "waiting_for": ["backend:use"]}]
}
```

- Step definitions are ordered by plan order of tasks, then task step order.
- The terminal step definition is `{"task": null, "kind": "done", "node": null, ...}`.
- In single-plan instructions, `StepResponse.task` and `BlockedResponse.task` are present and `null`. This is additive.
- `step brief` (`BriefResponse`) gains `imports: dict[str, str]` (`{"contract": "api:contract"}`), and `inputs` includes the imported names.

## 7. Error model

New classes in `exceptions/planning_errors.py` (P1):

| Class | Base | Code | HTTP hint | Raised by |
| --- | --- | --- | --- | --- |
| `InvalidPlan` | `DomainException` | `invalid_plan` | 422 | `Plan.create`, `PlanParser`, `CompilePlanHandler` |
| `PlanExists` | `ApplicationException` | `plan_exists` | 409 | `CompilePlanHandler` |
| `UnknownPlan` | `ApplicationException` | `unknown_plan` | 404 | plan read and show paths in both adapters |

```python
class InvalidPlan(DomainException):
    __error_code__ = "invalid_plan"
    next_steps = ("Fix the listed tasks and outputs and compile again; nothing was created.",)

    @classmethod
    def of(cls, errors: Sequence[Mapping[str, object]]) -> InvalidPlan:
        """Message: 'N plan error(s): <task>: <message>; ...'; metadata {"errors": [...]}."""


class PlanExists(ApplicationException):
    __error_code__ = "plan_exists"
    next_steps = ("Inspect it with 'orca-planner plan show PLAN_ID' or choose a new ID.",)


class UnknownPlan(ApplicationException):
    __error_code__ = "unknown_plan"
    __http_error__ = 404
    next_steps = (
        "Check the plan ID and --store path, or run 'orca-planner plan compile FILE --yes'.",
    )
```

**`InvalidPlan` metadata shape.** `{"errors": [{"task": str | None, "node": str | None, "output": str | None, "line": int | None, "message": str}]}`. The keys are always present, with `null` when not applicable.
- T1: `{e["task"] for e in errors} == {"a", "b", "c"}`.
- T2: exactly one error, `task="api"`, `output="nope"`, message `"producer@1 declares no output 'nope'"`.
- Open decision with `hitl: false`: `task` and `node` set.

**Missing store or plan.** A read of a plan in a store without it raises `UnknownPlan`, never `UnknownTask` or `StoreError`. That means a missing file-store directory, a missing SQLite database, and a missing `plans` table. This makes T1's `plan show cycle` return `unknown_plan`.

**Reused errors:**

| Existing error | Use here |
| --- | --- |
| `WorkflowGate` | A claim or dispatch refused for a cross-plan blocker, metadata `{"waiting_for": [...], "plan": id}`. Also a brief for a step whose producer has not completed. |
| `EmptyDocument`, `InvalidIdentifier` | Plan ID validation. |
| `InvalidTask` | A corrupt `plan.json`, or a plan listing a missing task. |
| `StoreError` | Write failures. |
| `UnknownTask` | Task commands as today. |
| `UnreadableDocument`, `InvalidUsage`, `ConfirmationRequired` | CLI argument and file errors. |

Exit codes follow the existing `exit_code_for`: `InvalidPlan`, `PlanExists` and `UnknownPlan` exit 1.

## 8. Storage

Plan state lives in the same store as its tasks. A plan stores only its identity, task IDs and links. Each task keeps its own request, workflow pin, imports and attempts.

### File backend

Layout: `<root>/plans/<id>/plan.json`, which is `TypeAdapter(Plan)` JSON. It has no event log.

```json
{"id": "svc", "hitl": false, "tasks": ["api", "backend"], "links": [{"producer": "api", "consumer": "backend", "output": "contract"}]}
```

- `find_plan` reads the buffered plan first, then the file.
- `plan_of` checks buffered plans first, then scans `plans/*/plan.json`.
- `commit()` stages the task documents and `plan.json` as temporary files, then renames the tasks first and the plan last.
- A crash mid-rename leaves ordinary tasks without a plan. A repeat compile adopts tasks with equal inputs and writes only the missing pieces.
- An invalid plan ID cannot reach disk, because the path comes from `PLAN_ID`.
- Reads never take the lock.

### SQLite backend

`write()` creates these tables with `IF NOT EXISTS` on every write, like `events`:

```sql
CREATE TABLE IF NOT EXISTS plans (id TEXT PRIMARY KEY, document TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plan_tasks (task_id TEXT PRIMARY KEY, plan_id TEXT NOT NULL);
```

- `save_plan` upserts `plans` and plain-`INSERT`s one `plan_tasks` row per task. A task in two plans violates the primary key and fails loudly.
- `plan_of` is `SELECT plan_id FROM plan_tasks WHERE task_id = ?`.
- Read paths catch `sqlite3.OperationalError` on a missing table and treat it as no plans. `plan(id)` then raises `UnknownPlan`.

### Transaction boundary

One `uow.write(create=True)` in `CompilePlanHandler` covers all task saves, all task event logs and `save_plan`.
- SQLite: one `BEGIN IMMEDIATE` transaction, so it is atomic.
- File: one exclusive lock, with the staged-then-renamed protocol above.

`catalog.pin` happens before saving, as in `CreateTaskHandler`. A stale pin only freezes a workflow version.

## 9. Import-linter

New modules and where they sit:

| Layer | Module |
| --- | --- |
| domain | `entities/plan.py`, `services/plan_readiness.py`, `repositories/i_plan_repository.py`, `repositories/i_planning_repository.py` |
| application | `dtos/plan_dto.py`, `handlers/commands/compile_plan_handler.py`, `handlers/queries/show_plan_handler.py`, `handlers/queries/plan_instructions_handler.py`, `ports/i_plan_parser.py`, `ports/read_repositories/i_plan_read_repository.py` |
| infrastructure | `inbound/plan_parser.py`, plan storage in the existing `outbound/persistence/*` adapters |
| interfaces | `cli/commands/plan_commands.py`, `cli/responses/plan_response.py`, bootstrap wiring in `cli/bootstrap.py` |

How each existing contract holds:
- **Planning dependencies point inward.** Interfaces import application. Infrastructure imports application and domain. Application imports domain and exceptions. Domain imports exceptions and `shared`. No new module imports upward.
- **Independent of CLI frameworks.** No new planning module imports Typer or click.
- **CLI commands only use the composition root.** `plan_commands.py` imports application handlers and DTOs, never planning `infrastructure` or `domain`.
- **Domain and application do not import the diagram parser or `yaml`.** `yaml` and `shared.mermaid` appear only in `inbound/plan_parser.py`. The handler sees only `IPlanParser`. `Path` is stdlib.
- **Library contracts.** Nothing new imports `library`. The handler uses `IWorkflowCatalog` only.

One contract is added to `pyproject.toml` (P1) so the aggregate does not learn plans:

```toml
[[tool.importlinter.contracts]]
name = "The task aggregate does not know plans"
type = "forbidden"
source_modules = ["orca_planner.bounded_context.planning.domain.entities.task"]
forbidden_modules = [
    "orca_planner.bounded_context.planning.domain.entities.plan",
    "orca_planner.bounded_context.planning.domain.services.plan_readiness",
]
```

## 10. Decisions and alternatives rejected

| ID | Decision | Rejected alternative and why |
| --- | --- | --- |
| D-001 | `Task` gains `imports: tuple[str, ...]` and public read helpers. It keeps no plan reference and never reads another task. | Leave `Task` untouched: impossible, because `seal()` refuses unsatisfied inputs. A `plan` back-reference on `Task` was rejected: it duplicates what the plan already knows and can drift. |
| D-002 | `Link` is one output per link (`output: str | None`). Comma labels expand to several links. | One link carrying a tuple of outputs: it breaks the decomposition's `Link(producer, output, consumer)` and complicates per-output checks. |
| D-003 | The plan stores only id, hitl, tasks and links. Idempotency compares those plus each task's `(request, hitl, workflow, imports)`. | Storing request text and workflow refs inside the plan: duplicates task state. Comparing task state: wrong, since a task that has progressed would stop matching and compile would stop being idempotent. |
| D-004 | One combined `IPlanningRepository` yielded by the unit of work. | Putting plan methods on `ITaskRepository` (bloats it). A second unit of work (loses the single-write guarantee). |
| D-005 | Cross-plan readiness is a pure domain service over loaded tasks. Claim checks it in `WorkflowHandler`, after `Task.claim` returns a fresh claim and using the pre-claim state. | Passing sibling tasks into `Task.claim` (the aggregate would read other tasks). Checking before `apply` (breaks idempotent replays of the same claim). |
| D-006 | A link whose producing step is skipped or sits behind an unresolved decision is refused at compile. An output declared by two or more steps is refused. An unused link is refused. | Allowing them: the consumer would wait forever on a step that never runs, or on an ambiguous source. This is a judgment call, not found in the skill or spec; reopen if wanted otherwise. |
| D-007 | `task show`, `instructions TASK` and `step brief` for a plan task stay plan-local. `claim` is authoritative, and `plan show` and `instructions --plan` are the plan views. | Making every task read load siblings: it changes the meaning of `TaskDto.ready` for ordinary tasks and widens the read path. The cost is that per-plan views can show a step as ready that claim refuses. P7 docs must say to use the plan views. |
| D-008 | An unlabeled edge blocks every step of the consumer with `producer:*` until the producer reaches review. Gates of the consumer are not blocked. | Blocking only root steps: steps behind a gate without prerequisites could start early. Blocking gates too: a person could not answer a decision early. |
| D-009 | Failure propagation has no special case. Unfinished covers failed, so conflict-ordered successors are blocked as well as consumers. | A separate "blocked by failure" state: spec item 7 says "exactly the steps that consume its outputs", but write-conflict ordering is an ordering rule and the in-plan rule already blocks on a failed earlier writer. The one-sentence deviation from the literal spec text is accepted. |
| D-010 | The parser reads request files (relative to the plan file) behind `IPlanParser.parse(text, base)`. | A separate file-reader port, or reading in the CLI before parsing: the request paths are only known after parsing. |
| D-011 | Plan-wide write ordering: plan order is the topological order of tasks, ties by file position, then `Task.order()`. A pair already ordered by the graph G is exempt. | Always serializing overlapping writes: it would add waits where a link already orders them. |
| D-012 | A task ID equals its diagram node ID. A task that already exists with different inputs, or belongs to another plan, is an `invalid_plan` issue. A task with equal inputs and no plan is adopted. | Prefixing task IDs with the plan ID: the tests and AC8 expect `tasks/api/...` and `api:contract`. Failing on any existing task: compile retries after a partial file commit would never succeed. |
| D-013 | The `InvalidPlan` error shape is `{task, node, output, line, message}` and is a `DomainException`. | Reusing `InvalidDiagram`: it uses `node` only and has no `output`. |
| D-014 | SQLite adds a `plan_tasks` table keyed by task ID. The file backend scans `plans/*`. | Scanning in both: SQLite can enforce one plan per task and look up in O(1) at no real cost. A shared index file for the file backend: more files to keep consistent. |
| D-015 | `shared/mermaid.py` is unchanged. | Teaching it a plan mode: unnecessary, since comma labels already parse and the splitting is plan syntax. |

Open points the implementer should know:
- Output names in links are limited to `[A-Za-z0-9_.-]+`. A library workflow that declares an output with other characters cannot be linked (judgment call).
- In `PlanDto` views, `StepDto.blockers` are qualified (`task:node`), unlike the plan-local `TaskDto` where they are bare. This is intentional and documented in section 3.2.
