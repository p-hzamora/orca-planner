# Stop a task whose required skills or agents are missing

## Behaviour

**R1 Brief** (workflow context, domain: `brief.render_brief`). When a step requires a skill or an
agent, "Required skills and agents" says: if any listed skill or agent is not available, do not
start the work; run `orca-planner task fail ID TASK ASSIGNMENT "missing: skill X, agent Y" --yes`
naming every missing one (or report that message to the coordinator if you cannot run it). A step
that requires only tools keeps today's text. "Optional skills and tools" is unchanged.

**R2 Report** (planning context, application: instructions queries). Every `dispatch` step carries
`missing_skills` and `missing_agents` (empty lists when nothing is missing), in plan and program
instructions. Other step kinds carry empty lists. Text output names what is missing.

**R3 Refusal** (planning context, application: `WorkflowHandler`). `task claim` and
`orca dispatch` refuse a fresh claim of a task with missing requirements:

- code `missing_requirements` (`MissingRequirements`, DomainException), exit 1;
- metadata `task_id`, `missing_skills`, `missing_agents`;
- next_steps: install what is missing or run on a machine that has it, or pass `--allow-missing`;
- nothing is written and no worker starts.

**Override**: `--allow-missing` on `task claim` and `orca dispatch`. The brief still tells the
executor to stop if the requirement is really unavailable.

**Replays**: repeating an existing claim or dispatch is `unchanged` and never re-checked.
Readiness and program gates keep their own errors and are reported first.

**Cannot tell**: no `[capabilities] probe` configured, probe fails, times out or prints bad
output -> nothing is reported and nothing is refused. There is no built-in probe, so R2 and R3 act
only on projects that configure one; R1 always applies.

**Matching**: the same as `step show` (a bare name matches a namespaced one). Tools and optional
entries are never checked.

## Design

- planning application port `IInstalledCapabilities.missing(skills, agents) -> MissingDto`.
- planning infrastructure adapter delegating to the workflow context's `StepService` (same probe
  and matching); the probe runs at most once per command and only for tasks with requirements.
- workflow application: `StepService.missing(skills, agents)`, used by `capabilities` too.
- interface: the flag, the two response fields, wiring in `bootstrap`.
- `instructions` output now depends on the machine as well as the plan state.

## Out of scope

A built-in probe, checking tools, checking at `task brief`, changes to orca-planner-gui, storing
the override in the plan.

## Verification

| Criterion | Test |
|---|---|
| AC1 | brief wording for skills/agents; tools only; optional section unchanged |
| AC2 | instructions with missing skill, missing agent |
| AC3 | claim with missing skill, missing agent: code, metadata, next_steps, task still pending; dispatch starts no worker |
| AC4 | claim with `--allow-missing`; replay is `unchanged` |
| AC5 | claim and instructions with all installed, and with probe unavailable |
| AC6 | guide references `tasks` and `instructions` mention `missing_requirements` / `missing_skills` |
| AC7 | full `pytest`, `ruff check`, `ruff format --check`, type check if configured |
