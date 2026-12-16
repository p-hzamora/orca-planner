---
outcome: delivered
---
## Decisions

- Plans link tasks by output, not by whole task, so consumers start as soon as the producing step completes.
- A plan file is a Mermaid diagram of tasks; edge labels name the outputs (comma-separated); an unlabeled edge waits for the whole task.
- `Task` gains only `imports` and read helpers. Cross-plan readiness is a pure domain service, and `claim` checks it inside the same write (contract D-001 and D-005).
- Splits: P2, P3 and P4 run in parallel after P1 because their write sets are disjoint; P5 is split from P4 because it touches only the brief handler; P6 stays one step because every CLI file depends on P2–P5.

## Gotchas

- `conclude@1` needs `verification_report`, so a design-only workflow needed a custom `review-design` step definition that outputs it.
- The contract step definition changed the decomposition's write sets after `task` had completed, and nothing can reopen it; `contract.md` §0 is the source of truth.
- Under `--no-hitl` the approval passed although the review lists open questions Q1–Q3.

## Do differently

- Put a decision or `--hitl` approval after a design review whose open questions need an owner.
- Run contract before the final decomposition, or let a later step definition reopen an earlier one.
- Generate evidence templates instead of copying output and criterion names by hand.

## Evidence

- docs/design/plans/review.md: AC1–AC8 traced to contract sections and test designs T1–T7.
- docs/design/plans/contract.md: signatures, ports, errors and storage, no code changed.
- docs/design/plans/findings.md: what the tool did well and badly during this run.
