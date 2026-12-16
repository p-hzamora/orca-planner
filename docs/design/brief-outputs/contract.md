# Contract: `brief-outputs`, step `contract` (contract@2)

Status: sealed after design review (see §9, attached) · 2026-12-14 · designed by python-suite:ddd-architect
(ddd-hexagonal-python), reviewed by python-suite:ddd-reviewer in design-review mode.
Inputs: `specification` (spec.md, R1–R5, D1–D5, C1–C9), `decomposition` (decomposition.md), test
designs (test_designs.md, cases A–E). Interfaces only: nothing here is implemented.
Once sealed, this contract changes only by reopening step `contract`.

## §0 Final write sets and child bindings

### Outer steps

| Step | Final writes | Differs from decomposition |
|---|---|---|
| `contract` | `docs/design/brief-outputs/contract.md` (this file, on the contract branch) | no |
| `tests` | `tests/test_evidence.py`, `tests/test_steps.py`, `tests/test_evidence_layout.py`, new `tests/test_commit_reference.py`, `tests/snapshots/step_brief_keys.json`, new `tests/snapshots/brief_no_outputs.txt` | no |
| `impl.impl` | union of the children's `src/**` writes | no |
| `integrate` | `skill_guides/orca-planner/references/steps.md`, `skill_guides/orca-planner/references/orca.md`, as one separate docs commit after the merges and before `verify` | **yes** |
| `verify` | none | no |
| `docs` | `docs/**`, `README.md` | no |
| `conclude`, `sync`, `merge`, `finish` | none | no |

- **Gap G1 (R4 docs) resolved.** No step could write `skill_guides/**`. `integrate` gets the write,
  as the decomposition recommended. Its brief must say: edit only these two files, and edit nothing
  under `src/` or `tests/` except to resolve merge conflicts. `skills/orca-planner/SKILL.md` is not
  touched (spec R4.3).
- **Existing tests.** `tests/test_steps.py:198` asserts
  `"- Hand back these outputs by name: lint_report" in content`, a substring check, so it still
  passes. No other test holds a golden brief that has outputs. The one existing test expected to
  change is `test_e_old_layout_paths_still_resolve` (spec D3, owned by `tests`). This is a claim, not
  a check: `tests` must run the full existing suite against its new tests and list in its evidence
  every existing test whose expectation changed (F-6).
- **Amended D3 test.** The old-layout copy seeded at `evidence/intake/a1/request/request.md` and the
  live source outside the store must hold **identical bytes**; otherwise `keep` overwrites the copy
  and the "reads the old path" assertion changes meaning.

### `impl.impl` children

Write sets as in the decomposition. Every child declares `reads_forbidden: tests/**` and reports its
output as `branch@sha`.

| Child | Requires | Final writes | Bindings (input ← step.output) | Output |
|---|---|---|---|---|
| `d-brief` | none | `src/orca_planner/bounded_context/workflow/domain/services/brief.py` | request ← `intake.request`; contract ← `contract.contract`; specification ← `specify.specification` | `brief_bullets` |
| `d-commit` | none | new `src/orca_planner/bounded_context/planning/domain/entities/commit_reference.py` | same three | `commit_reference` |
| `i-archive` | none | `.../planning/infrastructure/outbound/persistence/evidence_archive.py`, `.../planning/application/ports/i_evidence_archive.py`, `src/orca_planner/exceptions/planning_errors.py` | same three | `archive_guard` |
| `a-brief-dto` | `d-commit` | `.../planning/application/dtos/brief_dto.py` | the three, plus commit_reference ← `d-commit.commit_reference` | `brief_dto` |
| `i-renderer` | `a-brief-dto` | `.../planning/infrastructure/outbound/workflow/workflow_adapter.py` | the three, plus brief_dto ← `a-brief-dto.brief_dto`, commit_reference ← `d-commit.commit_reference` | `brief_renderer` |
| `cli-brief` | `a-brief-dto` | `src/orca_planner/interfaces/cli/responses/brief_response.py` | the three, plus brief_dto ← `a-brief-dto.brief_dto` | `brief_response` |
| `impl-join` | `d-brief`, `i-archive`, `i-renderer`, `cli-brief` | none (merge commits only) | the three, plus brief_bullets ← `d-brief.brief_bullets`, archive_guard ← `i-archive.archive_guard`, brief_renderer ← `i-renderer.brief_renderer`, brief_response ← `cli-brief.brief_response` | `implementation` |

- Bindings are explicit because `step split` children inherit the parent's bindings, so a sibling's
  output is refused unless bound by name (gotcha "step split: children inherit parent bindings").
- `request ← intake.request` is expected to be `impl.impl`'s own binding; copy it from
  `step show brief-outputs impl.impl`, not from this table.
- Update `docs/design/brief-outputs/impl-children.json` with these bindings before `step split`.
  No write set moved.
- The two `impl.impl` done-when checks must appear verbatim on `impl-join`; copy them from the task.

## §1 Spec statements checked against the code

| # | Spec statement | Code fact | Resolution |
|---|---|---|---|
| S-1 | §2.2/§10: CLI changes only in error rendering; `brief_response.py` not listed. | `BriefResponse(Response)` is built by `BriefResponse.model_validate(dto)` (`step_commands.py:102`). `Response` has `from_attributes=True` and no `extra="forbid"`, so a DTO field without a response field is silently dropped from `--json`. | `BriefResponse` gains the field (§2.7, child `cli-brief`). Spec §10 is incomplete. |
| S-2 | `Evidence` is a value object "next to" the new module. | `Evidence` is `@dataclass(frozen=True, slots=True, kw_only=True)` inside `domain/entities/step.py`. | `CommitReference` gets its own module in the same package. |
| S-3 | R3.2: "the CLI's usual code for an `InfrastructureException`". | `exit_code_for` returns `USAGE (2)` only for `InterfaceException`; everything else `FAILURE`. | **Exit code is 1.** Tests assert 1. |
| S-4 | R5.3/§3.6: Inputs come from `Task.artifacts` alone. | `StepBriefHandler.handle` merges `imported.inputs` (plan imports) into `brief.inputs` after `from_task`. | The renderer annotates every value of `brief.inputs` by parsing it; a plan-imported commit gets the text note but no `upstream_commits` entry (Q-002). |
| S-5 | R5.1: the branch is "git-valid". | The regex only excludes whitespace and `@ ~ ^ : ? * [ \`, and a leading `/` or `.`; it accepts `a..b`, `a//b`, trailing `/`, `x.lock`. | Spec wording kept. The regex quoted in R5.1 is the operative definition of "git-valid" here (the parenthesis in R5.1 describes the regex, and "no git call" rules out a stricter check). No requirement is weakened (D-010). |
| S-6 | In-store output is "already archived" and kept. | Confirmed: `keep` lines 97–99; directory-contains-store `StoreError` lines 100–105; `workflow_handler.py:116` calls `archive.keep(...)` before `uow.write()` at line 123. | The in-store branch is replaced by a refusal. |
| S-7 | `BriefDto` shape. | Pydantic `FrozenObject` (`frozen`, `from_attributes`, `extra="forbid"`); siblings use `= {}` defaults; `from_task` is a classmethod; mappers are `to_<x>_dto`. | Follow those patterns (§2.5). |
| S-8 | R2.1 says "full sha"; R5.1 accepts 7–40 hex. | Not a contradiction: the brief asks for the full sha, the read-time parser is lenient. | Kept. |

## §2 Contract elements

### 2.1 `render_brief` (child `d-brief`) — Workflow · domain service (pure)

Module `src/orca_planner/bounded_context/workflow/domain/services/brief.py`.
Signature unchanged: `def render_brief(step definition: Step definition, context: BriefContext, *, check_params: bool = True) -> str`.
`SECTIONS`, `BriefContext`, `render_decision_brief` unchanged.

New module constants (bullet bodies; `_bullets` adds the `- ` prefix; `Final` from `typing`):

```python
OUTPUTS_WRITE_WHERE: Final = (
    "Write each output inside your own worktree or a temporary folder. Inputs are read-only: "
    "do not change them or write next to them. Write nothing under the plan store (the "
    "`.orca-planner/` folder that holds your inputs, or any other)."
)
OUTPUTS_REPORT_HOW: Final = (
    "Report each output by its name: a file or directory as its absolute path, code as "
    "`branch@sha` (the branch name, `@`, and the full sha of the commit that holds it), with "
    "nothing else in the value."
)
```

Both strings are byte-identical to spec R1.1 and R2.1.

Placement, inside the existing `if step definition.outputs:` block:

```python
constraints.append(f"Hand back these outputs by name: {', '.join(step definition.outputs)}")
constraints.extend((OUTPUTS_WRITE_WHERE, OUTPUTS_REPORT_HOW))
```

Invariants: the two bullets appear iff `step definition.outputs` is non-empty, in this order, directly after
"Hand back" (upstream and GUI bullets stay before it, nothing existing moves); no task data or path;
rendering twice is byte-identical; a step definition without outputs renders byte-identical to `main`;
`step definition brief` and `step brief` both get them. Errors: none new.

### 2.2 `CommitReference` (child `d-commit`) — Planning · domain value object

Module `src/orca_planner/bounded_context/planning/domain/entities/commit_reference.py`.
Imports `re`, `dataclasses`, `typing` only. No I/O, no git call.

```python
COMMIT_PATTERN: Final = re.compile(
    r"^(?P<branch>[^\s@~^:?*\[\\/.][^\s@~^:?*\[\\]*)@(?P<commit>[0-9a-f]{7,40})$"
)


@dataclass(frozen=True, slots=True)
class CommitReference:
    branch: str
    commit: str

    @classmethod
    def parse(cls, text: str) -> CommitReference | None:
        """The reference when the whole stripped text is `branch@sha`, else None."""
```

- Positional (no `kw_only`): tests construct `CommitReference("main", "abc1234")`.
- Stdlib frozen dataclass, not the Pydantic `FrozenObject`: every value object and entity of the
  planning domain is a stdlib dataclass and no module of `planning/domain` imports Pydantic (D-009).
- `parse` applies `COMMIT_PATTERN.fullmatch(text.strip())`; `fullmatch` on stripped text neutralises
  the `$`-before-newline quirk.
- Pure, total (never raises), deterministic; does not check that the branch or commit exists; never
  changes the stored string.

Accept/reject cases (1–12 from test design E; 13–24 additions the tests should include):

| # | Input | Result |
|---|---|---|
| 1 | `feat/x@0123456789abcdef0123456789abcdef01234567` | accept: `feat/x`, 40-hex |
| 2 | `" main@abc1234 "` | accept: `main`, `abc1234` |
| 3 | `origin/x@abc1234` | accept: branch `origin/x` |
| 4 | `feat/x@abc1234 (files)` | reject (free text) |
| 5 | `main@ABC1234` | reject (uppercase) |
| 6 | `main@abc12` | reject (5 hex) |
| 7 | `/main@abc1234` | reject (leading `/`) |
| 8 | `.x@abc1234` | reject (leading `.`) |
| 9 | `/abs/path/file.md` | reject |
| 10 | `none` | reject |
| 11 | `https://h/x@abc1234` | reject (`:`) |
| 12 | `"main@" + "a"*41` | reject (41 hex) |
| 13 | `main@abc1234` | accept (7 hex) |
| 14 | `main@abcdef` | reject (6 hex) |
| 15 | `"main@" + "a"*40` | accept (40 hex) |
| 16 | `a.b-c_d@abc1234` | accept |
| 17 | `""` | reject |
| 18 | `"   "` | reject |
| 19 | `"main@abc1234\n"` | accept (stripped) |
| 20 | `"main@abc1234\nmore"` | reject |
| 21 | `main @abc1234` | reject (space) |
| 22 | `feat~x@abc1234` | reject (`~`) |
| 23 | `a@b@abc1234` | reject (`@` in branch) |
| 24 | `main@abc123g` | reject (non-hex) |

Known limit (D-003): `me@deadbeef` and `docs/a@abc1234` parse as commits; accepted, recognition is
read-time and only adds a note.

### 2.3 `OutputInTaskStore` (child `i-archive`) — Planning · shared exceptions (raised only by the Planning persistence adapter)

Module `src/orca_planner/exceptions/planning_errors.py`. Base `InfrastructureException`
(roots in `PlannerError` and `raised.AppException`).

```python
class OutputInTaskStore(InfrastructureException):
    __error_code__ = "output_in_task_store"
    next_steps = ("Move the output outside the plan store, then run step complete again.",)

    def __init__(self, output: str, path: str, store: str) -> None: ...
```

Arguments are strings, like the sibling exceptions (the module imports no `pathlib`). The adapter
passes `str(resolved)` and `str(self.tasks)`.

### 2.4 `IEvidenceArchive.keep` / `EvidenceArchive.keep` (child `i-archive`) — Planning · application port / infrastructure adapter

- Port `.../planning/application/ports/i_evidence_archive.py`: signature unchanged, docstring gains:

  > Refuses, before copying anything, an output that names an existing path inside the plan store
  > (`OutputInTaskStore`) or a directory that contains the store (`StoreError`). When it refuses,
  > nothing is copied.
  >
  > Raises: `OutputInTaskStore`, `StoreError`.

- Adapter `.../planning/infrastructure/outbound/persistence/evidence_archive.py`, signature unchanged:
  `def keep(self, task_id: str, step: str, assignment: str, outputs: dict[str, str]) -> dict[str, str]`.

**Pass 1 (validate, no filesystem writes).** For each `(name, reference)` in insertion order, apply
the candidate predicate shared with pass 2 (nonblank, no `"\n"`, `Path(reference).expanduser()`
exists; one private helper, suggested `_candidate(reference: str) -> Path | None`, so the passes
cannot diverge). Resolve it, then in this order:
1. `resolved.is_relative_to(self.tasks)` → raise `OutputInTaskStore(name, str(resolved), str(self.tasks))`
   (includes `self.tasks` itself and symlinks resolving into the store);
2. `resolved.is_dir() and self.tasks.is_relative_to(resolved)` → raise the existing `StoreError`,
   message unchanged.

The first offender in dict order wins, whichever kind.

**Pass 2 (copy, the existing loop).** The `is_relative_to(self.tasks)` "already archived" branch is
deleted (unreachable). The directory-contains-store raise moves to pass 1, not duplicated.
Unchanged: `_target`, `_earlier`, flat/nested rules, the `taken` set, retry reuse when the source is
gone, the `OSError` → `StoreError` translation.

**Guarantee.** No `mkdir`, `copytree` or `copy2` runs until pass 1 has accepted every output; a
refusal leaves the evidence folder byte-for-byte as it was, even when valid outputs precede the
offender. (An `OSError` during pass 2 can still leave earlier copies: existing behaviour, Q-003.)

**Error model.**

| Item | Value |
|---|---|
| Class / base | `OutputInTaskStore(InfrastructureException)` |
| Code | `output_in_task_store` |
| Message | `Output {output!r} is {path}, inside the plan store {store}. Move it out of the plan store (into your worktree or a temporary folder) and run step complete again.` |
| Metadata | `{"output": <name>, "path": <str of resolved path>, "store": <str of resolved tasks folder>}` |
| next_steps | `("Move the output outside the plan store, then run step complete again.",)` |
| CLI exit code | `1` (`ExitCode.FAILURE`) |
| Rendering | `emit_error` already prints `code`, `message`, `metadata`, `next_steps` for any `PlannerError`; no CLI change |

`{path}`/`{store}` are absolute resolved forms (tests compare with `inside.resolve()` and
`(tmp_path/".orca-planner/tasks").resolve()`). The existing directory-contains-store `StoreError`
(code `store_error`, exit 1) is unchanged.

**Effect on `CompleteStep`.** `WorkflowHandler` calls `keep` before `uow.write()`: a raise records
nothing, the step stays `claimed`, the task is not saved. No handler change.

### 2.5 `CommitDto`, `to_commit_dto`, `BriefDto.upstream_commits` (child `a-brief-dto`) — Planning · application/dtos

Module `src/orca_planner/bounded_context/planning/application/dtos/brief_dto.py`.

```python
class CommitDto(FrozenObject):
    branch: str
    commit: str


def to_commit_dto(reference: CommitReference) -> CommitDto: ...


def _upstream_commits(
    upstream: Mapping[str, Mapping[str, str]],
) -> dict[str, dict[str, CommitDto]]: ...


class BriefDto(FrozenObject):
    ...  # every existing field and its default unchanged
    upstream_commits: dict[str, dict[str, CommitDto]] = {}
```

- Shape: step id → output name → `{branch, commit}`; only upstream outputs whose value parses via
  `CommitReference.parse`; no parsing output → no entry; none at all → `{}`.
- `from_task` signature unchanged; adds `upstream_commits=_upstream_commits(upstream)` from the
  `upstream` it already holds (`task.brief_inputs(key)`).
- JSON: `{"intake": {"request": {"branch": "feat/x", "commit": "<sha>"}}}`.
- `upstream_outputs` unchanged (raw string always stays); derived at read time; nothing stored;
  persistence adapters unchanged; `DecisionBriefDto`, `StepBriefHandler` unchanged (`model_copy`
  keeps the field).

### 2.6 `WorkflowBriefRenderer.render` (child `i-renderer`) — Planning · infrastructure/outbound/workflow

Module `.../planning/infrastructure/outbound/workflow/workflow_adapter.py`.
Signature unchanged: `def render(self, brief: BriefDto) -> str`; `render_decision` unchanged.

```python
def _commit_note(branch: str, commit: str) -> str:
    """` (commit {commit} on branch {branch})`, with the leading space."""


def _annotated(value: str) -> str:
    """value.strip() + note when CommitReference.parse(value) matches; value unchanged otherwise."""
```

Format: `feat/x@<sha> (commit <sha> on branch feat/x)`; raw value kept, unparsed values unchanged.

- Upstream bullet: for each `dep`, `name`, look up `brief.upstream_commits.get(dep, {}).get(name)`;
  present → `Upstream {dep} produced {name}: {v.strip()}{_commit_note(...)}`; else current text.
- Inputs: `inputs = {k: _annotated(v) for k, v in brief.inputs.items()}` passed as
  `BriefContext.inputs` (covers plan imports, S-4). Expected: `### request\n\nfeat/x@{SHA} (commit {SHA} on branch feat/x)`.
- Invariant: every value of `brief.inputs` is an upstream output value bound by name or a plan
  import (Q-002); no other source fills `inputs`, so annotating every value annotates only outputs.
  If a later change adds a non-output input, it must bypass `_annotated` (F-9).
- Both paths share `_commit_note`. Imports `CommitReference` from the planning domain
  (infrastructure → domain, allowed). Deterministic; `brief.inputs` itself unchanged, so
  `brief["inputs"]["request"] == "feat/x@{SHA}"` holds (R5.4).

### 2.7 `CommitResponse`, `BriefResponse.upstream_commits` (child `cli-brief`) — CLI interface

Module `src/orca_planner/interfaces/cli/responses/brief_response.py`.

```python
class CommitResponse(Response):
    branch: str
    commit: str


class BriefResponse(Response):
    ...  # existing fields unchanged
    upstream_commits: dict[str, dict[str, CommitResponse]] = {}
```

- Field placed right after `upstream_outputs`. `BriefResponse.model_validate(dto)` unchanged; the
  interface owns `CommitResponse` (no import of `CommitDto`), like `DefinitionResponse`.
- `--json` gains exactly `upstream_commits` (`{}` when none); text mode unchanged.
- `tests/snapshots/step_brief_keys.json` (sorted list): new entry between `"step"` and
  `"upstream_outputs"`. `DecisionBriefResponse` unchanged.

### 2.8 Skill guide statements (step `integrate`) — documentation, no code

No signature. `integrate` writes exactly these statements; `verify` checks each with a `grep -n`
on the named file and attaches the matching lines.

| # | File, place | Statement (meaning, wording free) | `verify` grep |
|---|---|---|---|
| G-1 | `references/steps.md`, `brief` bullet | The brief tells the executor to write outputs in its own worktree or a temporary folder, that inputs are read-only and that nothing goes under the plan store. | `worktree or a temporary folder` |
| G-2 | `references/steps.md`, `brief` bullet | The brief tells the executor to report each output as an absolute path, or `branch@sha` for code. | `branch@sha` |
| G-3 | `references/steps.md`, `Evidence` section | An output inside the plan store is refused with `output_in_task_store`: move it out, complete again; nothing is archived. | `output_in_task_store` |
| G-4 | `references/steps.md`, `Evidence` section | A `branch@sha` output is kept as text and shown to dependent briefs as a commit. | `shown .* as a commit\|as a commit` |
| G-5 | `references/steps.md`, `Evidence` or `brief` | `--json` of `step brief` gains `upstream_commits`. | `upstream_commits` |
| G-6 | `references/orca.md`, Dispatch `worker_done` bullet | Workers write outputs in their own worktree or a temporary folder, never in the coordinator's plan store. | `plan store` |
| G-7 | `references/orca.md`, Dispatch `worker_done` bullet | `worker_done` reports each output as an absolute path or `branch@sha`; the coordinator passes those values to `step complete` unchanged. | `unchanged` |

`skills/orca-planner/SKILL.md` gets no statement (R4.3).

## §3 Unchanged

`Task`, `Step`, `Attempt`, `Evidence` (`outputs: dict[str, str]`), stored tasks and evidence layout;
`WorkflowHandler`, `CompleteStep`, `StepBriefHandler`, `ITaskReadRepository`, `IBriefRenderer`,
`file_adapter.py`, `sqlite_adapter.py`; `render_decision_brief`; CLI `bootstrap.py`, `errors.py`,
`output.py`, `exit_codes.py`; `pyproject.toml` (no dependency, no new import-linter contract);
`skills/orca-planner/SKILL.md`.

**Recorded exception.** `EvidenceArchive` and `WorkflowBriefRenderer` do not end in `Adapter`;
renaming is out of scope (spec §7).

## §4 Traceability

| Requirement / AC | Contract element | Test case |
|---|---|---|
| R1.1–R1.3, AC1 | §2.1 `OUTPUTS_WRITE_WHERE` + placement | A (+ `step definition brief` assertion in `tests/test_steps.py`) |
| R2.1, R2.2, AC2 | §2.1 `OUTPUTS_REPORT_HOW` | A |
| AC4, C1 | §2.1 invariants | B (golden from `main`) |
| R3.1, R3.2, AC3 | §2.3, §2.4 pass 1 | C (CLI, exit 1) + adapter twin in `tests/test_evidence_layout.py` |
| R3.3 | §2.4 guarantee | C (valid output listed first; folder unchanged; step `claimed`) |
| R3.4, C2, C6 | §2.4 pass 2 unchanged | D, `test_evidence_layout.py`, amended `test_e_old_layout_paths_still_resolve`, full existing suite (F-6) |
| R3.5 | §2.4 port docstring | review |
| R5.1 | §2.2 | E unit `tests/test_commit_reference.py` |
| R5.2, AC5, C3, C5 | §2.5, §2.7 | E (CLI); `test_step_brief_json_keys` |
| R5.3 | §2.6 | E (Inputs and bullet; `abc1234 (files)` stays text) |
| R5.4 | §2.5, §2.6 invariants | E |
| R4.1, R4.2 | `integrate` write set (§0), §2.8 G-1–G-7 | `verify` greps of §2.8 |
| C4 | all | `mypy --strict`, `ruff`, `lint-imports` at `impl-join` and `verify` |

## §5 Decisions

| ID | Decision | Chosen over | Rationale |
|---|---|---|---|
| D-001 | In-store rule in `EvidenceArchive.keep` as a validation pre-pass (spec D5). | New port method called by the handler; rule in `Task.complete`. | No port widening; no filesystem fact in the domain. |
| D-002 | New `OutputInTaskStore(InfrastructureException)`. | Reusing `StoreError`; `ApplicationException`. | Fix must be in `next_steps`; adapter is the raiser; exit 1 either way. |
| D-003 | `CommitReference` frozen positional dataclass in `planning/domain/entities`; lenient regex. | Copy in workflow; parsing in DTO/renderer; strict git validator. | One owner, one rule, no I/O; strict validation out of scope. |
| D-004 | `upstream_commits: dict[step, dict[output, CommitDto]]`, read-time. | Flat list; stored kind in `Evidence`. | Mirrors `upstream_outputs`; no migration (C2, spec D4). |
| D-005 | Bullets annotated from `brief.upstream_commits`; Inputs by parsing each value. | DTO-only; parse-only. | Plan imports merge after `from_task` (S-4); shared `_commit_note`. |
| D-006 | Interface owns `CommitResponse`. | Reusing `CommitDto`. | Same pattern as `DefinitionResponse`. |
| D-007 | Two bullets as constants in the existing `if step definition.outputs:` block (spec D1). | New `Outputs` section. | `SECTIONS` untouched; output briefs gain two lines only. |
| D-008 | R4 docs written by `integrate` (G1). | New docs step; guide edit in an impl child. | Only step without a write limit; same as plan-workspace. |
| D-009 | `CommitReference` is a stdlib frozen dataclass. | Pydantic `FrozenObject`/`ValueObject`. | Project convention: every planning domain type (`Evidence`, `Step`, `Task`, `Gate`, ...) is a stdlib dataclass and `planning/domain` imports no Pydantic; consistency within the context wins. Overrides the reviewer checklist item "value objects use the frozen Pydantic base" (F-1). |
| D-010 | Keep spec R5.1 wording; the quoted regex defines "git-valid". | Dropping the wording; a strict git ref validator. | Spec unchanged, so no coordinator sign-off needed; strict validation would need a git call (excluded by R5.1) (F-2). |
| D-011 | Defer renaming `EvidenceArchive` and `WorkflowBriefRenderer` to `...Adapter`. | Renaming here. | Spec §7 excludes the rename; surgical change. Follow-up: an enhancement-backlog item, owner the task's coordinator (F-4). |

## §6 Not changed by design

- Spec D3 consequence: re-sending an archived path is refused; re-sending the worker's path, even
  after the worktree is gone, is `unchanged`.
- Short shas, non-hex, tags, remote refs, `branch@sha (files)` free text are not commits.

## §7 Open questions (non-blocking)

- **Q-001.** `impl.impl` done-when text: copy it verbatim from the task onto `impl-join` (§0).
- **Q-002.** A commit imported from another task of a plan is annotated in text but absent from
  `upstream_commits` (S-4); extending the key to imports is a later task.
- **Q-003.** An `OSError` while copying output N can leave outputs 1..N-1 copied; existing behaviour,
  out of scope for AC3.

## §8 Architecture checks

| Decision | Skill rule | Observable evidence |
|---|---|---|
| D-001 | Infrastructure holds I/O rules; domain free of I/O | `evidence_archive.py` holds the check; `task.py`, `step.py` import nothing new |
| D-002 | Typed errors rooted in `raised.AppException`; inner layers know no exit codes | `OutputInTaskStore(InfrastructureException)`; no `ExitCode` import in `exceptions/` or `planning/` |
| D-003 | Value object immutable, equal by value; cross-context via ids/contracts | frozen dataclass, stdlib imports only; `lint-imports` passes ("Workflow core is independent of frameworks, YAML and planning", "Planning domain and application do not import the workflow context") |
| D-004 | Handlers/queries return DTOs, never entities | `BriefDto`, `CommitDto` are `FrozenObject`; no `CommitReference` field in `brief_dto.py` |
| D-005 | Adapters depend inward | `workflow_adapter.py` imports the planning domain; "Only the planning workflow adapter imports workflow domain services" passes |
| D-006 | Interface builds its own output models from DTOs | `CommitResponse(Response)`; `brief_response.py` imports nothing from `planning.application.dtos` |
| D-007 | Domain service pure | `brief.py` gains two constants and `Final` only |
| Naming | Infrastructure ends in `Adapter` | No new infrastructure class. Recorded exceptions (D-011): `EvidenceArchive` (`persistence/evidence_archive.py:18`) and `WorkflowBriefRenderer` (`workflow/workflow_adapter.py:243`); neither ends in `Service` |
| D-001 port | Port behaviour is testable for every implementation | `tests` adds a test parametrised over `IEvidenceArchive` implementations (today only `EvidenceArchive`): an in-store output raises `OutputInTaskStore` and copies nothing (F-8) |

## §9 Design review (python-suite:ddd-reviewer, design-review mode)

Review of this contract against ddd-hexagonal-python, the spec, the decomposition and the code.
Verdict: **approve with changes**; no blockers. Every finding is resolved below or listed as open.

Checks that passed: dependency rule and import-linter (the layers contract and the four forbidden
contracts named in §8 exist under those names in `pyproject.toml`; the new imports are allowed);
code facts `step_commands.py:102`, `responses/__init__.py:7`, `exit_codes.py:14`,
`evidence_archive.py:97–105`, `step.py:103`, `tests/test_steps.py:198`, `tests/test_evidence.py:94`,
`tests/snapshots/step_brief_keys.json`, `brief_dto.py:9`; spec coverage of R1–R3, R5, C1–C6, C9;
the R5.1 regex and the accept/reject table. Claims the reviewer did not check were checked after
the review: no `ExitCode` import in `exceptions/` or `planning/`; `brief_response.py` imports only
from `interfaces.cli.responses`.

| ID | Severity | Finding | Status |
|---|---|---|---|
| F-1 | major | `CommitReference` should use the Pydantic frozen base, not a dataclass. | **Resolved by decision D-009**: planning domain has no Pydantic; consistency with `Evidence` and every other planning type. Recorded deviation. |
| F-2 | major | "git-valid" wording dropped from R5.1 without sign-off. | **Resolved**: wording restored, regex is its definition (§1 S-5, D-010). |
| F-3 | major | R4 docs content unspecified; traceability "review" only. | **Resolved**: §2.8 G-1–G-7 with `verify` greps; §4 updated. |
| F-4 | minor | `Adapter` naming exception not a decision; §8 row hides it. | **Resolved**: D-011; §8 row names both classes. Rename itself open as follow-up. |
| F-5 | minor | `OutputInTaskStore` lacks bounded context. | **Resolved**: §2.3 labelled Planning. |
| F-6 | minor | "only one existing test changes" unbacked. | **Resolved**: §0 requires `tests` to run the full suite and list changed tests; identical-bytes setup kept. |
| F-7 | minor | Wrong line range `workflow_handler.py:114-119`. | **Resolved**: §1 S-6 cites 116 (`keep`) and 123 (`write`). |
| F-8 | minor | In-store rule enforced only in the adapter, not testable at the port. | **Resolved**: decision kept; port-level parametrised test added to §8 for `tests`. |
| F-9 | minor | `_annotated` over all inputs; invariant unstated. | **Resolved**: invariant stated in §2.6. |

Open (non-blocking): the D-011 rename follow-up; Q-001–Q-003 (§7).
