# Example: `feature-tdd` as a sub-workflow

`jira-workflow` reads a Jira ticket, builds it with the whole
[`feature-tdd`](../feature-tdd/) workflow, then closes the ticket. The build is one node,
`uses: workflow:feature-tdd@1`, so the 15 feature-tdd step definitions are reused, not copied.

```mermaid
flowchart TD
  intake[Read ticket] --> build[[Build with feature-tdd]]
  build --> close[Close ticket]
```

| Node | Uses | Takes | Hands on |
|---|---|---|---|
| `intake` | [`jira-intake@1`](steps/jira-intake.yaml) | the request | `ticket` |
| `build` | `workflow:feature-tdd@1` | the request | nothing (feature-tdd declares no `outputs:`) |
| `close` | [`jira-close@1`](steps/jira-close.yaml) | `ticket` | `ticket_update` |

[`jira-workflow.yaml`](jira-workflow.yaml) draws `build` with `[[...]]` and forwards its own
`merge_request` parameter: `with: {merge_request: params.merge_request}`.

## Install

feature-tdd goes first: a workflow is checked against the workflows and step definitions it names.

```sh
examples/feature-tdd/install.sh            # add --project for this project only
examples/jira-workflow/install.sh          # same scope as above
orca-planner workflow validate examples/jira-workflow/jira-workflow.yaml
orca-planner workflow show jira-workflow --mermaid               # build drawn collapsed
orca-planner workflow show jira-workflow --expand build --mermaid
```

## Run it

```sh
orca-planner plan create proj-42 request.md --workflow jira-workflow --hitl --yes
orca-planner task show proj-42 --expand build --mermaid
orca-planner decision resolve proj-42 build.approve approved --yes   # once build.verify is done
```

The task is flat: feature-tdd's steps and gates carry the node path (`build.specify`,
`build.approve`, `build.deliver`), and their briefs say where they came from:
`build.specify (specify@1, in feature-tdd@1)`. `build.intake` runs after `intake`, and
`close` waits for feature-tdd's delivery step (`build.mr` or `build.merge`).

## Notes

- `close` can take only `ticket` as an input: feature-tdd@1 declares no `outputs:`, so its
  `delivery` stays private. Its brief still names the delivery step's output as upstream
  work. (feature-tdd cannot simply publish `delivery`: both `mr` and `merge` produce it, and
  `validate` refuses two producers of one published name.)
- `workflow promote jira-workflow@1` is refused while `feature-tdd@1` is a draft.
  `workflow delete feature-tdd@1` is refused while jira-workflow uses it, even with `--force`.
- `workflow export jira-workflow --output jira.bundle --yes` bundles jira-workflow,
  feature-tdd and every step definition both pin.
