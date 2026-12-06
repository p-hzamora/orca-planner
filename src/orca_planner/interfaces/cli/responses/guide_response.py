from orca_planner.interfaces.cli.responses import Response


class GuideResponse(Response):
    name: str
    content: str


class GuideListResponse(Response):
    guides: tuple[str, ...]


class VersionResponse(Response):
    version: str
