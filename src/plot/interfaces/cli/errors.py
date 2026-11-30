from plot.exceptions.base import InterfaceException, PlotError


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
    next_steps = ("Run 'plot --help' or 'plot COMMAND --help'.",)


class UnknownGuide(InterfaceException):
    __error_code__ = "unknown_guide"
    next_steps = ("Run 'plot skills list'.",)


class UnexpectedFailure(PlotError):
    __error_code__ = "CMN-500"
