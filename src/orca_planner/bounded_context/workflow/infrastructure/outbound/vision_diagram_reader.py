"""Reads a picture of a flowchart with a vision model.

This is the only code that sends image bytes off the machine, and only to the provider the user
configured. It never logs, stores or echoes the bytes.
"""

import base64
import json
from collections.abc import Mapping
from typing import Any

from orca_planner.bounded_context.workflow.domain.entities.diagram_image import DiagramImage
from orca_planner.bounded_context.workflow.domain.entities.extracted_diagram import (
    ExtractedDiagram,
    ExtractedEdge,
    ExtractedNode,
    ImportWarning,
    ShapeKind,
    WarningCode,
)
from orca_planner.exceptions.workflow_errors import VisionUnavailable

SUPPORTED_PROVIDER = "anthropic"
MAX_TOKENS = 4096
PROMPT = """This image is a flowchart of a workflow. Reply with one JSON object and nothing else:
{"nodes": [{"id": "n1", "label": "text in the shape", "shape": "task"}],
 "edges": [{"source": "n1", "target": "n2", "label": null}]}
Rules: "shape" is one of task (a rectangle or any step), decision (a diamond), approval (a
double circle or a human sign-off), terminal (a start or end marker) or unknown. Give every
node a unique "id". Copy each label exactly as written. An edge follows the arrow from its
source to its target; "label" is the text written on the arrow, or null. Do not invent nodes
or arrows that are not drawn."""


def _text(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    return value


def to_extracted_diagram(payload: Mapping[str, object]) -> ExtractedDiagram:
    """The diagram a reply describes; raises ValueError when its shape is wrong."""
    raw_nodes, raw_edges = payload.get("nodes"), payload.get("edges", [])
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise ValueError("nodes and edges must be lists")
    shapes = {kind.value: kind for kind in ShapeKind}
    nodes: list[ExtractedNode] = []
    for item in raw_nodes:
        if not isinstance(item, dict):
            raise ValueError("a node must be an object")
        shape = shapes.get(str(item.get("shape", "unknown")).lower(), ShapeKind.UNKNOWN)
        label = item.get("label", "")
        nodes.append(
            ExtractedNode(
                _text(str(item.get("id")) if item.get("id") is not None else None, "id"),
                label if isinstance(label, str) else "",
                shape,
            )
        )
    edges: list[ExtractedEdge] = []
    for item in raw_edges:
        if not isinstance(item, dict):
            raise ValueError("an edge must be an object")
        label = item.get("label")
        edges.append(
            ExtractedEdge(
                _text(item.get("source"), "source"),
                _text(item.get("target"), "target"),
                label if isinstance(label, str) and label.strip() else None,
            )
        )
    return ExtractedDiagram(tuple(nodes), tuple(edges))


def _json_object(reply: str) -> Mapping[str, object]:
    start, end = reply.find("{"), reply.rfind("}")
    if start < 0 or end < start:
        raise ValueError("the reply holds no JSON object")
    found = json.loads(reply[start : end + 1])
    if not isinstance(found, dict):
        raise ValueError("the reply is not a JSON object")
    return found


class VisionDiagramReaderAdapter:
    """IVisionDiagramReader on a provider SDK, imported and built on the first read."""

    def __init__(
        self,
        provider: str | None,
        model: str,
        api_key: str | None,
        timeout_seconds: float = 45.0,
    ) -> None:
        self._provider = provider
        self._model = model
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._client: Any = None

    def provider_label(self) -> str:
        return f"{self._provider}:{self._model}" if self._provider else "none"

    def read(self, image: DiagramImage) -> ExtractedDiagram:
        client = self._connect()
        reply = self._ask(client, image)
        try:
            return to_extracted_diagram(_json_object(reply))
        except ValueError:  # includes a JSON decoding error
            return ExtractedDiagram(
                warnings=(
                    ImportWarning(
                        WarningCode.VISION_REPLY_INVALID,
                        None,
                        "The model's reply could not be read as a diagram; nothing was extracted.",
                    ),
                )
            )

    def _unavailable(self, message: str, reason: str) -> VisionUnavailable:
        return VisionUnavailable(message, reason, self._provider)

    def _connect(self) -> Any:
        if self._client is not None:
            return self._client
        if self._provider != SUPPORTED_PROVIDER:
            raise self._unavailable(
                "No vision provider is configured, so the image cannot be read.", "not_configured"
            )
        if not self._api_key:
            raise self._unavailable(
                f"No API key is set for the {self._provider} vision provider.", "missing_key"
            )
        try:
            import anthropic
        except ImportError as error:
            raise self._unavailable(
                "The anthropic package is not installed.", "missing_sdk"
            ) from error
        self._client = anthropic.Anthropic(api_key=self._api_key, timeout=self._timeout)
        return self._client

    def _ask(self, client: Any, image: DiagramImage) -> str:
        content = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": image.media_type,
                    "data": base64.b64encode(image.data).decode("ascii"),
                },
            },
            {"type": "text", "text": PROMPT},
        ]
        try:
            response = client.messages.create(
                model=self._model,
                max_tokens=MAX_TOKENS,
                messages=[{"role": "user", "content": content}],
            )
        except Exception as error:  # the SDK raises its own hierarchy; never echo the request
            raise self._unavailable(
                f"The {self._provider} request failed ({type(error).__name__}).", "request_failed"
            ) from None
        return "".join(
            block.text for block in response.content if getattr(block, "type", "") == "text"
        )
