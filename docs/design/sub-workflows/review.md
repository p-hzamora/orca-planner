# Design review: sub-workflows

Inputs: `acceptance.md` (AC1-AC13), `contract.md` (sections, D-001-D-020, Q-001-Q-009),
`test-designs.md` (T1-T12). Report only; the design is not changed here.

## Traceability

| AC | Contract | Test design | Status |
| --- | --- | --- | --- |
| AC1 `workflow:ID@V` accepted; unknown workflow/version refused, naming the node | §2.1 (`NodeKind`, `reference`), §2.3 validation, §3 codec, §10 errors | T3 "Also" | traced |
| AC2 workflow cycle refused, naming the chain | §2.2 `build_tree` cycle rule, D-011 | T3 | traced |
| AC3 expansion with path-prefixed IDs | §2.5 flat expansion, §5.2 compile, D-001 | T1, T2 | traced |
| AC4 entry/exit wiring, inner parallelism kept | §2.5, §12 "Exit on a skipped branch" | T1 | traced |
| AC5 input from own, then enclosing contexts; unresolved refused | §2.4 `resolve_input`, §4.1 `Binding`, §4.2 `Task.artifacts`, D-002, D-007 | T4 | traced, see Q-A |
| AC6 only declared outputs published | §2.3 rule 3, §2.4 properties | T5 | traced |
| AC7 same sub-workflow twice; renames | §2.3 clash rule, §12, D-008 | T6 | traced |
| AC8 `with:` literals and `params.X`, type-checked | §2.2 `values(child)`, §2.3 | T7 | traced, see Q-007 |
| AC9 inner gates by path; `--no-hitl` refuses open inner decisions | §2.5 gates, `composition.unresolved_decisions`, §4.2 `seal`, §6.3 `needs_human` | T8 | traced |
| AC10 collapsed / `--expand` drawing, task statuses | §1.2-1.4, §7, §9, D-014-D-017 | T9 | traced |
| AC11 promote drafts, export tree, delete `in_use` | §6.2, §6.3, D-012, D-013, D-020 | T10 | traced, see Q-002, Q-005, Q-009 |
| AC12 outer and inner loops | §12 loop rules, `_reopen` unchanged | T11 (corrected, Q-001) | traced |
| AC13 existing workflows and tasks unchanged | §0.6, §11 storage, D-002, D-016, D-020 | T12 | traced |

Every AC has a contract section and a test design. Q-001 (generation numbers) was a factual
error in T11 and is corrected in `test-designs.md`.

## Open questions (need an owner before implementation)

- **Q-A (from §2.4 step definition 3, D-007): pass-through of outer inputs.** An input goes outward one
  level only if that level's `inputs:` declares it. In `deep -> mid -> inner`, `mid` must
  also declare `ticket` for `inner` to reach `deep`'s `ticket`. The request says an inner
  workflow "can rely on what the outer workflow already produced ... without restating it".
  Options: (a) keep strict per-level declaration (explicit interface at every level); (b)
  declaring a name in the innermost `inputs:` lets it resolve at any enclosing level, with
  no declaration needed in between.
- **Q-002 verify rule.** Count a step with profile `verify` (not only step definition id `verify`) as
  the verify step. Composed tasks only (contract), or all tasks?
- **Q-003 plan imports into nested step definitions.** Allowed only if the top workflow declares the
  name in `inputs:`.
- **Q-004 task drawing.** `task show` draws Mermaid only for tasks with sub-workflows.
- **Q-005 delete.** `workflow delete --force` overrides task pins but never a referencing
  workflow file.
- **Q-006 cycles by ID.** `a@2` using `a@1` is refused.
- **Q-007 `params.` prefix.** A `with:` value starting `params.` is always a forward; step definition
  nodes keep literal-only `with:`.
- **Q-008 new module.** Drawing goes in a new `shared/mermaid_draw.py` because
  `shared/mermaid.py` imports yaml and planning application may not.
- **Q-009 run records.** Per workflow version, aggregated over instances, recorded when the
  task finishes. An instance entirely on a skipped branch never counts as passed.

## Risks

- **No ddd-reviewer challenge round.** The architect skipped it (it may not spawn agents).
  The implementation task's contract step, or a separate review, should run it.
- **Contract changed write sets** (§0): persistence leaves S5, `brief.py` leaves S9,
  `workflow_handlers.py`/`workflow_dto.py` move to S6, S7 gains `show_task_handler.py` and
  `task_dto.py`, S8 gains one line in `plan_readiness.py`. `contract.md` §0 wins over
  `decomposition.md` (the same gotcha as `plans`).
- **Static bindings** are computed once at plan create. A step split later keeps its ID, so
  bindings to it still resolve through the merged child outputs; a split that renames
  outputs would break that, but splits must produce every parent output (current rule).
- **Published output on a skipped branch** silently arrives as `(not provided)` (D-010).
  Example: `feature-tdd` publishing `merge_request_url` when `merge` was taken.
- **Bigger surface than plans:** S2 (composition) is the critical path and the largest
  single step; T1-T11 all depend on it.
