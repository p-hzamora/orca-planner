"""The conclusion a plan leaves for future plans: what was decided, learned and proven."""

import re
from dataclasses import dataclass

from orca_planner.exceptions.planning_errors import InvalidConclusion

SECTIONS = ("Decisions", "Gotchas", "Do differently", "Evidence")
OUTCOMES = ("delivered", "abandoned", "failed")
_HEADING = re.compile(r"^##[ \t]+(.+?)[ \t]*$", re.MULTILINE)


@dataclass(frozen=True, slots=True, kw_only=True)
class Conclusion:
    plan_id: str
    workflow: str | None
    outcome: str
    sections: dict[str, str]

    @classmethod
    def parse(cls, text: str, *, plan_id: str, workflow: str | None) -> "Conclusion":
        """Read the Markdown an executor wrote; the plan supplies missing front matter.

        Front matter may set `outcome` (default `delivered`); the plan and workflow always
        come from the plan itself. Text outside the four sections is dropped.
        """
        body = text.strip()
        meta: dict[str, str] = {}
        if body.startswith("---"):
            head, sep, rest = body[3:].partition("\n---")
            if not sep:
                raise InvalidConclusion("The front matter has no closing '---' line.")
            for line in head.strip().splitlines():
                key, _, value = line.partition(":")
                meta[key.strip()] = value.strip()
            body = rest
        outcome = meta.get("outcome") or "delivered"
        if outcome not in OUTCOMES:
            raise InvalidConclusion(f"Outcome {outcome!r} is not one of {list(OUTCOMES)}.")
        headings = list(_HEADING.finditer(body))
        found: dict[str, str] = {}
        for i, match in enumerate(headings):
            end = headings[i + 1].start() if i + 1 < len(headings) else len(body)
            found[match.group(1)] = body[match.end() : end].strip()
        missing = [name for name in SECTIONS if not found.get(name)]
        if missing:
            raise InvalidConclusion(
                f"The conclusion needs non-empty sections {missing}.", {"missing": missing}
            )
        return cls(
            plan_id=plan_id,
            workflow=workflow,
            outcome=outcome,
            sections={name: found[name] for name in SECTIONS},
        )

    def render(self) -> str:
        lines = ["---", f"plan: {self.plan_id}"]
        if self.workflow:
            lines.append(f"workflow: {self.workflow}")
        lines += [f"outcome: {self.outcome}", "---"]
        for name in SECTIONS:
            lines += [f"## {name}", self.sections[name]]
        return "\n".join(lines) + "\n"
