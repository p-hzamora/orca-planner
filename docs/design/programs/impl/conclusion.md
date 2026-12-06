---
outcome: delivered
---

# Conclusion: programs-impl

## Decisions

- **Settled the design review before coding.** Q1: write sets from contract §0. Q2: per-plan
  views stay plan-local, the program views and `claim` are authoritative. Q3: no unlabeled
  edges in the first version. R2: a failed task also blocks write-ordered successors. R3: T5
  uses a concrete `standalone@1` plan. R4: a test for adoption after a partial write.
- **Contract as an amendment, not a rewrite.** The ddd-architect amended the sealed design
  contract and checked it against the real code (20 corrections, D-016 to D-018). The amendment
  wins where it differs.
- **Split `tests` ∥ `impl`, each in its own worktree and branch.** They write disjoint paths and
  build only against the sealed contract.
- **`impl` not split with `task split`.** P2–P6 consume P1 and P6 consumes all, which a split
  cannot order; inside the task the order was P1, P4, P2, P3, P5, P6 (D-018).
- **`tests` one task.** One shared fixture module, one file.
- **`docs` ∥ `conclude`.** Disjoint writes.
- **Accepted deviation:** `LibraryCatalog.compile` tolerates "no earlier node produces" errors,
  since a consumer workflow's input comes from another plan; `Plan.seal` still refuses
  unsupplied inputs. Outside the contract's write sets but inside the task's `src/**`.
- **Accepted deviation:** `check_outputs` runs producer-side checks even when the consumer fails
  to seal, so a wrong output name gives exactly one error.

## Gotchas

- Library workflow validation refused any step input no earlier node produces, which blocked
  every consumer workflow. Nobody saw it in the design; the implementer hit it in the smoke test.
- The first integrated run had 7 failures, all in the tests: three tests compiled a file they
  never wrote, and T9 guessed the SQLite file name. Tests written blind against a contract need
  the contract to name every fixture fact (store paths, file names).
- `invalid_usage` exits 2, not 1; the base test design had it wrong and the amendment caught it.
- The ddd-auditor's deterministic check reported `NO_TOPOLOGY` for `src/orca_planner/bounded_context`;
  layering was checked by grep and `lint-imports` instead.

## Do differently

- Put store layout facts (SQLite file name, program record paths) in the contract's test
  section, so blind tests do not guess.
- Smoke-test the contract against the library before sealing it: one real compile of a consumer
  workflow would have found the library check gap at contract time.
- Reopening a step is still impossible; the amendment pattern (a new contract that overrides the
  old one) worked as a stand-in.

## Evidence

- Branch `programs-impl/integration`: `a61024b` tests, `f226465` implementation, `0fc21c0`
  test fixes, `11641e4` docs.
- Verification: `docs/design/programs/impl/verification.md` (300 passed on both backends,
  ruff, mypy strict, lint-imports 7 kept, ddd-auditor PASS).
- Contract: `docs/design/programs/contract.md` plus `docs/design/programs/impl/contract.md`.
- Decomposition: `docs/design/programs/impl/decomposition.md`.
