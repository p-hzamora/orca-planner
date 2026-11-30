from dataclasses import dataclass, field
from typing import Literal

from plot.exceptions.planning_errors import (
    DesignExists,
    EmptyDocument,
    SpecificationExists,
    SpecificationRequired,
    UnknownCase,
)


def require_text(value: str, label: str) -> None:
    if not value.strip():
        raise EmptyDocument(label)


@dataclass
class RequestedCase:
    request: str
    design: str | None = None


@dataclass
class Plan:
    id: str
    request: str
    specification: str | None = None
    cases: list[RequestedCase] = field(default_factory=list)

    @classmethod
    def create(cls, plan_id: str, request: str, cases: list[str]) -> Plan:
        require_text(plan_id, "Plan ID")
        require_text(request, "Request")
        for case in cases:
            require_text(case, "Requested test")
        return cls(id=plan_id, request=request, cases=[RequestedCase(request=c) for c in cases])

    @property
    def pending_cases(self) -> list[int]:
        return [i for i, case in enumerate(self.cases, 1) if case.design is None]

    @property
    def next_step(self) -> Literal["specification", "test_design", "decomposition"]:
        if self.specification is None:
            return "specification"
        if self.pending_cases:
            return "test_design"
        return "decomposition"

    def specify(self, document: str) -> bool:
        require_text(document, "Specification")
        if self.specification == document:
            return False
        if self.specification is not None:
            raise SpecificationExists("This plan already has a different specification.")
        self.specification = document
        return True

    def cover(self, case_number: int, document: str) -> bool:
        if self.specification is None:
            raise SpecificationRequired("A specification is required before designing tests.")
        if not 1 <= case_number <= len(self.cases):
            raise UnknownCase(f"Requested case {case_number} does not exist.")
        require_text(document, "Test design")
        case = self.cases[case_number - 1]
        if case.design == document:
            return False
        if case.design is not None:
            raise DesignExists(f"Case {case_number} already has a different design.")
        case.design = document
        return True
