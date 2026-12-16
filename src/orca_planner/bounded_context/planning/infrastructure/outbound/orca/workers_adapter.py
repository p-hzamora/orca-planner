"""Orca adapter: the only module that knows Orca argv, for workers and plan workspaces."""

from typing import Any

from orca_planner.bounded_context.planning.application.dtos.brief_dto import BriefDto
from orca_planner.bounded_context.planning.application.dtos.step_dto import DispatchDto
from orca_planner.bounded_context.planning.application.ports.i_orca_workers import (
    OpenedWorkspace,
    WorkerReceipt,
    WorkspaceRequest,
)
from orca_planner.bounded_context.planning.domain.entities.worker_placement import (
    WorkerPlacement,
)
from orca_planner.exceptions.orca_errors import OrcaCommandFailed
from orca_planner.exceptions.planning_errors import MissingOrcaRepo, OrcaUnavailable
from orca_planner.shared.orca.placement import OrcaPlacement
from orca_planner.shared.orca.runner import OrcaArea, OrcaReply, executable, run_orca
from orca_planner.shared.orca.worker_start import WorkerStartSpec, worker_start_args

__all__ = ["OrcaReply", "OrcaWorkersAdapter", "executable"]


def to_orca_placement(placement: WorkerPlacement) -> OrcaPlacement:
    """The shared kernel's placement for a planning worker placement."""
    return OrcaPlacement(placement.value)


def _unavailable(error: OrcaCommandFailed) -> OrcaUnavailable:
    """The planning error for a failed Orca command; a timeout asks to reconcile."""
    suffix = " Reconcile this assignment." if error.reason == "timeout" else ""
    return OrcaUnavailable(error.message + suffix)


class OrcaWorkersAdapter:
    async def _run(self, area: OrcaArea, *args: str, stdin: str | None = None) -> OrcaReply:
        """Run one Orca command and return its reply, even when Orca reports a failure.

        Raises:
            OrcaUnavailable: If Orca cannot be launched, times out or prints no JSON object.
        """
        try:
            return await run_orca(area, *args, stdin=stdin)
        except OrcaCommandFailed as error:
            raise _unavailable(error) from error

    async def _call(self, area: OrcaArea, *args: str, stdin: str | None = None) -> dict[str, Any]:
        """Run one Orca command and return its result.

        Raises:
            OrcaUnavailable: On any failure, including a reply that is not ok.
        """
        reply = await self._run(area, *args, stdin=stdin)
        if not reply.ok:
            raise OrcaUnavailable(f"Orca {args[0]} failed: {str(reply.body)[:1500]}")
        result = reply.body.get("result") if reply.body is not None else None
        if not isinstance(result, dict):
            raise OrcaUnavailable(f"Invalid Orca response to {args[0]}: no result object.")
        return result

    async def start(self, dispatch: DispatchDto, brief: BriefDto) -> WorkerReceipt:
        spec = (
            "Execute this single orca-planner step in your assigned worktree. Follow the brief in "
            "its content field. "
            "For required GUI checks use Orca computer use. Report outputs keyed by declared "
            "output name (absolute paths or immutable references), and evidence keyed by each "
            "criterion and GUI check. Report back through worker_done. "
            "The coordinator records the result in orca-planner.\n"
            + brief.model_dump_json(indent=2)
        )
        placement = dispatch.placement
        if placement.needs_repo and dispatch.repo is None:
            raise MissingOrcaRepo(dispatch.marker)
        start_spec = WorkerStartSpec(
            run=dispatch.run,
            title=dispatch.marker,
            name=dispatch.name,
            placement=to_orca_placement(placement),
            repo=dispatch.repo,
            agent=dispatch.agent,
            model=dispatch.model,
            effort=dispatch.effort,
            base=dispatch.base,
        )
        result = await self._call("orchestration", *worker_start_args(start_spec), stdin=spec)
        return self._receipt(result)

    async def open_workspace(self, request: WorkspaceRequest) -> OpenedWorkspace:
        """Open the workspace named in the request, idempotent by name.

        A read-only lookup by name runs first; the worktree is created, and the agent launched,
        only when Orca answers that the name is not found. A failed create is followed by one
        more lookup, so a create that landed while its reply was lost is adopted, not repeated.

        Raises:
            OrcaUnavailable: On any Orca failure.
        """
        existing = await self._find_workspace(request.name)
        if existing is not None:
            return existing
        args = ["create", "--name", request.name, "--repo", request.repo]
        if request.base:
            args.extend(["--base-branch", request.base])
        args.extend(["--agent", request.agent])
        args.extend(["--model", request.model])
        if request.effort:
            args.extend(["--effort", request.effort])
        args.extend(["--prompt", request.prompt, "--no-parent"])
        try:
            result = await self._call("worktree", *args)
        except OrcaUnavailable:
            landed = await self._find_workspace(request.name)
            if landed is None:
                raise
            return landed
        worktree = _nested(result, "worktree", "id")
        if not isinstance(worktree, str) or not worktree:
            raise OrcaUnavailable("Incomplete Orca workspace receipt")
        terminal = _nested(result, "terminal", "handle")
        return OpenedWorkspace(
            worktree=worktree,
            terminal=terminal if isinstance(terminal, str) else None,
            reused=False,
        )

    async def _find_workspace(self, name: str) -> OpenedWorkspace | None:
        """Look a worktree up by name: the opened workspace, or None when Orca has none.

        Raises:
            OrcaUnavailable: On any answer other than found or not found.
        """
        reply = await self._run("worktree", "show", "--worktree", f"name:{name}")
        if reply.ok:
            worktree = _nested(reply.body, "result", "worktree", "id")
            if not isinstance(worktree, str) or not worktree:
                raise OrcaUnavailable(f"Invalid Orca response to show for worktree {name!r}.")
            return OpenedWorkspace(worktree=worktree, terminal=None, reused=True)
        if _is_not_found(reply):
            return None
        raise OrcaUnavailable(f"Orca show failed: {str(reply.body)[:1500]}")

    @staticmethod
    def _receipt(row: dict[str, Any]) -> WorkerReceipt:
        if not all(
            isinstance(row.get(k), str) and row[k] for k in ("taskId", "dispatchId", "workspace")
        ):
            raise OrcaUnavailable("Incomplete Orca receipt. Reconcile the saved dispatch intent.")
        return WorkerReceipt(
            remote_task=row["taskId"], dispatch_id=row["dispatchId"], workspace=row["workspace"]
        )

    async def locate(self, dispatch: DispatchDto) -> WorkerReceipt:
        result = await self._call("orchestration", "task-list", "--run", dispatch.run, "--full")
        tasks = [
            t.get("id")
            for t in result.get("tasks", [])
            if isinstance(t, dict) and t.get("task_title") == dispatch.marker
        ]
        if len(tasks) != 1:
            raise OrcaUnavailable(
                f"Expected one task for {dispatch.marker}; found {len(tasks)}. Reconcile later."
            )
        matches: list[dict[str, Any]] = []
        args = ["worker-list", "--run", dispatch.run, "--limit", "100"]
        cursor = None
        while True:
            page = await self._call(
                "orchestration", *args, *(["--cursor", cursor] if cursor else [])
            )
            matches.extend(
                w
                for w in page.get("workers", [])
                if isinstance(w, dict) and w.get("taskId") == tasks[0]
            )
            cursor = page.get("nextCursor")
            if not cursor:
                break
        if len(matches) != 1:
            raise OrcaUnavailable(f"Expected one worker for {tasks[0]}; found {len(matches)}.")
        return self._receipt(matches[0])


def _nested(value: object, *keys: str) -> object:
    """Walk nested JSON objects by key; None as soon as a level is not an object or lacks it."""
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _is_not_found(reply: OrcaReply) -> bool:
    """Whether Orca answered that the looked-up name does not exist."""
    if reply.returncode == 0 or reply.body is None or reply.body.get("ok") is not False:
        return False
    code = _nested(reply.body, "error", "code")
    return isinstance(code, str) and "not_found" in code.lower()
