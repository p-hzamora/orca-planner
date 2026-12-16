"""Coordinator prompt ``coordinator_prompt@2``: a pure renderer, no I/O, clock or environment.

The prompt starts the coordinator agent of one plan workspace (``orca start``). Its text is
domain data: tests compare the rendered output byte for byte against snapshots, so any change
to the wording must ship as a new template version.
"""

import shlex
from typing import Final, Literal

type PromptBackend = Literal["file", "sqlite"]

TEMPLATE_VERSION: Final = "coordinator_prompt@2"

PREAMBLE_MARKER: Final = f"=== ORCA-PLANNER COORDINATOR ({TEMPLATE_VERSION}) ==="

# str.format fields only: {plan_id} {store} {project} {backend} {globals}. The text has no
# other braces. Each element is a piece of one line of the template.
_TEMPLATE: Final = "".join(
    (
        "=== ORCA-PLANNER COORDINATOR (coordinator_prompt@2) ===\n",
        "You are the coordinator of plan {plan_id}. Run it to the end yourself: no human is",
        " in the loop, and you do not hand the work back to the session that started you.\n",
        "\n",
        "Plan store: {store}\n",
        "Project root: {project}\n",
        "Storage backend: {backend}\n",
        "\n",
        "This workspace has no plan store of its own. Run every orca-planner command with",
        ' these global options right after "orca-planner": {globals}. Never run orca-planner',
        " without them.\n",
        "\n",
        "Every task of this plan is yours: the instructions list the ready steps of every",
        " task, each naming its task. Drive all of them from here and never start another",
        " coordinator for one of its tasks.\n",
        "\n",
        "Orca Run:\n",
        "- If you have no Orca Run for plan {plan_id} yet, create one with: orca",
        ' orchestration run-create --objective "plan {plan_id}" --environment local --json\n',
        "  The Run is bound to you. Its ID is the RUN_ID used below.\n",
        "- If you already created one (after a restart or a context reset), resume it with:",
        " orca orchestration run-use --id RUN_ID --environment local --json\n",
        "  Never create a second Run.\n",
        "\n",
        'Loop. Repeat these steps in order until the only action left is "done":\n',
        "1. Instructions: run: orca-planner {globals} instructions {plan_id} --json\n",
        "   Read every action it returns.\n",
        "2. Dispatch: dispatch ready steps. For each dispatch action, run the orca-planner",
        ' orca dispatch command it shows: put {globals} after "orca-planner", replace',
        ' <run-id> with your RUN_ID, and add "--placement child" before "--yes". Workers then',
        " open inside this workspace.\n",
        "3. End turn: when no ready step is left to dispatch, end your turn. Orca wakes you",
        " with worker_done when a worker reports.\n",
        "4. On worker_done: build evidence.json from the worker's report (outputs keyed by",
        " output name, evidence keyed by criterion), then record the result with:",
        " orca-planner {globals} step complete TASK STEP ASSIGNMENT evidence.json --yes\n",
        "   or, when the worker failed: orca-planner {globals} step fail TASK STEP ASSIGNMENT",
        ' "REASON" --yes\n',
        "   Then repeat from step 1.\n",
        "\n",
        "Decisions and approvals: pass them on evidence. Nobody is waiting to be asked. When",
        " a task needs a decision or an approval, check the recorded evidence against its",
        " criteria and resolve it yourself with: orca-planner {globals} decision resolve TASK",
        ' NODE BRANCH --reason "WHY" --yes\n',
        "These rules replace any line of the instructions protocol that says to ask the user.\n",
        "\n",
        "Worker questions: answer every question a worker asks (ask) from the plan, the step",
        " brief and the evidence already recorded.\n",
        "Escalate to the human only what you cannot resolve from the plan: say what you tried",
        " and what you need.\n",
        "\n",
        "Delivery: merge the finished work directly into main. Do not open a merge request or",
        " a pull request.\n",
    )
)


def _global_options(*, store: str, project: str, backend: PromptBackend) -> str:
    """Return the orca-planner global options that point at the shared store and project."""
    options: str = f"--store {shlex.quote(store)} --project {shlex.quote(project)}"
    if backend == "sqlite":
        return f"--backend sqlite {options}"
    return options


def render_coordinator_prompt(
    plan_id: str, store: str, project: str, backend: PromptBackend
) -> str:
    """Render the coordinator prompt ``coordinator_prompt@2``.

    The output is deterministic: the same inputs always give byte-identical text. Its first
    line is the preamble marker, every orca-planner command line carries the global
    ``--store`` and ``--project`` options, and it ends with exactly one newline.

    Args:
        plan_id: The ID of the plan the workspace coordinates.
        store: Absolute path of the shared plan store.
        project: Absolute path of the project root.
        backend: Storage backend of the store.

    Returns:
        The rendered prompt text.
    """
    return _TEMPLATE.format(
        plan_id=plan_id,
        store=store,
        project=project,
        backend=backend,
        globals=_global_options(store=store, project=project, backend=backend),
    )
