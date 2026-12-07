# Memory: prior conclusions

- The brief of a `plan` step lists `prior_conclusions` recalled for the request.
- When a `conclude` task completes, the file named by its `conclusion` output is checked for the
  sections below and stored.
- A memory failure never blocks the plan; it is reported in `result.warnings`.

## Conclusion file

```markdown
---
outcome: delivered        # delivered | abandoned | failed
---
## Decisions
## Gotchas
## Do differently
## Evidence
```

## Adapters (`.orca-planner/config.toml`)

```toml
[memory]
adapter = "command"                     # file (default) | none | command
recall = "noesis search --json {query}" # placeholders {query}, {limit}
remember = "noesis remember --file {path}"
```

`file` keeps `.orca-planner/memory/index.jsonl` and one `PLAN.md` per plan.
