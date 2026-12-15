# verification_report: plan `plan-workspace`, task `verify` (verify@1)

> Since dispatch-model-flag, the `agent` and `coordinator_agent` settings are `model` and `coordinator_model`; see `skill_guides/orca-planner/references/orca.md`.

Verified commit: `8dda3e0`, the tip of `plan-workspace/integrate`. The input names `73a22d3`, but the branch has since gained `d34aa6a` (test alignment) and `8dda3e0` (docs), and the integration worktree is at `8dda3e0`. Checks ran in a worktree at that same commit:
/home/phzamora/orca/workspaces/pronoia/orca-planner-13110251d7ec4697865b44f90fe5b48f

## Criteria of this task

1. **Every test passes.** PASS. `uv run pytest -q` gave `1171 passed, 1 skipped in 92.46s`, with 0 failures and 0 errors. A second run gave the same counts (`1171 passed, 1 skipped in 90.93s`). The skip is `tests/test_plan_delete.py:496` ("the folder removal belongs to the file backend"). It was already there before this branch, and that file is not changed by it.
2. **Lint and the design audit report no violations.** PASS.
   - The ruff-linter agent ran `ruff check .` (ruff 0.15.11, project config). Result: `All checks passed!`, exit code 0.
   - `uv run ruff format --check --exclude '*.md' .` gave `211 files already formatted`, exit code 0.
   - With markdown included, `ruff format --check .` flags code blocks in 4 files under `docs/design/` (programs, step-usage, sub-workflows, sub-workflows/impl `contract.md`). These files are unchanged by this branch (`git diff main...HEAD -- docs/design` is empty), and the same check on a `main` export reports the same 4 files, so this was already there before the branch.
   - The ddd-auditor agent's verdict is **AUDIT PASS**, with no violations at medium severity or higher. It has 4 low-severity notes, which are not violations:
     - The `IWorkspaceReceipts` port is synchronous, so the async handler does blocking file I/O.
     - `orca_start_handler.py:102,108` does a read-only lookup through the write unit of work.
     - `orca_start_handler.py:110` translates `UnknownPlan` into `UnknownProgram`.
     - `orca_commands.py:126` takes `--yes` but never reads it. `dispatch` does the same, and the command is idempotent.
     - The deterministic `ddd-check.py` script returned NO_TOPOLOGY (exit code 3, the code is under `src/orca_planner/bounded_context/`), so the auditor checked the boundaries by hand with file:line evidence.
3. **Each acceptance criterion links to its evidence.** See below.

## Acceptance criteria → evidence (all tests pass at 8dda3e0)

- **AC1** Default placement → `--worktree new-child`. Evidence: `tests/test_orca.py::test_default_placement_starts_worker_as_child` (asserts `worker["worktree"] == "new-child"` and `repo is None`) and `tests/test_orca_defaults.py::test_dispatch_uses_the_project_repo_base_and_agent`.
- **AC1b** current / top-level / flag override / `--repo` only for top-level. Evidence:
  - `tests/test_orca.py::test_placement_maps_to_worktree_selector` (cases config-current, flag-beats-config, flag-top-level, child-ignores-repo, child-passes-base, current-ignores-base)
  - `tests/test_orca.py::test_top_level_without_repo_is_missing_orca_repo`
  - `tests/test_worker_placement.py::test_placement_rules`
  - `tests/test_orca_defaults.py::test_instructions_omit_repo_for_child_placement`, `test_instructions_keep_repo_and_base_for_top_level_placement`, `test_instructions_omit_repo_and_base_for_current_placement`
  - Mapping in `src/.../infrastructure/outbound/orca/workers_adapter.py:23-27`
- **AC2** Invalid placement → `invalid_settings`, and worker-start is not called. Evidence: `tests/test_orca.py::test_invalid_placement_is_invalid_settings`, `test_bad_config_placement_names_the_allowed_values_on_any_command`, `tests/test_orca_defaults.py::test_invalid_orca_settings_are_refused` and `tests/test_worker_placement.py::test_parse_refuses_anything_else_with_invalid_placement`.
- **AC3** One Orca launch and a saved receipt. Evidence: `tests/test_orca_start.py::test_start_launches_once_and_saves_receipt`. It asserts that the calls are exactly `worktree show` then `worktree create`, that the worktree name is `plan-csv`, and that the receipt file `plan-csv.json` equals the returned receipt.
- **AC4** An idempotent re-run returns the same receipt and launches no second coordinator. Evidence:
  - `tests/test_orca_start.py::test_second_start_returns_same_receipt`, `test_second_start_ignores_a_changed_config`
  - `test_lost_create_reply_is_adopted_without_a_second_coordinator`, `test_existing_worktree_without_receipt_is_adopted_not_launched`
  - `tests/test_orca_start_program.py::test_plan_and_program_start_racing_launch_one_coordinator`
- **AC5** Program workspace `program-<id>`. Evidence: `tests/test_orca_start_program.py::test_program_gets_one_workspace`, `test_member_plan_of_a_started_program_is_refused`, `test_program_with_a_member_plan_workspace_is_refused`, `test_unknown_program_calls_nothing` and the snapshot `tests/snapshots/coordinator_prompt@1.program.txt`.
- **AC6** The prompt has the plan ID, the absolute store, the run ID and the loop. Evidence: `tests/test_coordinator_prompt.py::test_prompt_carries_the_loop_in_order_and_the_store_on_every_command` and `tests/test_orca_start.py::test_prompt_sent_to_orca_is_the_rendered_template` (the store is absolute and appears in the prompt).
- **AC7** The prompt is deterministic, covered by a snapshot, and versioned. Evidence:
  - `tests/test_coordinator_prompt.py::test_prompt_matches_the_frozen_snapshot_and_is_deterministic`, `test_template_is_versioned`
  - Snapshots `tests/snapshots/coordinator_prompt@1.plan.txt`, `coordinator_prompt@1.plan.sqlite.txt`, `coordinator_prompt@1.program.txt`
  - The receipt records `template: coordinator_prompt@1`
- **AC8** The store is shared and `plan show` works from another directory. Evidence: `tests/test_orca_start.py::test_coordinator_elsewhere_sees_same_plan`. It changes to a new directory, passes `--store`/`--project` from the receipt, gets the same result from `plan show csv`, and dispatches a `new-child` worker. It also checks that no `.orca-planner` folder is created in that directory.
- **AC9** Orca unavailable → `orca_unavailable`, nothing is half-saved, and a retry reconciles. Evidence: `tests/test_orca_start.py::test_orca_unavailable_saves_nothing_and_reconciles`, run for each of down, missing-binary and show-error. It checks that no receipt and no worktree exist and the plan is unchanged, and that a retry then succeeds. The handler saves the receipt only after Orca opens the workspace (`orca_start_handler.py:149-177`, per the audit).
- **AC10** `coordinator_agent` / `coordinator_effort` apply to `orca start` only. Evidence:
  - `tests/test_orca_start.py::test_coordinator_agent_overrides_for_start_only`, `test_explicit_coordinator_effort_needs_a_model`, `test_start_without_any_agent_is_missing_worker_agent`
  - `tests/test_orca_defaults.py::test_coordinator_keys_are_valid_and_never_reach_the_worker_choice`, `test_coordinator_resolution_rules`
- **AC11** Skill guide and docs. Evidence: `tests/test_orca_start_docs.py::test_orca_guide_says_tackle_plan_means_orca_start_then_stop`, `test_orca_guide_tells_a_coordinator_agent_to_follow_the_loop`, `test_readme_and_cheatsheet_document_the_command_and_the_settings`. The files are `skill_guides/orca-planner/references/orca.md`, `README.md` and `docs/cheatsheet.md`.
- **AC12** Guards. Evidence: the existing dispatch/reconcile tests in `tests/test_orca.py` pass. The branch diff on that file has 259 insertions and 4 deletions; the deletions are only in the fake Orca script header, where the worktree flag changed. `tests/test_instructions.py`, `tests/test_worker.py` and `tests/test_orca_defaults.py` changed only to align with the `new-child` default (commit `d34aa6a`). The full suite passes.

## Open notes (not blocking)
- The 4 low-severity audit notes listed above.
- The markdown code-block formatting in `docs/design/*/contract.md` was already there on `main`.
