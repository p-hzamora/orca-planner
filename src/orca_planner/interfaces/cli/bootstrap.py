import os
import shutil
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from dotenv import dotenv_values

from orca_planner.bounded_context.planning.application.dtos.orca_defaults_dto import (
    OrcaDefaultsDto,
)
from orca_planner.bounded_context.planning.application.dtos.workspace_receipt_dto import Backend
from orca_planner.bounded_context.planning.application.handlers.commands.bind_plan_handler import (
    BindPlanHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.compile_plan_handler import (
    CompilePlanHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.create_plan_handler import (
    CreatePlanHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.create_plan_with_task_handler import (
    CreatePlanWithTaskHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.create_task_handler import (
    CreateTaskHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.delete_plan_handler import (
    DeletePlanHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.delete_task_handler import (
    DeleteTaskHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.edit_task_handler import (
    EditTaskHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.keep_conclusion import (
    MemoryKeeper,
)
from orca_planner.bounded_context.planning.application.handlers.commands.orca_dispatch_handler import (
    OrcaDispatchHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.orca_start_handler import (
    OrcaStartHandler,
)
from orca_planner.bounded_context.planning.application.handlers.commands.workflow_handler import (
    WorkflowHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.decision_brief_handler import (
    DecisionBriefHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.list_plans_handler import (
    ListPlansHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.list_tasks_handler import (
    ListTasksHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.parse_harness_handler import (
    ParseHarnessHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.plan_instructions_handler import (
    PlanInstructionsHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.show_plan_handler import (
    ShowPlanHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.show_task_handler import (
    ShowTaskHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.step_brief_handler import (
    StepBriefHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.task_events_handler import (
    TaskEventsHandler,
)
from orca_planner.bounded_context.planning.application.projections.plan_diagram import (
    PlanDiagramGenerator,
)
from orca_planner.bounded_context.planning.domain.entities.worker_model import WorkerModel
from orca_planner.bounded_context.planning.domain.entities.worker_placement import (
    WorkerPlacement,
)
from orca_planner.bounded_context.planning.infrastructure.inbound.harness_parser import (
    HarnessParser,
)
from orca_planner.bounded_context.planning.infrastructure.inbound.plan_parser import (
    PlanParserAdapter,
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
from orca_planner.bounded_context.planning.infrastructure.outbound.persistence.workspace_receipts_adapter import (
    WorkspaceReceiptsAdapter,
)
from orca_planner.bounded_context.planning.infrastructure.outbound.workflow.workflow_adapter import (
    InstalledCapabilitiesAdapter,
    WorkflowBriefRenderer,
    WorkflowCatalog,
)
from orca_planner.bounded_context.workflow.application.handlers.image_import_handlers import (
    ImageImportService,
)
from orca_planner.bounded_context.workflow.application.handlers.image_read_handlers import (
    ImageReadService,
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
from orca_planner.bounded_context.workflow.application.ports.i_reader_workers import (
    IReaderWorkers,
    ReaderConfig,
)
from orca_planner.bounded_context.workflow.domain.services.reader_selection import (
    ReaderSelection,
)
from orca_planner.bounded_context.workflow.domain.value_objects.reader_kind import (
    ReaderKind,
    ReaderSetting,
)
from orca_planner.bounded_context.workflow.domain.value_objects.reader_placement import (
    ReaderPlacement,
)
from orca_planner.bounded_context.workflow.infrastructure.outbound.mermaid_diagram_reader import (
    MermaidDiagramReaderAdapter,
)
from orca_planner.bounded_context.workflow.infrastructure.outbound.orca_reader_worker import (
    OrcaReaderWorkerAdapter,
)
from orca_planner.bounded_context.workflow.infrastructure.outbound.svg_diagram_reader import (
    SvgDiagramReaderAdapter,
)
from orca_planner.bounded_context.workflow.infrastructure.outbound.svg_rasterizer import (
    CairoSvgRasterizerAdapter,
)
from orca_planner.bounded_context.workflow.infrastructure.outbound.unavailable_vision_reader import (
    UnavailableVisionReaderAdapter,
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
from orca_planner.exceptions.planning_errors import InvalidPlacement, UnknownWorkerModel
from orca_planner.interfaces.cli.errors import InvalidSettings, InvalidUsage
from orca_planner.shared.orca.runner import executable


@dataclass(frozen=True)
class Handlers:
    create_plan_with_task: CreatePlanWithTaskHandler
    show_task: ShowTaskHandler
    list_tasks: ListTasksHandler
    step_brief: StepBriefHandler
    decision_brief: DecisionBriefHandler
    workflow: WorkflowHandler
    dispatch: OrcaDispatchHandler
    harness: ParseHarnessHandler
    task_events: TaskEventsHandler
    compile_plan: CompilePlanHandler
    show_plan: ShowPlanHandler
    plan_instructions: PlanInstructionsHandler
    delete_task: DeleteTaskHandler
    start: OrcaStartHandler
    create_plan: CreatePlanHandler
    create_task: CreateTaskHandler
    bind_plan: BindPlanHandler
    list_plans: ListPlansHandler
    delete_plan: DeletePlanHandler
    edit_task: EditTaskHandler


CONFIG = Path(".orca-planner/config.toml")
BACKENDS = ("file", "sqlite")
DEFAULT_STORES = {"file": ".orca-planner", "sqlite": ".orca-planner/plans.sqlite3"}


def config_path(project: Path | None) -> Path:
    """The project config: relative to the current directory unless a project root is given."""
    return CONFIG if project is None else project / CONFIG


def _project_table(name: str, *, project: Path | None = None) -> dict[str, object]:
    """One table of the project config, or nothing when there is no config."""
    config_file = config_path(project)
    if not config_file.is_file():
        return {}
    try:
        config = tomllib.loads(config_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as error:
        raise InvalidSettings(f"Cannot read {config_file}: {error}") from error
    table = config.get(name, {})
    if not isinstance(table, dict):
        raise InvalidSettings(f"[{name}] in {config_file} must be a table.")
    return table


def _project_storage(*, project: Path | None = None) -> dict[str, object]:
    return _project_table("storage", project=project)


def store_layers(*, project: Path | None = None) -> list[Layer]:
    """Project first, then the user workflow store shared by every project. Nothing is built in:
    users add their own steps and workflows (examples/ shows how)."""
    user = Path(os.getenv("ORCA_PLANNER_HOME") or Path.home() / ".orca-planner")
    return [
        Layer("project", config_path(project).parent, writable=True),
        Layer("user", user, writable=True),
    ]


def build_workflows(*, project: Path | None = None) -> WorkflowService:
    layers = store_layers(project=project)
    project_root, user = layers[0].root, layers[1].root
    return WorkflowService(
        store=RegisteringStore(workflow_store(layers), ProjectRegistry(user, project_root)),
        codec=YamlWorkflowCodec(),
        steps=build_steps(project=project),
        usage=WorkflowUsageAdapter(
            PinRegistry(layers), WorkflowReferenceUsageAdapter(project_root, user)
        ),
        runs=RunRegistry(layers),
        bundles=YamlBundleCodec(),
    )


def build_steps(*, project: Path | None = None) -> StepService:
    probe = _project_table("capabilities", project=project).get("probe")
    if probe is not None and not isinstance(probe, str):
        raise InvalidSettings(
            f"[capabilities] probe in {config_path(project)} must be a command string."
        )
    layers = store_layers(project=project)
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
    reader: ReaderSetting | None = None


def build_vision_settings(
    env_file_values: Mapping[str, str | None], *, project: Path | None = None
) -> VisionSettings:
    """Provider and model resolve from the environment, the settings file, the `[vision]` table
    of config.toml, then the default. The API key comes from the environment or settings file
    only."""
    table = _project_table("vision", project=project)
    for key, value in table.items():
        if key not in ("provider", "model", "reader") or not isinstance(value, str):
            raise InvalidSettings(
                f"[vision] in {config_path(project)} takes only provider, model and reader, "
                f"as strings (got {key!r})."
            )
    reader_text = table.get("reader")
    reader: ReaderSetting | None = None
    if reader_text is not None:
        try:
            reader = ReaderSetting(str(reader_text))
        except ValueError as error:
            raise InvalidSettings(
                f"[vision] reader in {config_path(project)} must be one of "
                f"{[setting.value for setting in ReaderSetting]} (got {reader_text!r})."
            ) from error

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
        reader=reader,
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


DEFAULT_READER_MODEL: Final[str] = "claude-sonnet-5-5"
ORCA_ENVIRONMENT_MARKERS: Final = ("ORCA_TERMINAL_HANDLE", "ORCA_DEV_REPO_ROOT", "ORCA_CLI_COMMAND")


@dataclass(frozen=True)
class ReaderOptions:
    """The reader flags of one `import` invocation, as typed."""

    model: str | None = None
    placement: str | None = None
    force_worker: bool = False


@dataclass(frozen=True)
class OrcaFacts:
    """What this process can tell about Orca."""

    executable_found: bool
    in_orca: bool

    @property
    def available(self) -> bool:
        """Whether an Orca worker can be started from here."""
        return self.executable_found and self.in_orca


def detect_orca(env: Mapping[str, str]) -> OrcaFacts:
    """Look for the Orca command and for signs that this process runs inside Orca."""
    return OrcaFacts(
        executable_found=shutil.which(executable()) is not None,
        in_orca=any(env.get(name) for name in ORCA_ENVIRONMENT_MARKERS),
    )


def resolve_reader_model(flag: str | None, defaults: OrcaDefaultsDto) -> WorkerModel:
    """The reader's model: the flag, then `[orca] model`, then the default.

    Raises:
        InvalidUsage: When the flag is not a known model id.
    """
    if flag is not None:
        try:
            return WorkerModel.parse(flag)
        except UnknownWorkerModel as error:
            raise InvalidUsage(
                f"--model {flag!r} is not a known model id.",
                {"domain_code": error.error_code},
                next_steps=error.next_steps,
            ) from error
    return WorkerModel.parse(defaults.model or DEFAULT_READER_MODEL)


def resolve_reader_placement(flag: str | None, *, project: Path | None = None) -> ReaderPlacement:
    """The reader's placement: the flag, then an explicit `[orca] placement`, then current.

    Raises:
        InvalidUsage: When the flag names no placement.
    """
    text = flag if flag is not None else _project_table("orca", project=project).get("placement")
    if text is None:
        return ReaderPlacement.CURRENT
    try:
        return ReaderPlacement(str(text))
    except ValueError as error:
        raise InvalidUsage(
            f"--placement must be one of child, current, top-level (got {text!r})."
        ) from error


def resolve_reader_config(options: ReaderOptions, *, project: Path | None = None) -> ReaderConfig:
    """Model, derived agent, placement and repo of the worker that reads an image.

    Raises:
        InvalidUsage: On an unknown model or placement, or top-level with no `[orca] repo`.
    """
    defaults = build_orca_defaults(project=project)
    model = resolve_reader_model(options.model, defaults)
    placement = resolve_reader_placement(options.placement, project=project)
    if placement.needs_repo and not defaults.repo:
        raise InvalidUsage(
            "--placement top-level needs repo under [orca] in .orca-planner/config.toml.",
            next_steps=(
                "Set repo under [orca] in .orca-planner/config.toml, or use --placement current "
                "or child.",
            ),
        )
    return ReaderConfig(model=model.id, agent=model.agent, placement=placement, repo=defaults.repo)


def build_reader_workers() -> IReaderWorkers:
    return OrcaReaderWorkerAdapter()


def build_image_import(
    settings: VisionSettings,
    options: ReaderOptions | None = None,
    *,
    project: Path | None = None,
) -> ImageImportService:
    options = options or ReaderOptions()
    workflows = build_workflows(project=project)
    kind = (
        ReaderKind.WORKER
        if options.force_worker
        else ReaderSelection.choose(
            orca_available=detect_orca(os.environ).available,
            reader_setting=settings.reader,
            key_present=settings.api_key is not None,
        )
    )
    reads: ImageReadService | None = None
    vision_reader: IVisionDiagramReader
    match kind:
        case ReaderKind.WORKER:
            reads = ImageReadService(
                build_reader_workers(), lambda: resolve_reader_config(options, project=project)
            )
            vision_reader = UnavailableVisionReaderAdapter()
        case ReaderKind.API:
            vision_reader = build_vision_reader(settings)
        case ReaderKind.NONE:
            vision_reader = UnavailableVisionReaderAdapter()
    return ImageImportService(
        steps=workflows.steps.store,
        workflows=workflows.store,
        svg_reader=build_svg_reader(),
        vision_reader=vision_reader,
        rasterizer=build_rasterizer(),
        text_reader=build_diagram_text_reader(),
        reads=reads,
    )


MEMORY_ADAPTERS = ("file", "none", "command")


ORCA_KEYS = (
    "repo",
    "base",
    "model",
    "effort",
    "placement",
    "coordinator_model",
    "coordinator_effort",
)


def build_orca_defaults(*, project: Path | None = None) -> OrcaDefaultsDto:
    """`[orca]` in config.toml: repo, base, model, effort and placement used when a dispatch
    names none, and the coordinator_* keys that `orca start` prefers.

    Raises:
        InvalidSettings: On a legacy `agent` or `coordinator_agent` key (checked first, whatever
            the value), an unknown key, a non-string or blank value, a bad placement, or a model
            id that is not known.
    """
    config_file = config_path(project)
    table = _project_table("orca", project=project)
    if "agent" in table:
        raise InvalidSettings(
            f"[orca] agent in {config_file} was replaced by model: orca-planner now takes a "
            "model id and derives the agent.",
            next_steps=(
                f"Rename agent to model under [orca] in {config_file} and give a model id, "
                'such as model = "claude-sonnet-5-5".',
            ),
        )
    if "coordinator_agent" in table:
        raise InvalidSettings(
            f"[orca] coordinator_agent in {config_file} was removed: the coordinator's agent "
            "is derived from coordinator_model.",
            next_steps=(
                f"Replace coordinator_agent with coordinator_model under [orca] in "
                f'{config_file}, such as coordinator_model = "claude-opus-5-5" '
                "(or remove it to use model).",
            ),
        )
    for key, value in table.items():
        if key not in ORCA_KEYS:
            raise InvalidSettings(
                f"Unknown key {key!r} under [orca] in {config_file}; use {ORCA_KEYS}."
            )
        if not isinstance(value, str) or not value.strip():
            raise InvalidSettings(f"[orca] {key} in {config_file} must be a non-empty string.")
        if key == "placement":
            try:
                WorkerPlacement.parse(value)
            except InvalidPlacement as error:
                raise InvalidSettings(
                    f"[orca] placement in {config_file} must be one of child, current, "
                    f"top-level (got {value!r}).",
                    {"domain_code": error.error_code},
                ) from error
    for key in ("model", "coordinator_model"):
        if key in table:
            try:
                WorkerModel.parse(str(table[key]))
            except UnknownWorkerModel as error:
                raise InvalidSettings(
                    f"[orca] {key} in {config_file} is not a known model id (got {table[key]!r}).",
                    {"domain_code": error.error_code},
                    next_steps=error.next_steps,
                ) from error
    return OrcaDefaultsDto.model_validate(table)


def build_memory(*, project: Path | None = None) -> MemoryKeeper:
    """`[memory] adapter` is file (default), none or command; command takes `recall` and
    `remember` command lines."""
    table = _project_table("memory", project=project)
    for key, value in table.items():
        if not isinstance(value, str):
            raise InvalidSettings(f"[memory] {key} in {config_path(project)} must be a string.")
    adapter = str(table.get("adapter", "file"))
    store: FileMemory | NoMemory | CommandMemory
    if adapter == "file":
        store = FileMemory(config_path(project).parent)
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
class Location:
    """Where this invocation's plans live: absolute store and project root."""

    backend: Backend
    store: Path
    project: Path


@dataclass(frozen=True)
class CliState:
    store: Path | None
    env_file: Path | None
    backend: str | None = None
    project: Path | None = None

    def _env_values(self) -> Mapping[str, str | None]:
        if self.env_file is None:
            return {}
        try:
            with self.env_file.open(encoding="utf-8") as file:
                return dotenv_values(stream=file, interpolate=False)
        except (OSError, UnicodeError) as error:
            raise InvalidSettings(f"Cannot read settings at {self.env_file}.") from error

    def _resolve_store(self, settings: Mapping[str, str | None]) -> tuple[Backend, Path]:
        project = _project_storage(project=self.project)
        for key in ("backend", "path"):
            if key in project and not isinstance(project[key], str):
                raise InvalidSettings(
                    f"[storage] {key} in {config_path(self.project)} must be a string."
                )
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
        return ("sqlite" if backend == "sqlite" else "file"), path

    def location(self) -> Location:
        """The backend, absolute store and absolute project root, resolved like `build()`."""
        backend, path = self._resolve_store(self._env_values())
        return Location(
            backend=backend,
            store=path.resolve(),
            project=(self.project or Path.cwd()).resolve(),
        )

    def build_image_import(self, options: ReaderOptions | None = None) -> ImageImportService:
        """The image import service; builds no planning adapter and creates no plan store."""
        return build_image_import(
            build_vision_settings(self._env_values(), project=self.project),
            options,
            project=self.project,
        )

    def build(self) -> Handlers:
        backend, path = self._resolve_store(self._env_values())
        project = self.project
        adapter = make_storage(backend, path)
        workflows = build_workflows(project=project)
        catalog = WorkflowCatalog(workflows)
        installed = InstalledCapabilitiesAdapter(workflows.steps)
        memory = build_memory(project=project)
        root = path if backend == "file" else path.parent
        archive = EvidenceArchive(root)
        workflow = WorkflowHandler(adapter, catalog, memory, archive, installed=installed)
        briefs = StepBriefHandler(adapter, WorkflowBriefRenderer(), memory, plans=adapter)
        orca = build_orca_defaults(project=project)
        workers = OrcaWorkersAdapter()
        receipts = WorkspaceReceiptsAdapter(root)
        return Handlers(
            CreatePlanWithTaskHandler(adapter, catalog),
            ShowTaskHandler(adapter),
            ListTasksHandler(adapter),
            briefs,
            DecisionBriefHandler(adapter, WorkflowBriefRenderer()),
            workflow,
            OrcaDispatchHandler(workflow, adapter, workers, briefs, orca),
            ParseHarnessHandler(HarnessParser()),
            TaskEventsHandler(adapter),
            CompilePlanHandler(adapter, catalog, PlanParserAdapter()),
            ShowPlanHandler(adapter, PlanDiagramGenerator()),
            PlanInstructionsHandler(adapter, installed, orca),
            DeleteTaskHandler(adapter, catalog, archive),
            OrcaStartHandler(adapter, workers, receipts, lambda: datetime.now(UTC), orca),
            CreatePlanHandler(adapter),
            CreateTaskHandler(adapter, catalog, PlanDiagramGenerator()),
            BindPlanHandler(adapter, receipts, lambda: datetime.now(UTC)),
            ListPlansHandler(adapter),
            DeletePlanHandler(adapter, catalog, archive, receipts),
            EditTaskHandler(adapter, catalog),
        )
