# Import a workflow from an image

`orca-planner import` builds a draft workflow from a picture of a workflow diagram: a
whiteboard photo, a PNG, JPEG, WEBP or GIF screenshot, or an SVG export. It extracts the
nodes, their labels and the edges with their branch labels. Prompts are left empty: every node
gets a placeholder step that you fill in afterwards. The GUI (orca-planner-gui) drives the same
command from its Workflows page ("Import from image").

## What changed

- New top-level command `orca-planner import --path IMAGE`. The bundle import stays
  `orca-planner workflow import FILE`, unchanged.
- New option `--diagram FILE`: save a Mermaid flowchart (as printed by `--dry-run`, possibly
  edited) instead of reading an image. The GUI uses it to save an edited preview.
- Steps may now be **incomplete**: an empty prompt (and, for a task, no `done_when` check) is a
  gap, not an error. `step show` returns `gaps`, and `workflow show` and `workflow validate`
  warn "N step(s) have no prompt yet". `plan create` refuses such a workflow with
  `incomplete_step`, so a plan never runs an empty prompt.
- New settings for the vision model: `ORCA_PLANNER_VISION_PROVIDER`,
  `ORCA_PLANNER_VISION_MODEL` and `ANTHROPIC_API_KEY`, and two optional extras, `vision` and
  `svg-raster`.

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
uv run orca-planner step show linear-a --json     # "prompt": "", "gaps": ["prompt", "done_when"]
```

The import saves, in the **user** workflow store (`~/.orca-planner` or `$ORCA_PLANNER_HOME`):

- the workflow `linear@1`, `status: draft`, description "Imported from linear.svg";
- one step per node, `<workflow>-<node>@1` (`linear-a@1`, `linear-b@1`, `linear-c@1`), with
  the node's kind and label, an empty prompt and no `done_when`.

Without `--id` the id is the file name slugged (`Linear Flow.svg` → `linear-flow`; a name that
does not start with a letter gets `imported-`). A taken workflow or step id fails with
`workflow_exists` or `step_exists`, and nothing is written. `--name` gives the original file
name when `--path` is a temporary copy (the GUI uses it).

### How shapes become nodes

| Drawn shape | Node |
| --- | --- |
| rectangle, rounded rectangle | task `[label]` |
| diamond | decision `{label}`; its outgoing edges keep their labels. An unlabelled branch becomes `branch-N` with an `unlabelled_branch` warning |
| circle, double circle | approval `((label))` |
| oval, pill (start / end) | dropped, with its edges |
| anything else | task, with an `unknown_shape` warning naming the node |

The format is read from the file content, not from its extension. Node keys are the labels
slugged and made unique. Data bindings between steps are never created: an image only shows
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

`plan create` refuses the imported workflow until every step has a prompt:

```sh
echo 'Ship the release.' > request.md
uv run orca-planner plan create p1 request.md --workflow linear --no-hitl --yes
# error [incomplete_step]: Workflow 'linear' has steps that are not filled in yet: linear-a@1, ...
```

The workflow pins version 1 of each step, so filling one writes version 2, and the workflow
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
uv run orca-planner step edit linear-a --from linear-a.yaml --user --yes   # linear-a@2
sed 's/linear-a@1/linear-a@2/' ~/.orca-planner/workflows/linear@1.yaml > linear.yaml
uv run orca-planner workflow edit linear --from linear.yaml --user --yes
# Warning: 2 step(s) have no prompt yet: b, c
```

In the GUI the problems card lists each step "has no prompt yet", and saving the prompt in the
Inspector does both writes for you.

## Where the image goes

An SVG with drawn shapes and text is parsed locally, with no network call. Every other image
(and an SVG with no shapes, after it is rasterised) is sent to the configured vision model.
Image never leaves the machine except to the configured model provider. The image is not stored
or logged; only the extracted workflow and steps are saved.

Configure the provider (the only one supported is `anthropic`):

| Setting | Environment / `--env-file` | `.orca-planner/config.toml` | Default |
| --- | --- | --- | --- |
| provider | `ORCA_PLANNER_VISION_PROVIDER` | `[vision] provider` | unset: raster images fail with `vision_unavailable` |
| model | `ORCA_PLANNER_VISION_MODEL` | `[vision] model` | `claude-sonnet-5-5` |
| API key | `ANTHROPIC_API_KEY` | — (never stored in config) | — |

The SDKs are optional extras:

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
| `no_workflow_found` | 1 | No task, decision or approval node was found. Try a clearer image, or `--diagram`. |
| `vision_unavailable` | 1 | A raster image (or a shapeless SVG) with no provider, no API key, no SDK, no rasteriser, or a failed provider call (`metadata.reason`). |
| `workflow_exists`, `step_exists` | 1 | The id is taken; pass another `--id`. |
| `confirmation_required` | 2 | A save without `--yes`. |
| `incomplete_step` | 1 | `plan create` from a workflow whose steps have empty prompts. |

```sh
uv run orca-planner import --path missing.png --dry-run    # unreadable_image, exit 2
echo hi > notes.txt
uv run orca-planner import --path notes.txt --dry-run      # unsupported_image_format, exit 1
uv run orca-planner import --path tests/fixtures/images/one-decision.png --dry-run
                                                           # vision_unavailable (no provider), exit 1
```

## For developers

The feature lives in the `workflow` bounded context, behind ports, so the domain and
application layers import no SVG, HTTP or provider code:

| Piece | Where |
| --- | --- |
| `DiagramImage`, `ImageFormat` (content-based detection) | `bounded_context/workflow/domain/entities/diagram_image.py` |
| `ExtractedDiagram`, `ExtractedNode`, `ExtractedEdge`, `ShapeKind`, `ImportWarning` | `bounded_context/workflow/domain/entities/extracted_diagram.py` |
| Factory: extracted diagram → workflow + placeholder steps | `bounded_context/workflow/domain/services/image_import.py` |
| Ports (`ISvgDiagramReader`, `IVisionDiagramReader`, `IImageRasterizer`) | `bounded_context/workflow/application/ports/i_diagram_reader.py` |
| Adapters (SVG, vision, Cairo rasteriser, Mermaid reader) | `bounded_context/workflow/infrastructure/outbound/` |
| Command and wiring | `interfaces/cli/commands/import_commands.py`, `interfaces/cli/bootstrap.py` |

Reading order: a parseable SVG uses the SVG reader only; an SVG with no shapes is rasterised
and sent to the vision reader; a raster image goes to the vision reader. Steps are written
before the workflow, and a failed write removes what the command already wrote.

### How it is verified

Tests use committed fixtures in `tests/fixtures/images/` (`linear.svg`, `one-decision.png`,
`hexagon.svg`, `blank.svg`, `malformed.svg`, `entity.svg`) and a stub vision reader and
rasteriser wired through the composition root, so no test calls a provider. They cover the
linear SVG (zero vision calls), the PNG with one decision (branch labels, one vision call),
the error cases above, `--dry-run` writing nothing, `--diagram`, id rules, unknown shapes,
`incomplete_step` and the privacy sentence in these docs.

```sh
uv run pytest tests/test_image_import.py tests/test_image_import_domain.py
uv run pytest
uv run ruff check .
uv run ruff format --check src tests
uv run mypy
uv run lint-imports
```

`lint-imports` keeps the contract "Workflow domain and application do not import the diagram
parser". A real provider call is not part of the test suite; it needs a key and the `vision`
extra.
