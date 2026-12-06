from orca_planner.bounded_context.planning.application.dtos.task_dto import DefinitionDto
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.utils import FrozenObject


class BriefDto(FrozenObject):
    plan_id: str
    request: str
    task: DefinitionDto
    upstream_outputs: dict[str, dict[str, str]]
    # Declared step inputs, each taken from the nearest upstream task that produced it.
    inputs: dict[str, str] = {}
    # Inputs another plan of the program handed over: name -> "plan:task" that produced it.
    imports: dict[str, str] = {}
    # Earlier conclusions recalled from memory, for the plan step.
    prior_conclusions: tuple[str, ...] = ()
    # The executor brief in the fixed section layout.
    content: str = ""
    warnings: tuple[str, ...] = ()

    @classmethod
    def from_plan(cls, plan: Plan, key: str) -> BriefDto:
        upstream = plan.brief_inputs(key)
        return cls(
            plan_id=plan.id,
            request=plan.request,
            task=DefinitionDto.model_validate(plan.tasks[key].definition),
            upstream_outputs=upstream,
            inputs=plan.artifacts(key),
        )
