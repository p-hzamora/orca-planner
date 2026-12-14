import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from dotenv import dotenv_values

from orca_planner.bounded_context.planning.application.dtos.orca_defaults_dto import (
    OrcaDefaultsDto,
)
from orca_planner.bounded_context.planning.application.handlers.commands.compile_program_handler import (
    CompileProgramHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.create_plan_handler import (
    CreatePlanHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.delete_plan_handler import (
    DeletePlanHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.keep_conclusion import (
    MemoryKeeper,
)
from orca_planner.bounded_context.planning.application.handlers.commands.orca_dispatch_handler import (
    OrcaDispatchHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.workflow_handler import (
    WorkflowHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.decision_brief_handler import (
    DecisionBriefHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.instructions_handler import (
    PlanInstructionsHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.list_plans_handler import (
    ListPlansHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.parse_harness_handler import (
    ParseHarnessHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.plan_events_handler import (
    PlanEventsHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.program_instructions_handler import (
    ProgramInstructionsHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.show_plan_handler import (
    ShowPlanHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.show_program_handler import (
    ShowProgramHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.task_brief_handler import (
    TaskBriefHandler,
)
from orca_planner.bounded_context.planning.infrastructure.inbound.harness_parser import (
    HarnessParser,
)
from orca_planner.bounded_context.planning.infrastructure.inbound.program_parser import (
    ProgramParser,
)
from orca_planner.bounded_context.planning.infrastructure.outbound.memory.memory_adapters import (
    CommandMemory,
    FileMemory,
    LocalArtifacts,
    NoMemory,
)
from orca_planner.bounded_context.planning.infrastructure.outbound.orca.workers_adapter import (
    OrcaWorkersAdapter,
)
from orca_planner.bounded_context.planning.infrastructure.outbound.persistence.evidence_archive import (
    EvidenceArchive,
)
from orca_planner.bounded_context.planning.infrastructure.outbound.persistence.file_adapter import (
    FilePlanningAdapter,
)
from orca_planner.bounded_context.planning.infrastructure.outbound.persistence.sqlite_adapter import (
    SQLitePlanningAdapter,
)
from orca_planner.bounded_context.planning.infrastructure.outbound.workflow.workflow_adapter import (
    InstalledCapabilitiesAdapter,
    WorkflowBriefRenderer,
    WorkflowCatalog,
)
from orca_planner.bounded_context.workflow.application.handlers.image_import_handlers import (
    ImageImportService,
)
from orca_planner.bounded_context.workflow.application.handlers.step_handlers import StepService
from orca_planner.bounded_context.workflow.application.handlers.workflow_handlers import (
    WorkflowService,
)
from orca_planner.bounded_context.workflow.application.ports.i_diagram_reader import (
    IDiagramTextReader,
    IImageRasterizer,
    ISvgDiagramReader,
    IVisionDiagramReader,
)
from orca_planner.bounded_context.workflow.infrastructure.outbound.mermaid_diagram_reader import (
    MermaidDiagramReaderAdapter,
)
from orca_planner.bounded_context.workflow.infrastructure.outbound.svg_diagram_reader import (
    SvgDiagramReaderAdapter,
)
from orca_planner.bounded_context.workflow.infrastructure.outbound.svg_rasterizer import (
    CairoSvgRasterizerAdapter,
)
from orca_planner.bounded_context.workflow.infrastructure.outbound.vision_diagram_reader import (
    VisionDiagramReaderAdapter,
)
from orca_planner.bounded_context.workflow.infrastructure.outbound.yaml_steps import (
    CommandCapabilityProbe,
    Layer,
    ProjectRegistry,
    RegisteringStore,
    WorkflowReferenceUsageAdapter,
    WorkflowStepUsage,
    WorkflowUsageAdapter,
    YamlStepCodec,
    step_store,
)
from orca_planner.bounded_context.workflow.infrastructure.outbound.yaml_workflows import (
    PinRegistry,
    RunRegistry,
    YamlBundleCodec,
    YamlWorkflowCodec,
    workflow_store,
)
from orca_planner.interfaces.cli.errors import InvalidSettings


@dataclass(frozen=True)
class Handlers:
    create: CreatePlanHandler
    show: ShowPlanHandler
    list_plans: ListPlansHandler
    brief: TaskBriefHandler
    decision_brief: DecisionBriefHandler
    workflow: WorkflowHandler
    dispatch: OrcaDispatchHandler
    harness: ParseHarnessHandler
    instructions: PlanInstructionsHandler
    events: PlanEventsHandler
    compile_program: CompileProgramHandler
    show_program: ShowProgramHandler
    program_instructions: ProgramInstructionsHandler
    delete_plan: DeletePlanHandler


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


def store_layers() -> list[Layer]:
    """Project first, then the user workflow store shared by every project. Nothing is built in:
    users add their own steps and workflows (examples/ shows how)."""
    user = Path(os.getenv("ORCA_PLANNER_HOME") or Path.home() / ".orca-planner")
    return [
        Layer("project", CONFIG.parent, writable=True),
        Layer("user", user, writable=True),
    ]


def build_workflows() -> WorkflowService:
    layers = store_layers()
    project, user = layers[0].root, layers[1].root
    return WorkflowService(
        store=RegisteringStore(workflow_store(layers), ProjectRegistry(user, project)),
        codec=YamlWorkflowCodec(),
        steps=build_steps(),
        usage=WorkflowUsageAdapter(
            PinRegistry(layers), WorkflowReferenceUsageAdapter(project, user)
        ),
        runs=RunRegistry(layers),
        bundles=YamlBundleCodec(),
    )


def build_steps() -> StepService:
    probe = _project_table("capabilities").get("probe")
    if probe is not None and not isinstance(probe, str):
        raise InvalidSettings(f"[capabilities] probe in {CONFIG} must be a command string.")
    layers = store_layers()
    return StepService(
        store=step_store(layers),
        codec=YamlStepCodec(),
        usage=WorkflowStepUsage(layers[0].root, layers[1].root),
        probe=CommandCapabilityProbe(probe),
    )


DEFAULT_VISION_MODEL: Final[str] = "claude-sonnet-5-5"
VISION_PROVIDERS: Final = ("anthropic",)


@dataclass(frozen=True)
class VisionSettings:
    """Which model reads pictures of diagrams. The key is never printed or stored."""

    provider: str | None = None
    model: str = DEFAULT_VISION_MODEL
    api_key: str | None = field(default=None, repr=False)


def build_vision_settings(env_file_values: Mapping[str, str | None]) -> VisionSettings:
    """Provider and model resolve from the environment, the settings file, the `[vision]` table
    of config.toml, then the default. The API key comes from the environment or settings file
    only."""
    table = _project_table("vision")
    for key, value in table.items():
        if key not in ("provider", "model") or not isinstance(value, str):
            raise InvalidSettings(
                f"[vision] in {CONFIG} takes only provider and model, as strings (got {key!r})."
            )

    def resolve(variable: str, key: str) -> str | None:
        value = os.getenv(variable) or env_file_values.get(variable) or table.get(key)
        return str(value) if value else None

    provider = resolve("ORCA_PLANNER_VISION_PROVIDER", "provider")
    if provider is not None and provider not in VISION_PROVIDERS:
        raise InvalidSettings(
            f"Unknown vision provider {provider!r}; use one of {list(VISION_PROVIDERS)}."
        )
    return VisionSettings(
        provider=provider,
        model=resolve("ORCA_PLANNER_VISION_MODEL", "model") or DEFAULT_VISION_MODEL,
        api_key=os.getenv("ANTHROPIC_API_KEY") or env_file_values.get("ANTHROPIC_API_KEY") or None,
    )


def build_svg_reader() -> ISvgDiagramReader:
    return SvgDiagramReaderAdapter()


def build_vision_reader(settings: VisionSettings) -> IVisionDiagramReader:
    """Always an adapter: with no provider it fails only when asked to read an image."""
    return VisionDiagramReaderAdapter(settings.provider, settings.model, settings.api_key)


def build_rasterizer() -> IImageRasterizer:
    return CairoSvgRasterizerAdapter()


def build_diagram_text_reader() -> IDiagramTextReader:
    return MermaidDiagramReaderAdapter()


def build_image_import(settings: VisionSettings) -> ImageImportService:
    workflows = build_workflows()
    return ImageImportService(
        steps=workflows.steps.store,
        workflows=workflows.store,
        svg_reader=build_svg_reader(),
        vision_reader=build_vision_reader(settings),
        rasterizer=build_rasterizer(),
        text_reader=build_diagram_text_reader(),
    )


MEMORY_ADAPTERS = ("file", "none", "command")


ORCA_KEYS = ("repo", "base", "agent", "effort")


def build_orca_defaults() -> OrcaDefaultsDto:
    """`[orca]` in config.toml: repo, base, agent and effort used when a dispatch names none."""
    table = _project_table("orca")
    for key, value in table.items():
        if key not in ORCA_KEYS:
            raise InvalidSettings(f"Unknown key {key!r} under [orca] in {CONFIG}; use {ORCA_KEYS}.")
        if not isinstance(value, str) or not value.strip():
            raise InvalidSettings(f"[orca] {key} in {CONFIG} must be a non-empty string.")
    return OrcaDefaultsDto.model_validate(table)


def build_memory() -> MemoryKeeper:
    """`[memory] adapter` is file (default), none or command; command takes `recall` and
    `remember` command lines."""
    table = _project_table("memory")
    for key, value in table.items():
        if not isinstance(value, str):
            raise InvalidSettings(f"[memory] {key} in {CONFIG} must be a string.")
    adapter = str(table.get("adapter", "file"))
    store: FileMemory | NoMemory | CommandMemory
    if adapter == "file":
        store = FileMemory(CONFIG.parent)
    elif adapter == "none":
        store = NoMemory()
    elif adapter == "command":
        recall, remember = table.get("recall"), table.get("remember")
        if not recall and not remember:
            raise InvalidSettings("[memory] adapter 'command' needs a recall or remember command.")
        store = CommandMemory(str(recall) if recall else None, str(remember) if remember else None)
    else:
        raise InvalidSettings(
            f"Unknown memory adapter {adapter!r}; use one of {list(MEMORY_ADAPTERS)}."
        )
    return MemoryKeeper(store, LocalArtifacts())


def make_storage(backend: str, store: Path) -> FilePlanningAdapter | SQLitePlanningAdapter:
    if backend == "sqlite":
        return SQLitePlanningAdapter(store)
    return FilePlanningAdapter(store)


@dataclass(frozen=True)
class CliState:
    store: Path | None
    env_file: Path | None
    backend: str | None = None

    def _env_values(self) -> Mapping[str, str | None]:
        if self.env_file is None:
            return {}
        try:
            with self.env_file.open(encoding="utf-8") as file:
                return dotenv_values(stream=file, interpolate=False)
        except (OSError, UnicodeError) as error:
            raise InvalidSettings(f"Cannot read settings at {self.env_file}.") from error

    def build_image_import(self) -> ImageImportService:
        """The image import service; builds no planning adapter and creates no plan store."""
        return build_image_import(build_vision_settings(self._env_values()))

    def build(self) -> Handlers:
        settings = self._env_values()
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
        workflows = build_workflows()
        catalog = WorkflowCatalog(workflows)
        installed = InstalledCapabilitiesAdapter(workflows.steps)
        memory = build_memory()
        archive = EvidenceArchive(path if backend == "file" else path.parent)
        workflow = WorkflowHandler(adapter, catalog, memory, archive, installed=installed)
        briefs = TaskBriefHandler(adapter, WorkflowBriefRenderer(), memory, programs=adapter)
        orca = build_orca_defaults()
        return Handlers(
            CreatePlanHandler(adapter, catalog),
            ShowPlanHandler(adapter),
            ListPlansHandler(adapter),
            briefs,
            DecisionBriefHandler(adapter, WorkflowBriefRenderer()),
            workflow,
            OrcaDispatchHandler(workflow, adapter, OrcaWorkersAdapter(), briefs, orca),
            ParseHarnessHandler(HarnessParser()),
            PlanInstructionsHandler(adapter, installed, orca),
            PlanEventsHandler(adapter),
            CompileProgramHandler(adapter, catalog, ProgramParser()),
            ShowProgramHandler(adapter),
            ProgramInstructionsHandler(adapter, installed, orca),
            DeletePlanHandler(adapter, catalog, archive),
        )
