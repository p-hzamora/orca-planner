import os
import tomllib
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from dotenv import dotenv_values

from orca_planner.bounded_context.library.application.handlers.step_handlers import StepLibrary
from orca_planner.bounded_context.library.application.handlers.workflow_handlers import (
    WorkflowLibrary,
)
from orca_planner.bounded_context.library.infrastructure.outbound.yaml_steps import (
    CommandCapabilityProbe,
    Layer,
    WorkflowStepUsage,
    YamlStepCodec,
    step_store,
)
from orca_planner.bounded_context.library.infrastructure.outbound.yaml_workflows import (
    PinRegistry,
    RunRegistry,
    YamlBundleCodec,
    YamlWorkflowCodec,
    workflow_store,
)
from orca_planner.bounded_context.planning.application.handlers.commands.create_plan_handler import (
    CreatePlanHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.orca_dispatch_handler import (
    OrcaDispatchHandler,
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
from orca_planner.bounded_context.planning.infrastructure.outbound.library.library_adapter import (
    LibraryBriefRenderer,
    LibraryCatalog,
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
    show: ShowPlanHandler
    brief: TaskBriefHandler
    workflow: WorkflowHandler
    dispatch: OrcaDispatchHandler
    harness: ParseHarnessHandler
    instructions: PlanInstructionsHandler


CONFIG = Path(".orca-planner/config.toml")
BACKENDS = ("file", "sqlite")
DEFAULT_STORES = {"file": ".orca-planner", "sqlite": ".orca-planner/plans.sqlite3"}


def _project_table(name: str) -> dict[str, object]:
    """One table of the project config, or nothing when there is no config."""
    if not CONFIG.is_file():
        return {}
    try:
        config = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as error:
        raise InvalidSettings(f"Cannot read {CONFIG}: {error}") from error
    table = config.get(name, {})
    if not isinstance(table, dict):
        raise InvalidSettings(f"[{name}] in {CONFIG} must be a table.")
    return table


def _project_storage() -> dict[str, object]:
    return _project_table("storage")


def library_layers() -> list[Layer]:
    """Project first, then the user library, then the steps shipped with the package."""
    user = Path(os.getenv("ORCA_PLANNER_HOME") or Path.home() / ".orca-planner")
    builtin = Path(str(files("orca_planner").joinpath("library")))
    return [
        Layer("project", CONFIG.parent, writable=True),
        Layer("user", user, writable=True),
        Layer("builtin", builtin, writable=False),
    ]


def build_workflows() -> WorkflowLibrary:
    layers = library_layers()
    return WorkflowLibrary(
        store=workflow_store(layers),
        codec=YamlWorkflowCodec(),
        steps=build_library(),
        usage=PinRegistry(CONFIG.parent),
        runs=RunRegistry(CONFIG.parent),
        bundles=YamlBundleCodec(),
    )


def build_library() -> StepLibrary:
    probe = _project_table("capabilities").get("probe")
    if probe is not None and not isinstance(probe, str):
        raise InvalidSettings(f"[capabilities] probe in {CONFIG} must be a command string.")
    layers = library_layers()
    return StepLibrary(
        store=step_store(layers),
        codec=YamlStepCodec(),
        usage=WorkflowStepUsage([layer.root for layer in layers]),
        probe=CommandCapabilityProbe(probe),
    )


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
        catalog = LibraryCatalog(build_workflows())
        workflow = WorkflowHandler(adapter, catalog)
        briefs = TaskBriefHandler(adapter, LibraryBriefRenderer())
        return Handlers(
            CreatePlanHandler(adapter, catalog),
            ShowPlanHandler(adapter),
            briefs,
            workflow,
            OrcaDispatchHandler(workflow, adapter, OrcaWorkersAdapter(), briefs),
            ParseHarnessHandler(HarnessParser()),
            PlanInstructionsHandler(adapter),
        )
