import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from orca_planner.bounded_context.planning.application.handlers.commands.cover_case_handler import (
    CoverCaseHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.create_plan_handler import (
    CreatePlanHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.orca_dispatch_handler import (
    OrcaDispatchHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.specify_plan_handler import (
    SpecifyPlanHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.workflow_handler import (
    WorkflowHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.instructions_handler import (
    PlanInstructionsHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.parse_harness_handler import (
    ParseHarnessHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.show_plan_handler import (
    ShowPlanHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.task_brief_handler import (
    TaskBriefHandler,
)
from orca_planner.bounded_context.planning.infrastructure.inbound.harness_parser import (
    HarnessParser,
)
from orca_planner.bounded_context.planning.infrastructure.outbound.orca.workers_adapter import (
    OrcaWorkersAdapter,
)
from orca_planner.bounded_context.planning.infrastructure.outbound.persistence.file_adapter import (
    FilePlanningAdapter,
)
from orca_planner.bounded_context.planning.infrastructure.outbound.persistence.sqlite_adapter import (
    SQLitePlanningAdapter,
)
from orca_planner.interfaces.cli.errors import InvalidSettings


@dataclass(frozen=True)
class Handlers:
    create: CreatePlanHandler
    specify: SpecifyPlanHandler
    cover: CoverCaseHandler
    show: ShowPlanHandler
    brief: TaskBriefHandler
    workflow: WorkflowHandler
    dispatch: OrcaDispatchHandler
    harness: ParseHarnessHandler
    instructions: PlanInstructionsHandler


CONFIG = Path(".orca-planner/config.toml")
BACKENDS = ("file", "sqlite")
DEFAULT_STORES = {"file": ".orca-planner", "sqlite": ".orca-planner/plans.sqlite3"}


def _project_storage() -> dict[str, object]:
    """The [storage] table of the project config, or nothing when there is no config."""
    if not CONFIG.is_file():
        return {}
    try:
        config = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as error:
        raise InvalidSettings(f"Cannot read {CONFIG}: {error}") from error
    storage = config.get("storage", {})
    if not isinstance(storage, dict):
        raise InvalidSettings(f"[storage] in {CONFIG} must be a table.")
    return storage


def make_storage(backend: str, store: Path) -> FilePlanningAdapter | SQLitePlanningAdapter:
    if backend == "sqlite":
        return SQLitePlanningAdapter(store)
    return FilePlanningAdapter(store)


@dataclass(frozen=True)
class CliState:
    store: Path | None
    env_file: Path | None
    backend: str | None = None

    def build(self) -> Handlers:
        settings = {}
        if self.env_file is not None:
            try:
                with self.env_file.open(encoding="utf-8") as file:
                    settings = dotenv_values(stream=file, interpolate=False)
            except (OSError, UnicodeError) as error:
                raise InvalidSettings(f"Cannot read settings at {self.env_file}.") from error
        project = _project_storage()
        for key in ("backend", "path"):
            if key in project and not isinstance(project[key], str):
                raise InvalidSettings(f"[storage] {key} in {CONFIG} must be a string.")
        # Each setting resolves independently: option, environment, settings file, project
        # config, then the default.
        backend = str(
            self.backend
            or os.getenv("ORCA_PLANNER_BACKEND")
            or settings.get("ORCA_PLANNER_BACKEND")
            or project.get("backend")
            or "file"
        )
        if backend not in BACKENDS:
            raise InvalidSettings(f"Unknown storage backend {backend!r}; use one of {BACKENDS}.")
        # The project path describes the project backend's store (a directory for file, a
        # database for sqlite), so it applies only when that backend was chosen.
        project_path = project.get("path") if project.get("backend", "file") == backend else None
        path = self.store or Path(
            os.getenv("ORCA_PLANNER_STORE")
            or settings.get("ORCA_PLANNER_STORE")
            or str(project_path or DEFAULT_STORES[backend])
        )
        adapter = make_storage(backend, path)
        workflow = WorkflowHandler(adapter)
        return Handlers(
            CreatePlanHandler(adapter),
            SpecifyPlanHandler(adapter),
            CoverCaseHandler(adapter),
            ShowPlanHandler(adapter),
            TaskBriefHandler(adapter),
            workflow,
            OrcaDispatchHandler(workflow, adapter, OrcaWorkersAdapter()),
            ParseHarnessHandler(HarnessParser()),
            PlanInstructionsHandler(adapter),
        )
