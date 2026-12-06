from orca_planner.bounded_context.planning.application.dtos.plan_dto import CaseDto
from orca_planner.bounded_context.planning.application.dtos.task_dto import DefinitionDto
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.utils import FrozenObject


class BriefDto(FrozenObject):
    plan_id: str
    request: str
    specification: str
    cases: tuple[CaseDto, ...]
    task: DefinitionDto
    upstream_outputs: dict[str, dict[str, str]]

    @classmethod
    def from_plan(cls, plan: Plan, key: str) -> BriefDto:
        upstream = plan.brief_inputs(key)
        return cls(
            plan_id=plan.id,
            request=plan.request,
            specification=plan.specification or "",
            cases=tuple(CaseDto(c.request, c.design) for c in plan.cases),
            task=DefinitionDto.model_validate(plan.tasks[key].definition),
            upstream_outputs=upstream,
        )
