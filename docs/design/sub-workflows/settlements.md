# Settlements of the design review

Decided by the user at the approval gate. These override `contract.md` and
`test-designs.md` where they differ; the implementation task's request must carry them.

- **Q-A, pass-through (overrides contract §2.4 step definition 3 and D-007).** An instance that lists a
  name in its `inputs:` resolves it outward through **every** enclosing level until a
  producer is found. Intermediate levels need no declaration. Step definitions 1, 2, 4 and 5 of §2.4
  stay. Step definition 3 becomes: not found, the instance is nested, and `name` is in the `inputs:` of
  the instance or of any nested instance that is resolving it: repeat step definition 1 in the parent,
  starting from the using node, then continue outward. Validation of an intermediate
  workflow treats such pass-through names as open (as if declared), so `mid@1` validates
  without `inputs: [ticket]`.
  - Test addition to T2: `mid@1` **without** `inputs:`; `wrap.review.spec`'s brief binds
    `ticket` to `deep`'s `start`.
  - Plan imports (Q-003) still need the **top** workflow's `inputs:`.
- **Q-001.** Generations start at 1: T11 corrected (`2` after one loop; untouched `1`).
- **Q-002.** The verify rule counts step definition id `verify` or profile `verify` for composed tasks
  only; flat tasks keep step definition id `verify` (D-020).
- **Q-003 to Q-009.** Accepted as the contract proposes.

## Settled during implementation (task `sub-workflows-impl`)

- **Q-I-001, standalone validation of an intermediate workflow (refines Q-A; user, 2026-12-09).**
  Pass-through applies when the intermediate workflow is validated or expanded inside an
  enclosing workflow: `deep@1` validates with `mid@1` declaring no `inputs:`. A standalone
  `workflow validate mid@1` is refused with `needs inputs ['ticket'] that no enclosing context
  provides`. AC5, T2c and T4c stay as written; only T2b's first assertion changes
  (impl/contract.md A-1, A-2, section 1.1).
