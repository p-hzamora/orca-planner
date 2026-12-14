# Manual plans: task put, harness

Without `--workflow`, `plan create` makes an empty plan. Fill it one of two ways, then it is
sealed and run like any other plan.

```text
orca-planner task put PLAN FILE --yes           # add or replace one task, then:
orca-planner plan seal PLAN --yes
orca-planner diagram validate FILE              # check a harness; writes nothing
orca-planner diagram compile PLAN FILE --yes    # create tasks and gates from a harness, then seal
```

## Task definition (`task put`, and each child of `task split`)

```json
{
  "id": "parser",
  "objective": "Write a parser module.",
  "instructions": "Create src/importer/parser.py ...",
  "inputs": ["request"],
  "constraints": ["Standard library only"],
  "outputs": ["parser"],
  "criteria": ["the module imports without errors"],
  "requires": [],
  "writes": ["src/importer/parser.py"],
  "gui_checks": []
}
```

Optional: `step`, `params`, `reads_forbidden`, `skills`, `agents`, `bindings`
(`{"INPUT": {"task": "TASK", "output": "OUTPUT"}}`). A `task split` child inherits the parent's
bindings and resolves its other inputs from the tasks it requires, so it needs `bindings` only to
override one.

## Harness (`diagram compile`)

```yaml
version: 1
diagram: |
  flowchart TD
    parser[Parser] --> import[Import]
    fixtures[Fixtures] --> import
tasks:
  parser:   {objective: ..., instructions: ..., inputs: [request], constraints: [], outputs: [parser], criteria: [imports cleanly]}
  fixtures: {objective: ..., instructions: ..., inputs: [request], constraints: [], outputs: [fixtures], criteria: [files exist]}
  import:   {objective: ..., instructions: ..., inputs: [parser, fixtures], constraints: [], outputs: [report], criteria: [counts match]}
```

Shapes: `[task]`, `{decision}` (edges need `-->|branch|`), `((approval))`. `diagram validate`
reports every structural error with line numbers (`invalid_diagram`, `metadata.errors`).
