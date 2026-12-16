# Acceptance criteria (verbatim from the request, each as an observable check)

| ID | Check | Observable by |
| --- | --- | --- |
| AC1 | Compiling a plan whose tasks form a cycle is refused, naming every task in the cycle | exit 1, `invalid_plan`, `metadata.errors[*].task` = the cycle members |
| AC2 | An edge naming an output the producing workflow does not declare is refused, with task and output names | exit 1, `invalid_plan`, message names producer task and output |
| AC3 | After `api` completes its `contract` step, the first `backend` step consuming `contract` is ready while `api` still has pending steps | `plan show` lists the backend step under ready; `api` shows pending steps |
| AC4 | Plan instructions list ready step definitions from two tasks in one response | `instructions --plan` JSON `step definitions[*].task` has two distinct values |
| AC5 | Two tasks whose steps write the same path never have both steps claimed at once | the second claim is refused with `workflow_gate` naming the other task's step |
| AC6 | Failing the producer of `contract` blocks `backend` and `frontend`, and leaves an unrelated task's ready steps ready | blocked lists both consumers; the unrelated task's ready set is unchanged |
| AC7 | Compiling the same plan file twice reports `unchanged`; a different file with the same ID is refused | outcome `unchanged`; then `plan_exists` |
| AC8 | A consumer's brief shows the producer's archived output path from the completing attempt | brief `inputs.contract` = `tasks/api/evidence/contract/<attempt>/...` |

Paths in scope: `docs/design/plans/` only (design; no code).
