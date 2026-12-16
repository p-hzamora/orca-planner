# Acceptance criteria

Verbatim from request.md. Each is checked by the command or test named in the verification report.

1. `workflow validate` accepts a node `uses: workflow:ID@V` and refuses an unknown workflow or
   version with `invalid_workflow`, naming the node.
2. A cycle of workflows (A uses B uses A) is refused, naming every workflow in the cycle.
3. `plan create` expands a sub-workflow node into its inner steps and gates, with IDs prefixed
   by the node path (`build.specify`; nested: `build.review.check`).
4. Edges into a sub-workflow node lead to its entry nodes (no inner predecessor); edges out of
   it leave from its exit nodes (no inner successor). Parallelism inside is unchanged.
5. A step definition's input resolves from its own context, then each enclosing context, then the global
   one. An input that no context provides is refused at validate time with the node path and
   the input name. A name declared only in the innermost `inputs:` passes through
   intermediate levels that do not declare it (Q-A).
6. Only a sub-workflow's declared `outputs` reach the enclosing context. An outer step definition that
   needs an undeclared inner output is refused at validate time.
7. The same sub-workflow used twice in one workflow validates when the node renames the
   outputs that would clash, and is refused without the renames, naming the output.
8. `with:` sets inner params; `params.X` forwards the outer param; an unknown param or a value
   of the wrong type is refused.
9. Inner approvals and decisions are task gates named by node path. Under `--no-hitl`, an
   inner decision without a `resolve` rule or `by: agent` refuses `plan create`, and
   `workflow show` lists it in `needs_human` by node path.
10. `workflow show` and `task show` draw sub-workflows collapsed; `--expand NODE` and
    `--expand all` draw them as subgraphs; `task show` shows inner step statuses.
11. `promote` refuses a workflow that uses a `draft` sub-workflow. `export` bundles every
    sub-workflow and every step definition it pins. `delete` of a sub-workflow version a workflow or task
    pins is refused with `in_use`.
12. An outer loop back to a node before a sub-workflow reopens every inner node that already
    ran; an inner loop stays inside its sub-workflow.
13. Existing workflows and tasks behave exactly as before: a task record written before this
    change (no `bindings`) loads and its briefs resolve inputs as today.
14. The existing suite, `ruff format --check`, `ruff check`, `mypy --strict` and
    `lint-imports` pass, on both storage backends. Tests run with `uv run pytest`.

## Paths in scope

- `src/orca_planner/bounded_context/workflow/**`
- `src/orca_planner/bounded_context/planning/**`
- `src/orca_planner/shared/mermaid.py`, new `src/orca_planner/shared/mermaid_draw.py`
- `src/orca_planner/interfaces/cli/**`
- `tests/**`
- `pyproject.toml` (one import-linter contract)
- `docs/**`, `README.md`, `examples/**` (a `jira-workflow` example using `feature-tdd`),
  `src/orca_planner/interfaces/cli/guides/orca-planner.md`, skill guides
- `docs/design/sub-workflows/impl/` (this task's records)

Not in scope: the `library` context, the plans file format, any change to existing step definition
or workflow YAML in the stores.
