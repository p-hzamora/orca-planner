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


class WorkflowExists(ApplicationException):
    __error_code__ = "workflow_exists"
    next_steps = ("Change it with 'orca-planner workflow edit WORKFLOW_ID' instead.",)
