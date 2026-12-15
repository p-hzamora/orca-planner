# Walkthrough: fixing an issue with orca-planner

This follows one issue from request to finished plan, using the example `feature-tdd`
workflow, added to the user workflow store first with `examples/feature-tdd/install.sh`. Every command and output below comes from a real run of this release (long
outputs are trimmed where marked). You play the **coordinator**: the person or agent who
asks orca-planner what to do next, hands tasks to executors, and records what they report.

Here the executor is you, using `task claim`. With Orca, `orca dispatch` replaces
`task claim` and a worker agent does the work in its own worktree (see the last section).
Everything else is the same.

For every command and flag, see [cheatsheet.md](cheatsheet.md).

## 0. Setup

```sh
uv tool install --editable /path/to/plot   # or: uv run orca-planner ... from the checkout
mkdir issue-42 && cd issue-42              # any project directory; state goes in .orca-planner/
```

## 1. Write the request

orca-planner never guesses what you want: the request is the source of truth that every
task brief repeats. Make it concrete. State the expected behaviour, the scope and the test
cases you want.

```markdown
# Issue 42: importing an empty CSV crashes

`importer.load("empty.csv")` raises `StopIteration` when the file has no header row.

Expected: an empty file imports 0 rows and returns an empty list.
A file with only a header also imports 0 rows.

Scope: `src/importer.py` and `tests/test_importer.py`.
Test cases requested: empty file, header only, one data row.
```

Save it as `request.md`.

## 2. Create the plan

Two choices are made here, once, before any work starts:

- **`--hitl` or `--no-hitl`.** Is a person available during the run? This flag is
  required.
- **Parameters.** `feature-tdd` takes `merge_request` (default `true`). We merge directly.

```console
$ orca-planner plan create issue-42 request.md --workflow feature-tdd --param merge_request=false
error [confirmation_required]: This command writes saved data.
  next: Repeat the command with --yes to apply the change.
[exit 2]

$ orca-planner plan create issue-42 request.md --workflow feature-tdd --param merge_request=false --yes
error [invalid_usage]: Missing option '--hitl'.
[exit 2]

$ orca-planner plan create issue-42 request.md --workflow feature-tdd --no-hitl --param merge_request=false --yes
Plan issue-42 (saved)
Built from workflow feature-tdd@1, no human in the loop
Next step: execution
...
Parameters
merge_request: false

Ready tasks: intake
intake: Capture the request, its acceptance criteria and requested test cases verbatim. (pending)
specify: Turn the request into a specification ... (pending, waiting on ['intake'])
design: Design one test for every requested test case. (pending, waiting on ['specify'])
plan: Decompose the specification into tasks ... (pending, waiting on ['design'])
contract: Freeze the interfaces both the tests and the implementation build against. (pending, waiting on ['plan'])
tests: Write failing tests from the contract and acceptance criteria. (pending, waiting on ['contract'])
impl: Implement the contract. (pending, waiting on ['contract'])
integrate: Merge the parallel branches into one integration worktree. (pending, waiting on ['tests', 'impl'])
verify: Run every check on the integrated result. (pending, waiting on ['integrate'])
docs: Document the change for users and developers. (pending, waiting on ['approve'])
conclude: Write the conclusion that future plans recall. (pending, waiting on ['approve'])
mr: Open a merge request for the integration branch. (skipped)
merge: Commit and merge the integration branch into the target branch. (pending, waiting on ['deliver'])
approve [approval]: open
deliver [decision]: direct
```

What just happened:

- The workflow became 13 tasks and 2 gates, and the plan is **sealed**: the graph cannot
  change any more.
- The plan **pins** `feature-tdd@1`, so editing the workflow later never changes this plan.
- The `deliver` decision was settled **by its rule** (`mr if params.merge_request else
  direct`), so `mr` is already `skipped`.
- Because there is no human in the loop, `approve` will pass on its own once everything
  before it has completed with evidence.

```mermaid
flowchart LR
  intake --> specify --> design --> plan --> contract
  contract --> tests & impl
  tests & impl --> integrate --> verify --> approve((approve))
  approve --> docs & conclude
  docs & conclude --> deliver{deliver}
  deliver -->|direct| merge
  deliver -.->|mr, skipped| mr
```

## 3. Ask what to do next

`instructions` is the coordinator's only loop. It lists every step you can take now, each
with the exact commands, and what is blocked and why.

```console
$ orca-planner instructions issue-42
# Coordinator instructions for plan issue-42

## Protocol
1. Run `orca-planner instructions PLAN --json` and act on every step in `steps`, in order.
...
6. After recording results, rerun `orca-planner instructions PLAN`. Repeat until the only step is `done`.

## Steps

### 1. dispatch: Dispatch intake: Capture the request, its acceptance criteria and requested test cases verbatim.

orca-planner orca dispatch issue-42 intake intake-1 --run <run-id> --repo <repo> --model <model> --yes
orca-planner task brief issue-42 intake --json
orca-planner task complete issue-42 intake intake-1 evidence.json --yes
orca-planner task fail issue-42 intake intake-1 "<reason>" --yes

## Blocked
- `specify` waits for: intake
...
- `approve` waits for: verify
```

Agents should read `--json`; the text form is for people.

## 4. Read the brief

The brief is everything an executor gets: the step's fixed prompt, the request, its inputs
(the outputs of earlier tasks), constraints and the checks that define "done". A fresh
agent can start from it alone.

```console
$ orca-planner task brief issue-42 intake
# intake (intake@1): Capture the request, its acceptance criteria and requested test cases verbatim.

## Instructions
Record the user's request in their own words. Do not summarise or reinterpret it.
List every acceptance criterion as an observable check, and every test case the user asked for.
List the paths and modules the work may touch.
If the request has no acceptance criteria or names no paths, stop and report exactly what is
missing instead of guessing. With a human in the loop, use the grill-with-context skill to ask.

## Request
# Issue 42: importing an empty CSV crashes
...

## Constraints
- Hand back these outputs by name: request, acceptance_criteria, requested_cases
- Write each output inside your own worktree or a temporary folder. Inputs are read-only: do not change them or write next to them. Write nothing under the plan store (the `.orca-planner/` folder that holds your inputs, or any other).
- Report each output by its name: a file or directory as its absolute path, code as `branch@sha` (the branch name, `@`, and the full sha of the commit that holds it), with nothing else in the value.

## Done when
1. every acceptance criterion is observable
2. every requested test case is listed
3. the paths in scope are named
```

## 5. Claim, do the work, hand back evidence

Each attempt gets its own assignment ID (`intake-1`, then `intake-2` for a retry).

```console
$ orca-planner task claim issue-42 intake intake-1 --worker agent-intake --yes
Plan issue-42 (saved)
...
intake: ... (claimed)
```

When the work is done, write the evidence: one entry for **every** declared output and
**every** done-when check, by exact name.

```json
{
  "outputs": {
    "request": "request.md",
    "acceptance_criteria": "work/acceptance.md",
    "requested_cases": "work/cases.md"
  },
  "criteria": {
    "every acceptance criterion is observable": "work/verify.txt",
    "every requested test case is listed": "work/verify.txt",
    "the paths in scope are named": "work/verify.txt"
  }
}
```

```console
$ orca-planner task complete issue-42 intake intake-1 work/evidence-intake.json --yes
Plan issue-42 (saved)
...
Ready tasks: specify
```

The same evidence as options, with each check named by its number in the brief:

```console
$ orca-planner task complete issue-42 intake intake-1 \
    --output request=work/request.md --output acceptance_criteria=work/acceptance.md \
    --output requested_cases=work/cases.md \
    --check 1=work/verify.txt --check 2=work/verify.txt --check 3=work/verify.txt --yes
```

Incomplete evidence is refused, and the task stays claimed (here `partial.json` leaves out
`requested_cases`):

```console
$ orca-planner task complete bad intake i1 partial.json --yes
error [workflow_gate]: Expected output evidence for ['request', 'acceptance_criteria', 'requested_cases']; missing ['requested_cases'], unexpected [].
  next: Inspect the current requirements with 'orca-planner plan show PLAN_ID --json'.
[exit 1]
```

Output files that exist locally are copied to
`.orca-planner/plans/issue-42/evidence/intake/intake-1/`, so later tasks read a stable copy
even after a worker's worktree is gone. An output inside `.orca-planner/plans/` is refused with
`output_in_plan_store` and nothing is archived; move it out and complete again
([brief-outputs guide](design/brief-outputs/guide.md)).

## 6. Loop: run what is ready, in parallel

Repeat *instructions → claim → work → complete*. These are the steps `instructions`
returned on each round of the real run:

| Round | Steps returned | Note |
| --- | --- | --- |
| 1–5 | `intake`, `specify`, `design`, `plan`, `contract` | each needs the one before it |
| 6 | `tests` **and** `impl` | both need only the contract: run them at the same time |
| 7 | `integrate` | waits for both branches |
| 8 | `verify` | it fails: see below |
| 9 | `verify` again | retried |
| 10 | `docs` **and** `conclude` | `approve` passed on evidence; both run in parallel |
| 11 | `merge` | `deliver` chose `direct` at creation |
| 12 | `done` | |

Claiming `tests` leaves `impl` ready, so two executors can work at once:

```console
$ orca-planner task claim issue-42 tests tests-1 --worker agent-tests --yes
...
Ready tasks: impl
tests: Write failing tests from the contract and acceptance criteria. (claimed)
impl: Implement the contract. (pending)
```

## 7. When a task fails

The executor reports the failure. Dependents stay blocked, and `instructions` offers a
retry:

```console
$ orca-planner task fail issue-42 verify verify-1 "two tests fail on header-only files" --yes
...
verify: Run every check on the integrated result. (failed)

$ orca-planner instructions issue-42
## Steps
### 1. retry: Retry verify, which failed: two tests fail on header-only files

orca-planner task retry issue-42 verify verify-1 --yes

$ orca-planner task retry issue-42 verify verify-1 --yes
...
Ready tasks: verify

$ orca-planner task claim issue-42 verify verify-2 --worker agent-verify --yes
$ orca-planner task complete issue-42 verify verify-2 work/evidence-verify.json --yes
...
Ready tasks: docs, conclude
approve [approval]: approved
```

A retry runs the same task again as a new attempt. Completed tasks are never reopened, so
the fix belongs to the retried task: give the new attempt the failure reason. If the fix is
too big for it, finish this plan and open a follow-up plan.

## 8. Conclude: memory for the next plan

The `conclude` task hands back a `conclusion` file with front matter and four sections:

```markdown
---
outcome: delivered
---
## Decisions
Empty and header-only files both return an empty list instead of raising.

## Gotchas
`next(reader)` raises StopIteration on an empty file; use `next(reader, None)`.

## Do differently
Ask for the header-only case in intake; it was not in the first draft.

## Evidence
work/verify.txt: 3 passed.
```

On completion it is stored in memory (`.orca-planner/memory/` by default), with the plan
and the workflow added. The next plan's `plan` step recalls it automatically:

```console
$ orca-planner task brief issue-43 plan
...
## Prior conclusions

---
plan: issue-42
workflow: feature-tdd@1
outcome: delivered
---
## Decisions
Empty and header-only files both return an empty list instead of raising.
## Gotchas
`next(reader)` raises StopIteration on an empty file; use `next(reader, None)`.
...
```

## 9. Finish and review

After `merge` completes, the next step is `review` and `instructions` returns `done`.
The event log records every transition, including who decided what:

```console
$ orca-planner plan events issue-42
Events of plan issue-42
2026-12-06T15:47:54+00:00 created (hitl=false, workflow=feature-tdd@1, param.merge_request=false)
2026-12-06T15:47:54+00:00 task_added intake
...
2026-12-06T15:47:54+00:00 sealed (tasks=13)
2026-12-06T15:47:54+00:00 skipped mr
2026-12-06T15:47:54+00:00 decided deliver (resolution=direct, by=rule)
2026-12-06T15:47:55+00:00 claimed intake (assignment=intake-1, worker=agent-intake)
2026-12-06T15:47:56+00:00 completed intake (assignment=intake-1)
...
2026-12-06T15:48:01+00:00 claimed tests (assignment=tests-1, worker=agent-tests)
2026-12-06T15:48:01+00:00 completed tests (assignment=tests-1)
2026-12-06T15:48:02+00:00 claimed impl (assignment=impl-1, worker=agent-impl)
2026-12-06T15:48:02+00:00 completed impl (assignment=impl-1)
...
2026-12-06T15:48:05+00:00 failed verify (assignment=verify-1, reason=two tests fail on header-only files)
2026-12-06T15:48:05+00:00 retried verify (generation=2)
2026-12-06T15:48:06+00:00 claimed verify (assignment=verify-2, worker=agent-verify)
2026-12-06T15:48:06+00:00 completed verify (assignment=verify-2)
2026-12-06T15:48:06+00:00 approved approve (resolution=approved, by=evidence)
...
2026-12-06T15:48:10+00:00 completed merge (assignment=merge-1)
```

## 10. Promote the workflow

The finished run counts toward the workflow's statistics. A run that finished and passed
`verify` lets you mark the version **tested**:

```console
$ orca-planner workflow show feature-tdd
feature-tdd@1 [draft] (current, user)
Runs: 1 started, 1 finished, 1 passed verify, 1 failed attempts
...

$ orca-planner workflow promote feature-tdd@1 --yes
feature-tdd@1 [tested] (promoted, user)
Runs: 1 started, 1 finished, 1 passed verify, 1 failed attempts
```

The version is promoted where it lives, in `~/.orca-planner/workflows/`, so every project
sees it as tested.

## What is on disk now

```text
.orca-planner/
  plans/issue-42/plan.json            the plan: tasks, attempts, gates, pin
  plans/issue-42/events.jsonl         the transition log above
  plans/issue-42/evidence/TASK/ATTEMPT/...   archived outputs
  memory/index.jsonl, issue-42.md     the conclusion, recalled by later plans
~/.orca-planner/
  steps/, workflows/feature-tdd@1.yaml   the user workflow store (now marked tested)
  pins/feature-tdd@1/issue-42~TAG     this plan pins that version (TAG names the project)
  runs/feature-tdd@1/issue-42~TAG.json   run statistics, used by promote
```

## Variant: with a person in the loop (`--hitl`)

With `--hitl`, the approval waits for a person. After `verify` completes, `instructions`
returns an `approve` step instead of moving on:

```console
$ orca-planner plan create issue-43 request.md --workflow feature-tdd --hitl --yes
...   (intake through verify completed as above)

$ orca-planner instructions issue-43
## Steps
### 1. approve: Approve
- Option `approved` leads to: nothing further

orca-planner decision resolve issue-43 approve approved --yes

## Blocked
- `docs` waits for: approve
- `conclude` waits for: approve
- `mr` waits for: deliver

$ orca-planner decision resolve issue-43 approve approved --yes
Ready tasks: docs, conclude
approve [approval]: approved
```

Here `merge_request` keeps its default (`true`), so `deliver` chose `mr` and `merge` is the
skipped branch. A decision without a `resolve` rule would appear as a `decide` step, and
you would choose a branch with `decision resolve PLAN NODE BRANCH --yes`. Under `--no-hitl`
such a workflow is refused at `plan create`.

## Variant: `feature-tdd` inside a larger workflow

[`examples/jira-workflow/`](../examples/jira-workflow/) wraps `feature-tdd@1` in a workflow
that reads a Jira ticket first and closes it at the end. The `build` node is
`uses: workflow:feature-tdd@1`; `plan create` expands it into tasks named by path:

```console
$ examples/jira-workflow/install.sh
$ orca-planner plan create proj-44 request.md --workflow jira-workflow --hitl --yes
...   (intake, then build.intake through build.verify completed)

$ orca-planner instructions proj-44
## Steps
### 1. approve: Approve
- Option `approved` leads to: nothing further

orca-planner decision resolve proj-44 build.approve approved --yes

$ orca-planner decision resolve proj-44 build.approve approved --yes
Ready tasks: build.docs, build.conclude
build.approve [approval]: approved

$ orca-planner plan show proj-44 --mermaid
flowchart TD
  intake["intake<br/>completed"]
  close["close<br/>pending"]
  build[["build<br/>feature-tdd@1<br/>9/12 completed"]]
  intake --> build
  build --> close
```

`plan show proj-44 --expand build` draws the inner tasks with their statuses.

## Variant: Orca workers do the tasks

The short way: hand the whole plan to a coordinator agent in its own Orca workspace and stop.

```console
$ orca-planner orca start issue-42 --yes
Coordinator workspace plan-issue-42 (plan issue-42)
  worktree: wt_1
  terminal: term_1
  agent: claude
  launched: yes
  store: /home/me/project/.orca-planner
  project: /home/me/project
  template: coordinator_prompt@1
  started: 2026-12-14T20:20:06+00:00
```

`orca start` needs `repo` (and a model) under `[orca]` in `.orca-planner/config.toml`. It
opens one top-level Orca worktree named `plan-issue-42`, starts the coordinator agent in it
with the fixed `coordinator_prompt@1` prompt, and saves the receipt as
`.orca-planner/workspaces/plan-issue-42.json`. Running it again prints the same receipt and
calls nothing in Orca. The prompt gives the coordinator the absolute plan store and project
root: its own worktree has no `.orca-planner`, so it runs every command as
`orca-planner --store STORE --project PROJECT ...` and sees the same plan. Then it loops:
`instructions`, dispatch every ready task, end its turn, record each `worker_done` with
`task complete`, repeat. Decisions and approvals pass on evidence. For a program,
`orca start --program svc --yes` opens one `program-svc` workspace whose coordinator drives
every plan of the program. `orca start api --yes` for a plan of that program is then
refused with `workflow_gate`.

The coordinator dispatches each task itself. orca-planner claims the task, starts one worker
with the brief, and saves the receipt:

```sh
orca-dev orchestration run-create --objective "Fix issue 42" --environment local --json   # gives RUN_ID
orca-planner orca dispatch issue-42 tests tests-1 --run RUN_ID --model claude-sonnet-5-5 --yes
orca-planner orca dispatch issue-42 impl  impl-1  --run RUN_ID --model claude-sonnet-5-5 --yes
# Orca wakes the coordinator with worker_done for each; record it:
orca-planner task complete issue-42 tests tests-1 evidence-tests.json --yes
```

By default each worker opens as a child worktree of the caller's workspace
(`--placement child`, Orca's `--worktree new-child`), so a plan adds one entry to the Orca
sidebar, not one per task. `--placement current` runs the worker in the caller's own
worktree. `--placement top-level` opens a new root worktree, the old behaviour, and is the
only placement that needs a repo:

```sh
orca-dev repo list --json                                                                 # gives REPO_ID
orca-planner orca dispatch issue-42 tests tests-1 --run RUN_ID --placement top-level --repo id:REPO_ID --model claude-sonnet-5-5 --yes
```

Set the default with `placement = "child" | "current" | "top-level"` under `[orca]`. Any
other value is refused with `invalid_settings` before anything is claimed.

Repeating a dispatch never starts a second worker, and repeating it with another placement
is refused with `workflow_gate`. After a coordinator restart, `instructions` shows a `wait`
step whose `orca reconcile` command reattaches the worker.

## Variant: several plans linked into a program

When the work spans several plans, say an API, a backend and a frontend, declare them in one
program file. Here `producer@1` (tasks `contract` then `rest`) and `consumer@1` (tasks `use`,
which takes input `contract`, then `finish`) are project workflows, and `standalone@1` builds
an unrelated `site`:

```yaml
id: svc
hitl: false
diagram: |
  flowchart TD
    api[api]
    backend[backend]
    frontend[frontend]
    site[site]
    api -->|contract| backend
    api -->|contract| frontend
plans:
  api:      {request: requests/api.md,      workflow: producer@1}
  backend:  {request: requests/backend.md,  workflow: consumer@1}
  frontend: {request: requests/frontend.md, workflow: consumer@1}
  site:     {request: requests/site.md,     workflow: standalone@1}
```

```console
$ orca-planner program compile svc.yaml --yes
Program svc (saved)
4 plans, no human in the loop; done: no

Order: api, backend, frontend, site
api -> backend: contract
api -> frontend: contract

Ready tasks: api:contract, site:page
```

One loop drives all four plans. `instructions --program svc` lists the dispatch steps of
`api` and `site`, each naming its plan, and shows `backend:use` and `frontend:use` waiting
for `api:contract`. Claiming a consumer early is refused:

```console
$ orca-planner task claim backend use use-1 --worker w --yes
error [workflow_gate]: Task 'use' is waiting on ['api:contract'] in program 'svc'.
```

As soon as `api` completes `contract`, both consumers are ready while `api:rest` still runs,
and the consumer's brief reads the archived output of that exact attempt:

```console
$ orca-planner program show svc
...
Ready tasks: api:rest, backend:use, frontend:use, site:page

$ orca-planner task brief backend use --json   # result.inputs and result.imports
{"contract": ".../.orca-planner/plans/api/evidence/contract/contract-1/contract.md"}
{"contract": "api:contract"}
```

Every edge must name an output; an unlabeled one is refused before anything is created:

```console
$ orca-planner program compile bad.yaml --yes
error [invalid_program]: 1 program error(s): api: edges name the outputs they hand over (line 7)
```

`plan show`, `instructions PLAN` and `task brief` stay plan-local and can list a task that
`claim` refuses, so drive a program with `instructions --program` and `program show`.
