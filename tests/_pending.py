"""Load a name the change under test adds, failing the test (not erroring) while it is missing.

New tests reach modules that do not exist before the implement task. A bare import would end
the test with a ModuleNotFoundError; this turns the missing behaviour into a plain test failure.
"""

import importlib
from typing import Any

import pytest


def pending(module: str, name: str) -> Any:
    """Return `module.name`, or fail the test saying that behaviour is not implemented yet."""
    try:
        return getattr(importlib.import_module(module), name)
    except (ModuleNotFoundError, AttributeError) as missing:
        pytest.fail(f"not implemented yet: {module}.{name} ({missing})", pytrace=False)
