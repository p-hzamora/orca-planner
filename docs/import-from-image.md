# Import a workflow from an image

`orca-planner import` builds a draft workflow from a picture of a workflow diagram: a
whiteboard photo, a PNG, JPEG, WEBP or GIF screenshot, or an SVG export. It extracts the
nodes, their labels and the edges with their branch labels. Prompts are left empty: every node
gets a placeholder step definition that you fill in afterwards. The GUI (orca-planner-gui) drives the same
command from its Workflows page ("Import from image").

## What changed

- New top-level command `orca-planner import --path IMAGE`. The bundle import stays
  `orca-planner workflow import FILE`, unchanged.
- New option `--diagram FILE`: save a Mermaid flowchart (as printed by `--dry-run`, possibly
  edited) instead of reading an image. The GUI uses it to save an edited preview.
- Step definitions may now be **incomplete**: an empty prompt (and, for a step, no `done_when` check) is a
  gap, not an error. `step-definition show` returns `gaps`, and `workflow show` and `workflow validate`
  warn "N step(s) have no prompt yet". `plan create` refuses such a workflow with
  `incomplete_step_definition`, so a task never runs an empty prompt.
- Raster images are read by an **Orca worker** on your Claude subscription, with no API key.
  New options `--model`, `--placement`, `--timeout`, `--no-wait` and `--result`, and a new
  `[vision] reader` setting (`worker` or `api`).
- The API-key vision adapter stays as an optional alternative (the API reader): settings
  `ORCA_PLANNER_VISION_PROVIDER`, `ORCA_PLANNER_VISION_MODEL`, `ANTHROPIC_API_KEY`, and two
  optional extras, `vision` and `svg-raster`.

## Use it

The commands below run from a checkout (`uv sync --locked`) against the test fixture
`tests/fixtures/images/linear.svg`: three boxes A → B → C.

```sh
uv run orca-planner import --path tests/fixtures/images/linear.svg --dry-run
```

```text
linear  [dry run: nothing was saved]
flowchart TD
  a[A]
  b[B]
  c[C]
  a --> b
  b --> c
Nodes:
  a (task): A
  b (task): B
  c (task): C
Edges:
  a -> b
  b -> c
```

`--dry-run` writes nothing and needs no `--yes`. With `--json` it returns `workflow`, `reader`
(`svg` or `vision`), `mermaid`, `nodes`, `edges` and `warnings`. Without `--dry-run` the
command saves, and needs `--yes` (else `confirmation_required`, exit 2):

```sh
uv run orca-planner import --path tests/fixtures/images/linear.svg --id linear --yes
uv run orca-planner workflow show linear
uv run orca-planner step-definition show linear-a --json     # "prompt": "", "gaps": ["prompt", "done_when"]
```

The import saves, in the **user** workflow store (`~/.orca-planner` or `$ORCA_PLANNER_HOME`):

- the workflow `linear@1`, `status: draft`, description "Imported from linear.svg";
- one step definition per node, `<workflow>-<node>@1` (`linear-a@1`, `linear-b@1`, `linear-c@1`), with
  the node's kind and label, an empty prompt and no `done_when`.

Without `--id` the id is the file name slugged (`Linear Flow.svg` → `linear-flow`; a name that
does not start with a letter gets `imported-`). A taken workflow or step definition id fails with
`workflow_exists` or `step_exists`, and nothing is written. `--name` gives the original file
name when `--path` is a temporary copy (the GUI uses it).

### How shapes become nodes

| Drawn shape | Node |
| --- | --- |
| rectangle, rounded rectangle | step `[label]` |
| diamond | decision `{label}`; its outgoing edges keep their labels. An unlabelled branch becomes `branch-N` with an `unlabelled_branch` warning |
| circle, double circle | approval `((label))` |
| oval, pill (start / end) | dropped, with its edges |
| anything else | step, with an `unknown_shape` warning naming the node |

The format is read from the file content, not from its extension. Node keys are the labels
slugged and made unique. Data bindings between step definitions are never created: an image only shows
control flow.

### Fix the preview before saving

Save the dry-run Mermaid, edit it, and import that instead of the image:

```sh
uv run orca-planner import --path tests/fixtures/images/linear.svg --dry-run --json \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["result"]["mermaid"])' > linear.mmd
sed -i 's/a\[A\]/a[Write spec]/' linear.mmd
uv run orca-planner import --diagram linear.mmd --name linear.svg --id linear-edited --yes
```

`--path` and `--diagram` together are `invalid_usage`.

### Fill in the prompts

`plan create` refuses the imported workflow until every step definition has a prompt:

```sh
echo 'Ship the release.' > request.md
uv run orca-planner plan create p1 request.md --workflow linear --no-hitl --yes
# error [incomplete_step_definition]: Workflow 'linear' has step definitions that are not filled in yet: linear-a@1, ...
```

The workflow pins version 1 of each step definition, so filling one writes version 2, and the workflow
must then pin it:

```sh
cat > linear-a.yaml <<'EOF'
id: linear-a
kind: task
description: A
prompt: Write the specification for the request.
done_when:
  - the specification lists every requirement
EOF
uv run orca-planner step-definition edit linear-a --from linear-a.yaml --user --yes   # linear-a@2
sed 's/linear-a@1/linear-a@2/' ~/.orca-planner/workflows/linear@1.yaml > linear.yaml
uv run orca-planner workflow edit linear --from linear.yaml --user --yes
# Warning: 2 step(s) have no prompt yet: b, c
```

In the GUI the problems card lists each step definition "has no prompt yet", and saving the prompt in the
Inspector does both writes for you.

## Where the image goes

An SVG with drawn shapes and text is parsed locally, with no network call. Every other image
(and an SVG with no shapes, after it is rasterised) is read by one of two readers:

- **Worker reader.** Default when the command runs inside an Orca workspace (the `orca`
  executable is found and `ORCA_*` variables are set). `import` copies the image to a temporary
  directory outside any repository and starts one Orca worker (a Claude Code agent) with a fixed
  brief: open the image, extract the nodes (step, decision, approval or terminal, by shape),
  labels, edges and branch labels, write the Mermaid flowchart to a file, and check it with
  `orca-planner import --diagram FILE --dry-run`. `import` then reads the file back and runs the
  normal `--diagram` path itself, so the worker never saves anything. **The image goes to the
  Orca worker's Claude session (your subscription), not to the API.** No key, no paid API call.
- **API reader.** Only when you set `reader = "api"` under `[vision]` and provide
  `ANTHROPIC_API_KEY`. The image is sent to the Anthropic API. A key alone does not select it.

The image is not stored or logged by orca-planner; the temporary directory is removed after the
read, and a child or top-level worktree the worker opened is removed once its diagram is read
back (a `current` worker opens none).

### Worker options

| Option | Meaning | Default |
| --- | --- | --- |
| `--model ID` | model of the reading worker | `[orca] model`, else `claude-sonnet-5-5` |
| `--placement child\|current\|top-level` | where the worker runs; `top-level` needs `[orca] repo` | `[orca] placement` if set explicitly, else `current` (the reader changes no repository file) |
| `--timeout SECONDS` | how long to wait for the worker (error `vision_worker_timeout`) | 300 |
| `--no-wait` | start the read and print its handle, without waiting | wait |
| `--result HANDLE` | collect a read started with `--no-wait`: `running`, `done` or `failed` | — |

The GUI uses `--no-wait` and polls `--result`, so its dialog can show "reading the image" and
then the usual preview, edit and save step definitions.

### Choose the reader

| Setting | Environment / `--env-file` | `.orca-planner/config.toml` | Default |
| --- | --- | --- | --- |
| reader | — | `[vision] reader` = `"worker"` or `"api"` | unset: worker reader inside Orca, else none |
| API provider | `ORCA_PLANNER_VISION_PROVIDER` | `[vision] provider` | unset (API reader only; `anthropic` is the only value) |
| API model | `ORCA_PLANNER_VISION_MODEL` | `[vision] model` | `claude-sonnet-5-5` |
| API key | `ANTHROPIC_API_KEY` | — (never stored in config) | — |

`[vision] model` is the API reader's model; the worker's model is `--model` / `[orca] model`.
The API reader's SDKs are optional extras:

```sh
uv sync --locked --extra vision --extra svg-raster
```

`vision` installs the Anthropic SDK; `svg-raster` installs `cairosvg`, which rasterises an SVG
that has no shapes to read. Files over 5 MiB are refused with `image_too_large`.

## Errors

| `error.code` | Exit | Cause |
| --- | --- | --- |
| `unreadable_image` | 2 | The path does not exist, cannot be read, or is not a file (`metadata.reason`). |
| `image_too_large` | 2 | The file is over 5 MiB. |
| `unsupported_image_format` | 1 | The content is not PNG, JPEG, WEBP, GIF or SVG (`.txt`, HEIC, PDF, a text file named `.png`, ...). |
| `no_workflow_found` | 1 | No step, decision or approval node was found. Try a clearer image, or `--diagram`. |
| `vision_unavailable` | 1 | A raster image (or a shapeless SVG) and no usable reader: outside Orca, and no `reader = "api"` with key, SDK or rasteriser (`metadata.reason`). Its next step definitions name both options. |
| `vision_worker_failed` | 1 | The Orca worker could not read the image, or `--result` has an unknown or failed handle. |
| `vision_worker_timeout` | 1 | The worker did not finish within `--timeout`. |
| `workflow_exists`, `step_exists` | 1 | The id is taken; pass another `--id`. |
| `confirmation_required` | 2 | A save without `--yes`. |
| `incomplete_step_definition` | 1 | `plan create` from a workflow whose step definitions have empty prompts. |

```sh
uv run orca-planner import --path missing.png --dry-run    # unreadable_image, exit 2
echo hi > notes.txt
uv run orca-planner import --path notes.txt --dry-run      # unsupported_image_format, exit 1
uv run orca-planner import --path tests/fixtures/images/one-decision.png --dry-run
                                      # outside Orca, no API reader: vision_unavailable, exit 1
```

## For developers

The feature lives in the `workflow` bounded context, behind ports, so the domain and
application layers import no SVG, HTTP or provider code:

| Piece | Where |
| --- | --- |
| `DiagramImage`, `ImageFormat` (content-based detection) | `bounded_context/workflow/domain/entities/diagram_image.py` |
| `ExtractedDiagram`, `ExtractedNode`, `ExtractedEdge`, `ShapeKind`, `ImportWarning` | `bounded_context/workflow/domain/entities/extracted_diagram.py` |
| Factory: extracted diagram → workflow + placeholder step definitions | `bounded_context/workflow/domain/services/image_import.py` |
| Ports (`ISvgDiagramReader`, `IVisionDiagramReader`, `IImageRasterizer`) | `bounded_context/workflow/application/ports/i_diagram_reader.py` |
| Reader worker port (`IReaderWorkers`) and use case (`ImageReadService`) | `bounded_context/workflow/application/` |
| Reader choice (`ReaderSelection`) and brief (`reader_brief.build`) | `bounded_context/workflow/domain/services/reader_selection.py`, `reader_brief.py` |
| Worker adapter (`OrcaReaderWorkerAdapter`, reuses the planning Orca placement mapping) | `bounded_context/workflow/infrastructure/outbound/orca_reader_worker.py` |
| Adapters (SVG, vision, Cairo rasteriser, Mermaid reader) | `bounded_context/workflow/infrastructure/outbound/` |
| Command and wiring | `interfaces/cli/commands/import_commands.py`, `interfaces/cli/bootstrap.py` |

Reading order: a parseable SVG uses the SVG reader only; an SVG with no shapes is rasterised
and read by the selected reader; a raster image goes to the selected reader (worker or API). The
worker's Mermaid goes through the same `--diagram` path (`ImageImportService.import_diagram`):
the diagram-to-workflow logic exists once. Step definitions are written
before the workflow, and a failed write removes what the command already wrote.

### How it is verified

Tests use committed fixtures in `tests/fixtures/images/` (`linear.svg`, `one-decision.png`,
`hexagon.svg`, `blank.svg`, `malformed.svg`, `entity.svg`) and a stub vision reader, rasteriser
and Orca reader worker wired through the composition root, so no test calls a provider or starts
a real worker. They assert the worker brief, the Orca selector per placement, the cleanup of
child and top-level worktrees, the model precedence, reader selection and the `--diagram`
hand-off. They cover the
linear SVG (zero vision calls), the PNG with one decision (branch labels, one vision call),
the error cases above, `--dry-run` writing nothing, `--diagram`, id rules, unknown shapes,
`incomplete_step_definition` and the privacy sentence in these docs.

```sh
uv run pytest tests/test_image_import.py tests/test_image_import_domain.py
uv run pytest
uv run ruff check .
uv run ruff format --check src tests
uv run mypy
uv run lint-imports
```

`lint-imports` keeps the contract "Workflow domain and application do not import the diagram
parser". A real worker or provider call is not part of the test suite; manual live checks are
optional.
