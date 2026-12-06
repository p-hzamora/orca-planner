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


class SpecificationExists(DomainException):
    __error_code__ = "spec_exists"
    next_steps = ("Use 'orca-planner plan show PLAN_ID' to inspect the saved specification.",)


class SpecificationRequired(DomainException):
    __error_code__ = "spec_required"
    next_steps = ("Run 'orca-planner plan specify PLAN_ID SPEC_FILE --yes'.",)


class UnknownCase(DomainException):
    __error_code__ = "unknown_case"
    next_steps = ("Run 'orca-planner plan show PLAN_ID' to list the requested test cases.",)


class DesignExists(DomainException):
    __error_code__ = "design_exists"
    next_steps = ("Use 'orca-planner plan show PLAN_ID' to inspect the saved case design.",)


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
