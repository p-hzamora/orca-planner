# Verification (step-usage/integration @ ec8b69f)

## Checks
- `uv run pytest`: 322 passed (310 existing + 12 new: 6 tests × 2 backends).
- `ruff format --check`: 151 files already formatted. `ruff check .`: All checks passed.
- `mypy` (strict): no issues in 133 source files. `lint-imports`: 7 kept, 0 broken.
- Design audit (python-suite:ddd-auditor): PASS on write set, ports/domain untouched, adapter
  placement, composition in bootstrap, §1 signatures, §3 errors, §2/§4 shapes. Its
  deterministic ddd-check script reported NO_TOPOLOGY (not applicable to this layout), so the
  layer rules rest on import-linter plus the manual review. Non-blocking notes: registry paths
  kept as written (already resolved); `# noqa: S324` on sha1 is a tag, not security.
- Deviation: ruff was run directly, not through the ruff-linter agent.

## Acceptance criteria → evidence
| AC | Evidence |
|---|---|
| 1 | `test_a_project_registers_once`; live: one file `home/projects/a8b54d1d` holding `.../e2e/a/.orca-planner` |
| 2 | `test_another_repos_workflow_protects_a_user_step`, `test_the_current_project_and_user_store_are_not_labelled`; live: `Pinned by: workflow:checks@1 (.../e2e/a/.orca-planner)` from repo B |
| 3 | same test asserts `versioned` v2 and `steps/probe/1.yaml` unchanged; live: `probe@2 [step] (versioned, user)` |
| 4 | same test asserts exit 1 `in_use` naming A's workflow; live: `error [in_use]: Step definition 'probe' is used by ['workflow:checks@1 (...)']` |
| 5 | `test_the_step_is_free_once_the_other_repo_stops_using_it`; live: after A's `workflow delete checks`, B shows no pins and `step-definition delete probe@1` succeeds |
| 6 | `test_a_removed_repo_is_ignored` |
