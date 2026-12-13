# Verification report role-variant (integration worktree role-variant-integration, HEAD 39e8d25)
Checks re-run by coordinator: uv run pytest -> 705 passed, 1 skipped; ruff check . clean; ruff format --check src tests clean (only 4 pre-existing docs/design markdown files fail a whole-repo format check, untouched by this plan); mypy: no issues in 149 files; lint-imports: 10 kept, 0 broken. ruff-linter agent: no violations. ddd-auditor: PASS (script scanned=24 violations=0); one low note: assert isinstance(node.uses, StepRef) in workflow_adapter.py:113.
AC1 tests/test_role_variant.py::test_b_two_variants_*, test_b_a_variant_with_a_different_interface_is_refused
AC2 test_c_validate_passes_when_every_candidate_exists, test_e_a_literal_variant_validates_without_params_and_pins
AC3 test_a_param_variant_pins_the_matching_step, test_e_task_definition_carries_role_and_variant
AC4 test_c_plan_create_with_an_unknown_variant_names_role_and_variant, test_c_validate_fails_when_a_candidate_variant_is_missing
AC5 test_e_creating_the_same_plan_twice_is_unchanged
AC6 test_e_workflow_show_and_mermaid_name_role_and_variant (needed fix fffe5af: plan show --mermaid was empty for flat plans)
Cases D: test_d_*; F: test_f_* guards and the unchanged existing suite.
