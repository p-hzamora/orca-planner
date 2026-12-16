# Decomposition

Prior conclusions applied: tests and implementation in separate branches/worktrees with
disjoint writes; the contract's write sets (contract.md §0) are authoritative; evidence is
generated from the brief (scratchpad ev.py), not copied by hand.

| Step | Inputs | Outputs | Writes | Waits for |
|---|---|---|---|---|
| contract | specification, decomposition | contract | docs/design/step-usage/contract.md | task |
| tests | contract, acceptance_criteria, test_designs | test_suite (branch step-usage/tests) | tests/test_step_usage.py | contract |
| impl | contract, specification | implementation (branch step-usage/impl) | src/orca_planner/bounded_context/workflow/infrastructure/outbound/yaml_steps.py, src/orca_planner/interfaces/cli/bootstrap.py | contract |
| integrate | test_suite, implementation | integration_branch (step-usage/integration) | merge of both branches | tests, impl |
| verify | integration_branch, acceptance_criteria | verification_report | docs/design/step-usage/verification.md | integrate |
| docs | specification, verification_report | docs | skill_guides/orca-planner/references/{step definitions,store}.md, docs/cheatsheet.md | approve |
| conclude | request, decomposition, verification_report | conclusion | docs/design/step-usage/conclusion.md | approve |
| merge | integration_branch, conclusion | delivery | fast-forward feat/orca-planner | deliver |

## Why these splits

- `tests` ∥ `impl`: disjoint write sets (`tests/` vs `src/`), both built only against the
  contract.
- `impl` is not split with `step split`: the registry, the store save hook and the usage scan
  are ~60 lines in one module plus wiring; the bootstrap edit consumes all three.
- `docs` ∥ `conclude`: disjoint writes.
- No other parallelism: every other step consumes its predecessor's output.
