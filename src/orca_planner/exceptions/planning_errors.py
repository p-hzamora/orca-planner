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


class TaskExists(ApplicationException):
    __error_code__ = "task_exists"
    next_steps = (
        "Inspect the existing task with 'orca-planner task show TASK_ID' or choose a new ID.",
    )


class UnknownTask(ApplicationException):
    __error_code__ = "unknown_task"
    __http_error__ = 404
    next_steps = (
        "Check the task ID and --store path, or create a task with 'orca-planner task create'.",
    )


class StoreError(InfrastructureException):
    __error_code__ = "store_error"
    next_steps = ("Check the database path and permissions, then retry.",)


class OutputInPlanStore(InfrastructureException):
    __error_code__ = "output_in_plan_store"
    next_steps = ("Move the output outside the plan store, then run step complete again.",)

    def __init__(self, output: str, path: str, store: str) -> None:
        super().__init__(
            f"Output {output!r} is {path}, inside the plan store {store}. Move it out of the "
            "plan store (into your worktree or a temporary folder) and run step complete again.",
            {"output": output, "path": path, "store": store},
        )


class InvalidRecord(InfrastructureException):
    __error_code__ = "invalid_record"
    next_steps = ("Recover the store from a known good backup.",)

    @staticmethod
    def missing_member(plan_id: str, task_id: str) -> "InvalidRecord":
        """A plan lists a task that is gone; an interrupted plan delete leaves this state."""
        return InvalidRecord(
            f"Plan {plan_id!r} lists the missing task {task_id!r}: an interrupted "
            f"'plan delete {plan_id} --force --yes' is finished by repeating it."
        )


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


def _describe(errors: Sequence[Mapping[str, object]], noun: str) -> tuple[str, dict[str, object]]:
    """Join error items (task, node, output, line, message) into one message and metadata."""
    parts: list[str] = []
    for error in errors:
        task, node, line = error.get("task"), error.get("node"), error.get("line")
        prefix = "" if task is None else f"{task}: " if node is None else f"{task}:{node}: "
        suffix = f" (line {line})" if line else ""
        parts.append(f"{prefix}{error['message']}{suffix}")
    message = f"{len(parts)} {noun} error(s): " + "; ".join(parts)
    return message, {"errors": [dict(error) for error in errors]}


class InvalidPlan(DomainException):
    __error_code__ = "invalid_plan"
    next_steps = ("Fix the listed tasks and links and run the command again; nothing changed.",)

    @classmethod
    def of(cls, errors: Sequence[Mapping[str, object]]) -> "InvalidPlan":
        """One error carrying every problem; each has task, node, output, line and message."""
        message, metadata = _describe(errors, "plan")
        return cls(message, metadata)


class InvalidPlanFile(ApplicationException):
    __error_code__ = "invalid_plan_file"
    next_steps = (
        "Fix the listed tasks and links in the plan file and run the command again; nothing changed.",
    )

    @classmethod
    def of(cls, errors: Sequence[Mapping[str, object]]) -> "InvalidPlanFile":
        """One error carrying every problem; each has task, node, output, line and message."""
        message, metadata = _describe(errors, "plan file")
        return cls(message, metadata)


class PlanExists(ApplicationException):
    __error_code__ = "plan_exists"
    next_steps = ("Inspect it with 'orca-planner plan show PLAN_ID' or choose a new ID.",)


class PlanSealed(ApplicationException):
    __error_code__ = "plan_sealed"
    next_steps: tuple[str, ...] = (
        "Tasks can only be added to a plan made with 'plan create'. Edit the plan "
        "file and compile a new plan, or create an open one.",
    )

    def __init__(
        self,
        message: str,
        metadata: Mapping[str, object] | None = None,
        *,
        next_steps: tuple[str, ...] | None = None,
    ) -> None:
        super().__init__(message, metadata)
        if next_steps is not None:
            self.next_steps = next_steps


class PlanBound(ApplicationException):
    __error_code__ = "plan_bound"
    next_steps = (
        "The plan already has a coordinator workspace; read it with "
        "'orca-planner orca start PLAN_ID --yes'.",
    )


class WorkspaceBound(ApplicationException):
    __error_code__ = "workspace_bound"
    next_steps = (
        "A workspace coordinates one plan. Bind this plan to another workspace, or "
        "read the plan that holds this one with 'orca-planner plan show PLAN_ID'.",
    )


class UnknownPlan(ApplicationException):
    __error_code__ = "unknown_plan"
    __http_error__ = 404
    next_steps = (
        "Check the plan ID and --store path, or run 'orca-planner plan create PLAN_ID "
        "--hitl|--no-hitl --yes' or 'orca-planner plan compile FILE --yes'.",
    )


class TaskUnfinished(DomainException):
    __error_code__ = "task_unfinished"
    next_steps = ("Finish and review the task, or repeat with --force to delete it anyway.",)

    def __init__(self, task_id: str, next_step: str) -> None:
        super().__init__(
            f"Task {task_id!r} is not finished (next step: {next_step}); "
            "deleting it would drop work in progress.",
            {"task_id": task_id, "next_step": next_step},
        )


class TaskInPlan(ApplicationException):
    __error_code__ = "task_in_plan"
    next_steps: tuple[str, ...] = (
        "No command removes a task from a plan; delete the whole plan with "
        "'orca-planner plan delete PLAN_ID'.",
    )

    def __init__(self, task_id: str, plan_id: str) -> None:
        super().__init__(
            f"Task {task_id!r} belongs to plan {plan_id!r}; a task in a plan cannot be deleted. "
            f"Delete the plan with 'orca-planner plan delete {plan_id}' instead.",
            {"task_id": task_id, "plan_id": plan_id},
        )
        self.next_steps = (
            f"Delete the whole plan with 'orca-planner plan delete {plan_id}'; no command "
            "removes one task from a plan, and --force does not apply here.",
        )


class PlanStepActive(DomainException):
    __error_code__ = "plan_step_active"
    next_steps = (
        "Settle the step with 'orca-planner step complete' or 'orca-planner step fail', "
        "then repeat the command. --force does not apply.",
    )

    def __init__(self, plan_id: str, task_id: str, step_id: str) -> None:
        super().__init__(
            f"Plan {plan_id!r} has a claimed step: step {step_id!r} of task {task_id!r} is "
            "being worked on.",
            {"plan_id": plan_id, "task_id": task_id, "step_id": step_id},
        )


class PlanUnfinished(DomainException):
    __error_code__ = "plan_unfinished"
    next_steps = ("Finish the tasks, or repeat with --force to delete the plan anyway.",)

    def __init__(self, plan_id: str, tasks: Sequence[str]) -> None:
        super().__init__(
            f"Plan {plan_id!r} has unfinished tasks {list(tasks)}; deleting it would drop "
            "work in progress.",
            {"plan_id": plan_id, "tasks": list(tasks)},
        )


class PlanFinished(DomainException):
    __error_code__ = "plan_finished"
    next_steps = ("A finished plan is history; repeat with --force to delete it.",)

    def __init__(self, plan_id: str) -> None:
        super().__init__(
            f"Plan {plan_id!r} is finished and kept as history.",
            {"plan_id": plan_id},
        )


class PlanBoundToWorkspace(DomainException):
    __error_code__ = "plan_bound"
    next_steps = (
        "The plan has a coordinator workspace; repeat with --force to delete the plan "
        "and its workspace receipt.",
    )

    def __init__(self, plan_id: str, workspace: str) -> None:
        super().__init__(
            f"Plan {plan_id!r} is bound to the coordinator workspace {workspace!r}.",
            {"plan_id": plan_id, "workspace": workspace},
        )


class TaskStarted(DomainException):
    __error_code__ = "task_started"
    next_steps = (
        "A task can only be edited before any claim, evidence or decision. Delete the plan "
        "with 'orca-planner plan delete PLAN_ID --force --yes' and create it again.",
    )

    def __init__(self, task_id: str, reason: str) -> None:
        super().__init__(
            f"Task {task_id!r} has started ({reason}) and can no longer be edited.",
            {"task_id": task_id, "reason": reason},
        )


class MissingOrcaRepo(DomainException):
    __error_code__ = "missing_orca_repo"
    next_steps = ("Pass --repo id:REPO_ID, or set repo under [orca] in .orca-planner/config.toml.",)

    def __init__(self, step_id: str) -> None:
        super().__init__(
            f"No Orca repo for step {step_id!r}: pass --repo, or set repo under [orca] in "
            ".orca-planner/config.toml.",
            {"step_id": step_id},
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

    def __init__(self, step_id: str, legacy_agent: str | None = None) -> None:
        metadata: dict[str, str] = {"step_id": step_id}
        hint = "."
        if legacy_agent is not None:
            metadata["legacy_agent"] = legacy_agent
            hint = (
                f" (its stored worker names the agent {legacy_agent!r}, which no longer "
                "selects a model)."
            )
        super().__init__(
            f"Step {step_id!r} has no model: pass --model, or declare worker.model on its "
            f"step definition or workflow node{hint}",
            metadata,
        )


class MissingRequirements(DomainException):
    __error_code__ = "missing_requirements"
    next_steps = (
        "Install what is missing, or run on a machine that has it.",
        "Or pass --allow-missing to go ahead anyway.",
    )

    def __init__(self, step_id: str, skills: Sequence[str], agents: Sequence[str]) -> None:
        names = [f"skill {s}" for s in skills] + [f"agent {a}" for a in agents]
        super().__init__(
            f"Step {step_id!r} requires what is not installed: {', '.join(names)}.",
            {"step_id": step_id, "missing_skills": list(skills), "missing_agents": list(agents)},
        )


class IncompleteStepDefinition(ApplicationException):
    __error_code__ = "incomplete_step_definition"
    next_steps = (
        "Fill the prompt with 'orca-planner step-definition edit STEP_ID' (worker steps also "
        "need a done_when check).",
        "Then pin the new step version in the workflow with 'orca-planner workflow edit "
        "WORKFLOW_ID' and run 'orca-planner task create' again.",
    )

    def __init__(self, workflow: str, incomplete: Sequence[tuple[str, str]]) -> None:
        """`incomplete` is (node, step ref) per step that still needs a prompt."""
        nodes = [node for node, _ in incomplete]
        steps = [step for _, step in incomplete]
        super().__init__(
            f"Workflow {workflow!r} has step definitions that are not filled in yet: "
            f"{', '.join(steps)}.",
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
        "or inspect the assignment with 'orca-planner task show TASK_ID --json'.",
    )


class MissingCoordinatorModel(MissingWorkerModel):
    next_steps = ("Set coordinator_model or model under [orca] in .orca-planner/config.toml.",)

    def __init__(self, plan_id: str) -> None:
        DomainException.__init__(
            self,
            f"No coordinator model for plan {plan_id!r}: set coordinator_model or model "
            "under [orca] in .orca-planner/config.toml.",
            {"plan_id": plan_id},
        )


class MissingCoordinatorRepo(MissingOrcaRepo):
    next_steps = (
        "Set repo under [orca] in .orca-planner/config.toml: a coordinator workspace is "
        "always top-level.",
    )

    def __init__(self, plan_id: str) -> None:
        DomainException.__init__(
            self,
            f"No Orca repo for the plan {plan_id!r} workspace: set repo under [orca] in "
            ".orca-planner/config.toml.",
            {"plan_id": plan_id},
        )
