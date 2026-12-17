# Walkthrough: fixing an issue with orca-planner

This follows one issue from request to finished plan, using the example `feature-tdd`
workflow, added to the user workflow store first with `examples/feature-tdd/install.sh`. Every command and output below comes from a real run of this release (long
outputs are trimmed where marked). You play the **coordinator**: the person or agent who
asks orca-planner what to do next, hands steps to executors, and records what they report.

Here the executor is you, using `step claim`. With Orca, `orca dispatch` replaces
`step claim` and a worker agent does the work in its own worktree (see the last section).
Everything else is the same.

For every command and flag, see [cheatsheet.md](cheatsheet.md).

## 0. Setup

```sh
uv tool install --editable /path/to/plot   # or: uv run orca-planner ... from the checkout
mkdir issue-42 && cd issue-42              # any project directory; state goes in .orca-planner/
```

## 1. Write the request

orca-planner never guesses what you want: the request is the source of truth that every
step brief repeats. Make it concrete. State the expected behaviour, the scope and the test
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

A single request is a plan with one task. `plan create ID REQUEST_FILE --workflow W` is the shortcut:
it saves a plan `issue-42` with one task of the same ID, built from the workflow. (A plan of several
tasks comes from `plan compile`, at the end of this walkthrough.)

Two choices are made here, once, before any work starts:

- **`--hitl` or `--no-hitl`.** Is a person available during the run? This flag is
  required.
- **Parameters.** `feature-tdd` takes `merge_request` (default `true`). We merge directly.

```console
$ orca-planner plan create issue-42 request.md --workflow feature-tdd --param merge_request=false --yes
error [invalid_usage]: Missing option '--hitl'.
  next: Run 'orca-planner --help' or 'orca-planner COMMAND --help'.
[exit 2]

$ orca-planner plan create issue-42 request.md --workflow feature-tdd --no-hitl --param merge_request=false
error [confirmation_required]: This command writes saved data.
  next: Repeat the command with --yes to apply the change.
[exit 2]

$ orca-planner plan create issue-42 request.md --workflow feature-tdd --no-hitl --param merge_request=false --yes
Plan issue-42 (saved)
1 task, no human in the loop, open; done: no

Order: issue-42

Ready steps: issue-42:intake

issue-42 [feature-tdd@1] (execution)
  intake: pending
  specify: pending, waiting on ['issue-42:intake']
  design: pending, waiting on ['issue-42:specify']
  plan: pending, waiting on ['issue-42:design']
  contract: pending, waiting on ['issue-42:plan']
  tests: pending, waiting on ['issue-42:contract']
  impl: pending, waiting on ['issue-42:contract']
  integrate: pending, waiting on ['issue-42:tests', 'issue-42:impl']
  verify: pending, waiting on ['issue-42:integrate']
  docs: pending, waiting on ['issue-42:approve']
  conclude: pending, waiting on ['issue-42:approve']
  mr: skipped
  merge: pending, waiting on ['issue-42:deliver']
```

What just happened:

- The workflow became 13 steps and 2 gates, and the task `issue-42` is **sealed**: the graph cannot
  change any more. The plan `issue-42` holds that one task.
- The task **pins** `feature-tdd@1`, so editing the workflow later never changes this task.
- The `deliver` decision was settled **by its rule** (`mr if params.merge_request else
  direct`), so `mr` is already `skipped`.
- Because there is no human in the loop, `approve` will pass on its own once everything
  before it has completed with evidence.

```mermaid
flowchart LR
  intake --> specify --> design --> task --> contract
  contract --> tests & impl
  tests & impl --> integrate --> verify --> approve((approve))
  approve --> docs & conclude
  docs & conclude --> deliver{deliver}
  deliver -->|direct| merge
  deliver -.->|mr, skipped| mr
```

## 3. Ask what to do next

`instructions PLAN_ID` is the coordinator's only loop. It lists every action you can take now, each
with the exact commands, and what is blocked and why.

````console
$ orca-planner instructions issue-42
# Coordinator instructions for plan issue-42

## Protocol
1. Run `orca-planner instructions PLAN --json` and act on every action in `actions`, in order.
...
6. After recording results, rerun `orca-planner instructions PLAN`. Repeat until the only action is `done`.
...

## Actions

### 1. dispatch: [issue-42] Dispatch intake: Capture the request, its acceptance criteria and requested test cases verbatim.

```sh
orca-planner orca dispatch issue-42 intake intake-1 --run <run-id> --model <model> --yes
orca-planner step brief issue-42 intake --json
orca-planner step complete issue-42 intake intake-1 evidence.json --yes
orca-planner step fail issue-42 intake intake-1 "<reason>" --yes
```

## Blocked

- `issue-42:specify` waits for: issue-42:intake
...
- `issue-42:approve` waits for: issue-42:verify
````

Agents should read `--json`; the text form is for people.

## 4. Read the brief

The brief is everything an executor gets: the step's fixed prompt (from its step definition), the request, its inputs
(the outputs of earlier steps), constraints and the checks that define "done". A fresh
agent can start from it alone.

```console
$ orca-planner step brief issue-42 intake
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
$ orca-planner step claim issue-42 intake intake-1 --worker agent-intake --yes
Task issue-42 (saved)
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
$ orca-planner step complete issue-42 intake intake-1 work/evidence-intake.json --yes
Task issue-42 (saved)
...
Ready steps: specify
```

The same evidence as options, with each check named by its number in the brief:

```console
$ orca-planner step complete issue-42 intake intake-1 \
    --output request=work/request.md --output acceptance_criteria=work/acceptance.md \
    --output requested_cases=work/cases.md \
    --check 1=work/verify.txt --check 2=work/verify.txt --check 3=work/verify.txt --yes
```

Incomplete evidence is refused, and the step stays claimed (here `partial.json` leaves out
`requested_cases`):

```console
$ orca-planner step complete bad intake i1 partial.json --yes
error [workflow_gate]: Expected output evidence for ['request', 'acceptance_criteria', 'requested_cases']; missing ['requested_cases'], unexpected [].
  next: Inspect the current requirements with 'orca-planner task show TASK_ID --json'.
[exit 1]
```

Output files that exist locally are copied to
`.orca-planner/tasks/issue-42/evidence/intake/intake-1/`, so later steps read a stable copy
even after a worker's worktree is gone. An output inside `.orca-planner/tasks/` is refused with
`output_in_plan_store` and nothing is archived; move it out and complete again
([brief-outputs guide](design/brief-outputs/guide.md)).

## 6. Loop: run what is ready, in parallel

Repeat *instructions → claim → work → complete*. These are the actions `instructions`
returned on each round of the real run:

| Round | Steps offered | Note |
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
$ orca-planner step claim issue-42 tests tests-1 --worker agent-tests --yes
...
Ready steps: impl
tests: Write tests from the contract and acceptance criteria; new ones fail first. (claimed)
impl: Implement the contract. (pending)
```

## 7. When a step fails

The executor reports the failure. Dependents stay blocked, and `instructions` offers a
retry:

```console
$ orca-planner step fail issue-42 verify verify-1 "two tests fail on header-only files" --yes
...
verify: Run every check on the integrated result. (failed)

$ orca-planner instructions issue-42
## Actions
### 1. retry: [issue-42] Retry verify, which failed: two tests fail on header-only files

orca-planner step retry issue-42 verify verify-1 --yes

$ orca-planner step retry issue-42 verify verify-1 --yes
...
Ready steps: verify

$ orca-planner step claim issue-42 verify verify-2 --worker agent-verify --yes
$ orca-planner step complete issue-42 verify verify-2 work/evidence-verify.json --yes
...
Ready steps: docs, conclude
approve [approval]: approved
```

A retry runs the same step again as a new attempt. Completed steps are never reopened, so
the fix belongs to the retried step: give the new attempt the failure reason. If the fix is
too big for it, finish this task and add a follow-up task to the plan.

## 8. Conclude: memory for the next task

The `conclude` step hands back a `conclusion` file with front matter and four sections:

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

On completion it is stored in memory (`.orca-planner/memory/` by default), with the task
and the workflow added. The next task's `plan` step recalls it automatically:

```console
$ orca-planner step brief issue-43 plan
...
## Prior conclusions

---
task: issue-42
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

After `merge` completes, the task is finished and `instructions` returns `done`.
The event log records every transition, including who decided what:

```console
$ orca-planner task events issue-42
Events of task issue-42
2026-12-06T15:47:54+00:00 created (hitl=false, workflow=feature-tdd@1, param.merge_request=false)
2026-12-06T15:47:54+00:00 step_added intake
...
2026-12-06T15:47:54+00:00 sealed (steps=13)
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
  plans/issue-42/plan.json            the plan: its task IDs and links
  tasks/issue-42/task.json            the task: steps, attempts, gates, pin
  tasks/issue-42/events.jsonl         the transition log above
  tasks/issue-42/evidence/STEP/ATTEMPT/...   archived outputs
  memory/index.jsonl, issue-42.md     the conclusion, recalled by later tasks
~/.orca-planner/
  steps/, workflows/feature-tdd@1.yaml   the user workflow store (now marked tested)
  pins/feature-tdd@1/issue-42~TAG     this task pins that version (TAG names the project)
  runs/feature-tdd@1/issue-42~TAG.json   run statistics, used by promote
```

## Variant: with a person in the loop (`--hitl`)

With `--hitl`, the approval waits for a person. After `verify` completes, `instructions`
returns an `approve` action instead of moving on:

```console
$ orca-planner plan create issue-43 request.md --workflow feature-tdd --hitl --yes
...   (intake through verify completed as above)

$ orca-planner instructions issue-43
## Actions
### 1. approve: [issue-43] Approve
- Option `approved` leads to: nothing further

orca-planner decision resolve issue-43 approve approved --yes

## Blocked
- `docs` waits for: approve
- `conclude` waits for: approve
- `mr` waits for: deliver

$ orca-planner decision resolve issue-43 approve approved --yes
Ready steps: docs, conclude
approve [approval]: approved
```

Here `merge_request` keeps its default (`true`), so `deliver` chose `mr` and `merge` is the
skipped branch. A decision without a `resolve` rule would appear as a `decide` action, and
you would choose a branch with `decision resolve TASK NODE BRANCH --yes`. Under `--no-hitl`
such a workflow is refused at `plan create`.

## Variant: `feature-tdd` inside a larger workflow

[`examples/jira-workflow/`](../examples/jira-workflow/) wraps `feature-tdd@1` in a workflow
that reads a Jira ticket first and closes it at the end. The `build` node is
`uses: workflow:feature-tdd@1`; creating the task expands it into steps named by path:

```console
$ examples/jira-workflow/install.sh
$ orca-planner plan create proj-44 request.md --workflow jira-workflow --hitl --yes
...   (intake, then build.intake through build.verify completed)

$ orca-planner instructions proj-44
## Actions
### 1. approve: [proj-44] Approve
- Option `approved` leads to: nothing further

orca-planner decision resolve proj-44 build.approve approved --yes

$ orca-planner decision resolve proj-44 build.approve approved --yes
Ready steps: build.docs, build.conclude
build.approve [approval]: approved

$ orca-planner task show proj-44 --mermaid
flowchart TD
  intake["intake<br/>completed"]
  close["close<br/>pending"]
  build[["build<br/>feature-tdd@1<br/>9/12 completed"]]
  intake --> build
  build --> close
```

`task show proj-44 --expand build` draws the inner steps with their statuses.

## Variant: Orca workers do the steps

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
  template: coordinator_prompt@2
  started: 2026-12-14T20:20:06+00:00
```

`orca start` needs `repo` (and a model) under `[orca]` in `.orca-planner/config.toml`. It
opens one top-level Orca worktree named `plan-issue-42`, starts the coordinator agent in it
with the fixed `coordinator_prompt@2` prompt, and saves the receipt as
`.orca-planner/workspaces/plan-issue-42.json`. Running it again prints the same receipt and
calls nothing in Orca. The prompt gives the coordinator the absolute plan store and project
root: its own worktree has no `.orca-planner`, so it runs every command as
`orca-planner --store STORE --project PROJECT ...` and sees the same plan. Then it loops:
`instructions`, dispatch every ready step, end its turn, record each `worker_done` with
`step complete`, repeat. Decisions and approvals pass on evidence. A plan of several tasks is
started the same way: `orca start svc --yes` opens one `plan-svc` workspace whose coordinator drives
every task of the plan.

The coordinator dispatches each step itself. orca-planner claims the step, starts one worker
with the brief, and saves the receipt:

```sh
orca-dev orchestration run-create --objective "Fix issue 42" --environment local --json   # gives RUN_ID
orca-planner orca dispatch issue-42 tests tests-1 --run RUN_ID --model claude-sonnet-5-5 --yes
orca-planner orca dispatch issue-42 impl  impl-1  --run RUN_ID --model claude-sonnet-5-5 --yes
# Orca wakes the coordinator with worker_done for each; record it:
orca-planner step complete issue-42 tests tests-1 evidence-tests.json --yes
```

By default each worker opens as a child worktree of the caller's workspace
(`--placement child`, Orca's `--worktree new-child`), so a plan adds one entry to the Orca
sidebar, not one per step. `--placement current` runs the worker in the caller's own
worktree. A child whose step works in another repository than the coordinator takes
`--repo id:REPO_ID` (or `[orca] repo`) and still nests under the coordinator's workspace, so a
plan that spans two repositories stays one entry in the sidebar. `--placement top-level` opens
a new root worktree, the old behaviour, and is the only placement that needs a repo:

```sh
orca-dev repo list --json                                                                 # gives REPO_ID
orca-planner orca dispatch issue-42 tests tests-1 --run RUN_ID --placement top-level --repo id:REPO_ID --model claude-sonnet-5-5 --yes
```

Set the default with `placement = "child" | "current" | "top-level"` under `[orca]`. Any
other value is refused with `invalid_settings` before anything is claimed.

Repeating a dispatch never starts a second worker, and repeating it with another placement
is refused with `workflow_gate`. After a coordinator restart, `instructions` shows a `wait`
action whose `orca reconcile` command reattaches the worker.

## Variant: several tasks linked into a plan

When the work spans several tasks, say an API, a backend and a frontend, declare them in one
plan file. Here `producer@1` (steps `contract` then `rest`) and `consumer@1` (steps `use`,
which takes input `contract`, then `finish`) are project workflows, and `standalone@1` builds
an unrelated `site`. Each entry of `links:` names the producer (`from`), the consumer (`to`),
the `outputs` handed over and a `mode`: `after-output` (the default) waits only for the step that
produces the output, `after-task` waits for the whole producer task:

```yaml
id: svc
hitl: false
tasks:
  api:      {request: requests/api.md,      workflow: producer@1}
  backend:  {request: requests/backend.md,  workflow: consumer@1}
  frontend: {request: requests/frontend.md, workflow: consumer@1}
  site:     {request: requests/site.md,     workflow: standalone@1}
links:
  - {from: api, to: backend, outputs: [contract]}
  - {from: api, to: frontend, outputs: [contract], mode: after-task}
```

```console
$ orca-planner plan compile svc.yaml --yes
Plan svc (saved)
4 tasks, no human in the loop, compiled; done: no

Order: api, backend, frontend, site
api -> backend [after-output]: contract
api -> frontend [after-task]: contract

Ready steps: api:contract, site:page
...
```

One loop drives all four tasks. `instructions svc` lists the dispatch actions of
`api` and `site`, each naming its task, and shows `backend:use` and `frontend:use` waiting
for `api:contract`. Claiming a consumer early is refused:

```console
$ orca-planner step claim backend use use-1 --worker w --yes
error [workflow_gate]: Step 'use' is waiting on ['api:contract'] in plan 'svc'.
  waiting_for: ['api:contract']
  plan: svc
  next: Inspect the current requirements with 'orca-planner plan show PLAN_ID --json'.
```

The `after-task` consumer waits longer: `frontend:use` waits for `api:contract` and `api:rest`,
because the link needs the whole `api` task. As soon as `api` completes `contract`, the
`after-output` consumer is ready while `api:rest` still runs, and its brief reads the archived
output of that exact attempt:

```console
$ orca-planner plan show svc
...
Ready steps: api:rest, backend:use, site:page
...
frontend [consumer@1] (execution)
  use: pending, waiting on ['api:rest']
  finish: pending, waiting on ['frontend:use', 'api:rest']

$ orca-planner step brief backend use --json   # result.inputs and result.imports
{"contract": ".../.orca-planner/tasks/api/evidence/contract/contract-1/contract.md"}
{"contract": "api:contract"}
```

`plan show svc` also generates the Mermaid diagram from the links (`--mermaid` prints only that);
relations are written once, in `links:`:

```console
$ orca-planner plan show svc --mermaid
flowchart TD
  api["api"]
  backend["backend"]
  frontend["frontend"]
  site["site"]
  api -->|contract| backend
  api -->|after task: contract| frontend
```

An `after-output` link must name an output, and the old hand-written `diagram:` key is refused,
both before anything is created:

```console
$ orca-planner plan compile bad.yaml --yes
error [invalid_plan_file]: 1 plan file error(s): backend: link api -> backend needs 'outputs' (after-output) (line 7)

$ orca-planner plan compile old.yaml --yes
error [invalid_plan_file]: 1 plan file error(s): 'diagram' is no longer a plan key: declare each relation under 'links:' with from, to, outputs, mode and metadata
```

`task show` and `step brief` stay task-local and can list a step that
`claim` refuses, so drive a plan with `instructions PLAN_ID` and `plan show`.

Every task knows its plan: `task show --json` and each entry of `task list --json` carry
`plan_id`, and `plan list` lists the plans.

```console
$ orca-planner plan list
issue-42  open  no-hitl  1 task  0 finished
```

Before work starts, `task edit` changes a task in place; once a step is claimed it refuses with
`task_started`, and a plan compiled from a file with `plan_sealed`:

```console
$ orca-planner task edit issue-42 --param merge_request=true --yes
```

To throw a plan away, `plan delete PLAN_ID` is a dry run that exits 2 and lists what would go;
`plan delete PLAN_ID --yes` removes it. Unfinished or finished work, and a bound plan, need
`--force`; a claimed step is always refused (`plan_step_active`).
