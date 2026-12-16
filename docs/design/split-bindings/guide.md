# Split bindings: split children find their own inputs

This guide covers what changed, how to use it, and how it is verified. The requirements and
decisions are in [spec.md](spec.md) and the domain design in [contract.md](contract.md).

## What changed

`step split` divides a pending step into child steps. Before this change, each child got a copy
of the parent's `bindings` and nothing else. In a task built from a workflow with sub-workflows
(such as feature-tdd), every step has a `bindings` map, and an input missing from it was
refused. So a child that took a sibling's output was refused, for example
`a-ports needs ['placement_domain'], which no earlier step produces`. The coordinator had to
write a `bindings` map for every child, and paste the contract path into each child's
instructions.

Now each child's bindings are built in three layers. A later layer never replaces a name that an
earlier layer set:

1. the child's own `bindings` from the children file, if it has any;
2. the parent's `bindings`, copied whole;
3. for each declared input that is still unbound, the nearest step the child requires that
   outputs it. The search looks first at the child's `requires` (the parent's prerequisites,
   then the siblings it lists), then through the required siblings transitively. In a chain
   `a -> b -> c`, `c` gets `b`'s outputs first, then `a`'s. A gate among the prerequisites is
   transparent: the steps it requires are searched in its place. The parent's prerequisites are
   not searched further upstream. When two steps at the same level output the name, the first
   in `requires` order wins.

The result is stored on the child, so `task show --json` and `step brief --json` show where each
input comes from. `request` is not derived: it resolves as for the parent (the parent's binding,
or else the task's request).

What did not change:

- An input that no layer provides still refuses the split, naming the child and the input. The
  task is left as it was.
- A children file whose explicit `bindings` cover every input stores the same children as
  before (the 8-child plan-workspace file gives byte-identical `task show` and briefs).
- Splitting the same file again reports `unchanged`.
- Tasks without a workflow (steps added with `step put`) have no `bindings`. Their children
  still search every earlier step, as before.
- No workflow or step definition changed. In feature-tdd, `impl.impl` still declares only `request`. A child
  that declares `contract` gets it from the parent's prerequisite `contract`.
- No CLI flag, JSON key or stored format changed. Stored tasks are not rewritten.

Known limitation: re-splitting a step stored before this change, when the parent had a non-empty
`bindings` map that the child did not repeat, can be refused as already split with different
children. A new split is not affected.

## How to use it

List in each child the inputs it takes and the siblings it requires. Leave `bindings` out,
unless you want an input to come from a different step than the search would pick.

The example below uses a small workflow: `intake -> contract -> impl`, where `impl` is a
sub-workflow, so the task has bindings like feature-tdd. Put these files in a project's
`.orca-planner/` folder.

`.orca-planner/steps/make-request@1.yaml`:

```yaml
id: make-request
version: 1
kind: step
description: Write the request down.
outputs: [request]
prompt: Write the request down.
done_when: [done]
```

`.orca-planner/steps/make-contract@1.yaml`:

```yaml
id: make-contract
version: 1
kind: step
description: Write the contract.
inputs: [request]
outputs: [contract]
prompt: Write the contract.
done_when: [done]
```

`.orca-planner/steps/implement@1.yaml`:

```yaml
id: implement
version: 1
kind: step
description: Implement the contract.
inputs: [request]
outputs: [implementation]
prompt: Implement the contract.
done_when: [done]
```

`.orca-planner/workflows/impl-inner@1.yaml`:

```yaml
id: impl-inner
version: 1
status: draft
description: Implementation sub-workflow.
diagram: |
  flowchart TD
    impl[Impl]
nodes:
  impl: {uses: implement@1}
```

`.orca-planner/workflows/demo@1.yaml`:

```yaml
id: demo
version: 1
status: draft
description: intake, contract, then an implementation sub-workflow.
diagram: |
  flowchart TD
    intake[Intake] --> contract[Contract]
    contract --> impl[[Impl]]
nodes:
  intake: {uses: make-request@1}
  contract: {uses: make-contract@1}
  impl: {uses: workflow:impl-inner@1}
```

`children.json` splits `impl.impl` into a parser and a loader. Neither child has `bindings`. The
loader requires the parser and takes its output. The parent's done-when check `done` must appear
on some child.

```json
[
  {"id": "parser", "objective": "Write the parser.", "instructions": "Implement the parser part of the contract.",
   "inputs": ["request", "contract"], "outputs": ["parser"], "criteria": ["the parser reads the sample file"],
   "requires": [], "writes": [], "constraints": []},
  {"id": "loader", "objective": "Write the loader.", "instructions": "Implement the loader on top of the parser.",
   "inputs": ["contract", "parser"], "outputs": ["implementation"], "criteria": ["done"],
   "requires": ["parser"], "writes": [], "constraints": []}
]
```

Create the task and split:

```sh
echo "Build the importer." > request.md
orca-planner plan create demo request.md --workflow demo@1 --no-hitl --yes
orca-planner step split demo impl.impl children.json --reason "parser and loader" --yes
```

The split is saved and `task show demo` lists the children under `impl.impl`:

```text
impl.impl: Implement the contract. (split, waiting on ['parser', 'loader'])
  split: parser and loader
  parser: Write the parser. (pending, waiting on ['contract'])
  loader: Write the loader. (pending, waiting on ['contract', 'parser'])
```

`task show demo --json` stores these bindings: `parser` gets
`{"contract": {"step": "contract", "output": "contract"}}`, and `loader` gets that and
`{"parser": {"step": "parser", "output": "parser"}}`. Running the same `step split` again
prints `Task demo (unchanged)`.

Once `contract` and `parser` are complete, the loader's brief points at their archived outputs:

```sh
orca-planner step brief demo loader --json
```

```json
"inputs": {
  "contract": "<project>/.orca-planner/tasks/demo/evidence/contract/contract-1/contract.md",
  "parser": "<project>/.orca-planner/tasks/demo/evidence/parser/parser-1/parser.md"
}
```

A child that takes an input nothing provides is refused. With a child `z` that declares input
`ghost` in `bad.json`:

```sh
orca-planner step split demo2 impl.impl bad.json --reason "ghost" --yes
```

```text
error [workflow_gate]: Cannot split impl.impl: z needs ['ghost'], which no earlier step produces.
  conflicts: []
  missing_inputs: {'z': ['ghost']}
```

The command exits 1 and the task is unchanged. To fix it, add the producing step to the
child's `requires`, or give the child an explicit binding.

## Code and tests

- `src/orca_planner/bounded_context/planning/domain/entities/task.py`: `Task._children` builds
  every child of a split; `Task._child` applies the three layers; `_derive_bindings` and
  `_required_order` do the search. `_missing_inputs`, `_bound` and `_check_bindings` are
  unchanged and read the stored bindings.
- `tests/test_split_bindings.py`: cases A (sibling output without bindings), B (parent input
  and `contract` inherited), C (missing input refused), D (explicit bindings unchanged),
  E (chain `a -> b -> c`), F (repeat split unchanged), G (layer order) and H (gate in front of
  the parent). Each runs on the file and sqlite backends.
- Skill guide: `skill_guides/orca-planner/references/steps.md` (Split section) and
  `diagrams.md` (step definition).

## How it is verified

Run from the repository root:

```sh
uv run pytest tests/test_split_bindings.py -q   # 28 passed
uv run pytest -q                                # whole suite, snapshots unchanged
uv run mypy
uv run ruff check .
uv run ruff format --check src tests
uv run lint-imports                             # 11 contracts kept
```

The verify step also rebuilt the real plan-workspace children file (8 children with explicit
`bindings`), split it on the old and the new code, and found identical `task show --json` and
`step brief` output.
