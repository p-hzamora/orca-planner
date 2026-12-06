# Acceptance criteria (verbatim from the request, each as an observable check)

| ID | Check | Observable by |
| --- | --- | --- |
| AC1 | A program whose plans form a cycle is refused, naming every plan in the cycle | exit 1, `invalid_program`, `{e.plan for e in metadata.errors}` = the cycle members; `program show` then gives `unknown_program` |
| AC2 | An edge naming an undeclared output is refused with the producer plan and output | exit 1, `invalid_program`, one error with `plan`, `output` and message `"<ref> declares no output '<x>'"` |
| AC3 | After `api` completes `contract`, the first `backend` task consuming `contract` is ready while `api` has pending tasks | `program show` `ready` contains `backend:use`; `plans.api.tasks.rest.status == "pending"` |
| AC4 | `instructions --program` lists ready steps from two plans | `{s.plan for s in steps if s.kind == "dispatch"}` has at least two values |
| AC5 | Overlapping writes across plans are never claimed at once | later claim exits 1, `workflow_gate`, message names the earlier `plan:task`; succeeds after it completes |
| AC6 | Failing the producer of `contract` blocks both consumers, an unrelated plan stays ready | `blocked["backend:use"]` and `blocked["frontend:use"]` contain `api:contract`; `site:page` in `ready` |
| AC7 | Same file twice gives `unchanged`; a different file with the same ID gives `program_exists` | outcomes `saved`, `unchanged`; third compile exit 1 `program_exists` |
| AC8 | Consumer brief shows the producer's archived output from the completing attempt | `result.inputs.contract` ends with `plans/api/evidence/contract/contract-1/contract/<file>`; file exists; `result.imports.contract == "api:contract"` |
| AC9 | An unlabeled edge is refused | exit 1, `invalid_program`, message "edges name the outputs they hand over" |
| AC10 | Existing suite, ruff, mypy strict, import-linter pass on both backends | `uv run pytest`, `uv run ruff check`, `uv run mypy`, `uv run lint-imports` all exit 0 |

Paths in scope: `src/orca_planner/bounded_context/planning/**`,
`src/orca_planner/exceptions/planning_errors.py`, `src/orca_planner/interfaces/cli/**`, `tests/**`,
`pyproject.toml` (one import-linter contract), `docs/**`, `README.md`,
`src/orca_planner/interfaces/cli/guides/orca-planner.md`. Not in scope: `shared/mermaid.py`, the
step and workflow schema, the `library` context.
