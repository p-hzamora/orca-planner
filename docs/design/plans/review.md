# Design review

Inputs: `acceptance.md`, `contract.md`, `test-designs.md` (archived copies from attempts
intake-1, contract-1, design-1).

## Traceability

| AC | Contract | Test design | Status |
| --- | --- | --- | --- |
| AC1 cycle names every task | §1.2 invariant 5: one issue per task on a cycle; §7 metadata shape | T1 | covered |
| AC2 unknown output | §1.2 `check_outputs` "unknown output" message `"<ref> declares no output '<x>'"` | T2 asserts that exact text | covered |
| AC3 output-level readiness | §2.1 group 1: blocker `a:p` clears when the producing step completes, not the task | T3 | covered |
| AC4 two tasks in one response | §3.1 `PlanInstructionsHandler`, §6.2 step definitions carry `task` | T3 | covered |
| AC5 cross-plan write conflict | §2.2 rule (plan order, not already ordered), §4.3 claim check raises `workflow_gate` with `waiting_for` | T4 | covered |
| AC6 failure isolation | §2.3: no special case; failed is unfinished | T5 | covered, with a deviation (see R2) |
| AC7 idempotent compile | §3.1 step definition 6, D-003, D-012 | T6 | covered |
| AC8 archived producer output in brief | §4.3 brief merge via `imports`, `delivery()` returns the archived path | T7 | covered |

All eight acceptance criteria trace to the contract and to a test design.

## Open questions

- **Q1. Stale decomposition.** The contract (§0) moves write paths: `task.py`, ports,
  DTOs and `exceptions/planning_errors.py` move to P1, P2, P3, P5 and P6. The `task` step
  is already completed and orca-planner cannot reopen it, so `decomposition.md` and §0
  disagree. The implementation task must take the write sets from `contract.md` §0.
- **Q2. Plan-local views inside a plan (D-007).** `instructions TASK` and `task show`
  can list a step as ready that `claim` refuses. A coordinator that uses the per-plan loop
  would loop on refusals. Should per-plan instructions warn when the task belongs to a
  plan?
- **Q3. Unlabeled edges (D-008).** They block every step of the consumer until the producer
  reaches review. Is a whole-plan link needed in the first version, or only output links?

## Risks

- **R1. Claim cost.** Each fresh claim loads every task of the plan (§4.3). This is fine
  for tens of tasks but grows linearly; there is no cache by design.
- **R2. Spec deviation (D-009).** A failed step also blocks conflict-ordered steps in other
  tasks, not only consumers. This is consistent with in-plan behaviour, but it contradicts
  spec item 7 word for word. Update the spec or accept it explicitly.
- **R3. Weak test design T5.** Its setup for the unrelated task `site` is vague ("a site
  workflow whose first step definition takes `request`"). It needs a concrete workflow before coding.
- **R4. File-backend partial commit.** The plan-first, plan-last rename leaves orphan
  tasks after a crash. Adoption on retry covers it (D-012), but no test design exercises it.
