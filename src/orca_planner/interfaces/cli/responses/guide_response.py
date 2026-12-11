from orca_planner.interfaces.cli.responses import Response


class GuideReferenceResponse(Response):
    name: str
    title: str


class GuideResponse(Response):
    name: str
    title: str
    reference: str | None = None
    content: str
    references: tuple[GuideReferenceResponse, ...] = ()


class GuideListResponse(Response):
    guides: tuple[GuideResponse, ...]


class VersionResponse(Response):
    version: str


class SkillStubResponse(Response):
    name: str
    path: str | None = None
    status: str


class SkillStubListResponse(Response):
    skills: tuple[SkillStubResponse, ...]
