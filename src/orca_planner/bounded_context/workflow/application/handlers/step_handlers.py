"""Use cases for steps: create, edit, show, list, validate and preview briefs."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from orca_planner.bounded_context.workflow.application.dtos.step_dto import (
    BriefTextDto,
    CapabilityReportDto,
    DeletedDto,
    LatestDto,
    PrunedDto,
    StepDto,
    StepEntryDto,
)
from orca_planner.bounded_context.workflow.application.ports.i_step_store import (
    ICapabilityProbe,
    IStepCodec,
    IStepStore,
    IStepUsage,
)
from orca_planner.bounded_context.workflow.domain.entities.step import (
    RoleRef,
    Step,
    StepRef,
    next_version,
)
from orca_planner.bounded_context.workflow.domain.services.brief import BriefContext, render_brief
from orca_planner.bounded_context.workflow.domain.services.roles import (
    RoleLookup,
    RoleMiss,
    effective_variants,
    interface_problems,
    select_variant,
)
from orca_planner.exceptions.workflow_errors import (
    InvalidStep,
    ItemInUse,
    StepExists,
    UnknownStep,
)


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
class DeleteStep:
    """Delete one version, or with `version` None every version, from one layer."""

    step_id: str
    version: int | None = None
    layer: str = "project"


@dataclass(frozen=True)
class PruneSteps:
    """Delete the versions that are not the latest and that nothing uses, from one layer."""

    step_id: str | None = None
    layer: str = "project"


@dataclass(frozen=True)
class RenderBrief:
    ref: str
    request: str = ""
    inputs: Mapping[str, str] = field(default_factory=dict)
    prior_conclusions: str = ""
    params: Mapping[str, str] = field(default_factory=dict)


def targets(found: list[tuple[str, int]], layer: str, version: int | None) -> tuple[int, ...]:
    """The versions a delete removes: one, or every version the layer holds."""
    return tuple(v for name, v in found if name == layer and version in (None, v))


def _installed(name: str, available: frozenset[str]) -> bool:
    # Plugin skills are namespaced ("suite:pytest"); a bare requirement matches either form.
    return name in available or any(a.split(":", 1)[-1] == name for a in available)


@dataclass
class StepService:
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
            raise UnknownStep(f"No step {str(ref)!r} in the workflow store.")
        # Latest version wins; for equal versions the earlier (higher precedence) layer wins.
        order = {layer: i for i, layer in enumerate(self.store.layers())}
        layer, version = max(found, key=lambda item: (item[1], -order[item[0]]))
        return self.store.load(ref.id, version, layer), layer

    def role_lookup(self, extra: Sequence[tuple[str, Step]] = ()) -> RoleLookup:
        """Finds the step for (role, variant): project over user over built-in. `extra` are
        steps about to be stored, as (layer, step)."""
        layers = self.store.layers()

        def lookup(ref: RoleRef, variant: str) -> Step | RoleMiss:
            matches = [*self.store.find_by_role(ref.role, variant), *extra]
            return select_variant(ref.role, variant, matches, layers)

        return lookup

    def bind(self, role: str, variant: str) -> StepDto:
        """The step that implements this variant of the role, or the error naming both."""
        found = self.role_lookup()(RoleRef.parse(role), variant)
        if isinstance(found, RoleMiss):
            raise found.error()
        return StepDto.model_validate(found)

    def _check_interface(self, step: Step, layer: str) -> None:
        """Every variant of a role has the same inputs and outputs, and one step per variant
        and layer."""
        if step.implements is None or step.variant is None:
            return
        matches = self.store.find_by_role(step.implements)
        rivals = sorted(
            other.id
            for held, other in matches
            if held == layer and other.variant == step.variant and other.id != step.id
        )
        if rivals:
            raise InvalidStep(
                f"Role {step.implements!r} variant {step.variant!r} is already implemented by "
                f"{rivals} in the {layer} workflow store.",
                {"role": step.implements, "variant": step.variant, "steps": rivals},
            )
        siblings = [
            other
            for other in effective_variants(step.implements, matches, self.store.layers()).values()
            if other.id != step.id and other.variant != step.variant
        ]
        if problems := interface_problems(step, siblings):
            raise InvalidStep(
                f"Step {step.id!r} does not match the interface of role {step.implements!r}: "
                + "; ".join(problems),
                {"problems": problems, "role": step.implements, "variant": step.variant},
            )

    def capabilities(self, step: Step) -> CapabilityReportDto:
        return self.missing(step.requires.skills, step.requires.agents)

    def missing(
        self, required_skills: tuple[str, ...], required_agents: tuple[str, ...]
    ) -> CapabilityReportDto:
        """What is not installed; the probe runs only when something is required."""
        if not required_skills and not required_agents:
            return CapabilityReportDto(checked=True)
        result = self.probe.installed()
        if isinstance(result, str):
            return CapabilityReportDto(checked=False, note=result)
        skills, agents = result
        return CapabilityReportDto(
            checked=True,
            missing_skills=tuple(s for s in required_skills if not _installed(s, skills)),
            missing_agents=tuple(a for a in required_agents if not _installed(a, agents)),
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
                "gaps": step.gaps(),
            }
        )

    def _writable(self, layer: str) -> None:
        if not self.store.writable(layer):
            raise InvalidStep(f"The {layer} workflow store is read-only.")

    def create(self, command: CreateStep) -> StepEntryDto:
        self._writable(command.layer)
        step = self.codec.decode(command.text)
        if command.step_id is not None and command.step_id != step.id:
            raise InvalidStep(f"The document defines {step.id!r}, not {command.step_id!r}.")
        step = step.with_version(1)
        step.validate()
        self._check_interface(step, command.layer)
        if existing := self.store.versions(step.id):
            current, layer = self.resolve(StepRef(step.id))
            if existing == [(command.layer, 1)] and current.same_content(step):
                return self.entry(current, layer, "unchanged")
            raise StepExists(
                f"Step {step.id!r} already exists in the {layer} workflow store.",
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
        self._check_interface(step, command.layer)
        self.store.save(step, command.layer)
        return self.entry(
            step, command.layer, "saved" if version == current.version else "versioned"
        )

    def delete(self, command: DeleteStep) -> DeletedDto:
        """Refused while any workflow uses a version: that workflow would stop validating."""
        self._writable(command.layer)
        versions = targets(self.store.versions(command.step_id), command.layer, command.version)
        if not versions:
            name = command.step_id + (f"@{command.version}" if command.version else "")
            raise UnknownStep(f"No step {name!r} in the {command.layer} workflow store.")
        users = {v: self.usage.pinned_by(command.step_id, v) for v in versions}
        if busy := {f"{command.step_id}@{v}": list(u) for v, u in users.items() if u}:
            raise ItemInUse(
                f"Step {command.step_id!r} is used by {sorted({u for us in busy.values() for u in us})}.",
                {"pinned_by": busy},
            )
        for version in versions:
            self.store.delete(command.step_id, version, command.layer)
        return DeletedDto(id=command.step_id, layer=command.layer, versions=versions)

    def latest(self, ref: str) -> LatestDto:
        """Whether the referenced version is the newest; `label` is `ID@latest` when it is."""
        step_ref = StepRef.parse(ref)
        newest, _ = self.resolve(StepRef(step_ref.id))
        version = step_ref.version if step_ref.version is not None else newest.version
        if version not in {v for _, v in self.store.versions(step_ref.id)}:
            raise UnknownStep(f"No step {str(step_ref)!r} in the workflow store.")
        is_latest = version == newest.version
        return LatestDto(
            id=step_ref.id,
            version=version,
            latest=newest.version,
            is_latest=is_latest,
            label=f"{step_ref.id}@{'latest' if is_latest else version}",
        )

    def prune(self, command: PruneSteps) -> PrunedDto:
        """Remove old versions nothing uses, so one version per step is left in the layer."""
        self._writable(command.layer)
        ids = [command.step_id] if command.step_id else sorted(self.store.ids())
        removed: list[str] = []
        kept: dict[str, tuple[str, ...]] = {}
        for step_id in ids:
            found = self.store.versions(step_id)
            if not found:
                raise UnknownStep(f"No step {step_id!r} in the workflow store.")
            newest = max(v for _, v in found)
            for version in targets(found, command.layer, None):
                if version == newest:
                    continue
                if users := self.usage.pinned_by(step_id, version):
                    kept[f"{step_id}@{version}"] = tuple(users)
                    continue
                self.store.delete(step_id, version, command.layer)
                removed.append(f"{step_id}@{version}")
        return PrunedDto(layer=command.layer, removed=tuple(removed), kept=kept)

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
        self._check_interface(step, "project")
        return StepEntryDto.model_validate(
            {
                "step": StepDto.model_validate(step),
                "layer": "",
                "versions": (),
                "pinned_by": (),
                "capabilities": self.capabilities(step),
                "outcome": "valid",
                "gaps": step.gaps(),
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
