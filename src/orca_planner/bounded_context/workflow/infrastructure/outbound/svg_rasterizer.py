"""Turns an SVG into a PNG so a vision model can read it."""

from orca_planner.bounded_context.workflow.domain.entities.diagram_image import (
    DiagramImage,
    ImageFormat,
)
from orca_planner.exceptions.workflow_errors import RasterizerUnavailable


class CairoSvgRasterizerAdapter:
    """IImageRasterizer on cairosvg, imported on first use."""

    def rasterize(self, svg: DiagramImage) -> DiagramImage:
        try:
            import cairosvg
        except (ImportError, OSError) as error:  # OSError: the cairo library is missing
            raise RasterizerUnavailable("No SVG rasteriser is installed.") from error
        # unsafe=False keeps external resources and entities off: rasterising makes no network call.
        png: bytes = cairosvg.svg2png(bytestring=svg.data, unsafe=False)
        return DiagramImage(svg.name, ImageFormat.PNG, png)
