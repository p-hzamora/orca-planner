"""The receipt of a coordinator workspace, as `orca start` prints it."""

from typing import Literal

from orca_planner.interfaces.cli.responses import Response


class WorkspaceReceiptResponse(Response):
    """Same fields and order as the stored receipt."""

    kind: Literal["plan", "program"]
    subject: str
    name: str
    worktree: str
    terminal: str | None = None
    store: str
    project: str
    backend: Literal["file", "sqlite"]
    agent: str | None = None
    effort: str | None = None
    model: str | None = None
    repo: str | None = None
    launched: bool
    template: str
    created_at: str


def workspace_text(receipt: WorkspaceReceiptResponse) -> str:
    """Text form of a workspace receipt."""
    agent = receipt.agent or "-"
    if receipt.effort:
        agent += f" effort {receipt.effort}"
    if receipt.model:
        agent += f" model {receipt.model}"
    lines = [
        f"Coordinator workspace {receipt.name} ({receipt.kind} {receipt.subject})",
        f"  worktree: {receipt.worktree}",
        f"  terminal: {receipt.terminal or '-'}",
        f"  agent: {agent}",
        f"  launched: {'yes' if receipt.launched else 'no'}",
    ]
    if receipt.template == "bound":
        lines.append("  bound to a workspace Orca already opened; orca-planner launched nothing")
    elif not receipt.launched:
        lines.append("  no agent was launched by orca-planner; inspect the workspace")
    lines += [
        f"  store: {receipt.store}",
        f"  project: {receipt.project}",
        f"  template: {receipt.template}",
        f"  started: {receipt.created_at}",
    ]
    return "\n".join(lines)
