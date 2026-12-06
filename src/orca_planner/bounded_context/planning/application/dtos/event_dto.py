from orca_planner.utils import FrozenObject


class EventDto(FrozenObject):
    at: str
    kind: str
    node: str | None = None
    detail: dict[str, str] = {}


class EventLogDto(FrozenObject):
    plan_id: str
    events: tuple[EventDto, ...]
