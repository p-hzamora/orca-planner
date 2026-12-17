"""Starts one supervised Orca worker, and creates the Run it belongs to."""

from dataclasses import dataclass

from orca_planner.exceptions.orca_errors import OrcaCommandFailed
from orca_planner.shared.orca.placement import OrcaPlacement, placement_selector
from orca_planner.shared.orca.runner import call_orca


@dataclass(frozen=True, slots=True)
class WorkerStartSpec:
    run: str
    title: str
    placement: OrcaPlacement
    repo: str | None
    agent: str
    model: str | None = None
    effort: str | None = None
    base: str | None = None
    # Workspace name; the title is the fallback. The title stays the unique task key.
    name: str | None = None


@dataclass(frozen=True, slots=True)
class WorkerStartResult:
    task_id: str
    dispatch_id: str
    workspace: str


def worker_start_args(spec: WorkerStartSpec) -> list[str]:
    """The ``worker-start`` arguments for a spec; the prompt goes on stdin."""
    args = [
        "worker-start",
        "--run",
        spec.run,
        "--spec-file",
        "-",
        "--task-title",
        spec.title,
        "--worktree",
        placement_selector(spec.placement),
    ]
    if spec.placement.accepts_creation_flags and spec.repo is not None:
        args.extend(["--repo", spec.repo])
    if spec.placement.accepts_creation_flags:
        args.extend(["--name", spec.name or spec.title])
    args.extend(["--agent", spec.agent])
    if spec.model:
        args.extend(["--model", spec.model])
    if spec.effort:
        args.extend(["--effort", spec.effort])
    if spec.base and spec.placement.accepts_creation_flags:
        args.extend(["--base-branch", spec.base])
    return args


async def start_worker(spec: WorkerStartSpec, prompt: str) -> WorkerStartResult:
    """Start one worker with the prompt as its spec.

    Raises:
        OrcaCommandFailed: When Orca fails or its receipt is incomplete.
    """
    row = await call_orca("orchestration", *worker_start_args(spec), stdin=prompt)
    task_id, dispatch_id, workspace = (
        row.get(key) for key in ("taskId", "dispatchId", "workspace")
    )
    if not (
        isinstance(task_id, str)
        and task_id
        and isinstance(dispatch_id, str)
        and dispatch_id
        and isinstance(workspace, str)
        and workspace
    ):
        raise OrcaCommandFailed(
            "Incomplete Orca receipt. Reconcile the saved dispatch intent.", "no_result"
        )
    return WorkerStartResult(task_id=task_id, dispatch_id=dispatch_id, workspace=workspace)


async def create_run(objective: str) -> str:
    """Create an orchestration Run and return its id.

    Raises:
        OrcaCommandFailed: When Orca fails or names no Run id.
    """
    result = await call_orca("orchestration", "run-create", "--objective", objective)
    run = result.get("runId")
    if not isinstance(run, str) or not run:
        nested = result.get("run")
        run = nested.get("id") if isinstance(nested, dict) else result.get("id")
    if not isinstance(run, str) or not run:
        raise OrcaCommandFailed("Orca run-create named no Run id.", "no_result")
    return run
