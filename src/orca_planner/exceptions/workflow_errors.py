from collections.abc import Mapping, Sequence

from orca_planner.exceptions.base import (
    ApplicationException,
    DomainException,
    InfrastructureException,
)


class InvalidStep(DomainException):
    __error_code__ = "invalid_step"
    next_steps = ("Fix the listed fields and run 'orca-planner step-definition validate FILE'.",)


class UnknownStep(ApplicationException):
    __error_code__ = "unknown_step"
    __http_error__ = 404
    next_steps = ("Run 'orca-planner step-definition list' to see the available step definitions.",)


class StepExists(ApplicationException):
    __error_code__ = "step_exists"
    next_steps: tuple[str, ...] = (
        "Change it with 'orca-planner step-definition edit STEP_ID' instead.",
    )


class InvalidParameter(DomainException):
    __error_code__ = "invalid_parameter"
    next_steps = ("Run 'orca-planner step-definition show STEP_ID' to list its parameters.",)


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
        "Finish a task built from this version whose verify step passes, then promote it.",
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
    next_steps: tuple[str, ...] = (
        "Change it with 'orca-planner workflow edit WORKFLOW_ID' instead.",
    )


class ItemInUse(ApplicationException):
    __error_code__ = "in_use"
    next_steps = (
        "Run 'orca-planner workflow show' or 'step-definition show' to see what uses it; "
        "delete or edit that first.",
    )


class UnsupportedImageFormat(DomainException):
    __error_code__ = "unsupported_image_format"
    next_steps = (
        "Use a PNG, JPEG, WEBP, GIF or SVG image; the format is read from the file content, "
        "not its extension.",
        "Export the diagram from your tool as PNG or SVG and import that.",
    )

    def __init__(self, name: str, reason: str, supported: Sequence[str]) -> None:
        detail = "is empty" if reason == "empty" else "is not a supported image format"
        super().__init__(
            f"The file {name!r} {detail}; use one of {', '.join(supported)}.",
            {"name": name, "supported": list(supported), "reason": reason},
        )


class NoWorkflowFound(DomainException):
    __error_code__ = "no_workflow_found"
    next_steps = (
        "Use a clearer, higher-resolution image with visible shapes and labels.",
        "Or write the flowchart yourself and import it with "
        "'orca-planner import --diagram FILE.mmd'; run with --dry-run first to see the format.",
    )

    def __init__(self, name: str, warnings: Sequence[str] = ()) -> None:
        super().__init__(
            f"No workflow steps were found in {name!r}.",
            {"name": name, "warnings": list(warnings)},
        )


class InvalidImportDiagram(DomainException):
    __error_code__ = "invalid_import_diagram"
    next_steps = (
        "Fix the listed nodes, or export the diagram as PNG and import that.",
        "Run the import with --dry-run to see the supported format.",
    )

    def __init__(
        self,
        message: str,
        errors: Sequence[Mapping[str, object]] = (),
        reason: str | None = None,
    ) -> None:
        metadata: dict[str, object] = {"errors": [dict(error) for error in errors]}
        if reason is not None:
            metadata["reason"] = reason
        super().__init__(message, metadata)


class VisionUnavailable(InfrastructureException):
    __error_code__ = "vision_unavailable"
    next_steps: tuple[str, ...] = (
        "Run inside an Orca workspace: an Orca worker reads the image with your Claude "
        "subscription, no API key needed.",
        'Or set reader = "api" under [vision] in .orca-planner/config.toml, with '
        "ORCA_PLANNER_VISION_PROVIDER=anthropic and ANTHROPIC_API_KEY set in the environment "
        "or the --env-file.",
        "Install the provider extra for the API reader: pip install 'orca-planner[vision]'.",
        "Or import an SVG export, which is read without a model, or use --diagram.",
    )

    def __init__(self, message: str, reason: str, provider: str | None = None) -> None:
        super().__init__(message, {"reason": reason, "provider": provider})


class VisionWorkerFailed(ApplicationException):
    __error_code__ = "vision_worker_failed"
    __http_error__ = 502
    next_steps = (
        "Run the import again; if it keeps failing, export the diagram as a clearer, "
        "higher-resolution image.",
        "Or write the flowchart yourself and import it with "
        "'orca-planner import --diagram FILE.mmd'; run with --dry-run first to see the format.",
        'Or configure the API reader: [vision] reader = "api" in .orca-planner/config.toml, '
        "with ANTHROPIC_API_KEY set.",
    )

    def __init__(self, message: str, reason: str, handle: str | None = None) -> None:
        super().__init__(message, {"reason": reason, "handle": handle, "status": "failed"})


class VisionWorkerTimeout(ApplicationException):
    __error_code__ = "vision_worker_timeout"
    __http_error__ = 504
    next_steps = (
        "Run the import again with a larger --timeout SECONDS (default 300).",
        "Or start the read with --no-wait and poll it with 'orca-planner import --result HANDLE'.",
    )

    def __init__(self, timeout_seconds: float, handle: str | None = None) -> None:
        super().__init__(
            f"The Orca worker did not finish reading the image within {timeout_seconds:g} seconds.",
            {"timeout_seconds": timeout_seconds, "handle": handle},
        )


class InvalidReadHandle(DomainException):
    __error_code__ = "invalid_read_handle"
    next_steps = ("Pass the handle printed by 'orca-planner import --path FILE --no-wait'.",)

    def __init__(self, handle: str) -> None:
        super().__init__(f"{handle!r} is not a valid read handle.", {"handle": handle})


class RasterizerUnavailable(VisionUnavailable):
    next_steps = (
        "Export the diagram as PNG and import that.",
        "Or install the SVG rasteriser: pip install 'orca-planner[svg-raster]'.",
    )

    def __init__(self, message: str) -> None:
        InfrastructureException.__init__(self, message, {"reason": "missing_rasterizer"})


class ImportWorkflowExists(WorkflowExists):
    next_steps = (
        "Choose another id with --id ID.",
        "Or change the existing workflow with 'orca-planner workflow edit WORKFLOW_ID'.",
    )

    def __init__(self, workflow: str, layer: str, version: int) -> None:
        super().__init__(
            f"Workflow {workflow!r} already exists in the {layer} workflow store.",
            {"workflow": workflow, "layer": layer, "version": version},
        )


class ImportStepExists(StepExists):
    next_steps = (
        "Choose another workflow id with --id ID so the placeholder step ids differ.",
        "Or remove the unused step with 'orca-planner step-definition delete STEP_ID'.",
    )

    def __init__(self, step: str, layer: str) -> None:
        super().__init__(
            f"Step {step!r} already exists in the {layer} workflow store with different content.",
            {"step": step, "layer": layer},
        )
