---
outcome: delivered
---
## Decisions
- Infrastructure-only fix (contract D-3): a `RegisteringStore` decorator composed in bootstrap
  registers a project in `~/.orca-planner/projects/<tag>` when it saves a workflow into its
  own store; `WorkflowStepUsage(project, user)` also scans every registered project.
- Usage is read from the real workflow files on every call (D-2), so edits and deletes in the
  other repo take effect at once; removed repos are skipped, nothing is pruned (D-7).
- Registration is best-effort (D-5): a read-only user store gives no cross-project protection
  rather than failing a save that already happened.
- Splits from the decomposition: `tests` ∥ `impl` in separate worktrees and branches
  (`step-usage/tests`, `step-usage/impl`) with disjoint writes; `impl` kept as one step (one
  module plus wiring); `docs` ∥ `conclude` with disjoint writes.
- Delivered by merging `step-usage/integration` into `feat/orca-planner` (not the workflow's
  default `main`), as in plans-impl.
## Gotchas
- `step brief` is refused for steps that are not ready yet, so the design step definitions cannot be
  read ahead; read each brief when it becomes ready.
- The `tests` step definition requires every new test to fail first, but tests that guard existing
  behaviour (no usage when none exists, unlabelled local hits) cannot; recorded as a deviation.
- The ddd-auditor's deterministic script reports NO_TOPOLOGY for this layout; the audit rests
  on import-linter and manual review.
- Projects that saved workflows before this change are protected only after their next save.
## Do differently
- Let `write-tests` distinguish "must fail first" tests from regression guards.
- Ship the evidence helper (generate evidence keys from the brief) as a command instead of a
  scratch script; it removed every key mismatch in this run.
## Evidence
- docs/design/step-usage/verification.md: 322 tests pass, lint/type/import clean, audit PASS,
  AC1–AC6 mapped to tests and live CLI output.
- Commits: 58b9a89 (tests), 8d7ff82 (impl), 5831385 (docs), merged in step-usage/integration.
