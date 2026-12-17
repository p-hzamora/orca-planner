"""`WorkspaceReceiptsAdapter.remove(plan_id)`: drop a plan's coordinator receipt (I3).

The adapter is the one the composition root wires into `plan bind`; receipts are real files
under the project store on both backends. `remove` is synchronous, idempotent, answers whether
a receipt existed and raises `StoreError` when the file cannot be removed.
"""

import os
import stat
from pathlib import Path
from typing import Any

import pytest
from plan_cli_support import (
    bind_receipt,
    captured_handlers,
    make_plan,
    receipt_files,
)
from plan_cli_support import project as project  # noqa: F401  (fixture)

from orca_planner.bounded_context.planning.infrastructure.outbound.persistence.workspace_receipts_adapter import (
    WorkspaceReceiptsAdapter,
)
from orca_planner.exceptions.planning_errors import StoreError


@pytest.fixture
def receipts(
    capsys: pytest.CaptureFixture[str], project: Path, monkeypatch: pytest.MonkeyPatch
) -> WorkspaceReceiptsAdapter:
    """The receipts adapter of the composition root, with plans `e` and `f` bound."""
    built = captured_handlers(monkeypatch)
    for plan_id, workspace in (("e", "wt_e"), ("f", "wt_f")):
        make_plan(capsys, plan_id)
        bind_receipt(capsys, plan_id, workspace)
    adapter: Any = built[-1].bind_plan.receipts
    assert isinstance(adapter, WorkspaceReceiptsAdapter)
    return adapter


def test_remove_deletes_the_receipt_and_says_so(receipts: WorkspaceReceiptsAdapter) -> None:
    """Kind: new. I3. `True` when a receipt existed; the file is gone, the other plan's stays."""
    assert receipts.remove("e") is True  # type: ignore[attr-defined]
    assert receipt_files("e") == []
    assert len(receipt_files("f")) == 1
    assert receipts.find("e") is None
    assert receipts.find("f") is not None


def test_remove_is_idempotent(receipts: WorkspaceReceiptsAdapter) -> None:
    """Kind: new. I3. A second call, and a call for a plan never bound, answer `False`."""
    assert receipts.remove("e") is True  # type: ignore[attr-defined]
    assert receipts.remove("e") is False  # type: ignore[attr-defined]
    assert receipts.remove("never-bound") is False  # type: ignore[attr-defined]
    assert len(receipt_files("f")) == 1


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_remove_raises_a_store_error_when_the_file_cannot_go(
    receipts: WorkspaceReceiptsAdapter,
) -> None:
    """Kind: new. I3. An `OSError` while removing is a `StoreError`, and the receipt is kept."""
    [path] = receipt_files("e")
    folder = path.parent
    folder.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        with pytest.raises(StoreError):
            receipts.remove("e")  # type: ignore[attr-defined]
    finally:
        folder.chmod(stat.S_IRWXU)
    assert len(receipt_files("e")) == 1
