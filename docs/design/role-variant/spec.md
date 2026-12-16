# Specification: late binding of step definitions by role and variant (v1)

Bounded context for all requirements: `workflow` (step definitions, workflows, composition), plus `planning` for task creation/show. Ubiquitous-language flag: "role" and "variant" are new terms; "kind" (step/decision/approval/workflow) is unrelated to "role"; the existing step definition `Profile.role` text is a different "role" (prompt text) and must not be confused with `implements: ROLE`.

## Behaviour (user wording kept)
R1 (workflow/domain, Step definition entity): A step definition may declare `implements: ROLE` and `variant: KEY` (both `[a-z][a-z0-9-]*`). Both or neither.
R2 (workflow/domain, reference parser `parse_uses` + new value object RoleRef): `uses: role:ROLE` is a late-bound reference; WorkflowNode gains `variant` (literal or `params.NAME`, a str workflow param) and kind stays "step definition".
R3 (workflow/domain service + application handlers, IStepStore port): every variant of a role has identical `inputs` and `outputs`; `step-definition validate`/`create` refuse a variant whose interface differs, with `invalid_step` naming the difference.
R4 (workflow/application + infrastructure yaml_steps): lookup by (role, variant) in the step definition store; project layer wins over user layer; zero or two matches is a clear error naming role and variant.
R5 (workflow/application, workflow validate): a late-bound node validates when every candidate variant (param allowed values/default, or the literal) resolves; error at `workflow validate` otherwise.
R6 (planning/application + workflow adapter, plan create): `plan create --param NAME=VALUE` resolves role+variant, pins the exact `step definition@N`, builds the task as if the node named it; re-creating same task with same param is `unchanged`; the task stores the pinned version.
R7 (interface/cli responses, planning drawing): `workflow show` and `task show --mermaid` show role and variant on the node label; `--json` only gains fields.
Constraints: task pins version at creation; existing steps/workflows/tasks load unchanged; mypy strict, ruff, import-linter kept; no new dependency.
## Out of scope
Sub-workflow roles; GUI (palette, inspector, drawing); changing existing step definition semantics; new dependencies.
## Verification mapping
AC1 -> case B + A (step-definition create accepts two variants, refuses third with invalid_step naming outputs difference).
AC2 -> case A/E workflow validate with role node, params.code, all variants present.
AC3 -> case A: plan create --param code=typescript, step shows implement-ts@N.
AC4 -> case C: missing variant error names role and variant.
AC5 -> idempotent plan create returns unchanged (case A).
AC6 -> workflow show / task show --mermaid contain role and variant (cases A, E).
Case D -> project step definition shadows user step definition. Case F -> existing workflows/tasks unchanged (full existing suite green).
Coordination note: worker-field task also reshapes Step definition/node entities; contract and later steps wait for its merge.
