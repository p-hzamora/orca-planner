# Example: building `feature-tdd` from step definitions

orca-planner ships no workflows. You write your own (a DDD build, a k8s deploy, a test run
for one language) and save them in your workflow store. This folder is one worked example: a
test-first feature workflow, taken apart into the 15 step definitions it is made of, and the commands
that put it back together.

## 1. Decompose the work into step definitions

A step definition is one reusable unit of work: what it needs (`inputs`), what it hands on (`outputs`),
what it may change (`writes`), the fixed prompt an executor follows and the checks that say
it is done. Inputs name outputs of earlier step definitions, or `request`.

| Step definition | Kind | Takes | Hands on |
|---|---|---|---|
| `intake` | task | the request | `request`, `acceptance_criteria`, `requested_cases` |
| `specify` | task | `request`, `acceptance_criteria` | `specification` |
| `test-design` | task | `specification`, `requested_cases` | `test_designs` |
| `plan` | task | `specification`, `test_designs` | `decomposition` |
| `contract` | task | `specification`, `decomposition` | `contract` |
| `write-tests` | task | `contract`, `acceptance_criteria`, `test_designs` | `test_suite` |
| `implement` | task | `contract`, `specification` | `implementation` |
| `integrate` | task | `test_suite`, `implementation` | `integration_branch` |
| `verify` | task | `integration_branch`, `acceptance_criteria` | `verification_report` |
| `approve` | approval | | |
| `write-docs` | task | `specification`, `verification_report` | `docs` |
| `conclude` | task | `request`, `decomposition`, `verification_report` | `conclusion` |
| `delivery-choice` | decision | | branch `mr` or `direct` |
| `merge-request` | task | `integration_branch`, `conclusion` | `delivery` |
| `merge` | task | `integration_branch`, `conclusion` | `delivery` |

The `kind` value `task` in a step definition file marks one that a worker runs (the other kinds are
`decision` and `approval`); the file format keeps that spelling.

`test-design` labels every test `new` (behaviour the change adds, so it must fail before the
change) or `guard` (behaviour that already works, so it passes today and must keep passing).
`write-tests` checks each kind on its own terms, so a guard is never counted as a test that
failed to fail.

Each one is a file in [`steps/`](steps/). Add them one by one:

```sh
orca-planner step-definition validate steps/intake.yaml                    # check without saving
orca-planner step-definition create intake --from steps/intake.yaml --user --yes
orca-planner step-definition brief intake --request request.md             # preview what an executor gets
```

`--user` saves to `~/.orca-planner`, which every project sees. Leave it out to keep a step definition
in this project's `.orca-planner/` only.

## 2. Wire the step definitions into a workflow

[`feature-tdd.yaml`](feature-tdd.yaml) is a Mermaid diagram plus the step definition version each node
runs. `[step]`, `((approval))` and `{decision}` set the node kind; `tests` and `impl` both
follow `contract`, so they run in parallel. The `deliver` decision has a `resolve` rule
driven by the `merge_request` parameter, so a task without a person in the loop can settle
it.

```sh
orca-planner workflow validate feature-tdd.yaml                 # every step definition must exist first
orca-planner workflow create feature-tdd --from feature-tdd.yaml --user --yes
orca-planner workflow show feature-tdd --mermaid
```

Or do parts 1 and 2 in one go: `./install.sh` (add `--project` for this project only).

## 3. Use, change and remove it

```sh
orca-planner plan create issue-7 request.md --workflow feature-tdd --no-hitl --yes   # any project
orca-planner workflow edit feature-tdd --from feature-tdd.yaml --user --yes
orca-planner workflow delete feature-tdd@2 --user --yes
orca-planner step-definition delete write-docs --user --yes
orca-planner workflow export feature-tdd --output feature-tdd.bundle --yes   # share it
orca-planner workflow import feature-tdd.bundle --user --yes                 # on another machine
```

- A version a task pins is never changed: `edit` writes the next version instead.
- `workflow delete` is refused while tasks pin the version; `--force` deletes it anyway.
  Tasks keep their own copy of the steps, so they carry on.
- `step-definition delete` is refused while any workflow uses the step definition: delete or edit the workflow
  first.
