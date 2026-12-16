# Findings: designing "plans" with orca-planner itself

What worked and what got in the way while running task `plans` (workflow
`design-only@1`, `--no-hitl`), with Claude as coordinator and executor.

## Worked

- A project step definition (`review-design@1`) and workflow (`design-only@1`) were created from YAML,
  validated, and used for a task in four commands. Validation caught nothing and the
  unnecessary-edge lint stayed quiet, which matches: every edge carries data.
- Each brief was enough to do its step definition without rereading the conversation: fixed prompt,
  request, inputs and done-when checks.
- Inputs resolved to the archived copies under `.orca-planner/tasks/plans/evidence/`, so
  later step definitions read exactly what the earlier attempt handed back.
- Completion refused nothing that was complete, and the ready set advanced one step definition at a time
  as the linear workflow implies.

## Got in the way

1. **`conclude@1` requires `verification_report`, which only `verify@1` produces.** A
   design-only workflow cannot end with the built-in conclude step definition without a custom step definition that
   happens to output `verification_report`. Conclude should accept any review output, or the
   library should ship a design review step definition.
2. **Writing evidence by hand is the slowest part.** Every completion needs exact output and
   criterion names copied from `task show --json`. I wrote a helper script to do it. A
   command such as `step evidence TASK STEP` that prints a template with every key would
   remove this.
3. **Required skills and agents are not checked at completion.** The briefs say "Load the
   sdd-workflow skill" and "Load the pytest skill"; nothing records whether that happened,
   and the evidence cannot say. Either drop the requirement from the prompt or let evidence
   carry `skills_used`.
4. **`contract@1` delegates to `python-suite:ddd-architect`, which cannot write files.** The
   step definition outputs a file (`contract`), so the coordinator has to save the agent's answer. The
   prompt should say who writes the output.
5. **`step claim` and `step complete` print the whole task, request included.** In a loop the
   useful line is "Ready steps"; the rest is noise. A short text form would help.
6. **Briefs of blocked steps are refused.** A coordinator cannot preview the next step definition while
   the current one runs; `step definition brief` is the workaround.
7. **Without a person, the approval passed although the review lists open questions.**
   Approvals settle on evidence, and evidence only proves the checks ran, not that the
   findings are acceptable. A review step definition could output `open_questions`, and a non-empty value
   could hold the approval, or `--no-hitl` could refuse a workflow whose approval follows a
   review with open questions.
8. **A completed step definition cannot be reopened.** The contract changed the decomposition's write
   sets after `task` had completed. The task has no way to send work back to an earlier step definition,
   so the decomposition is now stale and the review records it as Q1.
9. **This workflow can never be promoted.** Promotion requires a completed step whose step definition
   ID is `verify` (`Runs: ... 0 passed verify`). A design-only workflow has no verify step definition,
   so its finished, reviewed run does not count.
10. **Delegating one step definition to an agent worked through the brief alone.** The contract agent
    got only the brief's inputs and file paths and returned a complete contract. It also
    corrected the decomposition, which shows that per-step briefs are enough context.

## Verdict

The tool works for its intended loop. One coordinator drove a custom workflow from request
to `done` using only `instructions`, `step brief`, `claim` and `complete`. Every hand-off went
through archived evidence, and the conclusion landed in memory for later tasks. The friction
is in the library and the completion ergonomics (items 1–5, 9), plus one policy gap that
matters for running unattended (item 7).
