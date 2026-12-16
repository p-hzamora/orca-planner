"""A step: a reusable unit of work with a fixed prompt, declared artifacts and a gate."""

import re
from dataclasses import dataclass, field, replace
from typing import Literal

from orca_planner.exceptions.workflow_errors import InvalidStep

STEP_ID = re.compile(r"[a-z][a-z0-9-]{0,63}")
ARTIFACT = re.compile(r"[a-z][a-z0-9_]{0,63}")
REF = re.compile(r"([a-z][a-z0-9-]{0,63})(?:@([1-9][0-9]*))?")
StepKind = Literal["task", "decision", "approval"]
KINDS: tuple[StepKind, ...] = ("task", "decision", "approval")
ROLE_KEY = re.compile(r"[a-z][a-z0-9-]{0,63}")
WORKFLOW_PREFIX = "workflow:"
ROLE_PREFIX = "role:"


@dataclass(frozen=True, slots=True)
class Profile:
    """A kind of step work: fixed text every brief of the step opens with, and its limits."""

    role: str
    read_only: bool = False


PROFILES: dict[str, Profile] = {
    "review": Profile(
        "You are reviewing work that someone else did. Check it against the request, the "
        "inputs and the checks below, and report each finding with the file and line it "
        "concerns. Report only: do not change files, commit or push.",
        read_only=True,
    ),
    "research": Profile(
        "You are researching, not building. Answer from the code, the docs and primary "
        "sources, say where each finding comes from, and say what stays uncertain. Do not "
        "change files.",
        read_only=True,
    ),
    "verify": Profile(
        "You are verifying, not fixing. Run every check exactly as written and report each "
        "result with its output. When a check fails, report the failure; do not change code "
        "to make it pass."
    ),
}


@dataclass(frozen=True, slots=True, kw_only=True)
class Worker:
    """Who should run a step: a model id and an effort level. A suggestion only."""

    model: str | None = None
    effort: str | None = None

    def problems(self, label: str = "worker") -> list[str]:
        """Checks `model` and `effort` are text and non-blank.

        The model text is opaque; it is not mapped to an agent here.
        """
        found: list[str] = []
        for name in ("model", "effort"):
            value: object = getattr(self, name)
            if value is None:
                continue
            if not isinstance(value, str):
                found.append(f"{label}.{name} must be text")
            elif not value.strip():
                found.append(f"{label}.{name} must not be blank")
        return found


@dataclass(frozen=True, slots=True)
class StepRef:
    """`id@version`; a missing version means the latest one."""

    id: str
    version: int | None = None

    @classmethod
    def parse(cls, text: str) -> "StepRef":
        match = REF.fullmatch(text.strip())
        if match is None:
            raise InvalidStep(
                f"{text!r} is not a step or workflow reference; use ID or ID@VERSION."
            )
        return cls(match.group(1), int(match.group(2)) if match.group(2) else None)

    def __str__(self) -> str:
        return self.id if self.version is None else f"{self.id}@{self.version}"


@dataclass(frozen=True, slots=True)
class RoleRef:
    """`role:ROLE`: a step chosen late, by the variant a node names; never pinned."""

    role: str

    @classmethod
    def parse(cls, text: str) -> "RoleRef":
        stripped = text.strip()
        if ROLE_KEY.fullmatch(stripped) is None:
            raise InvalidStep(
                f"{text!r} is not a role; use role:ROLE with ROLE matching [a-z][a-z0-9-]* "
                "and no @VERSION."
            )
        return cls(stripped)

    def __str__(self) -> str:
        return self.role


def parse_uses(
    text: str,
) -> tuple[Literal["step", "workflow", "role"], StepRef | RoleRef]:
    """`workflow:ID@V` is a workflow reference, `role:ROLE` a late-bound role, and anything
    else a step reference."""
    stripped = text.strip()
    if stripped.startswith(WORKFLOW_PREFIX):
        return "workflow", StepRef.parse(stripped.removeprefix(WORKFLOW_PREFIX))
    if stripped.startswith(ROLE_PREFIX):
        return "role", RoleRef.parse(stripped.removeprefix(ROLE_PREFIX))
    return "step", StepRef.parse(stripped)


@dataclass(frozen=True, slots=True, kw_only=True)
class Param:
    default: str | None = None
    description: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class Requirements:
    skills: tuple[str, ...] = ()
    agents: tuple[str, ...] = ()
    # Commands or MCP tools the executor needs (gh, uv, a database client); not probed.
    tools: tuple[str, ...] = ()


ToolKind = Literal["skill", "agent", "tool"]
TOOL_KINDS: tuple[ToolKind, ...] = ("skill", "agent", "tool")


@dataclass(frozen=True, slots=True, kw_only=True)
class OptionalTool:
    """A skill, agent or tool to use when the executor has it, with what to do when it has not."""

    kind: ToolKind
    name: str
    use: str
    otherwise: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class Step:
    id: str
    version: int
    kind: StepKind
    description: str
    prompt: str
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    writes: tuple[str, ...] = ()
    reads_forbidden: tuple[str, ...] = ()
    requires: Requirements = field(default_factory=Requirements)
    optional: tuple[OptionalTool, ...] = ()
    params: dict[str, Param] = field(default_factory=dict)
    done_when: tuple[str, ...] = ()
    # The kind of work a worker step does (review, research, verify); None for plain work.
    profile: str | None = None
    # Who should run the step; a suggestion the task carries, never enforced.
    worker: Worker | None = None
    # The role this step implements and which variant of it: both or neither (worker steps only).
    implements: str | None = None
    variant: str | None = None

    @property
    def ref(self) -> StepRef:
        return StepRef(self.id, self.version)

    def gaps(self) -> tuple[str, ...]:
        """What an imported placeholder still lacks: the prompt, and for a worker step its done_when
        check. A step with gaps is valid but not ready to run."""
        found: list[str] = []
        if not self.prompt.strip():
            found.append("prompt")
        if self.kind == "task" and not self.done_when:
            found.append("done_when")
        return tuple(found)

    @property
    def incomplete(self) -> bool:
        return bool(self.gaps())

    def problems(self) -> list[str]:
        """Every rule this step breaks, so one validation reports them all."""
        found: list[str] = []
        if not STEP_ID.fullmatch(self.id):
            found.append(f"id {self.id!r} must match [a-z][a-z0-9-]* (at most 64 characters)")
        if self.version < 1:
            found.append("version must be 1 or more")
        if self.kind not in KINDS:
            found.append(f"kind must be one of {list(KINDS)}")
        if not self.description.strip():
            found.append("description is required")
        if "{{" in self.prompt or "{%" in self.prompt:
            found.append(
                "prompt must be fixed text: task data is added by the brief, not by placeholders"
            )
        if self.profile is not None:
            if self.profile not in PROFILES:
                found.append(f"profile must be one of {sorted(PROFILES)}")
            elif self.kind != "task":
                found.append("only task steps have a profile")
            elif PROFILES[self.profile].read_only and self.writes:
                found.append(f"a {self.profile} step changes no files: remove writes")
        if self.worker is not None:
            found += self.worker.problems("worker")
        if (self.implements is None) != (self.variant is None):
            found.append("implements and variant go together: set both or neither")
        for name in ("implements", "variant"):
            value: str | None = getattr(self, name)
            if value is not None and not ROLE_KEY.fullmatch(value):
                found.append(f"{name} {value!r} must match [a-z][a-z0-9-]* (at most 64 characters)")
        if self.implements is not None and self.kind != "task":
            found.append("only task steps implement a role")
        for name in ("inputs", "outputs"):
            values: tuple[str, ...] = getattr(self, name)
            for value in values:
                if not ARTIFACT.fullmatch(value):
                    found.append(f"{name} entry {value!r} must match [a-z][a-z0-9_]*")
            if len(values) != len(set(values)):
                found.append(f"{name} repeats an entry")
        if overlap := sorted(set(self.inputs) & set(self.outputs)):
            found.append(f"{overlap} are both inputs and outputs")
        for name in ("writes", "reads_forbidden", "done_when"):
            values = getattr(self, name)
            if any(not v.strip() for v in values):
                found.append(f"{name} has a blank entry")
            if len(values) != len(set(values)):
                found.append(f"{name} repeats an entry")
        for name in ("skills", "agents", "tools"):
            values = getattr(self.requires, name)
            if any(not v.strip() for v in values) or len(values) != len(set(values)):
                found.append(f"requires.{name} has a blank or repeated entry")
        seen: set[tuple[str, str]] = set()
        for tool in self.optional:
            label = f"optional {tool.kind} {tool.name!r}"
            if tool.kind not in TOOL_KINDS:
                found.append(f"optional entries name one of {list(TOOL_KINDS)}")
            if not tool.name.strip() or not tool.use.strip():
                found.append(f"{label} needs a name and a use")
            if (tool.kind, tool.name) in seen:
                found.append(f"{label} is listed twice")
            if tool.name in getattr(self.requires, f"{tool.kind}s", ()):
                found.append(f"{label} is also required: list it in one place")
            if "{{" in tool.use + tool.otherwise or "{%" in tool.use + tool.otherwise:
                found.append(f"{label} must be fixed text")
            seen.add((tool.kind, tool.name))
        for key in self.params:
            if not ARTIFACT.fullmatch(key):
                found.append(f"param {key!r} must match [a-z][a-z0-9_]*")
        return found

    def validate(self) -> None:
        if problems := self.problems():
            raise InvalidStep(
                f"Step {self.id!r} is invalid: " + "; ".join(problems),
                {"problems": problems},
            )

    def same_content(self, other: "Step") -> bool:
        """Equal apart from the version number."""
        return self == replace(other, version=self.version)

    def with_version(self, version: int) -> "Step":
        return replace(self, version=version)


def next_version(latest: int | None, latest_is_editable: bool) -> int:
    """Versions are immutable once something pins them: edit in place only when nothing does."""
    if latest is None:
        return 1
    return latest if latest_is_editable else latest + 1
