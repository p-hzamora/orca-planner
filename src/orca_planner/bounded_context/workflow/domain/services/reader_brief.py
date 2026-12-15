"""The fixed instructions an Orca worker follows to read an image into a Mermaid flowchart.

Pure text: the caller supplies every path, so this service performs no I/O.
"""

from dataclasses import dataclass
from typing import Final

FROZEN_PHRASES: Final = (
    "open the image",
    "extract the nodes",
    "task, decision, approval or terminal",
    "extract the edges and the branch labels",
    "write the mermaid flowchart to",
    "orca-planner import --diagram",
    "--dry-run",
    "report back through worker_done",
)
"""Casefolded substrings every brief contains."""


@dataclass(frozen=True, slots=True)
class ReaderBrief:
    text: str


def build(
    image_path: str,
    mermaid_path: str,
    done_path: str,
    failed_path: str,
    workflow_id: str | None,
) -> ReaderBrief:
    """Write the brief for one read.

    The worker always validates with --dry-run; the caller saves the workflow itself.

    Args:
        image_path: The image to open.
        mermaid_path: Where the worker writes the Mermaid flowchart.
        done_path: The file the worker creates when the flowchart is valid.
        failed_path: The file the worker writes the reason to when it cannot read the image.
        workflow_id: The id to validate with, or None to let the importer derive one.

    Returns:
        The brief.
    """
    id_option = f" --id {workflow_id}" if workflow_id is not None else ""
    text = (
        "Read a picture of a workflow flowchart and turn it into a Mermaid flowchart.\n"
        "\n"
        f"1. Open the image at {image_path}.\n"
        "2. Extract the nodes. Classify each by its shape: task, decision, approval or "
        "terminal (a start or end marker). Copy each label exactly as written.\n"
        "3. Extract the edges and the branch labels. An edge follows the arrow from its "
        "source to its target; keep the text written on an arrow as its label.\n"
        f"4. Write the Mermaid flowchart to {mermaid_path}.\n"
        f"5. Run: orca-planner import --diagram {mermaid_path} --dry-run{id_option}\n"
        "   Fix the flowchart and run it again until it reports ok. Never run it without "
        "--dry-run: saving is not your job.\n"
        f"6. When the dry run is ok, create the empty file {done_path}. If you cannot read "
        f"the image, write the reason to {failed_path} instead.\n"
        "\n"
        "Report back through worker_done.\n"
    )
    return ReaderBrief(text=text)
