# Requested test cases

Verbatim from request.md.

One per test design in `test-designs.md`, in `tests/test_sub_workflows.py` with one shared
fixture of project-store workflows and step definitions:

- T1 sub-workflow node expanded into prefixed steps, entry and exit edges wired
- T2 nested sub-workflows two levels deep, **plus** the pass-through case: `mid@1` without
  `inputs:`, and `wrap.review.spec`'s brief binds `ticket` to `deep`'s `start` (Q-A)
- T3 cycle between workflows refused
- T4 input resolved from an enclosing context, inner producer shadows outer; input no
  context provides refused
- T5 undeclared inner output used by an outer step definition refused
- T6 same sub-workflow twice, with and without output renames
- T7 params forwarded with `params.X`; unknown and mistyped params refused
- T8 inner approval resolved by node path; inner open decision under `--no-hitl` refused
- T9 collapsed and expanded Mermaid for `workflow show` and `task show`
- T10 promote with a draft sub-workflow refused; export bundles nested workflows; delete of a
  used version refused with `in_use`
- T11 outer loop reopens inner nodes (generation 2); inner loop stays inside
- T12 old task record without `bindings` loads and resolves as before

Each design is labelled `new` (must fail before the change) or `guard` (passes today).
