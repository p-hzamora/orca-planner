# Brief outputs: where executors write outputs, and how they report them

This guide covers what changed, how to use it, and how it is verified. The full requirements
are in [spec.md](spec.md) and the design is in [contract.md](contract.md).

## What changed

Before this change a brief listed every input as an absolute path inside the coordinator's task
store, but for outputs it only said "Hand back these outputs by name: ...". Two Orca workers
copied the input pattern and wrote their outputs into the coordinator's
`.orca-planner/tasks/<id>/evidence/...` folder. `step complete` then accepted those paths as
"already archived". Code outputs came back as free text such as `branch@sha (files)`. Now:

1. **The brief says where outputs go.** A step brief whose step definition declares outputs gains two
   fixed bullets in `Constraints`, right after "Hand back these outputs by name: ...":
   - "Write each output inside your own worktree or a temporary folder. Inputs are read-only:
     do not change them or write next to them. Write nothing under the plan store (the
     `.orca-planner/` folder that holds your inputs, or any other)."
   - "Report each output by its name: a file or directory as its absolute path, code as
     `branch@sha` (the branch name, `@`, and the full sha of the commit that holds it), with
     nothing else in the value."

   The text is fixed, so the brief stays deterministic. No section is added or renamed. A brief
   without outputs is byte-for-byte the same as before. `step brief` and `step definition brief` both show it.
2. **`step complete` refuses an output inside the plan store.** An output that names an
   existing file or directory under `<plan store>/tasks/` fails with `output_in_task_store`
   (exit 1). The message names the output, its absolute path and the `tasks/` folder, and says
   to move it. Every output is checked before any is copied, so nothing is archived, no
   evidence is recorded and the step stays `claimed`. The existing refusal of a directory that
   *contains* the plan store (`store_error`) is unchanged.
3. **A commit output is shown as a commit.** An output reported as exactly `branch@sha` (a
   branch name, `@`, then 7 to 40 lowercase hex characters) is stored as the text you gave. A
   dependent step's brief shows it as `branch@sha (commit SHA on branch BRANCH)`, both under
   `Inputs` and in the `Upstream STEP produced NAME: ...` bullet. `step brief --json` gains
   `upstream_commits`: `{step: {output: {"branch": ..., "commit": ...}}}`. Free text such as
   `feat/x@abc1234 (files)` stays text and has no entry. Nothing checks that the commit exists.
4. **Skill guide.** `skill_guides/orca-planner/references/steps.md` describes the two bullets,
   `upstream_commits`, `branch@sha` outputs and the `output_in_task_store` refusal.
   `references/orca.md` tells the coordinator that workers write in their own worktree and
   report each output in `worker_done` as an absolute path or `branch@sha`, and that those values
   go to `step complete` unchanged.

Stored tasks, the `Evidence` format and the evidence archive layout do not change. `--json`
of every command only gains fields.

## How to use it

As an executor, follow the brief: write outputs in your worktree or a temporary folder, and
report each one as an absolute path or `branch@sha`. As a coordinator, pass the reported values
to `step complete` as they are:

```sh
orca-planner step complete csv intake intake-1 \
  --output request=/abs/worktree/work/request.md \
  --output acceptance_criteria=feat/csv@aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa \
  --output requested_cases=/abs/worktree/work/cases.md \
  --check 1=ok --check 2=ok --check 3=ok --yes
```

The two files are copied to `.orca-planner/tasks/csv/evidence/intake/intake-1/`. The
`branch@sha` output is kept as text. The next step's brief shows the commit:

```console
$ orca-planner step brief csv specify
...
### acceptance_criteria

feat/csv@aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa (commit aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa on branch feat/csv)
...
- Upstream intake produced acceptance_criteria: feat/csv@aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa (commit aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa on branch feat/csv)
$ orca-planner step brief csv specify --json    # result.upstream_commits
{"intake": {"acceptance_criteria": {"branch": "feat/csv", "commit": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}}}
```

If a worker wrote an output inside the plan store, `step complete` refuses it:

```console
$ orca-planner step complete csv intake intake-1 \
    --output request=.orca-planner/tasks/csv/evidence/intake/intake-1/request.md \
    --output acceptance_criteria=work/cases.md --output requested_cases=work/cases.md \
    --check 1=ok --check 2=ok --check 3=ok --yes
error [output_in_task_store]: Output 'request' is /abs/project/.orca-planner/tasks/csv/evidence/intake/intake-1/request.md, inside the plan store /abs/project/.orca-planner/tasks. Move it out of the plan store (into your worktree or a temporary folder) and run step complete again.
  output: request
  path: /abs/project/.orca-planner/tasks/csv/evidence/intake/intake-1/request.md
  store: /abs/project/.orca-planner/tasks
  next: Move the output outside the plan store, then run step complete again.
[exit 1]
```

`work/cases.md` was not copied either. Move the file out and complete again:

```sh
mv .orca-planner/tasks/csv/evidence/intake/intake-1/request.md work/request.md
orca-planner step complete csv intake intake-1 --output request="$PWD/work/request.md" ... --yes
```

With `--json` the error is `error.code == "output_in_task_store"`, with `metadata.output`,
`metadata.path`, `metadata.store` and `next_steps`.

## How it is verified

Each requested case has a test, run for both the `file` and `sqlite` backends:

```sh
uv run pytest tests/test_evidence.py -k "test_a_ or test_c_ or test_e_ or outlive"  # cases A, C, E, D
uv run pytest tests/test_steps.py -k "outputs"              # A for step definition brief; B against tests/snapshots/brief_no_outputs.txt
uv run pytest tests/test_commit_reference.py                # branch@sha parse cases
uv run pytest tests/test_evidence_layout.py                 # refusal before any copy; layout unchanged
uv run pytest tests/test_cli_contract.py                    # --json only gains (tests/snapshots/step_brief_keys.json)
uv run mypy && uv run ruff check . && uv run lint-imports
```

| Case | What it shows |
| --- | --- |
| A | A brief with outputs has both bullets right after "Hand back ...", in text and `--json`, and renders byte-identically twice. |
| B | A brief without outputs equals the golden captured before the change. |
| C | An in-store output is refused with `output_in_task_store`, the path and the fix; no file is copied and the step stays `claimed`. |
| D | An output outside the store is still archived, and a retry after the worktree is gone is `unchanged`. |
| E | A `branch@sha` output appears in the dependent brief as a commit and in `upstream_commits`; free text does not. |

One existing test changed its setup: `test_e_old_layout_paths_still_resolve` now completes from
a source outside the store, because an in-store source is refused. It still checks that an
old-layout path stored earlier reads unchanged.
