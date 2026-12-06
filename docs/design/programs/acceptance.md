# Acceptance criteria (verbatim from the request, each as an observable check)

| ID | Check | Observable by |
| --- | --- | --- |
| AC1 | Compiling a program whose plans form a cycle is refused, naming every plan in the cycle | exit 1, `invalid_program`, `metadata.errors[*].plan` = the cycle members |
| AC2 | An edge naming an output the producing workflow does not declare is refused, with plan and output names | exit 1, `invalid_program`, message names producer plan and output |
| AC3 | After `api` completes its `contract` task, the first `backend` task consuming `contract` is ready while `api` still has pending tasks | `program show` lists the backend task under ready; `api` shows pending tasks |
| AC4 | Program instructions list ready steps from two plans in one response | `instructions --program` JSON `steps[*].plan` has two distinct values |
| AC5 | Two plans whose tasks write the same path never have both tasks claimed at once | the second claim is refused with `workflow_gate` naming the other plan's task |
| AC6 | Failing the producer of `contract` blocks `backend` and `frontend`, and leaves an unrelated plan's ready tasks ready | blocked lists both consumers; the unrelated plan's ready set is unchanged |
| AC7 | Compiling the same program file twice reports `unchanged`; a different file with the same ID is refused | outcome `unchanged`; then `program_exists` |
| AC8 | A consumer's brief shows the producer's archived output path from the completing attempt | brief `inputs.contract` = `plans/api/evidence/contract/<attempt>/...` |

Paths in scope: `docs/design/programs/` only (design; no code).
