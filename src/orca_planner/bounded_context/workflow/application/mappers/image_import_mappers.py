from collections.abc import Sequence

from orca_planner.bounded_context.workflow.application.dtos.image_import_dto import (
    ImageImportDto,
    ImportEdgeDto,
    ImportNodeDto,
    ImportWarningDto,
)
from orca_planner.bounded_context.workflow.domain.services.image_import import ImportDraft


def to_image_import_dto(
    draft: ImportDraft, *, dry_run: bool, reader: str, saved_steps: Sequence[str] = ()
) -> ImageImportDto:
    workflow = draft.workflow
    return ImageImportDto(
        workflow=workflow.id,
        dry_run=dry_run,
        reader=reader,
        mermaid=workflow.diagram,
        nodes=tuple(ImportNodeDto.model_validate(node) for node in workflow.nodes.values()),
        edges=tuple(ImportEdgeDto.model_validate(edge) for edge in workflow.edges),
        warnings=tuple(
            ImportWarningDto(code=w.code.value, node=w.node, message=w.message)
            for w in draft.warnings
        ),
        steps=tuple(saved_steps),
    )
