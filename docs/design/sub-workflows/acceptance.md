# Acceptance criteria

Verbatim from request.md.

1. `workflow validate` accepts a node `uses: workflow:ID@V` and refuses an unknown workflow
   or version with `invalid_workflow`, naming the node.
2. A cycle of workflows (A uses B uses A) is refused, naming every workflow in the cycle.
3. `plan create` expands a sub-workflow node into its inner steps and gates, with IDs prefixed
   by the node path (`build.specify`; nested: `build.review.check`).
4. Edges into a sub-workflow node lead to its entry nodes (no inner predecessor); edges out of
   it leave from its exit nodes (no inner successor). Parallelism inside is unchanged.
5. A step definition's input resolves from its own context, then each enclosing context, then the global
   one. An input that no context provides is refused at validate time with the node path and
   the input name.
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
13. Existing workflows and tasks behave exactly as before.

## Paths in scope

- `docs/design/sub-workflows/` (design only, no code)
- Code the design will touch later (read only here): `src/orca_planner/bounded_context/workflow/**`, `src/orca_planner/bounded_context/planning/**` (task creation, gates, loops, instructions), `src/orca_planner/shared/mermaid.py`, `src/orca_planner/interfaces/cli/**`, docs and guides.
