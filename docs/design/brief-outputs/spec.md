# Specification: `brief-outputs`. Tell executors where to write outputs, and keep them out of the plan store

Status: refined (specify@2) · 2026-12-14 · step `specify` of task `brief-outputs`
Inputs: intake `request.md`, `acceptance_criteria.md` (AC1–AC5 with observable checks), `requested_cases.md` (cases A–E).
Method: sdd-workflow (spec, then tests, then code) with ddd-hexagonal-python (dependencies point inward,
handlers return DTOs, adapters end in `Adapter`, typed errors rooted in `raised.AppException`).

Where this spec quotes the user, it keeps their words in quotation marks or code. Everything else
refines those words and never contradicts them. Where today's code contradicts an assumption of the
request, §3 says so and §5 records the decision that resolves it.

---

## 1. Problem and goal (user's wording)

- Problem: "A brief lists every input as an absolute path inside the coordinator's plan store
  (`<project>/.orca-planner/tasks/<id>/evidence/<step>/<assignment>/...`). For outputs it only says
  "Hand back these outputs by name: ..." [...] It never says where to write them. Two Orca workers
  (design and verify) copied the input pattern and wrote straight into `evidence/<step>/<assignment>/`
  of the coordinator's checkout, outside their own worktree."
- Goal: "The coordinator must be able to know, from what the worker reports, the whole of the
  worker's work (every output and where it lives: a file, a directory or a commit on a branch) so it
  can hand it to the next step without re-deriving or copying it. Today outputs that are code come
  back as free text ("branch@sha (files)") and the coordinator retypes them into later instructions."

## 2. Bounded contexts, layers and ubiquitous language

### 2.1 Contexts touched

| Context | Package | Role in this change |
|---|---|---|
| **Workflow** | `bounded_context/workflow` | Owns the brief layout: `Step definition`, `BriefContext`, the domain service `render_brief` (`domain/services/brief.py`). R1 and R2 live here. |
| **Planning** | `bounded_context/planning` | Owns `Task` (aggregate root), `Step`/`Attempt` (entities), `Evidence` (value object), `CompleteStep`/`WorkflowHandler` (application), `IEvidenceArchive` (outbound port), `EvidenceArchive` (persistence adapter), `BriefDto` and `WorkflowBriefRenderer` (the adapter that feeds the workflow brief). R3 and R5 live here. |
| Shared exceptions | `orca_planner/exceptions` | Typed errors (`planning_errors.py`). R3 adds one. |
| CLI interface | `interfaces/cli` | Delivery only: renders the new error and the new `--json` field. No new command or option. |
| Skill guide (docs) | `skill_guides/orca-planner/references/{steps,orca}.md`, `skills/orca-planner/SKILL.md` | Agent-facing contract (R4). |

No new bounded context. Planning already depends on Workflow's brief renderer through
`WorkflowBriefRenderer` (planning infrastructure), which is the only place the two meet; that
direction does not change.

### 2.2 Model elements

| Element | Kind | Context · layer | Change |
|---|---|---|---|
| `Step definition` (`outputs: tuple[str, ...]`) | Entity (versioned) | workflow · domain | Not changed. Its `outputs` decide whether the new text appears. |
| `BriefContext` | Value object | workflow · domain | Not changed. |
| `render_brief` | Domain service (pure function) | workflow · domain | **Changed**: when `step definition.outputs` is non-empty, two fixed constraint bullets follow "Hand back these outputs by name: ..." (R1, R2). `SECTIONS` unchanged. |
| `render_decision_brief` | Domain service | workflow · domain | Not changed (a decision has branches, not outputs). |
| `Task` | Aggregate root | planning · domain | Not changed. `brief_inputs`, `artifacts`, `complete` keep their behaviour. |
| `Step`, `Attempt` | Entities (in `Task`) | planning · domain | Not changed. |
| `Evidence` (`outputs: dict[str, str]`) | Value object | planning · domain | Not changed: an output stays a string. No stored format change. |
| `CommitReference` | **New value object** (`branch`, `commit`) with `parse(text) -> CommitReference \| None` | planning · domain (`domain/entities/commit_reference.py`, next to `Evidence`; the context has no `value_objects/` package) | Recognises the exact form `branch@sha` in an output string (R5). Pure, no I/O, no git call. |
| `WorkflowHandler` / `CompleteStep` | Command handler / command | planning · application | Not changed: it already calls `archive.keep(...)` before opening the transaction, so a refusal there saves nothing. |
| `IEvidenceArchive` | Outbound port | planning · application/ports | **Docstring changed**: `keep` refuses an output inside the plan store. Signature unchanged. |
| `EvidenceArchive` | Persistence adapter | planning · infrastructure/outbound/persistence | **Changed**: refuses any existing output that resolves inside the plan store (R3); validates every output before copying any. (Name lacks the `Adapter` suffix; renaming is out of scope, §7.) |
| `OutputInTaskStore` | **New typed error** (`InfrastructureException`, code `output_in_task_store`) | exceptions | Message names the output, the path and the fix; `metadata` = `output`, `path`, `store` (R3). |
| `BriefDto` | DTO | planning · application/dtos | **Gains** `upstream_commits: dict[str, dict[str, CommitDto]]` (`CommitDto` = `branch`, `commit`), filled from `upstream_outputs` via `CommitReference.parse` (R5). |
| `WorkflowBriefRenderer` | Adapter | planning · infrastructure/outbound/workflow | **Changed**: an upstream output (and a step definition input bound to it) that parses as a commit is rendered as the raw value followed by `(commit SHA on branch BRANCH)` (R5). |
| `step complete`, `step brief`, `step definition brief` | CLI commands | interface | No signature change. Error rendering and `--json` gain only what is above. |

### 2.3 Ubiquitous language: terms that mean different things in two contexts (flagged)

| Term | Meaning A | Meaning B | Rule in this spec |
|---|---|---|---|
| **output** | *Workflow*: a **declared output name** of a step definition (`Step definition.outputs`, e.g. `specification`). | *Planning*: an **output reference**, the string reported for that name at `step complete` (`Evidence.outputs[name]`: a path, `branch@sha`, or text). | "Output name" for A, "output reference" for B. The brief speaks of names; R3 and R5 act on references. |
| **store** | *Planning*: the **plan store** (`--store`, `ORCA_PLANNER_STORE`; a folder for the file backend, a database file for sqlite whose parent folder holds `tasks/`). | *Workflow*: the **workflow store** (project and user layers of step definitions and workflows). | "Plan store" always. R3's guard covers `<plan-store root>/tasks/` (where `EvidenceArchive.tasks` points, for both backends); the workflow store is not involved. |
| **constraint** | *Workflow*: a bullet of the brief's `Constraints` section (`BriefContext.constraints`, `Step definition.writes`, ...). | *Request*: a rule the implementation must keep (the request's "Constraints"). | §6 lists request constraints; "constraint bullet" names brief text. |
| **brief** | *Step brief*: the full message an executor receives (decision `Keep the name brief; define it once`). | *Decision brief*: the message for an agent that resolves a decision. | Only step briefs change. "Every brief" in AC1/AC2 means every **step** brief that has outputs (§5 D1). |
| **commit** | *Git*: an object named by a sha. | *Orca / skill text*: "commit" as the act of recording work. | `CommitReference` means only the git object: a branch name plus a sha. |
| **evidence** | *Planning*: `Evidence` (outputs, criteria, GUI notes) recorded by `step complete`. | *Filesystem*: the archive folder `tasks/<id>/evidence/<step>/<assignment>/`. | "Evidence archive" for the folder. |

## 3. What exists today (checked in code, 2026-12-14)

1. `render_brief` (`workflow/domain/services/brief.py`) appends one bullet,
   `Hand back these outputs by name: <names>`, to `Constraints` when `step definition.outputs` is non-empty.
   Nothing else about outputs. `step definition brief` (preview) and `step brief` both use it.
2. **The request assumes "`step complete` refuses an output inside the plan store". It does not.**
   `EvidenceArchive.keep` treats an existing output that resolves inside `<root>/tasks` as
   "already archived" and stores that path unchanged (`evidence_archive.py`, the
   `source.is_relative_to(self.tasks)` branch). The only refusal is for a **directory that contains**
   the plan store (`StoreError`, "it contains the plan store, so it would be copied into itself").
   The noesis gotcha `Orca workers write outputs into the coordinator's plan store` confirms it:
   "step complete then archives onto itself". So AC3's refusal is **new behaviour**, not a message
   change; the existing directory-contains-store refusal is kept as is.
3. Two existing guard tests rely on today's acceptance:
   - `tests/test_evidence.py::test_e_old_layout_paths_still_resolve` completes with an output path
     inside `tasks/csv/evidence/...` and expects it kept. Under AC3 it must be refused. Its intent
     ("Outputs already archived with the old layout are read as they are", decision
     `Flat evidence layout: single file at assignment root`: "Old stored paths still resolve") is
     about **reading** stored paths, which AC3 does not touch. See §5 D3.
   - `tests/test_evidence_layout.py::test_old_layout_copy_keeps_its_path_when_the_source_is_live`
     passes a source **outside** the store; it is unaffected.
4. The current loop in `keep` copies outputs one by one, so a refusal on a later output would leave
   earlier copies behind. AC3 says "nothing is archived", so validation must precede any copy.
5. `StoreError.next_steps` says "Check the database path and permissions, then retry.": the wrong fix
   for this case, hence a new typed error (§5 D2).
6. Upstream outputs reach a dependent brief twice: as `Inputs` (step definition inputs bound by name, via
   `Task.artifacts`) and as `Constraints` bullets `Upstream <step> produced <name>: <value>`
   (`WorkflowBriefRenderer`). Both print the reference verbatim.
7. `skills/orca-planner/SKILL.md` does not describe the brief's content (only the trigger phrase
   "brief this step"), so it needs no change; `steps.md` and `orca.md` do (R4).

## 4. Requirements

Each requirement names its bounded context and layer. IDs are stable for the tests and verification.

### R1. Where outputs go, inputs read-only, plan store untouched (AC1) — Workflow · domain

- R1.1 When a step's step definition declares one or more outputs, `render_brief` adds, in `Constraints`,
  directly after `Hand back these outputs by name: ...`, this fixed bullet (exact text):

  > Write each output inside your own worktree or a temporary folder. Inputs are read-only: do not change them or write next to them. Write nothing under the plan store (the `.orca-planner/` folder that holds your inputs, or any other).

- R1.2 The text is fixed: it contains no task data and no path, so the brief stays deterministic and
  the domain service stays free of filesystem knowledge (rendering twice is byte-identical).
- R1.3 It is the same for every step with outputs, in `step brief` (text and `--json` `content`) and
  in `step definition brief`.

### R2. How to report each output (AC2) — Workflow · domain

- R2.1 In the same condition, directly after the R1.1 bullet, this fixed bullet (exact text):

  > Report each output by its name: a file or directory as its absolute path, code as `branch@sha` (the branch name, `@`, and the full sha of the commit that holds it), with nothing else in the value.

- R2.2 "Every brief" is read together with AC4: every step brief that has outputs (§5 D1).

### R3. Refuse an output inside the plan store (AC3) — Planning · infrastructure (adapter), exceptions

- R3.1 `EvidenceArchive.keep` refuses an output reference that names an **existing** path whose
  resolved form lies inside `<plan-store root>/tasks/` (`self.tasks`), whichever task, step or
  assignment folder it is in. It raises `OutputInTaskStore`.
- R3.2 Message (text mode and `--json` `error.message`), exact form:

  > Output 'NAME' is PATH, inside the plan store PLANS. Move it out of the plan store (into your worktree or a temporary folder) and run step complete again.

  where PATH is the absolute resolved path and PLANS the absolute `tasks/` folder. `metadata`:
  `output`, `path`, `store`. `next_steps`: `("Move the output outside the plan store, then run step complete again.",)`. Error code `output_in_task_store`; exit code non-zero (the CLI's usual code for an `InfrastructureException`).
- R3.3 Nothing is archived and nothing is recorded: `keep` checks **every** output (R3.1 and the
  existing directory-contains-store check) before it copies any; the handler calls `keep` before the
  write transaction, so the step stays `claimed` and the task is not saved.
- R3.4 Kept unchanged: references that are not existing paths (text, `none`, URLs, `branch@sha`),
  a retry whose source is gone (reuse of the earlier copy), the flat/nested layout, the
  directory-contains-store `StoreError`, and reading stored in-store paths in briefs.
- R3.5 The port docstring (`IEvidenceArchive.keep`) states the refusal.

### R4. Documentation — Skill guide (docs)

- R4.1 `skill_guides/orca-planner/references/steps.md`, `brief` bullet: the brief tells the executor
  where to write outputs and how to report them (R1, R2). `Evidence` section: an output inside the
  plan store is refused with `output_in_task_store` (move it, complete again); a `branch@sha` output
  is kept as text and shown to dependent briefs as a commit; `--json` of `step brief` gains
  `upstream_commits`.
- R4.2 `skill_guides/orca-planner/references/orca.md`, worker side (`worker_done` bullet of
  Dispatch): workers write outputs in their own worktree or a temp folder, never in the coordinator's
  plan store; `worker_done` reports each output as an absolute path or `branch@sha`, and the
  coordinator passes those values to `step complete` unchanged.
- R4.3 `skills/orca-planner/SKILL.md`: no change (it does not describe the brief, §3.7).

### R5. Commit output rendered in a dependent brief (AC5) — Planning · domain (value object), application (DTO), infrastructure (renderer adapter)

Included (§5 D4).

- R5.1 `CommitReference.parse(text)` returns `CommitReference(branch, commit)` when the whole
  stripped text matches `^(?P<branch>[^\s@~^:?*\[\\/.][^\s@~^:?*\[\\]*)@(?P<commit>[0-9a-f]{7,40})$`
  (a git-valid branch not starting with `/` or `.`, then `@`, then 7–40 lowercase hex), else
  `None`. Free text such as `branch@sha (files)` stays text. No git call, no validation that the
  commit exists.
- R5.2 `BriefDto` gains `upstream_commits: dict[str, dict[str, CommitDto]]` (step → output name →
  `{branch, commit}`), only for upstream outputs that parse. `--json` of `step brief` gains this key;
  every existing key and value is unchanged (`tests/snapshots/step_brief_keys.json` gains one entry).
- R5.3 `WorkflowBriefRenderer` renders such a reference as the raw value followed by
  ` (commit SHA on branch BRANCH)`, both in the `Inputs` subsection of a bound input and in the
  `Upstream STEP produced NAME: ...` bullet. The raw value is kept, so existing briefs only gain text.
- R5.4 Stored tasks and evidence are unchanged: the reference is stored as the string the
  coordinator gave; recognition happens when a brief is read.

## 5. Decisions (each needs no further input unless the coordinator overrides it)

- **D1. New text goes in `Constraints`, not a new section.** Two bullets after the existing
  "Hand back..." bullet keep `SECTIONS` and every existing line unchanged (constraint: "existing
  briefs only gain text, no section is renamed or removed"), and appear only when outputs exist, so
  AC4 holds by construction. Alternative (a new `Outputs` section) is also allowed by the constraint
  but adds a heading to every output brief for two sentences.
- **D2. New typed error `OutputInTaskStore` (code `output_in_task_store`)**, not `StoreError`:
  its `next_steps` must name the fix (AC3), and `StoreError`'s say "Check the database path". The
  case was accepted before, so no existing error code changes (`--json` only gains).
- **D3. The refusal is new behaviour (§3.2), and it covers any existing path under `tasks/`,
  including the step's own assignment folder** (exactly where the design and verify workers wrote).
  `test_e_old_layout_paths_still_resolve` is **amended**, keeping its intent: it seeds the old-layout
  copy under `evidence/intake/a1/request/request.md`, completes with a live source **outside** the
  store named `request.md` (the adapter returns the old-layout path, as
  `test_old_layout_copy_keeps_its_path_when_the_source_is_live` shows), and asserts the brief still
  reads that old path. This is the only existing test whose expectation changes; the change must be
  stated in the implementation report. Consequence: a coordinator that re-sends the archived path
  (instead of the worker's path) is refused with the fix; re-sending the worker's path, even after
  the worktree is gone, stays idempotent (`unchanged`).
- **D4. Add the commit output kind as a read-time interpretation, not a stored kind.** The request
  makes it optional; the goal ("a file, a directory or a commit on a branch ... without re-deriving or
  copying it") is only met with it. Recognising `branch@sha` when a brief is read needs no change to
  `Evidence`, stored tasks or the archive (constraint: "No change to the evidence archive layout or to
  stored tasks"), and AC5 becomes testable (case E).
- **D5. The rule lives in the adapter, not the domain.** "Inside the plan store" is a filesystem
  fact the domain cannot know (dependencies point inward); the `Task` aggregate keeps treating an
  output reference as an opaque string. The application handler already orders the archive call
  before the transaction (R3.3).

## 6. Constraints

From the request (verbatim):

- C1 "The brief stays deterministic; existing briefs only gain text, no section is renamed or removed."
- C2 "No change to the evidence archive layout or to stored tasks."
- C3 "`--json` of every command only gains fields."
- C4 "mypy strict, ruff, import-linter contracts kept. No new dependency."

Carried from prior decisions and conventions (noesis, cited by title):

- C5 `Keep the name brief; define it once`: do not rename "brief"; the one-sentence definition in
  guides stays as is; snapshot tests guard `step brief --json` keys (they gain `upstream_commits`).
- C6 `Flat evidence layout: single file at assignment root`: layout unchanged; old stored paths still
  resolve; re-archive idempotent when bytes are identical. The change to `keep` is a pre-check only.
- C7 `Orca workers write outputs into the coordinator's plan store` (gotcha, plan-workspace): the
  failure this request fixes; its manual workaround stays valid and becomes unnecessary.
- C8 `orca-planner features are implemented with feature-tdd@3 and the DDD hexagonal skill`:
  tests first; typed errors rooted in `raised.AppException`; domain free of I/O; import-linter
  contracts "Workflow core is independent of frameworks, YAML and planning" and both
  "dependencies point inward" contracts hold (`CommitReference` lives in planning, not workflow).
- C9 `Workflow write limits block guide edits; evidence is unverified`: the implementing step definition must be
  allowed to write `skill_guides/**` (R4); `branch@sha` recognition (R5) does not verify the commit.

## 7. Out of scope

- Verifying that a reported path, branch or commit exists, or that the commit is on the branch.
- Storing an output kind in `Evidence` or the task (`Evidence.outputs` stays `dict[str, str]`), and
  any migration of stored tasks or archives.
- Changing the evidence archive layout, the flat/nested rules, or retry/idempotency behaviour.
- Telling the worker the concrete plan store path in the brief (the text is fixed, R1.2).
- Refusing writes at run time (sandboxing workers, file permissions on the plan store).
- Decision briefs (`render_decision_brief`) and the coordinator prompt (`coordinator_prompt@1`).
- Renaming `EvidenceArchive` to `...Adapter`, and other refactors of touched files.
- Short-sha or non-hex commit forms, tags, remote refs (`origin/x@sha` is accepted as a branch name
  only because `/` is allowed inside a branch), and `branch@sha (files)` free text (stays text).
- `skills/orca-planner/SKILL.md` (no brief description there, §3.7).

## 8. Acceptance criteria → verification

| AC (user's wording) | Verification | Test case |
|---|---|---|
| AC1 "Every brief with outputs says where to write them (inside the executor's own worktree or a temporary folder), that inputs are read-only, and that the plan store must not be written." | Unit (workflow domain): `render_brief` of a step definition with outputs contains the R1.1 bullet verbatim, after the "Hand back..." bullet; rendering twice is byte-identical. CLI: `step brief --json` `content` and text output of a feature-tdd step with outputs contain it; `step definition brief` too. | A |
| AC2 "Every brief says how to report each output: an absolute path, or `branch@sha` for code." | Same briefs contain the R2.1 bullet verbatim, right after R1.1. | A |
| AC3 "`step complete` with an output inside the plan store is refused with an error that names the path and the fix; nothing is archived." | CLI: claim, then `step complete --output NAME=<path under .orca-planner/tasks/<id>/evidence/<step>/<assignment>/>` plus a second valid output outside the store: exit non-zero, `error.code == "output_in_task_store"`, `error.message` contains the absolute path and "Move it out of the plan store", `metadata.path` equals it; afterwards the step is still `claimed` (task show), and the evidence folder holds no new file (the valid output was not copied). Adapter unit test: same with `EvidenceArchive.keep` raising and leaving `base` without the other output. | C |
| AC4 "A brief with no outputs is unchanged." | Snapshot: brief of a step/step without outputs equals a golden captured from `main` before the change (byte-identical); the brief contains neither new bullet. | B |
| AC5 "If the spec adds a commit output kind: a later step's brief shows the branch and commit, not free text." | CLI: complete an upstream step with an output `feat/x@<40-hex>`; the dependent step's `step brief --json` has `upstream_commits[<step>][<name>] == {"branch": "feat/x", "commit": "<sha>"}` and `content` shows `(commit <sha> on branch feat/x)` in `Inputs` and the `Upstream ... produced` bullet; free text `feat/x@abc1234 (files)` yields no entry. Unit: `CommitReference.parse` accepts/rejects the R5.1 cases. | E |
| Regression for AC3: path outside the store still archived | CLI: complete with a worktree file outside the store: archived at `evidence/<step>/<assignment>/<file>`, brief inputs point there (existing `test_outputs_outlive_the_worktree` plus a new assertion), retry after removing the worktree is `unchanged`. | D |
| C1 deterministic, only gains text | Diff of a golden output brief before/after shows only the two added lines; `SECTIONS` unchanged. | A, B |
| C2 archive layout and stored tasks unchanged | `tests/test_evidence_layout.py` passes unchanged; storage tests pass unchanged; `test_e_old_layout_paths_still_resolve` amended per D3 and still asserts the old path reads. | D |
| C3 `--json` only gains | `tests/test_cli_contract.py` and `tests/snapshots/step_brief_keys.json` (one key added, none removed). | E |
| C4 quality gates | `uv run mypy --strict`, `ruff check`, `ruff format --check`, `lint-imports` pass; `pyproject.toml` dependencies unchanged. | — |

Requested cases (user's labels) map one to one: A → R1, R2; B → AC4; C → R3; D → R3.4 regression;
E → R5 (added, per D4). No other cases were requested; the unit tests above are the same cases at the
domain/adapter level.

## 9. Ambiguities resolved here (for the coordinator to override if wrong)

1. "check what exists today, keep the refusal": no refusal exists for an in-store output (§3.2);
   R3 adds it and keeps the existing directory-contains-store refusal (D3).
2. "Every brief says how to report each output" vs AC4: only briefs with outputs (D1, R2.2).
3. "the plan store" for the file backend is the `--store` folder, for sqlite the database's parent
   folder; R3 guards `tasks/` under it, which is where every archive and every brief input lives.
4. One existing guard test changes its setup (D3); every other existing test must pass unchanged.

## 10. Files expected to change

- `src/orca_planner/bounded_context/workflow/domain/services/brief.py` (R1, R2)
- `src/orca_planner/bounded_context/planning/infrastructure/outbound/persistence/evidence_archive.py` (R3)
- `src/orca_planner/bounded_context/planning/application/ports/i_evidence_archive.py` (docstring, R3.5)
- `src/orca_planner/exceptions/planning_errors.py` (`OutputInTaskStore`)
- `src/orca_planner/bounded_context/planning/domain/entities/commit_reference.py` new (R5.1)
- `src/orca_planner/bounded_context/planning/application/dtos/brief_dto.py` (R5.2)
- `src/orca_planner/bounded_context/planning/infrastructure/outbound/workflow/workflow_adapter.py` (R5.3)
- `tests/` (cases A–E, D3 amendment, `snapshots/step_brief_keys.json`)
- `skill_guides/orca-planner/references/steps.md`, `skill_guides/orca-planner/references/orca.md` (R4)
