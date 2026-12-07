from typing import Annotated

import typer

from orca_planner.interfaces.cli import skill_guides
from orca_planner.interfaces.cli.errors import UnknownGuide
from orca_planner.interfaces.cli.options import JsonOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.guide_response import (
    GuideListResponse,
    GuideReferenceResponse,
    GuideResponse,
)

skills_app = typer.Typer(no_args_is_help=True)


def _references(guide: str) -> tuple[GuideReferenceResponse, ...]:
    return tuple(
        GuideReferenceResponse(name=name, title=skill_guides.title(content))
        for name, content in sorted(skill_guides.references(guide).items())
    )


def _list_text(response: GuideListResponse) -> str:
    lines: list[str] = []
    for guide in response.guides:
        lines.append(f"{guide.name}: {guide.title}")
        lines.extend(f"  --reference {ref.name}: {ref.title}" for ref in guide.references)
    return "\n".join(lines)


@skills_app.command("list")
def list_guides(machine: JsonOption = False) -> None:
    """List the guides packaged with this release, with their references."""
    response = GuideListResponse(
        guides=tuple(
            GuideResponse(
                name=name,
                title=skill_guides.title(content),
                content="",
                references=_references(name),
            )
            for name, content in sorted(skill_guides.guides().items())
        )
    )
    emit(response, _list_text)


@skills_app.command("get")
def get_guide(
    name: Annotated[str, typer.Argument(help="Guide name, such as orca-planner.")],
    reference: Annotated[
        str | None,
        typer.Option("--reference", help="Reference to print instead of the guide, such as tasks."),
    ] = None,
    machine: JsonOption = False,
) -> None:
    """Print a guide (what an agent reads before using orca-planner), or one of its references."""
    available = skill_guides.guides()
    if name not in available:
        raise UnknownGuide(f"Unknown guide {name!r}.", metadata={"available": sorted(available)})
    content = available[name]
    if reference is not None:
        wanted = reference.strip().removeprefix("references/").removesuffix(".md")
        refs = skill_guides.references(name)
        if wanted not in refs:
            raise UnknownGuide(
                f"Guide {name!r} has no reference {reference!r}.",
                metadata={"available": sorted(refs)},
            )
        reference, content = wanted, refs[wanted]
    response = GuideResponse(
        name=name,
        title=skill_guides.title(content),
        reference=reference,
        content=content,
        references=() if reference else _references(name),
    )
    emit(response, lambda r: r.content)
