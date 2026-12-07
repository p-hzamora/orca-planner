from orca_planner.exceptions.base import ApplicationException, DomainException


class InvalidStep(DomainException):
    __error_code__ = "invalid_step"
    next_steps = ("Fix the listed fields and run 'orca-planner step validate FILE'.",)


class UnknownStep(ApplicationException):
    __error_code__ = "unknown_step"
    __http_error__ = 404
    next_steps = ("Run 'orca-planner step list' to see the available steps.",)


class StepExists(ApplicationException):
    __error_code__ = "step_exists"
    next_steps = ("Change it with 'orca-planner step edit STEP_ID' instead.",)


class InvalidParameter(DomainException):
    __error_code__ = "invalid_parameter"
    next_steps = ("Run 'orca-planner step show STEP_ID' to list its parameters.",)


class InvalidWorkflow(DomainException):
    __error_code__ = "invalid_workflow"
    next_steps = ("Fix the listed nodes and run 'orca-planner workflow validate FILE'.",)


class UnknownWorkflow(ApplicationException):
    __error_code__ = "unknown_workflow"
    __http_error__ = 404
    next_steps = ("Run 'orca-planner workflow list' to see the available workflows.",)


class PromotionRefused(ApplicationException):
    __error_code__ = "promotion_refused"
    next_steps = (
        "Finish a plan built from this version whose verify step passes, then promote it.",
    )


class InvalidBundle(DomainException):
    __error_code__ = "invalid_bundle"
    next_steps = ("Export the bundle again with 'orca-planner workflow export'.",)


class BundleConflict(ApplicationException):
    __error_code__ = "bundle_conflict"
    next_steps = (
        "Versions are immutable once shared: edit the local workflow or step to get a new "
        "version, or import into a project that does not hold the conflicting versions.",
    )


class WorkflowExists(ApplicationException):
    __error_code__ = "workflow_exists"
    next_steps = ("Change it with 'orca-planner workflow edit WORKFLOW_ID' instead.",)


class LibraryItemInUse(ApplicationException):
    __error_code__ = "in_use"
    next_steps = (
        "Run 'orca-planner workflow show' or 'step show' to see what uses it; "
        "delete or edit that first.",
    )
