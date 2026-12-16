# Acceptance criteria (verbatim from the request, each as an observable check)

| ID | Check | Observable by |
| --- | --- | --- |
| AC1 | A plan whose tasks form a cycle is refused, naming every task in the cycle | exit 1, `invalid_plan`, `{e.task for e in metadata.errors}` = the cycle members; `plan show` then gives `unknown_plan` |
| AC2 | An edge naming an undeclared output is refused with the producer task and output | exit 1, `invalid_plan`, one error with `task`, `output` and message `"<ref> declares no output '<x>'"` |
| AC3 | After `api` completes `contract`, the first `backend` step consuming `contract` is ready while `api` has pending steps | `plan show` `ready` contains `backend:use`; `tasks.api.steps.rest.status == "pending"` |
| AC4 | `instructions --plan` lists ready step definitions from two tasks | `{s.task for s in step definitions if s.kind == "dispatch"}` has at least two values |
| AC5 | Overlapping writes across tasks are never claimed at once | later claim exits 1, `workflow_gate`, message names the earlier `task:step`; succeeds after it completes |
| AC6 | Failing the producer of `contract` blocks both consumers, an unrelated task stays ready | `blocked["backend:use"]` and `blocked["frontend:use"]` contain `api:contract`; `site:page` in `ready` |
| AC7 | Same file twice gives `unchanged`; a different file with the same ID gives `plan_exists` | outcomes `saved`, `unchanged`; third compile exit 1 `plan_exists` |
| AC8 | Consumer brief shows the producer's archived output from the completing attempt | `result.inputs.contract` ends with `tasks/api/evidence/contract/contract-1/contract/<file>`; file exists; `result.imports.contract == "api:contract"` |
| AC9 | An unlabeled edge is refused | exit 1, `invalid_plan`, message "edges name the outputs they hand over" |
| AC10 | Existing suite, ruff, mypy strict, import-linter pass on both backends | `uv run pytest`, `uv run ruff check`, `uv run mypy`, `uv run lint-imports` all exit 0 |

Paths in scope: `src/orca_planner/bounded_context/planning/**`,
`src/orca_planner/exceptions/planning_errors.py`, `src/orca_planner/interfaces/cli/**`, `tests/**`,
`pyproject.toml` (one import-linter contract), `docs/**`, `README.md`,
`src/orca_planner/interfaces/cli/guides/orca-planner.md`. Not in scope: `shared/mermaid.py`, the
step definition and workflow schema, the `library` context.
