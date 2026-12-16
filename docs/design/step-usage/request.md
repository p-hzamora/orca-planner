# Request: protect user-store step definitions used by project workflows in other repos

## Problem

A step definition in the user workflow store (`~/.orca-planner/steps/`) can be used by a workflow saved
in a project's own store (`<repo A>/.orca-planner/workflows/`). From repo B, `step-definition show`
reports that step definition version as unused, because the usage check only scans the workflow files
of the current project and of the user store. So repo B can:

- `step-definition edit X --user` and rewrite version N in place, changing what repo A's workflow runs;
- `step-definition delete X --user` and remove it, so repo A's workflow stops validating.

Step definitions used by user-store workflows are already safe.

## Scope

- `src/orca_planner/bounded_context/workflow/infrastructure/outbound/` (step definition usage scan,
  workflow store save hook, a project registry in the user store).
- `src/orca_planner/interfaces/cli/bootstrap.py` (wiring).
- `tests/` (new test file for this behaviour).
- Docs: `skill_guides/orca-planner/references/steps.md`, `store.md`, `docs/cheatsheet.md`.

## Constraints

- Infrastructure-only fix: no change to domain entities or application ports' meaning.
- Usage must be computed from the real workflow files, not from cached records, so a workflow
  deleted or edited in repo A stops counting at once, and a repo folder that was removed is
  skipped without error.
- No new runtime dependency. Python 3.14, mypy strict, ruff, import-linter contracts kept.
- Never write outside `ORCA_PLANNER_HOME` and the current project's `.orca-planner/`.

## Acceptance criteria

1. When a project saves a workflow into its own store (create, edit or import), the project
   is registered in the user store, once.
2. From any project, `step-definition show X@N` lists every workflow, in any registered project, whose
   file uses `X@N`; workflows of another project are labelled with that project's path.
3. From repo B, `step-definition edit X --user` on a version used by repo A's workflow writes version
   N+1 (`versioned`) and leaves version N unchanged.
4. From repo B, `step-definition delete X --user` on that version is refused with `in_use`, naming repo
   A's workflow.
5. After repo A deletes or edits its workflow so it no longer uses `X@N`, repo B can edit `X`
   in place and delete it.
6. A registered project whose folder no longer exists is ignored.

## Test cases requested

- A: project A workflow uses user step definition; from B the step definition shows as used, edit versions, delete
  refused.
- B: A deletes its workflow (`workflow delete --force` if pinned, else plain); from B the
  step definition is free again.
- C: A's project folder removed; B's commands still work and see no usage from A.
- D: registering is idempotent (saving several workflows registers the project once).
