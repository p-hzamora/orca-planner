from importlib.resources import files

import typer

from orca_planner.interfaces.cli.errors import UnknownGuide
from orca_planner.interfaces.cli.options import JsonOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.guide_response import GuideListResponse, GuideResponse

skills_app = typer.Typer(no_args_is_help=True)


@skills_app.command("list")
def list_guides(machine: JsonOption = False) -> None:
    """List the guides packaged with this release."""
    emit(GuideListResponse(guides=("orca-planner",)), lambda r: "\n".join(r.guides))


@skills_app.command("get")
def get_guide(name: str, machine: JsonOption = False) -> None:
    """Read the agent guide for this release."""
    if name != "orca-planner":
        raise UnknownGuide(f"Unknown guide {name!r}.", metadata={"available": ["orca-planner"]})
    document = (
        files("orca_planner.interfaces.cli")
        .joinpath("guides", "orca-planner.md")
        .read_text(encoding="utf-8")
    )
    emit(GuideResponse(name=name, content=document), lambda r: r.content)
