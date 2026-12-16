"""Reads a flowchart drawn as SVG shapes, without a model and without any network access."""

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from orca_planner.bounded_context.workflow.domain.entities.diagram_image import DiagramImage
from orca_planner.bounded_context.workflow.domain.entities.extracted_diagram import (
    ExtractedDiagram,
    ExtractedEdge,
    ExtractedNode,
    ImportWarning,
    ShapeKind,
    WarningCode,
)
from orca_planner.exceptions.workflow_errors import InvalidImportDiagram

_SKIPPED = frozenset(
    {"defs", "marker", "clipPath", "mask", "pattern", "symbol", "style", "title", "desc"}
)
_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_TRANSLATE = re.compile(r"translate\(\s*([-+.\d]+)(?:[\s,]+([-+.\d]+))?\s*\)")
_COMMAND = re.compile(r"([MmLlHhVvCcSsQqTtAaZz])([^MmLlHhVvCcSsQqTtAaZz]*)")
# Counts of the numbers each path command takes, and how many of them end the segment.
_ARITY = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7}
_TINY = 12.0
_REACH = 14.0
_LABEL_REACH = 70.0


@dataclass(frozen=True, slots=True)
class _Box:
    left: float
    top: float
    right: float
    bottom: float

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.bottom - self.top

    @property
    def centre(self) -> tuple[float, float]:
        return (self.left + self.right) / 2, (self.top + self.bottom) / 2

    def holds(self, x: float, y: float, margin: float = 0.0) -> bool:
        return (
            self.left - margin <= x <= self.right + margin
            and self.top - margin <= y <= self.bottom + margin
        )

    def contains(self, other: "_Box") -> bool:
        return (
            self.left <= other.left
            and self.top <= other.top
            and other.right <= self.right
            and other.bottom <= self.bottom
            and other is not self
        )

    def distance(self, x: float, y: float) -> float:
        return math.hypot(
            max(self.left - x, 0, x - self.right), max(self.top - y, 0, y - self.bottom)
        )


@dataclass(slots=True)
class _Shape:
    box: _Box
    kind: ShapeKind
    double: bool = False
    texts: list[tuple[float, str]] = field(default_factory=list)


@dataclass(slots=True)
class _Connector:
    start: tuple[float, float]
    end: tuple[float, float]
    label: list[str] = field(default_factory=list)


def _tag(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else ""


def _num(value: str | None, default: float | None = None) -> float | None:
    if value is None:
        return default
    match = _NUMBER.match(value.strip())
    if match is None or value.strip().endswith("%"):
        return None
    return float(match.group(0))


def _points(value: str | None) -> list[tuple[float, float]]:
    numbers = [float(n) for n in _NUMBER.findall(value or "")]
    return list(zip(numbers[0::2], numbers[1::2], strict=False))


def _path_points(data: str) -> tuple[list[tuple[float, float]], bool]:
    """The end point of every segment of a path, and whether it is closed."""
    points: list[tuple[float, float]] = []
    x = y = 0.0
    closed = False
    for command, body in _COMMAND.findall(data):
        upper = command.upper()
        if upper == "Z":
            closed = True
            continue
        numbers = [float(n) for n in _NUMBER.findall(body)]
        size = _ARITY[upper]
        relative = command.islower()
        for index in range(0, len(numbers) - size + 1, size):
            chunk = numbers[index : index + size]
            if upper == "H":
                x = x + chunk[0] if relative else chunk[0]
            elif upper == "V":
                y = y + chunk[0] if relative else chunk[0]
            else:
                px, py = chunk[-2], chunk[-1]
                x, y = (x + px, y + py) if relative else (px, py)
            points.append((x, y))
    return points, closed


def _bounds(points: list[tuple[float, float]]) -> _Box:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return _Box(min(xs), min(ys), max(xs), max(ys))


def _is_diamond(points: list[tuple[float, float]]) -> bool:
    if len(points) == 5 and points[0] == points[-1]:
        points = points[:-1]
    if len(points) != 4:
        return False
    box = _bounds(points)
    if box.width <= 0 or box.height <= 0:
        return False
    cx, cy = box.centre
    tolerance_x, tolerance_y = 0.15 * box.width, 0.15 * box.height
    found: set[str] = set()
    for x, y in points:
        if abs(x - cx) <= tolerance_x and abs(y - box.top) <= tolerance_y:
            found.add("top")
        elif abs(x - cx) <= tolerance_x and abs(y - box.bottom) <= tolerance_y:
            found.add("bottom")
        elif abs(y - cy) <= tolerance_y and abs(x - box.left) <= tolerance_x:
            found.add("left")
        elif abs(y - cy) <= tolerance_y and abs(x - box.right) <= tolerance_x:
            found.add("right")
    return len(found) == 4


def _has_marker(element: ET.Element) -> tuple[bool, bool]:
    """Whether the line ends in an arrowhead (end, start)."""
    style = element.get("style", "")
    end = element.get("marker-end") is not None or "marker-end" in style
    start = element.get("marker-start") is not None or "marker-start" in style
    return end, start


def _text_of(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


class _Scan:
    """One pass over the document, collecting shapes, texts and connectors."""

    def __init__(self) -> None:
        self.shapes: list[_Shape] = []
        self.texts: list[tuple[float, float, str]] = []
        self.connectors: list[_Connector] = []

    def walk(self, element: ET.Element, dx: float, dy: float) -> None:
        tag = _tag(element)
        if tag in _SKIPPED:
            return
        match = _TRANSLATE.search(element.get("transform", ""))
        if match is not None:
            dx += float(match.group(1))
            dy += float(match.group(2) or 0)
        self.visit(tag, element, dx, dy)
        if tag != "text":
            for child in element:
                self.walk(child, dx, dy)

    def visit(self, tag: str, element: ET.Element, dx: float, dy: float) -> None:
        if tag == "rect":
            self.rect(element, dx, dy)
        elif tag in {"circle", "ellipse"}:
            self.round(tag, element, dx, dy)
        elif tag in {"polygon", "path", "polyline", "line"}:
            self.outline(tag, element, dx, dy)
        elif tag == "text":
            x, y = _num(element.get("x"), 0.0), _num(element.get("y"), 0.0)
            text = _text_of(element)
            if text and x is not None and y is not None:
                self.texts.append((x + dx, y + dy, text))

    def add(self, box: _Box, kind: ShapeKind, double: bool = False) -> None:
        if box.width >= _TINY or box.height >= _TINY:
            self.shapes.append(_Shape(box, kind, double))

    def rect(self, element: ET.Element, dx: float, dy: float) -> None:
        x, y = _num(element.get("x"), 0.0), _num(element.get("y"), 0.0)
        width, height = _num(element.get("width")), _num(element.get("height"))
        if x is None or y is None or width is None or height is None:
            return
        radius = _num(element.get("rx"), _num(element.get("ry"), 0.0)) or 0.0
        pill = height > 0 and radius >= 0.45 * height
        box = _Box(x + dx, y + dy, x + dx + width, y + dy + height)
        self.add(box, ShapeKind.TERMINAL if pill else ShapeKind.TASK)

    def round(self, tag: str, element: ET.Element, dx: float, dy: float) -> None:
        cx, cy = _num(element.get("cx"), 0.0), _num(element.get("cy"), 0.0)
        if tag == "circle":
            rx = ry = _num(element.get("r"))
        else:
            rx, ry = _num(element.get("rx")), _num(element.get("ry"))
        if cx is None or cy is None or rx is None or ry is None:
            return
        box = _Box(cx + dx - rx, cy + dy - ry, cx + dx + rx, cy + dy + ry)
        # A wide oval is a start or end marker; a round one is an approval once it is doubled.
        wide = ry > 0 and rx > 1.3 * ry
        self.add(box, ShapeKind.TERMINAL if wide else ShapeKind.APPROVAL)

    def outline(self, tag: str, element: ET.Element, dx: float, dy: float) -> None:
        closed = tag == "polygon"
        if tag == "line":
            coords = [_num(element.get(k)) for k in ("x1", "y1", "x2", "y2")]
            if any(c is None for c in coords):
                return
            x1, y1, x2, y2 = (c for c in coords if c is not None)
            points = [(x1, y1), (x2, y2)]
        elif tag == "path":
            points, closed = _path_points(element.get("d", ""))
        else:
            points = _points(element.get("points"))
        if len(points) < 2:
            return
        points = [(x + dx, y + dy) for x, y in points]
        at_end, at_start = _has_marker(element)
        if at_end or at_start:
            start, end = (points[0], points[-1]) if at_end else (points[-1], points[0])
            self.connectors.append(_Connector(start, end))
        elif closed or tag == "polygon":
            if len(points) == 3:
                return  # an arrowhead drawn by hand
            self.add(
                _bounds(points), ShapeKind.DECISION if _is_diamond(points) else ShapeKind.UNKNOWN
            )


def _settle_shapes(shapes: list[_Shape]) -> list[_Shape]:
    """Drop a container (a lane or the background) and the inner ring of a double circle."""
    kept: list[_Shape] = []
    for shape in shapes:
        inside = [o for o in shapes if shape.box.contains(o.box)]
        if shape.kind is ShapeKind.TASK and inside:
            continue
        rings = [o for o in inside if o.kind is ShapeKind.APPROVAL]
        if shape.kind is ShapeKind.APPROVAL and rings:
            shape.double = True
        if shape.kind is ShapeKind.APPROVAL and any(o.box.contains(shape.box) for o in shapes):
            continue
        kept.append(shape)
    for shape in kept:
        if shape.kind is ShapeKind.APPROVAL and not shape.double:
            shape.kind = ShapeKind.UNKNOWN
    return kept


def _nearest(shapes: list[_Shape], point: tuple[float, float]) -> int | None:
    best: tuple[float, int] | None = None
    for index, shape in enumerate(shapes):
        distance = shape.box.distance(*point)
        if distance <= _REACH and (best is None or distance < best[0]):
            best = (distance, index)
    return None if best is None else best[1]


class SvgDiagramReaderAdapter:
    """ISvgDiagramReader on the standard library's XML parser.

    Shapes become nodes (rectangle: task, diamond: decision, double circle: approval, pill or
    oval: start or end), text inside a shape is its label, and a line, polyline or path with
    an arrowhead is an edge; text next to an edge is its branch label.
    """

    def read(self, image: DiagramImage) -> ExtractedDiagram:
        # The standard parser never fetches entities, but a declaration has no place in a
        # diagram and is how entity-expansion attacks are written, so it is refused outright.
        if b"<!ENTITY" in image.data:
            raise InvalidImportDiagram(
                f"The SVG {image.name!r} declares an entity, which is not allowed.",
                reason="entity_declaration",
            )
        try:
            root = ET.fromstring(image.data)
        except ET.ParseError as error:
            raise InvalidImportDiagram(
                f"The SVG {image.name!r} is not well-formed XML: {error}.",
                reason="malformed_xml",
            ) from error
        scan = _Scan()
        scan.walk(root, 0.0, 0.0)
        shapes = _settle_shapes(scan.shapes)
        self._label(shapes, scan)
        return self._diagram(shapes, scan.connectors)

    @staticmethod
    def _label(shapes: list[_Shape], scan: _Scan) -> None:
        free: list[tuple[float, float, str]] = []
        for x, y, text in scan.texts:
            holders = [s for s in shapes if s.box.holds(x, y, margin=6.0)]
            if holders:
                min(holders, key=lambda s: s.box.width * s.box.height).texts.append((y, text))
            else:
                free.append((x, y, text))
        for x, y, text in free:
            best: tuple[float, _Connector] | None = None
            for connector in scan.connectors:
                mx = (connector.start[0] + connector.end[0]) / 2
                my = (connector.start[1] + connector.end[1]) / 2
                distance = math.hypot(mx - x, my - y)
                if distance <= _LABEL_REACH and (best is None or distance < best[0]):
                    best = (distance, connector)
            if best is not None:
                best[1].label.append(text)

    @staticmethod
    def _diagram(shapes: list[_Shape], connectors: list[_Connector]) -> ExtractedDiagram:
        ordered = sorted(range(len(shapes)), key=lambda i: (shapes[i].box.top, shapes[i].box.left))
        names = {index: f"shape-{number}" for number, index in enumerate(ordered, start=1)}
        nodes = tuple(
            ExtractedNode(
                names[index],
                " ".join(text for _, text in sorted(shapes[index].texts)),
                shapes[index].kind,
            )
            for index in ordered
        )
        edges: list[ExtractedEdge] = []
        warnings: list[ImportWarning] = []
        for connector in connectors:
            source, target = _nearest(shapes, connector.start), _nearest(shapes, connector.end)
            if source is None or target is None:
                warnings.append(
                    ImportWarning(
                        WarningCode.EDGE_DROPPED,
                        None,
                        "An arrow does not start and end on a shape; it was dropped.",
                    )
                )
                continue
            label = " ".join(connector.label) or None
            edges.append(ExtractedEdge(names[source], names[target], label))
        return ExtractedDiagram(nodes, tuple(edges), tuple(warnings))
