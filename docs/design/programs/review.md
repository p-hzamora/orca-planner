# Design review

Inputs: `acceptance.md`, `contract.md`, `test-designs.md` (archived copies from attempts
intake-1, contract-1, design-1).

## Traceability

| AC | Contract | Test design | Status |
| --- | --- | --- | --- |
| AC1 cycle names every plan | §1.2 invariant 5: one issue per plan on a cycle; §7 metadata shape | T1 | covered |
| AC2 unknown output | §1.2 `check_outputs` "unknown output" message `"<ref> declares no output '<x>'"` | T2 asserts that exact text | covered |
| AC3 output-level readiness | §2.1 group 1: blocker `a:p` clears when the producing task completes, not the plan | T3 | covered |
| AC4 two plans in one response | §3.1 `ProgramInstructionsHandler`, §6.2 steps carry `plan` | T3 | covered |
| AC5 cross-plan write conflict | §2.2 rule (program order, not already ordered), §4.3 claim check raises `workflow_gate` with `waiting_for` | T4 | covered |
| AC6 failure isolation | §2.3: no special case; failed is unfinished | T5 | covered, with a deviation (see R2) |
| AC7 idempotent compile | §3.1 step 6, D-003, D-012 | T6 | covered |
| AC8 archived producer output in brief | §4.3 brief merge via `imports`, `delivery()` returns the archived path | T7 | covered |

All eight acceptance criteria trace to the contract and to a test design.

## Open questions

- **Q1. Stale decomposition.** The contract (§0) moves write paths: `plan.py`, ports,
  DTOs and `exceptions/planning_errors.py` move to P1, P2, P3, P5 and P6. The `plan` task
  is already completed and orca-planner cannot reopen it, so `decomposition.md` and §0
  disagree. The implementation plan must take the write sets from `contract.md` §0.
- **Q2. Plan-local views inside a program (D-007).** `instructions PLAN` and `plan show`
  can list a task as ready that `claim` refuses. A coordinator that uses the per-plan loop
  would loop on refusals. Should per-plan instructions warn when the plan belongs to a
  program?
- **Q3. Unlabeled edges (D-008).** They block every task of the consumer until the producer
  reaches review. Is a whole-plan link needed in the first version, or only output links?

## Risks

- **R1. Claim cost.** Each fresh claim loads every plan of the program (§4.3). This is fine
  for tens of plans but grows linearly; there is no cache by design.
- **R2. Spec deviation (D-009).** A failed task also blocks conflict-ordered tasks in other
  plans, not only consumers. This is consistent with in-plan behaviour, but it contradicts
  spec item 7 word for word. Update the spec or accept it explicitly.
- **R3. Weak test design T5.** Its setup for the unrelated plan `site` is vague ("a site
  workflow whose first step takes `request`"). It needs a concrete workflow before coding.
- **R4. File-backend partial commit.** The plan-first, program-last rename leaves orphan
  plans after a crash. Adoption on retry covers it (D-012), but no test design exercises it.
