"""Identifier grammar and text checks shared by the plan, task and step entities."""

import re
from typing import Final

from orca_planner.exceptions.planning_errors import EmptyDocument

# Plan, task and plan-file task IDs name directories and branches, so they stay portable
# path segments. Lowercase only, so two IDs never collide on a case-insensitive filesystem.
ENTITY_ID: Final = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


def require_text(value: str, label: str) -> None:
    """Reject blank text.

    Args:
        value: The text to check.
        label: What the text is, for the error message.

    Raises:
        EmptyDocument: If `value` is empty or only whitespace.
    """
    if not value.strip():
        raise EmptyDocument(label)
