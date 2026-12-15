"""The model a worker or coordinator runs on, and the Orca agent derived from it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from orca_planner.exceptions.planning_errors import UnknownWorkerModel

MODEL_AGENTS: Final[tuple[tuple[str, str], ...]] = (
    ("claude-", "claude"),
    ("gpt-", "codex"),
    ("codex-", "codex"),
)
"""Model id prefix to Orca agent id. First match wins. The table is closed (D-01)."""


@dataclass(frozen=True, slots=True)
class WorkerModel:
    """The model a worker or coordinator runs on and the Orca agent derived from it.

    Equal by value. Build it with `parse`; the agent is never configured (R-01).
    Pure: no I/O, no framework.
    """

    id: str
    agent: str

    @classmethod
    def parse(cls, text: str) -> WorkerModel:
        """Read a model id.

        Args:
            text: A model id such as ``claude-sonnet-5-5``. Surrounding whitespace is stripped.
                Matching is case-sensitive (A-01).

        Returns:
            The model with its derived agent; `id` is the stripped text.

        Raises:
            UnknownWorkerModel: If the text is blank or starts with no prefix of `MODEL_AGENTS`.
                The error carries `tuple(prefix for prefix, _ in MODEL_AGENTS)`.
        """
        model_id = text.strip()
        for prefix, agent in MODEL_AGENTS:
            if model_id.startswith(prefix):
                return cls(id=model_id, agent=agent)
        raise UnknownWorkerModel(text, tuple(prefix for prefix, _ in MODEL_AGENTS))
