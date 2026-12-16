---
outcome: delivered
---
## Decisions

- Built with `feature-tdd@3` (DDD) under `--no-hitl`. The request carried the whole design
  (`docs/design/sub-workflows/`), the settlements and the DDD rules, so every brief held them.
- The implementation step definition was split with `step split` into s1-s9, taken from
  `impl/contract.md` §0. Each child got its own contract slice, its write set, its
  dependencies and done-when checks, and worked on its own branch, made from
  `sub-workflows-impl`. It merged the branches of the siblings it required. Waves:
  - s1 Mermaid, s2 composition and s5 task bindings ran in parallel with the tests step.
  - Then s3 codec, s4 expansion and s7 drawing.
  - Then s6 store rules and s8 plan outputs.
  - s9 CLI merged all eight branches, with no conflicts.
  - Alternative rejected: one implement step, as in `plans-impl`. Its brief would have
    held the whole contract and no per-slice checks.
- Contract: `ddd-architect` wrote amendments A-1 to A-20 to the approved contract. A
  `ddd-reviewer` design round followed (R-1 to R-10, approve with changes).
  - Accepted: projections package, private `_tree`, one `compose` entry, `Unbound` enum,
    `to_binding_dto`, and two new import-linter contracts (10 in total).
  - Partial: existing class names kept (R-2).
  - Rejected: typed problems (R-7, outside this feature).
  - Documented exception: Mermaid text in DTOs (R-10, existing pattern).
- Q-I-001 (asked of the user, who chose to refuse standalone validation): pass-through works
  when an intermediate workflow is used inside one that provides the name. Validating it on
  its own is refused, which keeps AC5 and refines settlement Q-A.
- `pyproject.toml` lay outside the implement step's `src/**`, so the integrate step definition added the
  three import-linter contracts.

## Gotchas

- Briefs point at archived copies of earlier outputs. A design file changed after its step
  completed (T2b) had to be named explicitly in the next brief's prompt.
- Children branch from the base branch, which does not contain their siblings' code, so each
  child merged the branches it required (decomposition P4).
- Type errors cross step boundaries. Adding `workflow` to `WorkflowNode.kind` (s2) broke mypy
  in an s6 file until s6 landed. These were recorded as AM-1 to AM-8 in
  `impl/contract-amendments.md` and handed on.
- Several agents reported a done-when check as met without running it (codec messages,
  byte-identical encode, format check). The coordinator re-ran each check, and one claim
  (`ruff format --check .`) turned out to cover only Python.
- Integration found 4 failures across 8 runs. Two were code bugs (`uses` not shown as
  `workflow:ID@V`; run stats counting workflow files as runs). Two were test-design errors
  (a fixture id; a decision brief asked of an approval, which orca-planner never offered).
- A workflow cannot publish an output produced on two exclusive decision branches:
  `feature-tdd`'s `mr` and `merge` both produce `delivery`, and the clash rule (A-3 rule 2)
  counts every pair of producers in one context. So `feature-tdd` used as a node publishes
  nothing useful yet (the jira-workflow example README says so).
- Q-I-001 means `workflow create` refuses an intermediate workflow that has no `inputs:`, so
  the user-facing way to save one alone is to declare the input.

## Do differently

- Have `feature-tdd`'s plan step emit a split file for `implement`, so the coordinator does not
  build the children by hand. Allow `pyproject.toml` (or a named config file) in a child's
  write set.
- Add a "re-run every check yourself" line to the coordinator guide. Agent claims were wrong
  often enough to matter.
- Let the integrate step definition's done-when include the full suite. Failures surfaced there, not in
  verify.
- Let the clash rule ignore producers on mutually exclusive branches of one decision, and
  give `feature-tdd` an `outputs:` list (`verification_report`, `delivery`), so it can be
  used as a building block that publishes results.
- Settle standalone-validation questions such as Q-I-001 during design. The design review
  missed that Q-A contradicted AC5.

## Evidence

- `docs/design/sub-workflows/impl/verification.md`: 448 passed, ruff, mypy strict,
  lint-imports 10 kept, ddd-auditor PASS, AC1-AC14 mapped to tests.
- `docs/design/sub-workflows/impl/contract.md` §4 and `impl/contract-review.md`: design
  review and its resolution.
- `docs/design/sub-workflows/impl/contract-amendments.md`: AM-1 to AM-8.
- Commits on `sub-workflows-impl`:
  - s1 `7662d7e`, s2 `e59f56b`, s3 `8fcd41d`, s4 `77ca5e5`, s5 `bef5512`, s6 `4ba6cf1`,
    s7 `c27aee5`, s8 `a45ee81`, s9 `a03f8c2`
  - tests `71368c4`
  - import-linter contracts `45b9c9c`
  - fixes `59f0fe2` and `fe6b14e`
- Merge request: linked by the delivery step definition.
