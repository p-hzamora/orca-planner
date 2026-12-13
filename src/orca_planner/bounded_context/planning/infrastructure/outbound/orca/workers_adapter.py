import asyncio
import json
import os
import sys
from typing import Any

from orca_planner.bounded_context.planning.application.dtos.brief_dto import BriefDto
from orca_planner.bounded_context.planning.application.dtos.task_dto import DispatchDto
from orca_planner.bounded_context.planning.application.ports.i_orca_workers import WorkerReceipt
from orca_planner.exceptions.planning_errors import OrcaUnavailable


def executable() -> str:
    if override := os.environ.get("ORCA_CLI_COMMAND"):
        return override
    if os.environ.get("ORCA_DEV_REPO_ROOT"):
        return "orca-dev"
    if sys.platform.startswith("linux") and not os.environ.get("ORCA_TERMINAL_HANDLE"):
        return "orca-ide"
    return "orca"


class OrcaWorkersAdapter:
    async def _call(self, *args: str, spec: str | None = None) -> dict[str, Any]:
        try:
            process = await asyncio.create_subprocess_exec(
                executable(),
                "orchestration",
                *args,
                # Pin every call to this machine's Orca, whatever ORCA_ENVIRONMENT selects, so
                # the Run, its Tasks and its workers are always looked up in the same place.
                "--environment",
                "local",
                "--json",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as error:
            raise OrcaUnavailable(f"Cannot launch Orca: {error}") from error
        try:
            stdout, stderr = await asyncio.wait_for(
                process.communicate(spec.encode() if spec is not None else None), timeout=180
            )
        except TimeoutError as error:
            process.kill()
            await process.wait()
            raise OrcaUnavailable(
                "Timed out waiting for Orca. Reconcile this assignment."
            ) from error
        try:
            body = json.loads(stdout)
            if process.returncode or not isinstance(body, dict) or not body.get("ok"):
                raise OrcaUnavailable(f"Orca {args[0]} failed: {str(body)[:1500]}")
            result = body["result"]
            if not isinstance(result, dict):
                raise TypeError
            return result
        except (ValueError, KeyError, TypeError) as error:
            raise OrcaUnavailable(
                f"Invalid Orca response to {args[0]}. {stderr.decode(errors='replace')[:400]}"
            ) from error

    async def start(self, dispatch: DispatchDto, brief: BriefDto) -> WorkerReceipt:
        spec = (
            "Execute this single orca-planner task in your assigned worktree. Follow the brief in "
            "its content field. "
            "For required GUI checks use Orca computer use. Report outputs keyed by declared "
            "output name (absolute paths or immutable references), and evidence keyed by each "
            "criterion and GUI check. Report back through worker_done. "
            "The coordinator records the result in orca-planner.\n"
            + brief.model_dump_json(indent=2)
        )
        args = [
            "worker-start",
            "--run",
            dispatch.run,
            "--spec-file",
            "-",
            "--task-title",
            dispatch.marker,
            "--worktree",
            "new-top-level",
            "--repo",
            dispatch.repo,
            "--name",
            dispatch.marker,
            "--agent",
            dispatch.agent,
        ]
        if dispatch.effort:
            args.extend(["--effort", dispatch.effort])
        if dispatch.base:
            args.extend(["--base-branch", dispatch.base])
        result = await self._call(*args, spec=spec)
        return self._receipt(result)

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
        result = await self._call("task-list", "--run", dispatch.run, "--full")
        tasks = [t["id"] for t in result.get("tasks", []) if t.get("task_title") == dispatch.marker]
        if len(tasks) != 1:
            raise OrcaUnavailable(
                f"Expected one task for {dispatch.marker}; found {len(tasks)}. Reconcile later."
            )
        matches: list[dict[str, Any]] = []
        args = ["worker-list", "--run", dispatch.run, "--limit", "100"]
        cursor = None
        while True:
            page = await self._call(*args, *(["--cursor", cursor] if cursor else []))
            matches.extend(w for w in page.get("workers", []) if w.get("taskId") == tasks[0])
            cursor = page.get("nextCursor")
            if not cursor:
                break
        if len(matches) != 1:
            raise OrcaUnavailable(f"Expected one worker for {tasks[0]}; found {len(matches)}.")
        return self._receipt(matches[0])
