from typing import Protocol

from orca_planner.bounded_context.workflow.domain.entities.diagram_image import DiagramImage
from orca_planner.bounded_context.workflow.domain.entities.extracted_diagram import (
    ExtractedDiagram,
)


class ISvgDiagramReader(Protocol):
    """Reads the shapes of a vector image without a model."""

    def read(self, image: DiagramImage) -> ExtractedDiagram:
        """An empty diagram for a valid SVG with no shapes; raises InvalidImportDiagram for
        malformed XML."""
        ...


class IVisionDiagramReader(Protocol):
    """Reads a picture with a vision model; the only reader that sends the image away."""

    def read(self, image: DiagramImage) -> ExtractedDiagram:
        """A malformed reply gives an empty diagram and a vision_reply_invalid warning; raises
        VisionUnavailable when the provider, SDK or key is missing, or the provider fails."""
        ...

    def provider_label(self) -> str:
        """`anthropic:<model>`, or `stub` for a test double."""
        ...


class IDiagramTextReader(Protocol):
    def parse(self, text: str) -> ExtractedDiagram:
        """Raises InvalidImportDiagram."""
        ...


class IImageRasterizer(Protocol):
    def rasterize(self, svg: DiagramImage) -> DiagramImage:
        """A PNG of the SVG; raises RasterizerUnavailable."""
        ...
