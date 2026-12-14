# Verification
785 passed, 1 skipped (file and sqlite). ruff check, ruff format --check src tests, mypy: clean.
ddd-auditor: pass, no findings (manual review; its automated layer check did not apply to the src layout).

| AC | Evidence (tests/test_missing_requirements.py) |
|---|---|
| 1 | test_ac1_* |
| 2 | test_ac2_* (plan, text, program) |
| 3 | test_ac3_* (claim, dispatch starts no worker) |
| 4 | test_ac4_* |
| 5 | test_ac5_* |
| 6 | test_ac6_guide_documents_missing_requirements |
| 7 | full run above; orca-planner-gui not touched |

Note: there is no built-in probe. Without `[capabilities] probe` in `.orca-planner/config.toml`,
only the brief wording applies.
