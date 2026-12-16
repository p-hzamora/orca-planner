# Contract (ddd-architect, reviewed by ddd-reviewer)

- workflow domain: `render_brief` adds the stop sentence when skills or agents are required.
- workflow application: `StepService.missing(skills, agents) -> CapabilityReportDto`; `capabilities` delegates.
- workflow infrastructure: `CommandCapabilityProbe.installed()` caches its result.
- planning application: port `IInstalledCapabilities.missing(skills, agents) -> MissingDto`; `allow_missing` on
  `ClaimStep`, `ReserveDispatch`, `StartDispatch`; `StepDto.missing_skills/agents`; `annotate()` in the
  instructions queries, `build()` stays pure.
- planning infrastructure: `InstalledCapabilitiesAdapter(StepService)`.
- interface: `--allow-missing`, response fields, text line, wiring in bootstrap.
- error: `MissingRequirements(step_id, skills, agents)`, code `missing_requirements`.
- probe runs before the write lock (pre-read of the step's requirements); refusal raises before save.

## Review findings
High: probe inside the write transaction -> resolved by the pre-read. Medium: optional port -> made required.
Open/judgment: CLI command text in the workflow domain brief (required by R1); unknown and installed look
alike (by spec); planning adapter uses `StepService` as `WorkflowCatalog` does.
