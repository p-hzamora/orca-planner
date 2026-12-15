from typing import Literal

from orca_planner.utils import FrozenObject


class ParamDto(FrozenObject):
    default: str | None = None
    description: str = ""


class RequirementsDto(FrozenObject):
    skills: tuple[str, ...] = ()
    agents: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()


class OptionalToolDto(FrozenObject):
    kind: Literal["skill", "agent", "tool"]
    name: str
    use: str
    otherwise: str = ""


class WorkerDto(FrozenObject):
    model: str | None = None
    effort: str | None = None


class StepDto(FrozenObject):
    id: str
    version: int
    kind: Literal["task", "decision", "approval"]
    description: str
    prompt: str
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    writes: tuple[str, ...] = ()
    reads_forbidden: tuple[str, ...] = ()
    requires: RequirementsDto = RequirementsDto()
    optional: tuple[OptionalToolDto, ...] = ()
    params: dict[str, ParamDto] = {}
    done_when: tuple[str, ...] = ()
    profile: str | None = None
    worker: WorkerDto | None = None
    implements: str | None = None
    variant: str | None = None


class CapabilityReportDto(FrozenObject):
    checked: bool
    missing_skills: tuple[str, ...] = ()
    missing_agents: tuple[str, ...] = ()
    note: str = ""


class StepEntryDto(FrozenObject):
    step: StepDto
    layer: str
    versions: tuple[int, ...]
    pinned_by: tuple[str, ...]
    capabilities: CapabilityReportDto
    outcome: Literal["created", "saved", "versioned", "unchanged", "current", "valid"]
    gaps: tuple[str, ...] = ()


class BriefTextDto(FrozenObject):
    ref: str
    content: str


class DeletedDto(FrozenObject):
    """What a delete removed: the versions of one item in one workflow store layer."""

    id: str
    layer: str
    versions: tuple[int, ...]
    forgotten_pins: tuple[str, ...] = ()


class LatestDto(FrozenObject):
    """Whether a step version is the newest one in the workflow store, across layers."""

    id: str
    version: int
    latest: int
    is_latest: bool
    label: str


class PrunedDto(FrozenObject):
    """What a prune removed from one layer, and the old versions it kept because they are used."""

    layer: str
    removed: tuple[str, ...]
    kept: dict[str, tuple[str, ...]]
