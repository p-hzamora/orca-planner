"""A picture of a workflow diagram, recognised by its content and never by its file name."""

import re
from dataclasses import dataclass
from enum import StrEnum

from orca_planner.exceptions.workflow_errors import UnsupportedImageFormat


class ImageFormat(StrEnum):
    PNG = "png"
    JPEG = "jpeg"
    WEBP = "webp"
    GIF = "gif"
    SVG = "svg"


MEDIA_TYPES: dict[ImageFormat, str] = {
    ImageFormat.PNG: "image/png",
    ImageFormat.JPEG: "image/jpeg",
    ImageFormat.WEBP: "image/webp",
    ImageFormat.GIF: "image/gif",
    ImageFormat.SVG: "image/svg+xml",
}
_PNG = b"\x89PNG\r\n\x1a\n"
_JPEG = b"\xff\xd8\xff"
_GIF = (b"GIF87a", b"GIF89a")
_START_TAG = re.compile(r"<\s*(?:[A-Za-z_][\w.-]*:)?([A-Za-z_][\w.-]*)")


def _first_start_tag(text: str) -> str | None:
    """The name of the first element, skipping a declaration, comments and a doctype."""
    position = 0
    while True:
        position = _skip_space(text, position)
        if text.startswith("<?", position):
            end = text.find("?>", position)
            position = -1 if end < 0 else end + 2
        elif text.startswith("<!--", position):
            end = text.find("-->", position)
            position = -1 if end < 0 else end + 3
        elif text[position : position + 9].upper() == "<!DOCTYPE":
            position = _skip_doctype(text, position)
        else:
            match = _START_TAG.match(text, position)
            return match.group(1) if match else None
        if position < 0:
            return None


def _skip_space(text: str, position: int) -> int:
    while position < len(text) and text[position].isspace():
        position += 1
    return position


def _skip_doctype(text: str, position: int) -> int:
    """The index after a doctype, whose internal subset may hold `>` inside `[...]`."""
    depth = 0
    for index in range(position, len(text)):
        char = text[index]
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
        elif char == ">" and depth <= 0:
            return index + 1
    return -1


def _sniff(data: bytes) -> ImageFormat | None:
    if data.startswith(_PNG):
        return ImageFormat.PNG
    if data.startswith(_JPEG):
        return ImageFormat.JPEG
    if data.startswith(_GIF):
        return ImageFormat.GIF
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ImageFormat.WEBP
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    return ImageFormat.SVG if _first_start_tag(text) == "svg" else None


@dataclass(frozen=True, slots=True)
class DiagramImage:
    """The bytes of an image and the format they hold; equal by value."""

    name: str
    format: ImageFormat
    data: bytes

    @classmethod
    def detect(cls, name: str, data: bytes) -> "DiagramImage":
        """Recognise the format from the content; raises UnsupportedImageFormat."""
        supported = [image_format.value for image_format in ImageFormat]
        if not data:
            raise UnsupportedImageFormat(name, "empty", supported)
        detected = _sniff(data)
        if detected is None:
            raise UnsupportedImageFormat(name, "unrecognised", supported)
        return cls(name, detected, data)

    @property
    def media_type(self) -> str:
        return MEDIA_TYPES[self.format]
