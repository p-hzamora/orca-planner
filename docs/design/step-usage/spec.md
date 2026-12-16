# Specification: step definition usage across projects

## Behaviour

- **Project registry.** The user workflow store gains `projects/`, one file per project that
  has saved a workflow into its own store. File name: an 8-character tag (sha1 of the
  resolved project `.orca-planner` path); content: that path and a newline. Written when the
  workflow store saves a workflow into the `project` layer (create, edit, import, promote of
  a project copy). Writing an existing, identical file is a no-op, so registration is
  idempotent (AC1, case D).
- **Usage scan.** `WorkflowStepUsage.pinned_by(step definition, version)` scans, in order: the current
  project's `workflows/`, the user store's `workflows/`, then the `workflows/` folder of every
  registered project other than the current one. Each match is read from the real file
  (`uses: STEP@VERSION`), so the answer always reflects what the files say now (AC2, AC5).
  Labels: `workflow:W@V` for the current project and the user store;
  `workflow:W@V (<path>)` for another project (AC2).
- **Missing projects.** A registered path that is not a directory, or a file that cannot be
  read, is skipped silently (AC6, case C).
- **Effect on commands** (no code change needed in the application layer): `step-definition edit` edits
  in place only when `pinned_by` is empty, so a use in repo A makes B's edit write N+1 (AC3).
  `step-definition delete` refuses with `in_use` when `pinned_by` is non-empty (AC4). Both become free
  again as soon as A's file no longer uses the version (AC5).

## Constraints (from the request)

- Infrastructure only: `yaml_steps.py`, `yaml_workflows.py`, `bootstrap.py`.
- Computed from real files, never from cached records.
- Writes only under `ORCA_PLANNER_HOME` and the current project's `.orca-planner/`.
- No new dependency; mypy strict, ruff, import-linter clean.

## Out of scope

- Tasks that pin a project workflow in another repo (tasks copy their steps; unaffected).
- Step definitions in the project layer used by workflows of other projects (a project store is private
  to its repo by construction).
- Pruning stale registry entries (they are skipped, and cost one `is_dir` check).
- Projects that saved workflows before this change are registered the next time they save
  one; no migration.
- Concurrent writes to the registry: each project writes only its own file.

## Verification per acceptance criterion

| AC | Verified by |
|---|---|
| 1 | test D: two `workflow create` in A, assert one file in `home/projects/` with A's path |
| 2 | test A: `step-definition show X@1` from B lists `workflow:W@1 (<A>/.orca-planner)` |
| 3 | test A: `step-definition edit X --user` from B → `versioned`, v2; `steps/X/1.yaml` unchanged |
| 4 | test A: `step-definition delete X --user` from B → exit 1, `in_use`, pinned_by names A's workflow |
| 5 | test B: A runs `workflow delete W`; from B `step-definition edit` → `saved` v1, `step-definition delete` ok |
| 6 | test C: remove A's folder; from B `step-definition show` has no A entry, `step-definition delete` ok |
