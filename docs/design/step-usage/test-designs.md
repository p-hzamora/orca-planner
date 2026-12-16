# Test designs (tests/test_step_usage.py, both backends via conftest)

Shared setup: `tmp_path/home` is `ORCA_PLANNER_HOME`; repos `tmp_path/a` and `tmp_path/b`
(each with `git init` not needed: the store is `.orca-planner` in the cwd). In the user store:
step definition `probe@1` (step, no inputs, output `report`). In repo A's project store: workflow
`checks@1` with one node `run: {uses: probe@1}`. Helper `call(capsys, *args, code=0)`.

## T1 (case A, AC2-AC4): another repo's workflow protects a user step definition
- Setup: chdir A, `step-definition create probe --user`, `workflow create checks` (project). chdir B.
- Action/assert:
  - `step-definition show probe@1` → `pinned_by == [f"workflow:checks@1 ({A}/.orca-planner)"]`
    where `{A}` is `tmp_path/a` resolved.
  - `step-definition edit probe --user --from edited.yaml` → `outcome == "versioned"`,
    `step definition.version == 2`; `home/steps/probe/1.yaml` text equals its text before the edit.
  - `step-definition delete probe@1 --user` → exit 1, `code == "in_use"`,
    `metadata.pinned_by == {"probe@1": [f"workflow:checks@1 ({A}/.orca-planner)"]}`.

## T2 (case B, AC5): the step definition is free once A stops using it
- Setup: as T1 up to the workflow. chdir A, `workflow delete checks` (unpinned, no --force).
  chdir B.
- Assert: `step-definition show probe@1` → `pinned_by == []`; `step-definition edit probe --user` → `saved`,
  version 1; `step-definition delete probe --user` → `versions == [1]`.

## T3 (case C, AC6): a removed repo is ignored
- Setup: as T1 up to the workflow; then `shutil.rmtree(tmp_path / "a")`. chdir B.
- Assert: `step-definition show probe@1` → `pinned_by == []`; `step-definition delete probe --user` succeeds.

## T4 (case D, AC1): registration is idempotent
- Setup: chdir A, `step-definition create probe --user`, `workflow create checks`, `workflow create
  more` (same node), `workflow edit checks` with a new description.
- Assert: `list((home / "projects").iterdir())` has exactly one file whose stripped text is
  `str((tmp_path / "a" / ".orca-planner").resolve())`.

## T5 (AC2 labels): the current project and the user store stay unlabelled
- Setup: chdir A, user step definition `probe`, project workflow `checks`, user workflow `shared`
  using `probe@1`.
- Assert from A: `step-definition show probe@1` → `pinned_by == ["workflow:checks@1",
  "workflow:shared@1"]` (no path suffix).
