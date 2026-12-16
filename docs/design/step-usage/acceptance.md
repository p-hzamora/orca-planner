# Acceptance criteria (observable)

1. Saving a workflow into a project store (create, edit, import) creates exactly one file
   `$ORCA_PLANNER_HOME/projects/<tag>` whose content is that project's `.orca-planner` path.
2. `step-definition show X@N --json` from any project returns `pinned_by` containing
   `workflow:W@V (<path of other project>/.orca-planner)` for each other registered project
   whose `workflows/W/V.yaml` uses `X@N`, and `workflow:W@V` for workflows of the current
   project or the user store.
3. From repo B, `step-definition edit X --user --from F --yes` returns `outcome: versioned`, version N+1,
   and `~/.orca-planner/steps/X/N.yaml` is byte-identical to before.
4. From repo B, `step-definition delete X --user --yes` exits 1 with `error.code == "in_use"` and
   `metadata.pinned_by["X@N"]` naming repo A's workflow.
5. After repo A's workflow no longer uses `X@N` (deleted or edited to a new version), from B
   `step-definition edit` returns `saved` (same version) and `step-definition delete` succeeds.
6. With repo A's folder removed, every command in B succeeds and `pinned_by` has no entry
   from A.
