# Specification: late binding of steps by role and variant (v1)

Bounded context for all requirements: `workflow` (steps, workflows, composition), plus `planning` for plan creation/show. Ubiquitous-language flag: "role" and "variant" are new terms; "kind" (task/decision/approval/workflow) is unrelated to "role"; the existing step `Profile.role` text is a different "role" (prompt text) and must not be confused with `implements: ROLE`.

## Behaviour (user wording kept)
R1 (workflow/domain, Step entity): A step may declare `implements: ROLE` and `variant: KEY` (both `[a-z][a-z0-9-]*`). Both or neither.
R2 (workflow/domain, reference parser `parse_uses` + new value object RoleRef): `uses: role:ROLE` is a late-bound reference; WorkflowNode gains `variant` (literal or `params.NAME`, a str workflow param) and kind stays "step".
R3 (workflow/domain service + application handlers, IStepStore port): every variant of a role has identical `inputs` and `outputs`; `step validate`/`create` refuse a variant whose interface differs, with `invalid_step` naming the difference.
R4 (workflow/application + infrastructure yaml_steps): lookup by (role, variant) in the step store; project layer wins over user layer; zero or two matches is a clear error naming role and variant.
R5 (workflow/application, workflow validate): a late-bound node validates when every candidate variant (param allowed values/default, or the literal) resolves; error at `workflow validate` otherwise.
R6 (planning/application + workflow adapter, plan create): `plan create --param NAME=VALUE` resolves role+variant, pins the exact `step@N`, builds the plan as if the node named it; re-creating same plan with same param is `unchanged`; the plan stores the pinned version.
R7 (interface/cli responses, planning drawing): `workflow show` and `plan show --mermaid` show role and variant on the node label; `--json` only gains fields.
Constraints: plan pins version at creation; existing steps/workflows/plans load unchanged; mypy strict, ruff, import-linter kept; no new dependency.
## Out of scope
Sub-workflow roles; GUI (palette, inspector, drawing); changing existing step semantics; new dependencies.
## Verification mapping
AC1 -> case B + A (step create accepts two variants, refuses third with invalid_step naming outputs difference).
AC2 -> case A/E workflow validate with role node, params.code, all variants present.
AC3 -> case A: plan create --param code=typescript, task shows implement-ts@N.
AC4 -> case C: missing variant error names role and variant.
AC5 -> idempotent plan create returns unchanged (case A).
AC6 -> workflow show / plan show --mermaid contain role and variant (cases A, E).
Case D -> project step shadows user step. Case F -> existing workflows/plans unchanged (full existing suite green).
Coordination note: worker-field plan also reshapes Step/node entities; contract and later tasks wait for its merge.
