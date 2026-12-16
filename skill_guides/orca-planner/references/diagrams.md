# Manual tasks: step put, harness

Without `--workflow`, `plan create ID REQUEST_FILE` and `task create` make an empty task. Fill it one
of two ways, then it is sealed and run like any other task.

```text
orca-planner step put TASK FILE --yes           # add or replace one step, then:
orca-planner task seal TASK --yes
orca-planner diagram validate FILE              # check a harness; writes nothing
orca-planner diagram compile TASK FILE --yes    # create steps and gates from a harness, then seal
```

## Step (`step put`, and each child of `step split`)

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

Optional: `step_definition`, `params`, `reads_forbidden`, `skills`, `agents`, `bindings`
(`{"INPUT": {"step": "STEP", "output": "OUTPUT"}}`). A `step split` child inherits the parent's
bindings and resolves its other inputs from the steps it requires, so it needs `bindings` only to
override one.

## Harness (`diagram compile`)

```yaml
version: 1
diagram: |
  flowchart TD
    parser[Parser] --> import[Import]
    fixtures[Fixtures] --> import
tasks:                  # the harness file keeps this key: one entry per step node
  parser:   {objective: ..., instructions: ..., inputs: [request], constraints: [], outputs: [parser], criteria: [imports cleanly]}
  fixtures: {objective: ..., instructions: ..., inputs: [request], constraints: [], outputs: [fixtures], criteria: [files exist]}
  import:   {objective: ..., instructions: ..., inputs: [parser, fixtures], constraints: [], outputs: [report], criteria: [counts match]}
```

Shapes: `[step]`, `{decision}` (edges need `-->|branch|`), `((approval))`. `diagram validate`
reports every structural error with line numbers (`invalid_diagram`, `metadata.errors`).
