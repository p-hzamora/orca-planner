from orca_planner.bounded_context.workflow.application.dtos.image_import_dto import ImageImportDto
from orca_planner.bounded_context.workflow.domain.value_objects.read_status import ReadStatus
from orca_planner.utils import FrozenObject


class ReadErrorDto(FrozenObject):
    code: str
    message: str
    next_steps: tuple[str, ...]


class ReadOutcomeDto(FrozenObject):
    """Internal: one poll of a read, with the job the caller needs to finish it."""

    handle: str
    status: ReadStatus
    mermaid: str | None
    failure: str | None
    reason: str | None
    name: str | None
    workflow_id: str | None
    dry_run: bool
    model: str | None
    rasterised: bool


class ReadStatusDto(FrozenObject):
    """Public: the handle and status of a read, and its diagram once done."""

    handle: str | None
    status: ReadStatus
    diagram: ImageImportDto | None
    error: ReadErrorDto | None
