from importlib.resources import files

import typer

from plot.interfaces.cli.errors import UnknownGuide
from plot.interfaces.cli.options import JsonOption
from plot.interfaces.cli.output import emit
from plot.interfaces.cli.responses.guide_response import GuideListResponse, GuideResponse

skills_app = typer.Typer(no_args_is_help=True)


@skills_app.command("list")
def list_guides(machine: JsonOption = False) -> None:
    """List the guides packaged with this release."""
    emit(GuideListResponse(guides=("plot",)), lambda r: "\n".join(r.guides))


@skills_app.command("get")
def get_guide(name: str, machine: JsonOption = False) -> None:
    """Read the agent guide for this release."""
    if name != "plot":
        raise UnknownGuide(f"Unknown guide {name!r}.", metadata={"available": ["plot"]})
    document = (
        files("plot.interfaces.cli").joinpath("guides", "plot.md").read_text(encoding="utf-8")
    )
    emit(GuideResponse(name=name, content=document), lambda r: r.content)
