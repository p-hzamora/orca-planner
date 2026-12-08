# Requested test cases (verbatim from request.md)

- A: project A workflow uses user step; from B the step shows as used, edit versions, delete
  refused.
- B: A deletes its workflow (`workflow delete --force` if pinned, else plain); from B the
  step is free again.
- C: A's project folder removed; B's commands still work and see no usage from A.
- D: registering is idempotent (saving several workflows registers the project once).

Paths in scope: `src/orca_planner/bounded_context/workflow/infrastructure/outbound/`,
`src/orca_planner/interfaces/cli/bootstrap.py`, `tests/test_step_usage.py`,
`skill_guides/orca-planner/references/{steps,store}.md`, `docs/cheatsheet.md`.
