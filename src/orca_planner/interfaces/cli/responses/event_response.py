from orca_planner.interfaces.cli.responses import Response


class EventResponse(Response):
    at: str
    kind: str
    node: str | None
    detail: dict[str, str]


class EventLogResponse(Response):
    task_id: str
    events: tuple[EventResponse, ...]
