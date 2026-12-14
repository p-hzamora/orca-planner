"""Use cases that turn an image, or a flowchart text, into a draft workflow in the user store."""

import contextlib
from collections.abc import Sequence
from dataclasses import dataclass, replace

from orca_planner.bounded_context.workflow.application.dtos.image_import_dto import ImageImportDto
from orca_planner.bounded_context.workflow.application.mappers.image_import_mappers import (
    to_image_import_dto,
)
from orca_planner.bounded_context.workflow.application.ports.i_diagram_reader import (
    IDiagramTextReader,
    IImageRasterizer,
    ISvgDiagramReader,
    IVisionDiagramReader,
)
from orca_planner.bounded_context.workflow.application.ports.i_step_store import IStepStore
from orca_planner.bounded_context.workflow.application.ports.i_workflow_store import (
    IWorkflowStore,
)
from orca_planner.bounded_context.workflow.domain.entities.diagram_image import (
    DiagramImage,
    ImageFormat,
)
from orca_planner.bounded_context.workflow.domain.entities.extracted_diagram import (
    ExtractedDiagram,
    ImportWarning,
    WarningCode,
)
from orca_planner.bounded_context.workflow.domain.entities.step import Step, StepRef
from orca_planner.bounded_context.workflow.domain.entities.workflow import Problem, Workflow
from orca_planner.bounded_context.workflow.domain.services import composition
from orca_planner.bounded_context.workflow.domain.services.image_import import (
    ImportDraft,
    draft_workflow,
    workflow_id_from_name,
)
from orca_planner.exceptions.workflow_errors import (
    ImportStepExists,
    ImportWorkflowExists,
    InvalidWorkflow,
)

USER_LAYER = "user"


@dataclass(frozen=True)
class ImportWorkflowImage:
    name: str
    data: bytes
    workflow_id: str | None = None
    dry_run: bool = False


@dataclass(frozen=True)
class ImportWorkflowDiagram:
    name: str
    text: str
    workflow_id: str | None = None
    dry_run: bool = False


def _invalid(workflow: Workflow, problems: Sequence[Problem]) -> InvalidWorkflow:
    errors = [{"node": node, "line": None, "message": m} for node, m in problems]
    text = "; ".join(f"{node + ': ' if node else ''}{m}" for node, m in problems)
    return InvalidWorkflow(f"Workflow {workflow.id!r} is invalid: {text}", {"errors": errors})


class ImageImportService:
    """Reads a diagram, drafts a workflow with placeholder steps and saves it as one command."""

    def __init__(
        self,
        steps: IStepStore,
        workflows: IWorkflowStore,
        svg_reader: ISvgDiagramReader,
        vision_reader: IVisionDiagramReader,
        rasterizer: IImageRasterizer,
        text_reader: IDiagramTextReader,
    ) -> None:
        self.steps = steps
        self.workflows = workflows
        self.svg_reader = svg_reader
        self.vision_reader = vision_reader
        self.rasterizer = rasterizer
        self.text_reader = text_reader

    def import_image(self, command: ImportWorkflowImage) -> ImageImportDto:
        image = DiagramImage.detect(command.name, command.data)
        diagram, reader = self._read(image)
        return self._finish(
            diagram,
            reader,
            command.name,
            command.workflow_id,
            command.dry_run,
            keep_ids=False,
        )

    def import_diagram(self, command: ImportWorkflowDiagram) -> ImageImportDto:
        diagram = self.text_reader.parse(command.text)
        return self._finish(
            diagram,
            "diagram",
            command.name,
            command.workflow_id,
            command.dry_run,
            keep_ids=True,
        )

    def _read(self, image: DiagramImage) -> tuple[ExtractedDiagram, str]:
        """A parseable SVG is read without a model; an SVG with no shapes is rasterised and
        read like a picture."""
        if image.format is ImageFormat.SVG:
            found = self.svg_reader.read(image)
            if not found.is_empty:
                return found, "svg"
            fallback = ImportWarning(
                WarningCode.SVG_FALLBACK,
                None,
                "The SVG has no shapes; it was rasterised and read by the vision model.",
            )
            seen = self.vision_reader.read(self.rasterizer.rasterize(image))
            diagram = replace(seen, warnings=(*found.warnings, fallback, *seen.warnings))
            return diagram, f"vision:{self.vision_reader.provider_label()}"
        return (
            self.vision_reader.read(image),
            f"vision:{self.vision_reader.provider_label()}",
        )

    def _finish(
        self,
        diagram: ExtractedDiagram,
        reader: str,
        name: str,
        workflow_id: str | None,
        dry_run: bool,
        *,
        keep_ids: bool,
    ) -> ImageImportDto:
        target = workflow_id or workflow_id_from_name(name)
        draft = draft_workflow(diagram, target, name, keep_ids=keep_ids)
        self._validate(draft)
        if dry_run:
            if self.workflows.versions(draft.workflow.id):
                taken = ImportWarning(
                    WarningCode.WORKFLOW_ID_TAKEN,
                    None,
                    f"A workflow {draft.workflow.id!r} already exists: choose another id with "
                    "--id before saving.",
                )
                draft = replace(draft, warnings=(*draft.warnings, taken))
            return to_image_import_dto(draft, dry_run=True, reader=reader)
        saved = self._save(draft)
        return to_image_import_dto(draft, dry_run=False, reader=reader, saved_steps=saved)

    @staticmethod
    def _validate(draft: ImportDraft) -> None:
        """The workflow's own rules, then the composition's, against the draft's own steps."""
        held = {(step.id, step.version): step for step in draft.steps}

        def lookup(ref: StepRef) -> Step | None:
            return held.get((ref.id, ref.version)) if ref.version is not None else None

        def flows(ref: StepRef) -> Workflow | None:
            return None

        workflow = draft.workflow
        found = [
            *workflow.problems(lookup, flows),
            *composition.compose(workflow, flows, lookup).problems,
        ]
        if problems := list(dict.fromkeys(found)):
            raise _invalid(workflow, problems)

    def _save(self, draft: ImportDraft) -> tuple[str, ...]:
        """Steps first, then the workflow as the commit marker.

        A step that already exists with identical content is reused, so a retry after a crash
        succeeds; one that differs refuses the import before anything is written. When a write
        fails, the steps this command created are removed on a best-effort basis.
        """
        workflow = draft.workflow
        if not self.workflows.writable(USER_LAYER):
            raise InvalidWorkflow(f"The {USER_LAYER} workflow store is read-only.")
        if existing := self.workflows.versions(workflow.id):
            layer, version = max(existing, key=lambda item: item[1])
            raise ImportWorkflowExists(workflow.id, layer, version)
        new_steps = [step for step in draft.steps if not self._reusable(step)]
        created: list[Step] = []
        try:
            for step in new_steps:
                self.steps.save(step, USER_LAYER)
                created.append(step)
            self.workflows.save(workflow, USER_LAYER)
        except BaseException:
            for step in created:
                with contextlib.suppress(Exception):
                    self.steps.delete(step.id, step.version, USER_LAYER)
            raise
        return tuple(str(step.ref) for step in draft.steps)

    def _reusable(self, step: Step) -> bool:
        """True when the step exists as an identical version; raises when it differs."""
        found = self.steps.versions(step.id)
        if not found:
            return False
        for layer, version in found:
            if version == step.version and step.same_content(
                self.steps.load(step.id, version, layer)
            ):
                return True
        raise ImportStepExists(step.id, found[0][0])
