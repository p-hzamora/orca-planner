from orca_planner.interfaces.cli.responses import Response
from orca_planner.interfaces.cli.responses.plan_response import CaseResponse, DefinitionResponse


class BriefResponse(Response):
    plan_id: str
    request: str
    specification: str
    cases: tuple[CaseResponse, ...]
    task: DefinitionResponse
    upstream_outputs: dict[str, dict[str, str]]
