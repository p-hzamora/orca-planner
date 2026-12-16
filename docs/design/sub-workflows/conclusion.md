---
outcome: delivered
---
## Decisions

- A node may use a whole workflow: `uses: workflow:ID@V`, drawn `[[Label]]` (kind `workflow`).
  Expansion happens once, at `plan create`, in `WorkflowCatalog.compile` through a pure
  `composition.py` service; the task stays flat with path-prefixed IDs (`build.specify`)
  (contract D-001). Alternative rejected: tasks that know about nesting at run time.
- Contexts: each workflow instance has its own context; the outermost is global. Only names in
  a workflow's `outputs:` are published one level up, renameable per node
  (`outputs: {INNER: OUTER}`). Inputs resolve nearest first. Settled at the gate (Q-A): a name
  in the innermost `inputs:` resolves through every enclosing level; intermediate levels need
  no declaration (overrides contract D-007).
- Static `bindings` per step (input -> producer step + output name), computed at plan create;
  absent on old and flat tasks, which keep today's lookup (D-002). `Task.exports` gives
  plans the global-context names (D-004).
- `with:` takes literals or `params.X` forwards, type-checked. Inner gates keep prefixed IDs.
- Zoom-in: `--expand PATH|all` on `workflow show` and `task show`; drawing primitives in a new
  `shared/mermaid_draw.py` because `shared/mermaid.py` imports yaml (D-014, Q-008).
- Versions: `promote` refuses draft sub-workflows; `export` bundles the tree; a version used by
  another workflow file cannot be deleted, even with `--force` (D-012); run records per
  workflow version, verify counted by step definition id or profile for composed tasks only (D-020, Q-002).
- Splits (decomposition, write sets per contract §0): S1 Mermaid, S2 composition model and
  S5 task bindings start in parallel (disjoint files, each needs only the contract). S3 codec,
  S4 expansion, S6 store rules and S7 drawing follow S2 in parallel (S4 also needs S5).
  S8 plan outputs is separate (one handler, needs S4). S9 CLI is one step (needs all).
  S10 docs last. Tests are one step in parallel with S1-S9 (one fixture, one file).

## Gotchas

- Inputs were matched by name to the nearest upstream step with no scope at all, so nesting
  needed a stored binding, not just ID prefixes.
- The Mermaid parser did not accept `[[...]]`, and `shared/mermaid.py` imports yaml, which
  planning application code may not import.
- `Step.generation` starts at 1: the test design for loops had the wrong numbers (Q-001).
- `Task.verified` matches step definition id `verify`, not the `verify` profile.
- The contract moved several write sets again (persistence needs no change; `brief.py`,
  `workflow_handlers.py`, `workflow_dto.py` moved between steps): `contract.md` §0 wins over
  `decomposition.md`, as in `plans`.
- The architect did not run a `ddd-reviewer` challenge round (it may not spawn agents).

## Do differently

- Kept from `plans`: `--hitl` with an approval after the review worked; the open
  questions were settled by the user before approval, not passed silently.
- Run contract before the final decomposition (the workflow still orders task before contract).
- In the implementation task: carry `settlements.md` into the request, add the T2
  pass-through test, and run a `ddd-reviewer` round on the contract before coding.

## Evidence

- docs/design/sub-workflows/review.md: AC1-AC13 traced to contract sections and T1-T12.
- docs/design/sub-workflows/contract.md: signatures, DTOs, errors, storage, D-001-D-020.
- docs/design/sub-workflows/settlements.md: gate decisions overriding the contract.
- docs/design/sub-workflows/spec.md, test-designs.md, decomposition.md.
