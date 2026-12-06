from orca_planner.interfaces.cli.responses import Response
from orca_planner.interfaces.cli.responses.plan_response import DefinitionResponse


class BriefResponse(Response):
    plan_id: str
    request: str
    task: DefinitionResponse
    upstream_outputs: dict[str, dict[str, str]]
    inputs: dict[str, str]
    imports: dict[str, str] = {}
    prior_conclusions: tuple[str, ...]
    content: str
    warnings: tuple[str, ...]
