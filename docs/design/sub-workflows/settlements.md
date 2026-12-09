# Settlements of the design review

Decided by the user at the approval gate. These override `contract.md` and
`test-designs.md` where they differ; the implementation plan's request must carry them.

- **Q-A, pass-through (overrides contract §2.4 step 3 and D-007).** An instance that lists a
  name in its `inputs:` resolves it outward through **every** enclosing level until a
  producer is found. Intermediate levels need no declaration. Steps 1, 2, 4 and 5 of §2.4
  stay. Step 3 becomes: not found, the instance is nested, and `name` is in the `inputs:` of
  the instance or of any nested instance that is resolving it: repeat step 1 in the parent,
  starting from the using node, then continue outward. Validation of an intermediate
  workflow treats such pass-through names as open (as if declared), so `mid@1` validates
  without `inputs: [ticket]`.
  - Test addition to T2: `mid@1` **without** `inputs:`; `wrap.review.spec`'s brief binds
    `ticket` to `deep`'s `start`.
  - Program imports (Q-003) still need the **top** workflow's `inputs:`.
- **Q-001.** Generations start at 1: T11 corrected (`2` after one loop; untouched `1`).
- **Q-002.** The verify rule counts step id `verify` or profile `verify` for composed plans
  only; flat plans keep step id `verify` (D-020).
- **Q-003 to Q-009.** Accepted as the contract proposes.
