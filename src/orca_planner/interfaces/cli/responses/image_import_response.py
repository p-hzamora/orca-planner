from typing import Literal

from orca_planner.bounded_context.workflow.application.dtos.image_import_dto import ImageImportDto
from orca_planner.interfaces.cli.responses import Response


class ImportNodeResponse(Response):
    key: str
    label: str
    kind: Literal["task", "decision", "approval"]


class ImportEdgeResponse(Response):
    source: str
    target: str
    label: str | None


class ImportWarningResponse(Response):
    code: str
    node: str | None
    message: str


class ImageImportResponse(Response):
    workflow: str
    dry_run: bool
    reader: str
    mermaid: str
    nodes: tuple[ImportNodeResponse, ...]
    edges: tuple[ImportEdgeResponse, ...]
    warnings: tuple[ImportWarningResponse, ...]
    steps: tuple[str, ...]


def to_image_import_response(dto: ImageImportDto) -> ImageImportResponse:
    return ImageImportResponse.model_validate(dto)


def describe_image_import(response: ImageImportResponse) -> str:
    outcome = (
        "dry run: nothing was saved"
        if response.dry_run
        else f"saved as draft@1 in the user store with {len(response.steps)} placeholder steps"
    )
    lines = [f"{response.workflow}  [{outcome}]", response.mermaid, "Nodes:"]
    lines += [f"  {n.key} ({n.kind}): {n.label}" for n in response.nodes]
    lines.append("Edges:")
    lines += [
        f"  {e.source} -> {e.target}" + (f" [{e.label}]" if e.label else "") for e in response.edges
    ]
    if response.warnings:
        lines.append("Warnings:")
        lines += [
            f"  {w.code}" + (f" [{w.node}]" if w.node else "") + f": {w.message}"
            for w in response.warnings
        ]
    if not response.dry_run:
        lines.append("Next: fill each step's prompt with 'orca-planner step edit STEP_ID'.")
    return "\n".join(lines)
