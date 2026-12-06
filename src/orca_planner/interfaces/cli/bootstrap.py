import os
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


@dataclass(frozen=True)
class CliState:
    store: Path | None
    env_file: Path | None

    def build(self) -> Handlers:
        settings = {}
        if self.env_file is not None:
            try:
                with self.env_file.open(encoding="utf-8") as file:
                    settings = dotenv_values(stream=file, interpolate=False)
            except (OSError, UnicodeError) as error:
                raise InvalidSettings(f"Cannot read settings at {self.env_file}.") from error
        path = self.store or Path(
            os.getenv("ORCA_PLANNER_STORE")
            or settings.get("ORCA_PLANNER_STORE")
            or ".orca-planner/plans.sqlite3"
        )
        adapter = SQLitePlanningAdapter(path)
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
