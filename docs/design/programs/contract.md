# Contract: programs

Status: proposed. Once sealed it changes only by reopening the `contract` step.

Inputs: `request.md`, `spec.md`, `decomposition.md`, `test-designs.md`, and the existing `planning` code (`Plan`, `CreatePlanHandler`, `WorkflowHandler`, `IWorkflowCatalog`, `IPlanningUnitOfWork`, `build()` in the instructions handler, `TaskBriefHandler`, `shared.mermaid`, both persistence adapters, `pyproject.toml` contracts).

Conventions used below:
- A task reference is `plan:task`, for example `api:contract`.
- A whole-plan reference is `plan:*`, which means the plan has not reached review yet.
- Task and node IDs never contain `:`.
- Signatures are Python 3.14.

## 0. Decomposition reconciliation (read first)

Three things in `decomposition.md` cannot hold as written. The task IDs and the DAG stay the same, but the write paths change.

1. **`Plan` must change.** `Plan.seal()` refuses any step input that no earlier task produces. A consumer plan's imported input would therefore fail to compile. A `Plan` needs an `imports` field and a few public read helpers (section 1.1). `plan.py` is in no task's write set today.
2. **`InvalidProgram` is raised by P1.** P1 writes the domain model, so it needs the error class. P6 currently owns `exceptions/planning_errors.py`.
3. **Ports and DTOs have no owner.** The repository protocols, the unit-of-work type, the DTOs, the parser port and the bootstrap wiring are not in any task.

Corrected write sets. The signatures in this document are sealed, so P2, P3, P5 and P6 can be coded against them while P4 is still in progress. Only their integration tests need P4's implementation.

| Task | Writes (additions marked +) |
| --- | --- |
| P1 | `planning/domain/entities/program.py`; **+** `planning/domain/entities/plan.py`; **+** `planning/domain/repositories/i_program_repository.py`; **+** `planning/domain/repositories/i_planning_repository.py`; **+** `planning/application/ports/transactions/i_planning_unit_of_work.py`; **+** `exceptions/planning_errors.py`; **+** `pyproject.toml` (one import-linter contract) |
| P2 | `…/commands/compile_program_handler.py`; `…/inbound/program_parser.py`; **+** `…/application/ports/i_program_parser.py`; **+** `…/application/dtos/program_dto.py` |
| P3 | `…/outbound/persistence/*` (both adapters, program storage and read side); **+** `…/application/ports/read_repositories/i_program_read_repository.py` and `read_repositories/__init__.py` |
| P4 | `…/domain/services/program_readiness.py`; `…/commands/workflow_handler.py` |
| P5 | `…/queries/task_brief_handler.py`; **+** `…/application/dtos/brief_dto.py` |
| P6 | `interfaces/cli/commands/program_commands.py`, `instructions_commands.py`, `responses/*` (`program_response.py` new, `instructions_response.py` and `brief_response.py` changed); **+** `…/queries/show_program_handler.py`, `program_instructions_handler.py`, `instructions_handler.py`; **+** `…/application/dtos/instructions_dto.py`; **+** `interfaces/cli/bootstrap.py`, `interfaces/cli/app.py` |

`shared/mermaid.py` is **not** changed (see section 5).

## 1. Domain

All of it lives under `src/orca_planner/bounded_context/planning/domain/`. It imports no library code, no `yaml` and no Typer.

### 1.1 Additions to `Plan` (`entities/plan.py`, P1)

`Plan` still never reads another plan. It only learns the names of inputs that something outside it supplies.

```python
@dataclass
class Plan:
    ...  # existing fields unchanged
    # Step inputs another plan hands over through a program link. No task of this plan
    # produces them. Sorted and unique. Empty for every plan outside a program.
    imports: tuple[str, ...] = ()

    def compile(
        self,
        definitions: list[TaskDefinition],
        gates: dict[str, Gate],
        imports: tuple[str, ...] = (),
    ) -> bool:
        """As today, with `imports` stored before sealing. Same harness and same imports
        again returns False; the same harness with different imports raises WorkflowGate."""

    # _missing_inputs: `produced` starts as {"request", *self.imports}.

    def producers(self, output: str) -> tuple[str, ...]:
        """Workflow-defined tasks (split_from is None) that declare `output`, in task order."""

    def importers(self, name: str) -> tuple[str, ...]:
        """Leaf tasks (no children) that need imported input `name`.

        A task needs it when `name` is in its step inputs, or in the inputs of any task in
        its `split_from` chain, and no in-plan ancestor of the task produces `name`.
        """

    def delivery(self, key: str) -> dict[str, str] | None:
        """Outputs a task delivered (children merged for a split parent); None until then."""

    def order(self) -> list[str]:
        """Public form of `_order`: every node in dependency order."""

    def ancestors(self, key: str) -> frozenset[str]:
        """Public form of `_ancestors`."""

    def conditional(self, key: str) -> bool:
        """True when the node is skipped, or has an unresolved decision gate among its
        ancestors, so it may never run."""
```

Invariant added: `imports` is fixed when the plan is sealed. A sealed plan never changes its imports.

### 1.2 Value objects and aggregate (`entities/program.py`, P1)

```python
PROGRAM_ID = PLAN_ID  # same grammar as plan IDs: lowercase, 1-64, path-safe


@dataclass(frozen=True, slots=True, kw_only=True)
class Link:
    """Plan `consumer` takes `output` of plan `producer`; output None means the whole plan."""

    producer: str
    consumer: str
    output: str | None = None

    @property
    def whole_plan(self) -> bool:
        """An unlabeled edge: the consumer starts only after the producer reaches review."""


@dataclass(frozen=True, slots=True, kw_only=True)
class ProgramIssue:
    """One problem found while validating a program. Never raised alone."""

    message: str
    plan: str | None = None
    node: str | None = None      # a decision or task node inside the plan
    output: str | None = None

    def as_error(self) -> dict[str, object]:
        """{"plan", "node", "output", "line": None, "message"}; the parser adds `line`."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Program:
    """A sealed set of plans linked by outputs. Immutable: a change means a new program."""

    id: str
    hitl: bool                     # one value for every plan in the program
    plans: tuple[str, ...]         # plan IDs in file order (first appearance in the diagram)
    links: tuple[Link, ...]        # deduplicated, in file order; one link per output

    @classmethod
    def check(cls, plans: Sequence[str], links: Sequence[Link]) -> list[ProgramIssue]:
        """Structural issues, all of them."""

    @classmethod
    def create(
        cls, program_id: str, *, hitl: bool, plans: Sequence[str], links: Sequence[Link]
    ) -> Program:
        """Validate the ID, then `check`; raise InvalidProgram listing every issue."""

    def check_outputs(self, plans: Mapping[str, Plan]) -> list[ProgramIssue]:
        """Link issues against plans compiled with this program's imports."""

    def order(self) -> tuple[str, ...]:
        """Topological order of plans, ties broken by position in `plans`."""

    def imports_of(self, plan: str) -> tuple[str, ...]:
        """Sorted unique outputs the plan consumes; the value for `Plan.imports`."""

    def links_into(self, plan: str) -> tuple[Link, ...]: ...

    def same_as(self, other: Program) -> bool:
        """Same id, hitl and plans in the same order, and the same set of links."""
```

**Invariants.**

`Program.create` raises `EmptyDocument` or `InvalidIdentifier` for the ID, as `Plan.create` does. `Program.check` reports every one of these:
1. At least one plan.
2. Every plan ID matches `PLAN_ID` and is unique.
3. Every link endpoint is a listed plan. A link from a plan to itself is refused.
4. A labeled link has a nonblank output.
5. The plan graph (all links, labeled or not) has no cycle. **Every plan on a cycle** gets one issue, `"is part of a dependency cycle"`, so a three-plan cycle names a, b and c.

`Program.check_outputs` reports, per link with an output, using `Plan.producers`, `Plan.importers`, `Plan.conditional` and `Plan.workflow.ref`:
- **Unknown output.** The producer has no task declaring it. Issue: `plan=producer`, `output=…`, message `"<workflow ref> declares no output '<output>'"`. For example `"producer@1 declares no output 'nope'"`. No further checks run for this link.
- **Ambiguous output.** More than one producer task. Message: `"output 'x' is declared by tasks [...] of <ref>; a link needs exactly one producing task"`.
- **Unreliable producer.** The one producer task is `conditional`. Message: `"output 'x' comes from task 't', which may not run (skipped branch or open decision)"`.
- **Unused link.** `plans[consumer].importers(output)` is empty. Issue: `plan=consumer`, message `"no task takes input 'x'"`.

A program is valid only if all of these hold, so a sealed `Program` can never contain a cycle.

## 2. Domain service: cross-plan readiness

File: `domain/services/program_readiness.py` (P4). Pure functions with no I/O and no mutation.

```python
@dataclass(frozen=True, slots=True)
class TaskRef:
    plan: str
    task: str                      # "*" means the whole plan

    def __str__(self) -> str: ...  # "plan:task"
    @classmethod
    def parse(cls, text: str) -> TaskRef: ...


@dataclass(frozen=True, slots=True)
class ImportedInput:
    name: str
    source: TaskRef                # the producing task
    reference: str                 # that task's archived output from its completed attempt


def cross_blockers(program: Program, plans: Mapping[str, Plan]) -> dict[str, tuple[str, ...]]:
    """For every pending leaf task `plan:task` with cross-plan blockers, the refs it waits for.

    `plans` holds every plan of the program as read. Tasks with no cross-plan blocker are
    absent. Skipped, split-parent, claimed, failed and completed tasks are absent.
    """


def cross_blockers_of(
    program: Program, plans: Mapping[str, Plan], plan_id: str, task_id: str
) -> tuple[str, ...]: ...


def program_ready(program: Program, plans: Mapping[str, Plan]) -> tuple[str, ...]:
    """`plan:task` of every task that is locally ready and has no cross-plan blocker,
    in program order."""


def imported_inputs(
    program: Program, plans: Mapping[str, Plan], plan_id: str, task_id: str
) -> dict[str, ImportedInput]:
    """The task's imported inputs, each resolved to the producing task's archived output.

    Raises WorkflowGate("Task 't' is waiting on [...]") when a producer has not completed.
    """
```

**Precondition.** Every plan listed by the program is in `plans`. The adapter loading them raises `InvalidPlan` if one is missing; the service does not check.

### 2.1 Blockers

For a pending leaf task T in plan P, the cross-plan blockers are the union of three groups, listed in this order and without duplicates.

1. **Imports.** For each `Link(a, P, out)` with `out` not None, in `program.links` order: if T is in `plans[P].importers(out)`, or inherits the import from a split parent, then the producer is the single task `p = plans[a].producers(out)[0]`. The blocker `a:p` stands until `plans[a].status(p) == "completed"`. A split child inherits the waits of every task in its `split_from` chain.
2. **Whole-plan links.** For each `Link(a, P, None)`, in program order: the blocker `a:*` stands until `plans[a].finished`. It applies to **every** task of P. Gates of P are not blocked.
3. **Write conflicts across plans**, in program order (rule below).

### 2.2 Program order and the write-conflict rule

**Order key.** `key(P, t) = (program.order().index(P), plans[P].order().index(t))`.

**The graph G.** Its nodes are `(plan, node)` pairs. Its edges, always from a task to what it must wait for, are:
- (a) the in-plan `requires` of tasks and gates;
- (b) an import edge from each importer to the producing task of that link;
- (c) for each whole-plan link `a -> P`, an edge from every task of P to every task of a.

`ancestors_G(x)` is everything reachable from `x` along these edges.

**The rule.** T in P with non-empty `writes` waits for U in Q ≠ P when all of the following hold:
1. U is a leaf task, not skipped, with `writes` that overlap T's under `shared.paths.conflicts`.
2. `key(U) < key(T)`.
3. U is not in `ancestors_G(T)` and T is not in `ancestors_G(U)`, so no link already orders them.
4. `plans[Q].status(U) != "completed"`.

The blocker is the ref `Q:U`. A failed U is not completed, so it keeps blocking.

**No cycles.** Every wait edge in groups 1 to 3, and every in-plan wait, points to a strictly smaller `key`. Imports and whole-plan links point to an earlier plan in `program.order()`. Conflict waits point to an earlier key by rule 2. In-plan waits point to an earlier node in `Plan.order()`. A relation that strictly decreases a total order cannot contain a cycle.

### 2.3 Failure propagation

There is no special case. A failed task is unfinished, so the rules above give:
- A failed producer of `contract` keeps `api:contract` in the blockers of each importer of `contract`.
- Every later task of that consumer plan waits on its predecessor through in-plan `requires`, so the block reaches the consumer plan's downstream tasks transitively.
- Plans that neither import from the failed task nor conflict with it by write overlap are unaffected. That is AC6.
- A write-conflict wait on a failed task blocks the later task exactly as the in-plan rule does today. The spec says "exactly the tasks that consume its outputs". This also blocks conflict-ordered successors, which are ordered rather than consuming (see D-009).

`retry` followed by `complete` clears the blockers. The next read reflects it, because no state is cached.

## 3. Application

All of it lives under `planning/application/`.

### 3.1 Commands and queries

```python
# handlers/commands/compile_program_handler.py
@dataclass(frozen=True)
class CompileProgram:
    text: str       # the program file's contents
    base: Path      # the program file's directory; relative request paths resolve against it


@dataclass
class CompileProgramHandler:
    uow: IPlanningUnitOfWork
    catalog: IWorkflowCatalog
    parser: IProgramParser

    async def handle(self, command: CompileProgram) -> ProgramDto: ...
```

`CompileProgramHandler.handle` runs in this order:

1. `spec = parser.parse(text, base)`. Syntax problems raise `InvalidProgram`.
2. Structural issues from `Program.check(...)`, collected. Nothing raises yet.
3. For each plan: `catalog.compile(ref, params)`, then `Plan.create(id, request, hitl=spec.hitl, workflow=WorkflowPin(...))`, then `plan.compile(defs, gates, imports=program_imports)`.
   - Any `PlannerError` raised for a plan becomes an issue with `plan=<id>`.
   - A `WorkflowGate` whose metadata has `decisions` becomes one issue per decision, with `plan` and `node` set. This enforces the HITL rule: with `hitl: false`, an open decision refuses the whole program.
4. `program.check_outputs(plans)`, collected.
5. If any issue exists, raise `InvalidProgram` once. Nothing was written. Each issue gets its `line` from the parser's node or link lines when known.
6. Open `uow.write(create=True)` and do the following inside it:
   - **Existing program.** `find_program(id)`: if it exists, compare with `Program.same_as` and, for each plan, the tuple `(request, hitl, workflow, imports)` as `CreatePlanHandler` does. If all match, return the `ProgramDto` with outcome `"unchanged"`. Otherwise raise `ProgramExists`.
   - **Plan ID collisions.** For each plan ID, check `find` and `program_of`:
     - A plan that belongs to another program is an issue: `"plan 'x' already belongs to program 'y'"`.
     - A plan with different inputs is an issue: `"plan 'x' already exists with different inputs"`.
     - A plan with equal inputs and no program is **adopted**: it is not overwritten. This makes a compile retry safe after a crash between plan writes and the program write (section 8).
   - Raise one `InvalidProgram` if any collision issue exists.
   - `catalog.pin(ref, plan_id)` for each new plan, before saving, as `CreatePlanHandler` does.
   - For each new plan: `save(plan)` and `log(plan.id, transitions(None, plan))`.
   - `save_program(program)`.
   - Return `ProgramDto.from_program(program, plans, "saved")`.

```python
# handlers/queries/show_program_handler.py
class ShowProgram(FrozenObject):
    program_id: str

@dataclass
class ShowProgramHandler:
    repository: IProgramReadRepository

    async def handle(self, query: ShowProgram) -> ProgramDto: ...  # raises UnknownProgram


# handlers/queries/program_instructions_handler.py
class ProgramInstructions(FrozenObject):
    program_id: str

PROGRAM_PROTOCOL: tuple[str, ...]  # PROTOCOL with `instructions --program PROGRAM`; one extra
                                   # rule: each step names its `plan`, and every command
                                   # already carries that plan's ID

@dataclass
class ProgramInstructionsHandler:
    repository: IProgramReadRepository

    async def handle(self, query: ProgramInstructions) -> ProgramInstructionsDto: ...
```

`ProgramInstructionsHandler.handle` does the following:
1. `dto = await repository.program(id)`. Its per-plan blockers are already merged and qualified (see 3.2).
2. For each plan in program order, `build(dto.plans[p], done=False)`.
3. Set `plan=p` on every step and every blocked entry.
4. Qualify any `waiting_for` entry that has no `:` as `p:<entry>`.
5. Concatenate the results.
6. If no steps and no blocked entries remain, add one step `StepDto(kind="done", plan=None, node=None, title="Program complete", commands=("orca-planner program show <id> --json",), options={}, blocked_by=())`.

`build` in `queries/instructions_handler.py` changes to `def build(plan: PlanDto, *, done: bool = True) -> InstructionsDto`. With `done=False` it never emits the per-plan `done` step. The single-plan path is unchanged.

`PlanInstructionsHandler`, `plan show` and `task brief` for a plan inside a program stay plan-local. They may list as ready a task that `claim` will refuse (see D-007).

### 3.2 DTOs

```python
# dtos/program_dto.py
@dataclass(frozen=True)
class LinkDto:
    producer: str
    consumer: str
    output: str | None
    line: int | None = None        # set by the parser only; None in stored views

class PlanSpecDto(FrozenObject):
    id: str
    request: str                   # the request text, already read from its file
    workflow: str                  # NAME or NAME@VERSION
    params: dict[str, str] = {}
    line: int | None = None

class ProgramSpecDto(FrozenObject):
    id: str
    hitl: bool
    plans: tuple[PlanSpecDto, ...]    # diagram order
    links: tuple[LinkDto, ...]        # one per output; `output=None` for an unlabeled edge

@dataclass(frozen=True)
class ProgramDto:
    id: str
    hitl: bool
    order: tuple[str, ...]                       # program order
    links: tuple[LinkDto, ...]
    plans: dict[str, PlanDto]                    # keyed in program order (see note)
    ready: tuple[str, ...]                       # "plan:task", program order
    blocked: dict[str, tuple[str, ...]]          # "plan:task" -> every blocker, qualified
    done: bool                                   # every plan finished
    outcome: Literal["saved", "unchanged", "current"]

    @classmethod
    def from_program(
        cls, program: Program, plans: Mapping[str, Plan], outcome: Literal["saved", "unchanged", "current"]
    ) -> Self: ...
```

Note on `ProgramDto.plans`: each value is a `PlanDto` built with `PlanDto.from_plan(plan, "current")` and then adjusted.
- `TaskDto.blockers` holds the in-plan blockers plus the cross-plan blockers, **all qualified** as `plan:node`.
- `PlanDto.ready` holds the program-ready bare task IDs.

```python
# dtos/instructions_dto.py (additions)
class StepDto(FrozenObject):
    ...
    plan: str | None = None        # set only in program instructions

class BlockedDto(FrozenObject):
    ...
    plan: str | None = None

class ProgramInstructionsDto(FrozenObject):
    program_id: str
    protocol: tuple[str, ...]
    steps: tuple[StepDto, ...]
    blocked: tuple[BlockedDto, ...]

# dtos/brief_dto.py (additions; P5)
class BriefDto(FrozenObject):
    ...
    imports: dict[str, str] = {}   # input name -> "plan:task" that produced it

class ImportedInputsDto(FrozenObject):
    inputs: dict[str, str]         # input name -> archived output reference
    sources: dict[str, str]        # input name -> "plan:task"
```

## 4. Ports

### 4.1 Repositories and unit of work (domain and application)

```python
# domain/repositories/i_program_repository.py
class IProgramRepository(Protocol):
    async def find_program(self, program_id: str) -> Program | None: ...
    async def save_program(self, program: Program) -> None: ...
    async def program_of(self, plan_id: str) -> Program | None:
        """The program the plan belongs to, if any."""

# domain/repositories/i_planning_repository.py
class IPlanningRepository(IPlanRepository, IProgramRepository, Protocol): ...

# application/ports/transactions/i_planning_unit_of_work.py
class IPlanningUnitOfWork(Protocol):
    def write(self, *, create: bool = False) -> AbstractAsyncContextManager[IPlanningRepository]: ...
```

`IPlanRepository` is unchanged. The existing handlers use only `find`, `save` and `log`, so they keep working with the combined type.

### 4.2 Program read repository (application)

```python
# application/ports/read_repositories/i_program_read_repository.py
class IProgramReadRepository(Protocol):
    async def program(self, program_id: str) -> ProgramDto:
        """The program, its plans as read, and cross-plan readiness. Raises UnknownProgram."""

    async def imports(self, plan_id: str, task_id: str) -> ImportedInputsDto:
        """Imported inputs of a task. Empty when the plan is outside a program or the task
        imports nothing. Raises WorkflowGate when a producer has not completed."""
```

The method name `program` (not `show`) avoids a clash with `show` on the same adapter classes.

### 4.3 How claim and dispatch consult cross-plan blockers

Where: `WorkflowHandler.handle` in P4. `OrcaDispatchHandler` already calls it through `ReserveDispatch`, so dispatch is covered with no change.

Inside the existing `uow.write()` block, after `before = deepcopy(plan)`:
1. `fresh = command.apply(plan)` runs exactly as today.
2. If `fresh` is True and the command is `ClaimTask` or `ReserveDispatch`:
   - `program = await repository.program_of(plan_id)`.
   - If `program` is not None, load every other plan of the program with `repository.find`. A missing plan raises `InvalidPlan`.
   - Compute `blockers = cross_blockers_of(program, {**others, plan_id: before}, plan_id, command.key)`. The pre-claim state `before` is used because only pending tasks are evaluated.
   - If `blockers` is not empty, raise `WorkflowGate(f"Task {key!r} is waiting on {list(blockers)} in program {program.id!r}.", {"waiting_for": list(blockers), "program": program.id})`.
3. Nothing is saved when it raises: the file adapter buffers saves until commit, and SQLite rolls back.

The `before` state keeps replays idempotent. A repeated claim with the same assignment and worker returns `fresh=False` from `Plan.claim`, so the cross check never runs for it. The `Plan` aggregate never sees any other plan. The lookup and loading happen on the repository, inside the same write lock or transaction, so the snapshot cannot change mid-check.

Cost: one program lookup plus loading the program's plans per **fresh** claim.

For briefs, `TaskBriefHandler` (P5) gains `programs: IProgramReadRepository | None = None`:

```python
brief = await self.repository.brief(plan_id, task_id)
if self.programs is not None:
    imported = await self.programs.imports(plan_id, task_id)
    brief = brief.model_copy(update={
        "inputs": {**brief.inputs, **imported.inputs},
        "imports": imported.sources,
    })
```

This runs before the renderer, so the rendered brief shows imported inputs. AC8 follows from `ImportedInputsDto.inputs[name] = plans[a].delivery(p)[name]`. That value is the archived path recorded in the completed attempt's evidence, so it is the exact producing attempt.

## 5. Program file format and parser port

### 5.1 Port

```python
# application/ports/i_program_parser.py
class IProgramParser(Protocol):
    def parse(self, text: str, base: Path) -> ProgramSpecDto:
        """Raise InvalidProgram listing every syntax error. Reads each plan's request file."""
```

Adapter: `infrastructure/inbound/program_parser.py`, class `ProgramParser`. It uses `yaml` and `shared.mermaid.parse_flowchart` and `diagram_start`. It does **not** call `check_branches`, which rejects labels on non-decision nodes. It does **not** call `check_cycles`, because cycles are reported by `Program.check`. `shared/mermaid.py` is unchanged: the existing `_ARROW` regex already captures a label such as `contract, schema` as one string.

The parser maps each `Report` error from `node` to `plan` and fills the `{plan, node, output, line, message}` shape.

### 5.2 File

```yaml
version: 1              # optional; if present it must be 1
id: svc                 # PROGRAM_ID
hitl: false             # required boolean, for the whole program
diagram: |
  flowchart TD
    api[API]
    backend[Backend]
    frontend[Frontend]
    api -->|contract| backend
    api -->|contract, schema| frontend
plans:
  api:
    request: requests/api.md     # path, relative to the program file's directory
    workflow: producer@1         # NAME or NAME@VERSION; required
    params: {}                   # optional; every value must be a string
```

Rules:
- Allowed top-level keys: `version`, `id`, `hitl`, `diagram`, `plans`. Any other key is an error.
- Allowed keys per plan: `request`, `workflow`, `params`. `request` and `workflow` are required.
- Every diagram node must have a `plans` entry and every `plans` entry must have a node.
- A plan's workflow must be library-backed. Manual-decomposition plans cannot join a program, because links need declared outputs.
- Node IDs match `NODE_ID` (`[a-z][a-z0-9_-]*`). The node ID is the plan ID.
- Only the `[label]` shape is allowed. `{...}` and `((...))` give the error `"plan nodes use [label]"`.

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
| `orca-planner program compile FILE --yes [--json]` | `FILE`: the program file. `--yes` is the same `YesOption` as `plan create`. There is no `--hitl`: the file decides. | `CompileProgram(text, base=FILE.parent)`; outcome `saved` or `unchanged` |
| `orca-planner program show PROGRAM_ID [--json]` | | `ShowProgram` |
| `orca-planner instructions [PLAN_ID] [--program PROGRAM_ID] [--json]` | Exactly one of `PLAN_ID` or `--program`. Both or neither raises `InvalidUsage`. | `PlanInstructions` or `ProgramInstructions` |

Reading `FILE` uses the existing `document(path)` helper, so an unreadable file raises `UnreadableDocument`.

### 6.2 JSON results

All results use the existing envelope `{"ok": true, "result": {...}}`.

`program compile` and `program show` (`ProgramResponse`):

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
  "plans": {
    "api": {
      "next_step": "execution",
      "workflow": "producer@1",
      "finished": false,
      "ready": ["contract"],
      "tasks": {"contract": {"status": "pending", "blockers": []}}
    }
  }
}
```

- `ready` and `blocked` keys are `plan:task`. `blocked` lists every blocker of a pending leaf task, in-plan and cross-plan, qualified.
- `plans[*].ready` holds bare task IDs that are program-ready.
- `plans[*].tasks[*].blockers` is qualified.

`instructions --program` (`ProgramInstructionsResponse`):

```json
{
  "program_id": "svc",
  "protocol": ["..."],
  "steps": [
    {"plan": "api", "kind": "dispatch", "node": "rest", "title": "...", "commands": ["..."], "options": {}, "blocked_by": []},
    {"plan": "backend", "kind": "dispatch", "node": "use", "title": "...", "commands": ["..."], "options": {}, "blocked_by": []}
  ],
  "blocked": [{"plan": "backend", "node": "finish", "waiting_for": ["backend:use"]}]
}
```

- Steps are ordered by program order of plans, then plan task order.
- The terminal step is `{"plan": null, "kind": "done", "node": null, ...}`.
- In single-plan instructions, `StepResponse.plan` and `BlockedResponse.plan` are present and `null`. This is additive.
- `task brief` (`BriefResponse`) gains `imports: dict[str, str]` (`{"contract": "api:contract"}`), and `inputs` includes the imported names.

## 7. Error model

New classes in `exceptions/planning_errors.py` (P1):

| Class | Base | Code | HTTP hint | Raised by |
| --- | --- | --- | --- | --- |
| `InvalidProgram` | `DomainException` | `invalid_program` | 422 | `Program.create`, `ProgramParser`, `CompileProgramHandler` |
| `ProgramExists` | `ApplicationException` | `program_exists` | 409 | `CompileProgramHandler` |
| `UnknownProgram` | `ApplicationException` | `unknown_program` | 404 | program read and show paths in both adapters |

```python
class InvalidProgram(DomainException):
    __error_code__ = "invalid_program"
    next_steps = ("Fix the listed plans and outputs and compile again; nothing was created.",)

    @classmethod
    def of(cls, errors: Sequence[Mapping[str, object]]) -> InvalidProgram:
        """Message: 'N program error(s): <plan>: <message>; ...'; metadata {"errors": [...]}."""

class ProgramExists(ApplicationException):
    __error_code__ = "program_exists"
    next_steps = ("Inspect it with 'orca-planner program show PROGRAM_ID' or choose a new ID.",)

class UnknownProgram(ApplicationException):
    __error_code__ = "unknown_program"
    __http_error__ = 404
    next_steps = ("Check the program ID and --store path, or run 'orca-planner program compile FILE --yes'.",)
```

**`InvalidProgram` metadata shape.** `{"errors": [{"plan": str | None, "node": str | None, "output": str | None, "line": int | None, "message": str}]}`. The keys are always present, with `null` when not applicable.
- T1: `{e["plan"] for e in errors} == {"a", "b", "c"}`.
- T2: exactly one error, `plan="api"`, `output="nope"`, message `"producer@1 declares no output 'nope'"`.
- Open decision with `hitl: false`: `plan` and `node` set.

**Missing store or program.** A read of a program in a store without it raises `UnknownProgram`, never `UnknownPlan` or `StoreError`. That means a missing file-store directory, a missing SQLite database, and a missing `programs` table. This makes T1's `program show cycle` return `unknown_program`.

**Reused errors:**

| Existing error | Use here |
| --- | --- |
| `WorkflowGate` | A claim or dispatch refused for a cross-plan blocker, metadata `{"waiting_for": [...], "program": id}`. Also a brief for a task whose producer has not completed. |
| `EmptyDocument`, `InvalidIdentifier` | Program ID validation. |
| `InvalidPlan` | A corrupt `program.json`, or a program listing a missing plan. |
| `StoreError` | Write failures. |
| `UnknownPlan` | Plan commands as today. |
| `UnreadableDocument`, `InvalidUsage`, `ConfirmationRequired` | CLI argument and file errors. |

Exit codes follow the existing `exit_code_for`: `InvalidProgram`, `ProgramExists` and `UnknownProgram` exit 1.

## 8. Storage

Program state lives in the same store as its plans. A program stores only its identity, plan IDs and links. Each plan keeps its own request, workflow pin, imports and attempts.

### File backend

Layout: `<root>/programs/<id>/program.json`, which is `TypeAdapter(Program)` JSON. It has no event log.

```json
{"id": "svc", "hitl": false, "plans": ["api", "backend"], "links": [{"producer": "api", "consumer": "backend", "output": "contract"}]}
```

- `find_program` reads the buffered program first, then the file.
- `program_of` checks buffered programs first, then scans `programs/*/program.json`.
- `commit()` stages the plan documents and `program.json` as temporary files, then renames the plans first and the program last.
- A crash mid-rename leaves ordinary plans without a program. A repeat compile adopts plans with equal inputs and writes only the missing pieces.
- An invalid program ID cannot reach disk, because the path comes from `PROGRAM_ID`.
- Reads never take the lock.

### SQLite backend

`write()` creates these tables with `IF NOT EXISTS` on every write, like `events`:

```sql
CREATE TABLE IF NOT EXISTS programs (id TEXT PRIMARY KEY, document TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS program_plans (plan_id TEXT PRIMARY KEY, program_id TEXT NOT NULL);
```

- `save_program` upserts `programs` and plain-`INSERT`s one `program_plans` row per plan. A plan in two programs violates the primary key and fails loudly.
- `program_of` is `SELECT program_id FROM program_plans WHERE plan_id = ?`.
- Read paths catch `sqlite3.OperationalError` on a missing table and treat it as no programs. `program(id)` then raises `UnknownProgram`.

### Transaction boundary

One `uow.write(create=True)` in `CompileProgramHandler` covers all plan saves, all plan event logs and `save_program`.
- SQLite: one `BEGIN IMMEDIATE` transaction, so it is atomic.
- File: one exclusive lock, with the staged-then-renamed protocol above.

`catalog.pin` happens before saving, as in `CreatePlanHandler`. A stale pin only freezes a workflow version.

## 9. Import-linter

New modules and where they sit:

| Layer | Module |
| --- | --- |
| domain | `entities/program.py`, `services/program_readiness.py`, `repositories/i_program_repository.py`, `repositories/i_planning_repository.py` |
| application | `dtos/program_dto.py`, `handlers/commands/compile_program_handler.py`, `handlers/queries/show_program_handler.py`, `handlers/queries/program_instructions_handler.py`, `ports/i_program_parser.py`, `ports/read_repositories/i_program_read_repository.py` |
| infrastructure | `inbound/program_parser.py`, program storage in the existing `outbound/persistence/*` adapters |
| interfaces | `cli/commands/program_commands.py`, `cli/responses/program_response.py`, bootstrap wiring in `cli/bootstrap.py` |

How each existing contract holds:
- **Planning dependencies point inward.** Interfaces import application. Infrastructure imports application and domain. Application imports domain and exceptions. Domain imports exceptions and `shared`. No new module imports upward.
- **Independent of CLI frameworks.** No new planning module imports Typer or click.
- **CLI commands only use the composition root.** `program_commands.py` imports application handlers and DTOs, never planning `infrastructure` or `domain`.
- **Domain and application do not import the diagram parser or `yaml`.** `yaml` and `shared.mermaid` appear only in `inbound/program_parser.py`. The handler sees only `IProgramParser`. `Path` is stdlib.
- **Library contracts.** Nothing new imports `library`. The handler uses `IWorkflowCatalog` only.

One contract is added to `pyproject.toml` (P1) so the aggregate does not learn programs:

```toml
[[tool.importlinter.contracts]]
name = "The plan aggregate does not know programs"
type = "forbidden"
source_modules = ["orca_planner.bounded_context.planning.domain.entities.plan"]
forbidden_modules = [
    "orca_planner.bounded_context.planning.domain.entities.program",
    "orca_planner.bounded_context.planning.domain.services.program_readiness",
]
```

## 10. Decisions and alternatives rejected

| ID | Decision | Rejected alternative and why |
| --- | --- | --- |
| D-001 | `Plan` gains `imports: tuple[str, ...]` and public read helpers. It keeps no program reference and never reads another plan. | Leave `Plan` untouched: impossible, because `seal()` refuses unsatisfied inputs. A `program` back-reference on `Plan` was rejected: it duplicates what the program already knows and can drift. |
| D-002 | `Link` is one output per link (`output: str | None`). Comma labels expand to several links. | One link carrying a tuple of outputs: it breaks the decomposition's `Link(producer, output, consumer)` and complicates per-output checks. |
| D-003 | The program stores only id, hitl, plans and links. Idempotency compares those plus each plan's `(request, hitl, workflow, imports)`. | Storing request text and workflow refs inside the program: duplicates plan state. Comparing plan state: wrong, since a plan that has progressed would stop matching and compile would stop being idempotent. |
| D-004 | One combined `IPlanningRepository` yielded by the unit of work. | Putting program methods on `IPlanRepository` (bloats it). A second unit of work (loses the single-write guarantee). |
| D-005 | Cross-plan readiness is a pure domain service over loaded plans. Claim checks it in `WorkflowHandler`, after `Plan.claim` returns a fresh claim and using the pre-claim state. | Passing sibling plans into `Plan.claim` (the aggregate would read other plans). Checking before `apply` (breaks idempotent replays of the same claim). |
| D-006 | A link whose producing task is skipped or sits behind an unresolved decision is refused at compile. An output declared by two or more tasks is refused. An unused link is refused. | Allowing them: the consumer would wait forever on a task that never runs, or on an ambiguous source. This is a judgment call, not found in the skill or spec; reopen if wanted otherwise. |
| D-007 | `plan show`, `instructions PLAN` and `task brief` for a program plan stay plan-local. `claim` is authoritative, and `program show` and `instructions --program` are the program views. | Making every plan read load siblings: it changes the meaning of `PlanDto.ready` for ordinary plans and widens the read path. The cost is that per-plan views can show a task as ready that claim refuses. P7 docs must say to use the program views. |
| D-008 | An unlabeled edge blocks every task of the consumer with `producer:*` until the producer reaches review. Gates of the consumer are not blocked. | Blocking only root tasks: tasks behind a gate without prerequisites could start early. Blocking gates too: a person could not answer a decision early. |
| D-009 | Failure propagation has no special case. Unfinished covers failed, so conflict-ordered successors are blocked as well as consumers. | A separate "blocked by failure" state: spec item 7 says "exactly the tasks that consume its outputs", but write-conflict ordering is an ordering rule and the in-plan rule already blocks on a failed earlier writer. The one-sentence deviation from the literal spec text is accepted. |
| D-010 | The parser reads request files (relative to the program file) behind `IProgramParser.parse(text, base)`. | A separate file-reader port, or reading in the CLI before parsing: the request paths are only known after parsing. |
| D-011 | Program-wide write ordering: program order is the topological order of plans, ties by file position, then `Plan.order()`. A pair already ordered by the graph G is exempt. | Always serializing overlapping writes: it would add waits where a link already orders them. |
| D-012 | A plan ID equals its diagram node ID. A plan that already exists with different inputs, or belongs to another program, is an `invalid_program` issue. A plan with equal inputs and no program is adopted. | Prefixing plan IDs with the program ID: the tests and AC8 expect `plans/api/...` and `api:contract`. Failing on any existing plan: compile retries after a partial file commit would never succeed. |
| D-013 | The `InvalidProgram` error shape is `{plan, node, output, line, message}` and is a `DomainException`. | Reusing `InvalidDiagram`: it uses `node` only and has no `output`. |
| D-014 | SQLite adds a `program_plans` table keyed by plan ID. The file backend scans `programs/*`. | Scanning in both: SQLite can enforce one program per plan and look up in O(1) at no real cost. A shared index file for the file backend: more files to keep consistent. |
| D-015 | `shared/mermaid.py` is unchanged. | Teaching it a program mode: unnecessary, since comma labels already parse and the splitting is program syntax. |

Open points the implementer should know:
- Output names in links are limited to `[A-Za-z0-9_.-]+`. A library workflow that declares an output with other characters cannot be linked (judgment call).
- In `ProgramDto` views, `TaskDto.blockers` are qualified (`plan:node`), unlike the plan-local `PlanDto` where they are bare. This is intentional and documented in section 3.2.
