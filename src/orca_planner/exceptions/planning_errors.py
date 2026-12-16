from collections.abc import Mapping, Sequence

from orca_planner.exceptions.base import (
    ApplicationException,
    DomainException,
    InfrastructureException,
)


class EmptyDocument(DomainException):
    __error_code__ = "empty_document"
    next_steps = ("Supply a nonblank value or document and retry.",)

    def __init__(self, label: str) -> None:
        super().__init__(f"{label} must contain text.")


class InvalidIdentifier(DomainException):
    __error_code__ = "invalid_id"
    next_steps = (
        "Use 1-64 lowercase letters, digits, '.', '_' or '-', starting with a letter or digit.",
    )

    def __init__(self, label: str, value: str) -> None:
        super().__init__(f"{label} {value!r} is not a valid identifier.")


class PlanExists(ApplicationException):
    __error_code__ = "plan_exists"
    next_steps = (
        "Inspect the existing plan with 'orca-planner plan show PLAN_ID' or choose a new ID.",
    )


class UnknownPlan(ApplicationException):
    __error_code__ = "unknown_plan"
    __http_error__ = 404
    next_steps = (
        "Check the plan ID and --store path, or create a plan with 'orca-planner plan create'.",
    )


class StoreError(InfrastructureException):
    __error_code__ = "store_error"
    next_steps = ("Check the database path and permissions, then retry.",)


class OutputInPlanStore(InfrastructureException):
    __error_code__ = "output_in_plan_store"
    next_steps = ("Move the output outside the plan store, then run task complete again.",)

    def __init__(self, output: str, path: str, store: str) -> None:
        super().__init__(
            f"Output {output!r} is {path}, inside the plan store {store}. Move it out of the "
            "plan store (into your worktree or a temporary folder) and run task complete again.",
            {"output": output, "path": path, "store": store},
        )


class InvalidPlan(InfrastructureException):
    __error_code__ = "invalid_plan"
    next_steps = ("Recover the plan database from a known good backup.",)


class WorkflowGate(DomainException):
    __error_code__ = "workflow_gate"
    next_steps = ("Inspect the current requirements with 'orca-planner plan show PLAN_ID --json'.",)


class OrcaUnavailable(InfrastructureException):
    __error_code__ = "orca_unavailable"
    next_steps = ("Inspect the Orca run and use 'orca-planner orca reconcile' before retrying.",)


class InvalidDiagram(ApplicationException):
    __error_code__ = "invalid_diagram"
    next_steps = ("Fix the listed nodes and run 'orca-planner diagram validate FILE'.",)


class InvalidConclusion(DomainException):
    __error_code__ = "invalid_conclusion"
    next_steps = (
        "Write the conclusion with the sections Decisions, Gotchas, Do differently and Evidence.",
    )


class MemoryUnavailable(InfrastructureException):
    __error_code__ = "memory_unavailable"
    next_steps = ("Check the [memory] settings in .orca-planner/config.toml.",)


class InvalidProgram(DomainException):
    __error_code__ = "invalid_program"
    next_steps = ("Fix the listed plans and outputs and run the command again; nothing changed.",)

    @classmethod
    def of(cls, errors: Sequence[Mapping[str, object]]) -> "InvalidProgram":
        """One error carrying every problem; each has plan, node, output, line and message."""
        parts: list[str] = []
        for error in errors:
            plan, node, line = error.get("plan"), error.get("node"), error.get("line")
            prefix = "" if plan is None else f"{plan}: " if node is None else f"{plan}:{node}: "
            suffix = f" (line {line})" if line else ""
            parts.append(f"{prefix}{error['message']}{suffix}")
        return cls(
            f"{len(parts)} program error(s): " + "; ".join(parts),
            {"errors": [dict(error) for error in errors]},
        )


class ProgramExists(ApplicationException):
    __error_code__ = "program_exists"
    next_steps = ("Inspect it with 'orca-planner program show PROGRAM_ID' or choose a new ID.",)


class ProgramSealed(ApplicationException):
    __error_code__ = "program_sealed"
    next_steps = (
        "Plans can only be added to a program made with 'program create'. Edit the program "
        "file and compile a new program, or create an open one.",
    )


class ProgramBound(ApplicationException):
    __error_code__ = "program_bound"
    next_steps = (
        "The program already has a coordinator workspace; read it with "
        "'orca-planner orca start --program PROGRAM_ID --yes'.",
    )


class WorkspaceBound(ApplicationException):
    __error_code__ = "workspace_bound"
    next_steps = (
        "A workspace coordinates one program. Bind this program to another workspace, or "
        "read the program that holds this one with 'orca-planner program show PROGRAM_ID'.",
    )


class UnknownProgram(ApplicationException):
    __error_code__ = "unknown_program"
    __http_error__ = 404
    next_steps = (
        "Check the program ID and --store path, or run 'orca-planner program create PROGRAM_ID "
        "--hitl|--no-hitl --yes' or 'orca-planner program compile FILE --yes'.",
    )


class PlanUnfinished(DomainException):
    __error_code__ = "plan_unfinished"
    next_steps = ("Finish and review the plan, or repeat with --force to delete it anyway.",)

    def __init__(self, plan_id: str, next_step: str) -> None:
        super().__init__(
            f"Plan {plan_id!r} is not finished (next step: {next_step}); "
            "deleting it would drop work in progress.",
            {"plan_id": plan_id, "next_step": next_step},
        )


class PlanInProgram(ApplicationException):
    __error_code__ = "plan_in_program"
    next_steps = ("No command removes a plan from a program yet, and --force does not apply.",)

    def __init__(self, plan_id: str, program_id: str) -> None:
        super().__init__(
            f"Plan {plan_id!r} belongs to program {program_id!r}; "
            "a plan in a program cannot be deleted.",
            {"plan_id": plan_id, "program_id": program_id},
        )


class MissingOrcaRepo(DomainException):
    __error_code__ = "missing_orca_repo"
    next_steps = ("Pass --repo id:REPO_ID, or set repo under [orca] in .orca-planner/config.toml.",)

    def __init__(self, task_id: str) -> None:
        super().__init__(
            f"No Orca repo for task {task_id!r}: pass --repo, or set repo under [orca] in "
            ".orca-planner/config.toml.",
            {"task_id": task_id},
        )


class UnknownWorkerModel(DomainException):
    __error_code__ = "unknown_worker_model"
    next_steps = (
        "Use a model id starting with claude- (Claude) or gpt- / codex- (Codex), "
        "such as claude-sonnet-5-5.",
    )

    def __init__(self, model: str, prefixes: tuple[str, ...]) -> None:
        super().__init__(
            f"Unknown worker model {model!r}: orca-planner derives the Orca agent from the "
            "model id prefix.",
            {"model": model, "prefixes": list(prefixes)},
        )


class MissingWorkerModel(DomainException):
    __error_code__ = "missing_worker_model"
    next_steps = (
        "Pass --model MODEL (such as claude-sonnet-5-5), declare worker.model on the step or "
        "the workflow node, or set model under [orca] in .orca-planner/config.toml.",
    )

    def __init__(self, task_id: str, legacy_agent: str | None = None) -> None:
        metadata: dict[str, str] = {"task_id": task_id}
        hint = "."
        if legacy_agent is not None:
            metadata["legacy_agent"] = legacy_agent
            hint = (
                f" (its stored worker names the agent {legacy_agent!r}, which no longer "
                "selects a model)."
            )
        super().__init__(
            f"Task {task_id!r} has no model: pass --model, or declare worker.model on its "
            f"step or workflow node{hint}",
            metadata,
        )


class MissingRequirements(DomainException):
    __error_code__ = "missing_requirements"
    next_steps = (
        "Install what is missing, or run on a machine that has it.",
        "Or pass --allow-missing to go ahead anyway.",
    )

    def __init__(self, task_id: str, skills: Sequence[str], agents: Sequence[str]) -> None:
        names = [f"skill {s}" for s in skills] + [f"agent {a}" for a in agents]
        super().__init__(
            f"Task {task_id!r} requires what is not installed: {', '.join(names)}.",
            {"task_id": task_id, "missing_skills": list(skills), "missing_agents": list(agents)},
        )


class IncompleteStep(ApplicationException):
    __error_code__ = "incomplete_step"
    next_steps = (
        "Fill the prompt with 'orca-planner step edit STEP_ID' (task steps also need a "
        "done_when check).",
        "Then pin the new step version in the workflow with 'orca-planner workflow edit "
        "WORKFLOW_ID' and create the plan again.",
    )

    def __init__(self, workflow: str, incomplete: Sequence[tuple[str, str]]) -> None:
        """`incomplete` is (node, step ref) per step that still needs a prompt."""
        nodes = [node for node, _ in incomplete]
        steps = [step for _, step in incomplete]
        super().__init__(
            f"Workflow {workflow!r} has steps that are not filled in yet: {', '.join(steps)}.",
            {"workflow": workflow, "nodes": nodes, "steps": steps},
        )


PLACEMENT_VALUES: tuple[str, ...] = ("child", "current", "top-level")


class InvalidPlacement(DomainException):
    __error_code__ = "invalid_placement"
    next_steps = ("Use child, current or top-level.",)

    def __init__(self, value: str) -> None:
        super().__init__(
            f"Unknown worker placement {value!r}: use child, current or top-level.",
            {"value": value, "allowed": list(PLACEMENT_VALUES)},
        )


class DispatchConflict(WorkflowGate):
    next_steps = (
        "Pass --placement top-level to retry a dispatch reserved before placement existed, "
        "or inspect the assignment with 'orca-planner plan show PLAN_ID --json'.",
    )


class MissingCoordinatorModel(MissingWorkerModel):
    next_steps = ("Set coordinator_model or model under [orca] in .orca-planner/config.toml.",)

    def __init__(self, subject: str, kind: str) -> None:
        DomainException.__init__(
            self,
            f"No coordinator model for {kind} {subject!r}: set coordinator_model or model "
            "under [orca] in .orca-planner/config.toml.",
            {"subject": subject, "kind": kind},
        )


class MissingCoordinatorRepo(MissingOrcaRepo):
    next_steps = (
        "Set repo under [orca] in .orca-planner/config.toml: a coordinator workspace is "
        "always top-level.",
    )

    def __init__(self, subject: str, kind: str) -> None:
        DomainException.__init__(
            self,
            f"No Orca repo for the {kind} {subject!r} workspace: set repo under [orca] in "
            ".orca-planner/config.toml.",
            {"subject": subject, "kind": kind},
        )
