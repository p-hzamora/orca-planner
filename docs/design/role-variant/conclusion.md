---
outcome: delivered
---
## Decisions
- Late binding via `WorkflowNode.uses: StepRef | RoleRef` plus `variant` (literal or `params.NAME`); binding happens in `expand` from instance params. Rejected: a pre-pass rewriting nodes (cannot know nested params), a flag on StepRef (invalid states).
- Precedence (project over user) and the 0/2-match errors are pure domain (`select_variant`); `IStepStore.find_by_role` is a raw-data port.
- Interface rule checked in `StepService` at create/edit/validate, comparing inputs/outputs as sets.
- Added optional `WorkflowParam.values` so "every variant the param allows" is defined; roles only for task steps (assumptions, not asked).
- Splits: T1 domain (workflow), T2 application, T3 infrastructure + planning adapter, T4 CLI responses, T5 tests, T6 docs. In the plan the impl was one task over src/** and tests one over tests/**, disjoint, run in parallel, because the node reshape is tightly coupled.
## Gotchas
- `plan show --mermaid` was empty for flat plans (drawing only for plans with instances); fixed to draw when a task is late-bound.
- The tests were written without reading src, so signatures guessed from the contract needed fixes at integration (export flags, fake step fields, role as str).
- commit-cli plans one commit per scope; collapsed to one per task by editing the plan JSON.
- Other plans reshaped the same entities; contract waited for worker-field to merge.
## Do differently
- Put exact signatures (types of args) in the contract so blind test writers match them.
- List every consumer file (program_dto, plan.py _child) in write sets up front.
## Evidence
- Verification report: /home/phzamora/Desktop/orca-planner/.orca-planner/plans/role-variant/evidence/verify/verify-1/verification_report/verification_report.md (705 passed, ruff/mypy/lint-imports clean, auditor PASS).
- Branches role-variant/impl, role-variant/tests, role-variant/integration.
