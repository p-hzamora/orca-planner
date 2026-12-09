# Verification report: sub-workflows

Branch `sub-workflows-impl` (integration worktree), run on 2026-12-09. Every test runs on
both storage backends (file and sqlite) through the autouse `backend` fixture.

## Commands

| Check | Command | Result |
| --- | --- | --- |
| Full suite | `uv run pytest -q` | 448 passed (368 existing + 80 new: 40 cases x 2 backends) |
| Format | `uv run ruff format --check src tests` | all Python files formatted. `ruff format --check .` also flags Python snippets inside 4 design Markdown files (programs and step-usage design contracts on main have the same), not code |
| Lint | `uv run ruff check .` | All checks passed |
| Types | `uv run mypy --strict src` | no issues in 142 source files |
| Import boundaries | `uv run lint-imports` | 10 kept, 0 broken (7 existing + 3 new) |
| Design audit | python-suite:ddd-auditor on the 31 changed files | PASS, no violations; R-2 and R-10 documented exceptions |

## Acceptance criteria

All tests are in `tests/test_sub_workflows.py`.

| AC | Evidence |
| --- | --- |
| AC1 `workflow:ID@V` accepted; unknown refused naming the node | `test_t1_sub_workflow_node_expands_into_prefixed_wired_tasks`, `test_t3b_bad_workflow_references_name_the_node` |
| AC2 cycle refused naming every workflow | `test_t3a_workflow_cycle_is_refused_by_validate_and_create` |
| AC3 expansion with path-prefixed IDs, nested | `test_t1_...`, `test_t2a_nested_sub_workflows_two_levels_deep` |
| AC4 entry and exit wiring | `test_t1_...` (edges into entries, out of exits) |
| AC5 context resolution, nearest first; refusal with path and name; pass-through (Q-A, Q-I-001) | `test_t4a_input_resolves_from_the_enclosing_context`, `test_t4b_inner_producer_shadows_the_outer_one`, `test_t4c_input_no_context_provides_is_refused`, `test_t2b_pass_through_binds_ticket_to_outer_producer`, `test_t2c_pass_through_without_any_producer_is_refused` |
| AC6 only declared outputs published | `test_t5_undeclared_inner_output_is_refused` |
| AC7 same sub-workflow twice, renames | `test_t6a_...`, `test_t6b_renamed_outputs_validate_and_bind_to_the_renamed_producer`, `test_t6c_renaming_an_unpublished_output_is_refused` |
| AC8 `with:` literals and `params.X`; unknown and mistyped refused | `test_t7a_forwarded_param_drives_the_inner_decision`, `test_t7b_bad_params_are_refused_with_the_same_message_by_create`, `test_t7b_unset_required_param_is_refused` |
| AC9 inner gates by node path; open inner decision under `--no-hitl` refused, `needs_human` by path | `test_t8a_inner_approval_is_resolved_by_its_node_path`, `test_t8b_inner_open_decision_under_no_hitl_is_refused` |
| AC10 collapsed and expanded Mermaid, inner statuses | `test_t9a_...`, `test_t9b_workflow_show_nested_and_all`, `test_t9c_plan_show_draws_inner_statuses`, `test_t9d_flat_plan_and_workflow_have_nothing_to_expand`, `test_t9e_mermaid_id_collision_with_a_literal_double_underscore_key` |
| AC11 promote refuses draft sub-workflows; export bundles the tree; delete refused `in_use` | `test_t10a_promote_refuses_a_draft_sub_workflow`, `test_t10c_export_bundles_every_sub_workflow_and_step`, `test_t10d_delete_of_a_used_version_is_refused_with_in_use` |
| AC12 outer loop reopens inner nodes (generation 2); inner loop stays inside | `test_t11a_outer_loop_reopens_every_inner_node`, `test_t11b_inner_loop_stays_inside_its_sub_workflow` |
| AC13 existing workflows and plans unchanged; old records load | 368 existing tests pass; `test_t12a_old_plan_record_without_bindings_loads_and_resolves`, `test_t12b_flat_workflows_behave_as_before`, `test_t10b_flat_plans_keep_the_step_id_verify_rule` |
| AC14 suite, ruff, mypy strict, lint-imports on both backends | Commands table above |

## Fixes made during integration

- `59f0fe2` fix(workflow): `WorkflowNodeDto.uses` is the node `reference` (contract §6.3), so a
  workflow node shows `workflow:inner@1`; run stats count only plan pins, not workflow files
  that reference the version.
- `fe6b14e` test: the `outer-lit` fixture now has its own id; T8a no longer asks for a
  decision brief of an approval (orca-planner has never offered one; the approval is still
  resolved by its node path).

## Known limitation

Per Q-I-001 a standalone intermediate workflow (`mid@1` without `inputs:`) is refused, and
`workflow create`/`edit` validate before saving, so such a workflow can only be stored as a
file or by declaring `inputs: [ticket]`. See the conclusion.
