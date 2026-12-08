from pathlib import Path
from typing import Annotated

import typer

from orca_planner.interfaces.cli import skill_guides
from orca_planner.interfaces.cli.errors import SkillPathIsLink, UnknownGuide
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

SkillsDirOption = Annotated[
    Path | None,
    typer.Option(
        "--dir",
        file_okay=False,
        help="Agent skills folder (default: $CLAUDE_CONFIG_DIR/skills or ~/.claude/skills).",
    ),
]


def _stub_path(root: Path, name: str) -> Path:
    """The stub's SKILL.md; refuses to write through a link the user set up."""
    for path in (root / name, root / name / "SKILL.md"):
        if path.is_symlink():
            raise SkillPathIsLink(
                f"{str(path)!r} is a symbolic link; orca-planner does not write through it.",
                metadata={"path": str(path), "link_target": str(path.readlink())},
            )
    return root / name / "SKILL.md"


def _emit_stubs(results: list[SkillStubResponse]) -> None:
    emit(
        SkillStubListResponse(skills=tuple(results)),
        lambda r: "\n".join(f"{s.name}: {s.status} ({s.path})" for s in r.skills),
    )


@skills_app.command("install")
def install_stubs(
    skills_dir: SkillsDirOption = None, yes: YesOption = False, machine: JsonOption = False
) -> None:
    """Install or refresh the agent skill stub (safe to re-run; run again after upgrading)."""
    root = skill_guides.skills_dir(skills_dir)
    results: list[SkillStubResponse] = []
    for name, content in sorted(skill_guides.stubs().items()):
        path = _stub_path(root, name)
        previous = path.read_text(encoding="utf-8") if path.is_file() else None
        status = (
            "created" if previous is None else "unchanged" if previous == content else "updated"
        )
        if status != "unchanged":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        results.append(SkillStubResponse(name=name, path=str(path), status=status))
    _emit_stubs(results)


@skills_app.command("status")
def stub_status(skills_dir: SkillsDirOption = None, machine: JsonOption = False) -> None:
    """Check whether the installed skill stub matches this version (read-only)."""
    root = skill_guides.skills_dir(skills_dir)
    results: list[SkillStubResponse] = []
    for name, content in sorted(skill_guides.stubs().items()):
        path = root / name / "SKILL.md"
        installed = path.read_text(encoding="utf-8") if path.is_file() else None
        status = "missing" if installed is None else "current" if installed == content else "stale"
        results.append(SkillStubResponse(name=name, path=str(path), status=status))
    _emit_stubs(results)


@skills_app.command("uninstall")
def uninstall_stubs(
    skills_dir: SkillsDirOption = None, yes: YesOption = False, machine: JsonOption = False
) -> None:
    """Remove the agent skill stub that `skills install` wrote (safe to re-run)."""
    root = skill_guides.skills_dir(skills_dir)
    results: list[SkillStubResponse] = []
    for name in sorted(skill_guides.stubs()):
        path = _stub_path(root, name)
        status = "absent"
        if path.is_file():
            path.unlink()
            status = "removed"
            if not any(path.parent.iterdir()):
                path.parent.rmdir()
        results.append(SkillStubResponse(name=name, path=str(path), status=status))
    _emit_stubs(results)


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
