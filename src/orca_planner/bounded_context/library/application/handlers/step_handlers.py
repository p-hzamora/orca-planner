"""Use cases for the step library: create, edit, show, list, validate and preview briefs."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from orca_planner.bounded_context.library.application.dtos.step_dto import (
    BriefTextDto,
    CapabilityReportDto,
    StepDto,
    StepEntryDto,
)
from orca_planner.bounded_context.library.application.ports.i_step_store import (
    ICapabilityProbe,
    IStepCodec,
    IStepStore,
    IStepUsage,
)
from orca_planner.bounded_context.library.domain.entities.step import Step, StepRef, next_version
from orca_planner.bounded_context.library.domain.services.brief import BriefContext, render_brief
from orca_planner.exceptions.library_errors import InvalidStep, StepExists, UnknownStep


@dataclass(frozen=True)
class CreateStep:
    text: str
    layer: str = "project"
    step_id: str | None = None


@dataclass(frozen=True)
class EditStep:
    step_id: str
    text: str
    layer: str = "project"


@dataclass(frozen=True)
class RenderBrief:
    ref: str
    request: str = ""
    inputs: Mapping[str, str] = field(default_factory=dict)
    prior_conclusions: str = ""
    params: Mapping[str, str] = field(default_factory=dict)


def _installed(name: str, available: frozenset[str]) -> bool:
    # Plugin skills are namespaced ("suite:pytest"); a bare requirement matches either form.
    return name in available or any(a.split(":", 1)[-1] == name for a in available)


@dataclass
class StepLibrary:
    store: IStepStore
    codec: IStepCodec
    usage: IStepUsage
    probe: ICapabilityProbe

    def resolve(self, ref: StepRef) -> tuple[Step, str]:
        """The step version a reference names, and the layer it comes from."""
        found = self.store.versions(ref.id)
        if ref.version is not None:
            found = [(layer, v) for layer, v in found if v == ref.version]
        if not found:
            raise UnknownStep(f"No step {str(ref)!r} in the library.")
        # Latest version wins; for equal versions the earlier (higher precedence) layer wins.
        order = {layer: i for i, layer in enumerate(self.store.layers())}
        layer, version = max(found, key=lambda item: (item[1], -order[item[0]]))
        return self.store.load(ref.id, version, layer), layer

    def capabilities(self, step: Step) -> CapabilityReportDto:
        if not step.requires.skills and not step.requires.agents:
            return CapabilityReportDto(checked=True)
        result = self.probe.installed()
        if isinstance(result, str):
            return CapabilityReportDto(checked=False, note=result)
        skills, agents = result
        return CapabilityReportDto(
            checked=True,
            missing_skills=tuple(s for s in step.requires.skills if not _installed(s, skills)),
            missing_agents=tuple(a for a in step.requires.agents if not _installed(a, agents)),
        )

    def entry(self, step: Step, layer: str, outcome: str) -> StepEntryDto:
        return StepEntryDto.model_validate(
            {
                "step": StepDto.model_validate(step),
                "layer": layer,
                "versions": tuple(sorted({v for _, v in self.store.versions(step.id)})),
                "pinned_by": self.usage.pinned_by(step.id, step.version),
                "capabilities": self.capabilities(step),
                "outcome": outcome,
            }
        )

    def _writable(self, layer: str) -> None:
        if not self.store.writable(layer):
            raise InvalidStep(f"The {layer} library is read-only.")

    def create(self, command: CreateStep) -> StepEntryDto:
        self._writable(command.layer)
        step = self.codec.decode(command.text)
        if command.step_id is not None and command.step_id != step.id:
            raise InvalidStep(f"The document defines {step.id!r}, not {command.step_id!r}.")
        step = step.with_version(1)
        step.validate()
        if existing := self.store.versions(step.id):
            current, layer = self.resolve(StepRef(step.id))
            if existing == [(command.layer, 1)] and current.same_content(step):
                return self.entry(current, layer, "unchanged")
            raise StepExists(
                f"Step {step.id!r} already exists in the {layer} library.",
                {"layer": layer, "version": current.version},
            )
        self.store.save(step, command.layer)
        return self.entry(step, command.layer, "created")

    def edit(self, command: EditStep) -> StepEntryDto:
        self._writable(command.layer)
        current, layer = self.resolve(StepRef(command.step_id))
        step = self.codec.decode(command.text)
        if step.id != command.step_id:
            raise InvalidStep(f"The document defines {step.id!r}, not {command.step_id!r}.")
        if current.same_content(step):
            return self.entry(current, layer, "unchanged")
        editable = layer == command.layer and not self.usage.pinned_by(current.id, current.version)
        version = next_version(current.version, editable)
        step = step.with_version(version)
        step.validate()
        self.store.save(step, command.layer)
        return self.entry(
            step, command.layer, "saved" if version == current.version else "versioned"
        )

    def show(self, ref: str) -> StepEntryDto:
        step, layer = self.resolve(StepRef.parse(ref))
        return self.entry(step, layer, "current")

    def document(self, ref: str) -> str:
        """The step as an editable document."""
        step, _ = self.resolve(StepRef.parse(ref))
        return self.codec.encode(step)

    def list(self) -> tuple[StepEntryDto, ...]:
        return tuple(self.show(step_id) for step_id in sorted(self.store.ids()))

    def validate(self, text: str) -> StepEntryDto:
        step = self.codec.decode(text)
        step.validate()
        return StepEntryDto.model_validate(
            {
                "step": StepDto.model_validate(step),
                "layer": "",
                "versions": (),
                "pinned_by": (),
                "capabilities": self.capabilities(step),
                "outcome": "valid",
            }
        )

    def brief(self, command: RenderBrief) -> BriefTextDto:
        step, _ = self.resolve(StepRef.parse(command.ref))
        context = BriefContext(
            request=command.request,
            inputs=command.inputs,
            prior_conclusions=command.prior_conclusions,
            params=command.params,
        )
        return BriefTextDto(ref=str(step.ref), content=render_brief(step, context))
