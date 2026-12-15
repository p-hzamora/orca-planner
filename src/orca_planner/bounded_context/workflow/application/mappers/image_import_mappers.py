from collections.abc import Sequence

from orca_planner.bounded_context.workflow.application.dtos.image_import_dto import (
    ImageImportDto,
    ImportEdgeDto,
    ImportNodeDto,
    ImportWarningDto,
)
from orca_planner.bounded_context.workflow.application.dtos.image_read_dto import (
    ReadErrorDto,
    ReadOutcomeDto,
    ReadStatusDto,
)
from orca_planner.bounded_context.workflow.application.ports.i_reader_workers import ReaderPoll
from orca_planner.bounded_context.workflow.domain.entities.extracted_diagram import ImportWarning
from orca_planner.bounded_context.workflow.domain.services.image_import import ImportDraft
from orca_planner.bounded_context.workflow.domain.value_objects.read_handle import ReadHandle
from orca_planner.exceptions.base import PlannerError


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


def to_image_import_dto_with_warnings(
    dto: ImageImportDto, extra: Sequence[ImportWarning]
) -> ImageImportDto:
    """The same import with warnings from an earlier stage put before its own."""
    earlier = tuple(
        ImportWarningDto(code=w.code.value, node=w.node, message=w.message) for w in extra
    )
    return dto.model_copy(update={"warnings": (*earlier, *dto.warnings)})


def to_read_outcome_dto(handle: ReadHandle, poll: ReaderPoll) -> ReadOutcomeDto:
    job = poll.job
    return ReadOutcomeDto(
        handle=handle.value,
        status=poll.status,
        mermaid=poll.mermaid,
        failure=poll.failure,
        reason=poll.reason,
        name=job.name if job else None,
        workflow_id=job.workflow_id if job else None,
        dry_run=job.dry_run if job else False,
        model=job.model if job else None,
        rasterised=job.rasterised if job else False,
    )


def to_read_error_dto(error: PlannerError) -> ReadErrorDto:
    return ReadErrorDto(
        code=error.error_code, message=error.message, next_steps=tuple(error.next_steps)
    )


def to_read_status_dto(
    outcome: ReadOutcomeDto, diagram: ImageImportDto | None, error: ReadErrorDto | None
) -> ReadStatusDto:
    return ReadStatusDto(handle=outcome.handle, status=outcome.status, diagram=diagram, error=error)
