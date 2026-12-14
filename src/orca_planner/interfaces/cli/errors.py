from orca_planner.exceptions.base import InterfaceException, PlannerError


class ConfirmationRequired(InterfaceException):
    __error_code__ = "confirmation_required"
    next_steps = ("Repeat the command with --yes to apply the change.",)


class UnreadableDocument(InterfaceException):
    __error_code__ = "unreadable_document"
    next_steps = ("Pass the path to a readable UTF-8 document.",)


class UnreadableImage(InterfaceException):
    __error_code__ = "unreadable_image"
    next_steps = (
        "Pass the path to an image file you can read, for example "
        "'orca-planner import --path diagram.png'.",
    )

    def __init__(self, path: str, reason: str) -> None:
        super().__init__(f"Cannot read {path}: {reason}.", {"path": path, "reason": reason})


class ImageTooLarge(InterfaceException):
    __error_code__ = "image_too_large"
    next_steps = ("Export a smaller image (under 5 MiB) and import that.",)

    def __init__(self, name: str, size: int, limit: int) -> None:
        super().__init__(
            f"The image {name!r} is {size} bytes; the limit is {limit}.",
            {"name": name, "bytes": size, "max_bytes": limit},
        )


class InvalidSettings(InterfaceException):
    __error_code__ = "invalid_settings"
    next_steps = ("Supply a readable UTF-8 --env-file or omit the option.",)


class InvalidOrcaSetting(InvalidSettings):
    """An [orca] setting or Orca option the planner cannot use; same code as InvalidSettings."""

    __error_code__ = "invalid_settings"
    next_steps = ("Fix the [orca] setting in .orca-planner/config.toml or the option you passed.",)


class InvalidUsage(InterfaceException):
    __error_code__ = "invalid_usage"
    next_steps = ("Run 'orca-planner --help' or 'orca-planner COMMAND --help'.",)


class UnknownGuide(InterfaceException):
    __error_code__ = "unknown_guide"
    next_steps = ("Run 'orca-planner skills list'.",)


class NpxMissing(InterfaceException):
    __error_code__ = "npx_missing"
    next_steps = ("Install Node.js, which provides npx, and run the command again.",)


class NpxFailed(InterfaceException):
    __error_code__ = "npx_failed"
    next_steps = ("Run the 'npx skills' command by hand to see what failed.",)


class UnexpectedFailure(PlannerError):
    __error_code__ = "CMN-500"
