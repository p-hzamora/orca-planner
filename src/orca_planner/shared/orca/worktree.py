"""Removes an Orca worktree."""

from orca_planner.shared.orca.runner import call_orca


async def remove_worktree(worktree: str) -> None:
    """Remove a worktree, discarding whatever it holds.

    Args:
        worktree: A selector, or the bare ``<repo-id>::<path>`` id a worker start reports.

    Raises:
        OrcaCommandFailed: When Orca fails.
    """
    selector = f"id:{worktree}" if "::" in worktree and not worktree.startswith("id:") else worktree
    await call_orca("worktree", "rm", "--worktree", selector, "--force")
