"""The vision reader used when no reader is configured or detected."""

from orca_planner.bounded_context.workflow.domain.entities.diagram_image import DiagramImage
from orca_planner.bounded_context.workflow.domain.entities.extracted_diagram import (
    ExtractedDiagram,
)
from orca_planner.exceptions.workflow_errors import VisionUnavailable


class UnavailableVisionReaderAdapter:
    """Implements IVisionDiagramReader by refusing: there is nothing to read the image with."""

    def read(self, image: DiagramImage) -> ExtractedDiagram:
        """Always fails.

        Raises:
            VisionUnavailable: With reason ``no_reader``.
        """
        raise VisionUnavailable(
            "No reader is available for this image: no Orca workspace was detected and the API "
            "reader is not configured.",
            "no_reader",
            None,
        )

    def provider_label(self) -> str:
        return "none"
