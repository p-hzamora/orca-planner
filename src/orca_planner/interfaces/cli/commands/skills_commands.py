from typing import Annotated

import typer

from orca_planner.interfaces.cli import npx_skills, skill_guides
from orca_planner.interfaces.cli.errors import UnknownGuide
from orca_planner.interfaces.cli.options import JsonOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.guide_response import (
    GuideListResponse,
    GuideReferenceResponse,
    GuideResponse,
    SkillStubListResponse,
    SkillStubResponse,
)

skills_app = typer.Typer(no_args_is_help=True)


def _stub_statuses() -> list[SkillStubResponse]:
    installed = npx_skills.installed()
    results: list[SkillStubResponse] = []
    for name, content in sorted(skill_guides.stubs().items()):
        folder = installed.get(name)
        path = folder / skill_guides.STUB_FILE if folder else None
        if path is None or not path.is_file():
            results.append(SkillStubResponse(name=name, status="missing"))
            continue
        status = "current" if path.read_text(encoding="utf-8") == content else "stale"
        results.append(SkillStubResponse(name=name, path=str(path), status=status))
    return results


def _emit_stubs(results: list[SkillStubResponse]) -> None:
    emit(
        SkillStubListResponse(skills=tuple(results)),
        lambda r: "\n".join(
            f"{s.name}: {s.status}" + (f" ({s.path})" if s.path else "") for s in r.skills
        ),
    )


@skills_app.command("install")
def install_stubs(yes: YesOption = False, machine: JsonOption = False) -> None:
    """Install or refresh the agent skill stub with `npx skills add`, which asks where to put it."""
    npx_skills.add(skill_guides.stubs_folder(), machine)
    _emit_stubs(_stub_statuses())


@skills_app.command("status")
def stub_status(machine: JsonOption = False) -> None:
    """Check whether the installed skill stub matches this version (read-only)."""
    _emit_stubs(_stub_statuses())


@skills_app.command("uninstall")
def uninstall_stubs(yes: YesOption = False, machine: JsonOption = False) -> None:
    """Remove the agent skill stub with `npx skills remove` (safe to re-run)."""
    present = tuple(s.name for s in _stub_statuses() if s.status != "missing")
    if present:
        npx_skills.remove(present, machine)
    _emit_stubs(_stub_statuses())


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
