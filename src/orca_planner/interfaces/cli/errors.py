from orca_planner.exceptions.base import InterfaceException, PlannerError


class ConfirmationRequired(InterfaceException):
    __error_code__ = "confirmation_required"
    next_steps = ("Repeat the command with --yes to apply the change.",)


class UnreadableDocument(InterfaceException):
    __error_code__ = "unreadable_document"
    next_steps = ("Pass the path to a readable UTF-8 document.",)


class InvalidSettings(InterfaceException):
    __error_code__ = "invalid_settings"
    next_steps = ("Supply a readable UTF-8 --env-file or omit the option.",)


class InvalidUsage(InterfaceException):
    __error_code__ = "invalid_usage"
    next_steps = ("Run 'orca-planner --help' or 'orca-planner COMMAND --help'.",)


class UnknownGuide(InterfaceException):
    __error_code__ = "unknown_guide"
    next_steps = ("Run 'orca-planner skills list'.",)


class SkillPathIsLink(InterfaceException):
    __error_code__ = "skill_path_is_link"
    next_steps = ("Remove the link and run the command again, or pass --dir with another folder.",)


class UnexpectedFailure(PlannerError):
    __error_code__ = "CMN-500"
