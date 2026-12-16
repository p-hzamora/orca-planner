# Requested test cases

Verbatim from request.md.

- sub-workflow node expanded into prefixed steps, entry and exit edges wired
- nested sub-workflows two levels deep
- cycle between workflows refused
- input resolved from an enclosing context; input no context provides refused
- undeclared inner output used by an outer step definition refused
- same sub-workflow twice, with and without output renames
- params forwarded with `params.X`; unknown and mistyped params refused
- inner approval resolved by node path; inner open decision under `--no-hitl` refused
- collapsed and expanded Mermaid for `workflow show` and `task show`
- promote with a draft sub-workflow refused; export bundles nested workflows
- outer loop reopens inner nodes
