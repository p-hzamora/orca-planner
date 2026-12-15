# Specification: `plan-workspace`. One Orca workspace per plan, with workers nested inside

> Since dispatch-model-flag, the `agent` and `coordinator_agent` settings are `model` and `coordinator_model`; see `skill_guides/orca-planner/references/orca.md`.

Status: refined (specify@2) · 2026-12-14 · task `specify` of plan `plan-workspace`
Inputs: intake `request.md`, `acceptance_criteria.md` (AC1–AC12), `requested_cases.md` (TC1–TC11).
Method: sdd-workflow (spec, then tests, then code) with ddd-hexagonal-python (dependencies point inward, handlers return DTOs, adapters end in `Adapter`, typed errors rooted in `raised.AppException`).

Where this spec quotes the user, it keeps their words in quotation marks or code. Everything else
refines those words and never contradicts them.

---

## 1. Problem and goal (user's wording)

- Problem: "`orca dispatch` starts every worker with `--worktree new-top-level`, so 3 plans make ~45 root worktrees in the Orca sidebar."
- Goal: "saying "tackle plan X" (or program Y) opens one plan workspace with a coordinator agent that runs the whole plan, and its workers live inside that workspace."

## 2. Bounded contexts, layers and ubiquitous language

### 2.1 Contexts touched

| Context | Package | Role in this change |
|---|---|---|
| **Planning** | `bounded_context/planning` | Owns Plan, Program, Task/Attempt/Dispatch, the Orca outbound port, dispatch and the new start handler. Every requirement belongs here. |
| **Workflow** | `bounded_context/workflow` | Not changed. It is named only because its terms collide with the new ones (§2.3). |
| CLI interface | `interfaces/cli` | Delivery: commands, options, the composition root (`bootstrap.py`), settings parsing, error rendering. |
| Skill guide (docs) | `skill_guides/orca-planner`, `README.md`, `docs/` | Agent-facing contract. It is not code, but it is a deliverable. |

No new bounded context is needed. Orca is an external system, reached only through the outbound
port `IOrcaWorkers` (an anti-corruption layer: Orca's JSON never reaches the domain).

### 2.2 Model elements

| Element | Kind | Layer | Change |
|---|---|---|---|
| `Plan` | Aggregate root | domain | Not changed. A plan workspace refers to it by plan ID only. |
| `Program` | Aggregate root | domain | Not changed. A program workspace refers to it by program ID; its plans come from `Program.order`. |
| `Task`, `Attempt` | Entities (in Plan) | domain | Not changed. |
| `Dispatch` | Value-like entity on `Attempt` | domain | **Changed**: `repo` becomes optional, because it is required only for `top-level`. The entity gains `placement`. |
| `WorkerPlacement` | **New value object** (`child` / `current` / `top-level`) | domain | Validates the value. It maps to the Orca selector `new-child` / `current` / `new-top-level` in the adapter, not in the domain. |
| `Workspace receipt` (`WorkspaceReceipt`) | **New value object / DTO** | application (DTO), infrastructure (persisted) | Records one coordinator launch: kind (`plan`/`program`), subject ID, workspace name, Orca worktree/workspace ID, terminal/agent handle if Orca returns one, run ID, store path, template version, agent, effort, created-at. |
| `CoordinatorPrompt` | **New domain service (pure function)** + versioned template | domain (rendering of fixed text, no I/O) | Renders the prompt deterministically from plan/program ID, absolute store path, run ID and template version. |
| `OrcaDefaultsDto` | DTO | application | **Changed**: adds `placement` (default `child`), `coordinator_agent` and `coordinator_effort`. |
| `IOrcaWorkers` | Outbound port | application/ports | **Changed**: `start` takes the placement. It gains `open_workspace(...) -> WorkspaceReceipt`, and a locate-by-name used only to reconcile. |
| `IWorkspaceReceipts` | **New outbound port** (or a method on the planning store) | application/ports | `find(kind, id)` and `save(receipt)`. The receipt is written at most once per subject. |
| `OrcaStartHandler` | **New command handler** | application/handlers/commands (`orca_start_handler.py`) | Idempotent start (§3.2). |
| `OrcaDispatchHandler` | Command handler | application | **Changed**: resolves the placement, and requires a repo only for `top-level`. |
| `OrcaWorkersAdapter` | Adapter | infrastructure/outbound/orca | **Changed**: `--worktree` comes from the placement, and `--repo` is sent only for `top-level`. It adds an `orca worktree create` call. |
| Receipt persistence | Adapter | infrastructure/outbound/persistence | Writes the file atomically under the plan store (§3.2, R2.6). |
| `orca start` command, `--placement` option, `[orca]` keys | Interface | interfaces/cli | New. |

### 2.3 Ubiquitous language: terms that mean different things in two contexts (flagged)

| Term | Meaning A | Meaning B | Rule in this spec |
|---|---|---|---|
| **placement** | *Existing*: `OrcaDispatchHandler.placement()` returns the saved `DispatchDto`, and the test `test_conflicting_placement_for_one_assignment_is_refused` uses the word for the whole dispatch identity. | *New*: where a worker's worktree goes (`child`/`current`/`top-level`). | From now on "placement" means only meaning B. Rename the existing static method (for example to `saved_dispatch`). The old test name may stay (a guard), and its docstring says "dispatch identity". |
| **run** | *Workflow context*: `RunRecord` / `RunRegistry`, the outcome of a plan built from a workflow version (promotion evidence). | *Orca*: an Orca orchestration Run (`run-create`, `--run`). | "run ID" in the prompt, the receipt and `orca start` always means the **Orca Run ID**. Code says `orca_run` where it could be confused. |
| **workspace** | *Existing*: `WorkerReceipt.workspace` / `Dispatch.workspace`, Orca's identifier for the worktree a worker runs in. | *New*: the "plan workspace" / "program workspace", the one top-level Orca worktree named `plan-<id>` / `program-<id>` that holds the coordinator. | "Plan workspace" and "program workspace" (together, a **coordinator workspace**) always carry their qualifier. A bare `workspace` keeps meaning A. |
| **store** | *Planning*: the plan store (`--store`, `ORCA_PLANNER_STORE`; a directory for file, a database for sqlite). | *Workflow*: the workflow store / step store (project and user layers under `.orca-planner/` and `~/.orca-planner`). | "Store" in R4 means the **plan store** only. The workflow layers and `config.toml` are the "project root" (§3.4, R4.4). |
| **dispatch** | *orca-planner*: `orca-planner orca dispatch` reserves a task and starts a worker. | *Orca*: a Dispatch record (`dispatch_id`, `--dispatch-id`). | This is already the case and does not change. The prompt says "orca-planner orca dispatch" in full. |
| **coordinator** | *Orca*: the caller that owns a Run and receives `worker_done`. | *New*: the agent `orca start` launches in a coordinator workspace. | These are the same thing on purpose: the launched agent becomes the Orca coordinator of its Run. |

---

## 3. Requirements

Each requirement carries an ID, its source (the user's words), its context and layer, and its
verification. "Planning" is the bounded context of every requirement.

### R1. Worker placement (Scope 1)

User: "`[orca] placement = "child" | "current" | "top-level"` plus a `--placement` flag on `orca dispatch`. Default `child` (`--worktree new-child`). `--repo` is needed only for `top-level`."

| ID | Behaviour | Layer |
|---|---|---|
| R1.1 | `[orca] placement` accepts exactly `child`, `current`, `top-level`. When it is absent, the default is `child`. | interface (settings parse in `bootstrap.build_orca_defaults`), application (`OrcaDefaultsDto.placement`) |
| R1.2 | `orca dispatch --placement {child,current,top-level}` overrides `[orca] placement`. | interface |
| R1.3 | Mapping: `child` → `worker-start --worktree new-child`, `current` → `--worktree current`, `top-level` → `--worktree new-top-level`. The mapping lives in `OrcaWorkersAdapter`. The domain holds only the `WorkerPlacement` value. | domain (VO), infrastructure (mapping) |
| R1.4 | `--repo` (flag or `[orca] repo`) is **required only for `top-level`**. With `top-level` and no repo, the command keeps today's `missing_orca_repo` (`invalid_usage`), and nothing is claimed. With `child`/`current`, `--repo` is not sent to Orca, and a configured repo is ignored. | application (handler), infrastructure (argv) |
| R1.5 | The creation flags `--base-branch` and `--name` are sent only for `child` and `top-level`. Orca rejects creation flags for `current` (Orca CLI note: "Creation flags … are rejected for current/existing worktrees"). | infrastructure |
| R1.6 | An invalid placement value, from the config or the flag, fails with `invalid_settings` before any claim, and worker-start is **not called**. | interface (config), interface/domain (flag → VO validation surfaced as `invalid_settings`) |
| R1.7 | The saved `Dispatch` records the placement and an optional repo, so reconcile and retries reuse the same placement. A repeated dispatch with a different placement for the same assignment is refused as `workflow_gate` (consistent with the existing conflicting-dispatch rule). | domain (`Dispatch`), infrastructure (persistence, backwards compatible: missing `placement` in old documents reads as `top-level`, missing `repo` stays required for top-level only) |
| R1.8 | `instructions` prints dispatch commands that match the placement: with `child`/`current` it omits `--repo <repo>`, and with `top-level` it keeps today's `--repo` flag. | application (`instructions_handler.dispatch_flags`). **Scope note**: this file is not in the user's "Paths in scope" list, but R1.4 implies the change. It is a minimal consequential change (§6, A3). |

### R2. `orca start` (Scope 2, decisions 1–2)

User: "New command `orca-planner orca start PLAN|--program ID --yes`: creates one top-level Orca worktree named `plan-<id>`, launches the coordinator agent with a fixed prompt, and saves a receipt. Running it again never launches a second coordinator."
Decision: "A program gets one workspace named `program-<id>`; the coordinator of that workspace runs every plan of the program, and all their workers nest inside it as children."

| ID | Behaviour | Layer |
|---|---|---|
| R2.1 | CLI: `orca-planner orca start PLAN --yes` or `orca-planner orca start --program ID --yes`. Exactly one of the two is given, otherwise `invalid_usage`. Without `--yes` the command follows the CLI's existing confirmation contract (it describes the action and changes nothing). | interface |
| R2.2 | The subject must exist: an unknown plan gives `unknown_plan`, and an unknown program gives `unknown_program`. These checks are read-only and make no Orca call. | application (read repositories) |
| R2.3 | It creates **one top-level** Orca worktree named `plan-<id>` (`program-<id>` for a program), using `[orca] repo` and `base` (repo is required here, because a coordinator workspace is always top-level, otherwise `missing_orca_repo`). It does this and launches the coordinator agent with the rendered prompt in **one Orca call**: `orca worktree create --name … --repo … [--base-branch …] --agent … [--model …] [--effort …] --prompt … --no-parent --json`, pinned to `--environment local` like every existing call. | infrastructure (adapter), application (handler orchestrates) |
| R2.4 | Agent and effort (decision 2): `[orca] coordinator_agent` / `coordinator_effort` when set, else `[orca] agent` / `effort`. These keys apply **only to `orca start`**: `dispatch` keeps using `agent`/`effort` and the node/step worker chain. When no agent resolves, the result is `missing_worker_agent` (`invalid_usage`), with no Orca call. | application (`OrcaDefaultsDto.coordinator` property), interface (key validation) |
| R2.5 | Idempotency: when a receipt already exists for (kind, id), `orca start` returns **that same receipt** and makes **no Orca call**. "Running it again never launches a second coordinator." | application |
| R2.6 | The receipt is saved after Orca confirms, as a single atomic write (write a temporary file, then rename) under the plan store: `<store>/workspaces/<plan|program>-<id>.json` for the file backend, and the same folder next to the database for sqlite (as `EvidenceArchive` does). It is written under the store's existing writer lock, so two concurrent `orca start` calls cannot both launch. | infrastructure (persistence adapter behind `IWorkspaceReceipts`) |
| R2.7 | A program workspace's coordinator runs **every plan of the program** with `instructions --program ID`. All workers it dispatches nest inside its workspace, because placement `child` resolves against the caller's workspace (Orca `--from` defaults to `ORCA_TERMINAL_HANDLE`). A plan that already has its own plan workspace receipt is not given a second coordinator by a program start. The program coordinator simply drives it, and `orca start PLAN` for a plan of a started program returns `workflow_gate` naming the program workspace. | application |
| R2.8 | Output: the response is a receipt DTO, rendered by the CLI as JSON (`--json`) or text (workspace name, Orca IDs, run ID, store path, template version). | application (DTO), interface (response model) |

### R3. Fixed coordinator prompt (Scope 3)

User: "the CLI renders it from a versioned template (plan ID, store path, run ID, loop rules: instructions → dispatch ready → end turn → on worker_done task complete → repeat; ask/approvals → human). It is deterministic, so tests can compare it exactly."
Decision: "No human in the loop: approvals pass on evidence."

| ID | Behaviour | Layer |
|---|---|---|
| R3.1 | The template is versioned text shipped in the package (for example `coordinator_prompt@1`). Its version is in the rendered text and in the receipt. Changing the wording means a new version. | domain (pure renderer), with the template as a package resource read through the renderer, not through an adapter, because it is code, not data |
| R3.2 | Inputs: the subject (plan ID or program ID), the **absolute** plan store path, the backend, the Orca run ID (or the fixed run-creation clause, see A1), and the template version. **No timestamps, random IDs, environment-dependent paths or dict-order-dependent output.** The same inputs give byte-identical output. | domain |
| R3.3 | It contains a coordinator preamble marker (a fixed first line, for example `=== ORCA-PLANNER COORDINATOR (coordinator_prompt@1) ===`), so the skill guide can tell a coordinator agent apart (R5.2). | domain |
| R3.4 | Loop rules, in this order and with the user's arrows: "instructions → dispatch ready → end turn → on worker_done task complete → repeat". Concretely: run `orca-planner --store <abs> instructions <PLAN>` (or `--program <ID>`), run every ready `orca-planner orca dispatch …` step, end the turn, and when Orca wakes you with `worker_done`, record it with `task complete` (or `task fail`), then repeat until finished. | domain (text) |
| R3.5 | "ask/approvals → human" **as amended by the 2026-12-14 decision**: approvals pass on evidence (`decision resolve` with the evidence, no human wait). Questions a worker asks are answered by the coordinator from the plan. Only an escalation the coordinator cannot resolve goes to the human. Delivery merges directly into main, with no merge request (the plan's own workflow carries this out, and the prompt states it). See §6 A2 for the conflict between the two user statements. | domain (text) |
| R3.6 | The prompt repeats the absolute store path in every command it shows (`orca-planner --store <abs> …`), and says never to run orca-planner without it (R4). | domain (text) |

### R4. Shared store (Scope 4)

User: "the coordinator must use the original plan store, not an empty one in its own worktree. `orca start` passes the store as an absolute path (`--store`/env var), and the prompt repeats it."
Prior gotcha (noesis, *Run orca-planner plan claims from the main checkout, not from a worktree*, convention 01M9DYD7…): "Git worktrees for orca-planner feature branches have no plan store." This requirement fixes that for coordinators.

| ID | Behaviour | Layer |
|---|---|---|
| R4.1 | `orca start` resolves the active plan store (`--store` > `ORCA_PLANNER_STORE` > settings file > `[storage] path` > default) to an **absolute** path (`Path.resolve()`), and uses it in the prompt and the receipt. | interface (resolution already lives in `CliState.build`; expose the resolved path to the handler) |
| R4.2 | The coordinator gets the store in two ways: the env var `ORCA_PLANNER_STORE=<abs>` (and `ORCA_PLANNER_BACKEND` when it is not `file`) if Orca's `worktree create` can set the agent's environment, and **always** through `--store <abs>` in every command of the prompt (R3.6). The prompt alone is enough. The env var is a convenience. | infrastructure / domain (text) |
| R4.3 | Run in another directory (the coordinator's own worktree), `orca-planner --store <abs> plan show <id>` shows the **same plan**: the same tasks, statuses and events as from the original checkout. | (verification of existing resolution) |
| R4.4 | **Gap (found during refinement)**: `.orca-planner/config.toml`, `pins/`, `runs/` and `memory/` are **not versioned** (see `.gitignore`), and `bootstrap.CONFIG` is relative to the cwd. A coordinator in a fresh worktree would therefore lose `[orca]` defaults (repo, agent, placement) and the project workflow layer, even with the right `--store`. Requirement: when `orca start` launches a coordinator, orca-planner run in that coordinator workspace resolves the project config and the project workflow layer from the **original project root**. Minimal design: a new env var/global option `ORCA_PLANNER_PROJECT=<abs project root>` (where `.orca-planner/config.toml` lives). When it is set, `CONFIG` and `store_layers()[0]` resolve under it, and `orca start` passes it with the store and repeats it in the prompt. See §6 A4. | interface (bootstrap), domain (prompt text) |

### R5. Skill guide (Scope 5)

User: "in `references/orca.md`, "tackle plan X" means run `orca start`, then stop. An agent whose prompt has the coordinator preamble follows the loop."

| ID | Behaviour | Layer |
|---|---|---|
| R5.1 | `skill_guides/orca-planner/references/orca.md` states that "tackle plan X" (or "tackle program Y") means: run `orca-planner orca start X --yes` (or `--program Y`), report the receipt, **then stop**, and do not dispatch from the current session. | docs |
| R5.2 | It states that an agent whose prompt starts with the coordinator preamble (R3.3) follows the loop in R3.4, with the store from its prompt. | docs |
| R5.3 | It documents `placement`, `--placement`, `coordinator_agent`/`coordinator_effort`, the new rule that `--repo` is only for top-level, and the `[orca]` key list. It replaces the sentence "Only these four keys". `README.md` and `docs/cheatsheet.md` document the new command and settings. The top-level `SKILL.md` routing table points "tackle plan" to `orca.md` if it lists triggers. | docs |

### R6. Failure and recovery

User: "Orca unavailable → `orca_unavailable`, and nothing is half-saved, so it can be reconciled."

| ID | Behaviour | Layer |
|---|---|---|
| R6.1 | Any failure of the `orca worktree create` call (cannot launch, timeout, non-ok response, incomplete receipt) raises `OrcaUnavailable` (`orca_unavailable`, exit 1). **No receipt file and no temporary file is left**, and the plan/program documents are untouched. | infrastructure (adapter raises), application (save only after success) |
| R6.2 | Reconcile: a later `orca start` with no saved receipt must not create a second coordinator when the earlier call did reach Orca (for example a timeout after creation). The adapter treats Orca's "name already exists" answer for `plan-<id>`/`program-<id>`, or a pre-check done **only after a failed attempt**, as a signal to *locate* the existing worktree by `name:` and build the receipt from it. The happy path stays a single Orca call (AC3). See §6 A5. | infrastructure |
| R6.3 | Existing dispatch errors keep their codes: `missing_orca_repo` and `missing_worker_agent` (both `invalid_usage`), `workflow_gate`, and `orca_unavailable`. | all |

### R7. Guards (non-functional)

User: "The existing dispatch/reconcile tests keep passing (guards)."

| ID | Behaviour |
|---|---|
| R7.1 | `tests/test_orca.py`, `test_worker.py`, `test_orca_defaults.py`, `test_instructions.py` and `test_programs.py` keep passing. They change only where the default worktree flag moves from `new-top-level` to `new-child` (or where a test passes `--placement top-level` to keep its old argv). |
| R7.2 | `tests/snapshots/cli_surface.json` is regenerated for the new command and flag, and nothing else in it changes. |
| R7.3 | Architecture: the domain imports no Typer/subprocess/tomllib. The renderer is pure. `OrcaWorkersAdapter` is the only module that knows Orca argv. Handlers return DTOs. |
| R7.4 | `ruff`, the type checker and the whole test suite are green before delivery. Delivery: "merging directly into main (no merge request)". |

---

## 4. Constraints

1. **DDD/hexagonal** (convention *orca-planner features are implemented with feature-tdd@3 and the DDD hexagonal skill*, 01M9DHAB…): dependencies point inward. The domain has no framework or I/O imports. Expansion and I/O live in infrastructure adapters. Interface errors stay in the CLI layer. A `ddd-reviewer` pass checks the result.
2. **Worker launch** (decision *worker: {agent, effort} on steps and nodes*, 01M9QAEV…, accepted): workers start with `orca orchestration worker-start --effort`, not `orca worktree create`. The worker choice order (flag > node > step > `[orca]`) is unchanged. `coordinator_*` does not enter this chain.
3. **`--effort` needs `--model`** (decision *Orca workers run on Sonnet 5.5, Opus only coordinates*, 01M9TR5C…, proposed): Orca rejects `--effort` without `--model`, and the coordinator is the Opus session. The coordinator launch must pass a model whenever it passes an effort. Because `[orca]` has no `model` key today, see §6 A6.
4. **Pin to local Orca**: every Orca call keeps `--environment local --json` (existing adapter rule).
5. **Run-scoped recovery** (*Agent launch authority*, 3WD98J…): the Orca runtime owns Run/Task/Dispatch state, and orca-planner only keeps receipts. The two-phase pattern for dispatch (save the intent, call Orca, attach the receipt) stays. `orca start` deliberately saves **nothing** before Orca succeeds (R6.1) and recovers by locating by name (R6.2).
6. **Determinism**: the prompt renderer is a pure function, and its snapshot test compares bytes.
7. **Simplicity / surgical change** (sdd-workflow): no new bounded context, no new persistence backend, and no configurability beyond the keys the user named, plus `ORCA_PLANNER_PROJECT` (R4.4, which a stated requirement needs).
8. **Settings policy**: `[orca]` keys stay non-empty strings. Unknown keys give `invalid_settings`. The key set becomes `repo, base, agent, effort, placement, coordinator_agent, coordinator_effort`.
9. **Paths in scope** (user's list) plus the consequential files listed in §6 A3.

## 5. Out of scope

- Changing the Orca app or CLI (worktree nesting, the sidebar UI, `--retry-request` semantics).
- Placement for **remote** servers (`--on`) and federated workers.
- Automatic cleanup or release of coordinator workspaces or child worktrees after a plan finishes. The coordinator still removes each worker's worktree once its evidence is archived, as today.
- Migrating plans already running with top-level workers. Old dispatch documents keep working (R1.7 back-compat), but they are not moved.
- A `model` key for workers (`[orca] model`) beyond what A6 decides for the coordinator.
- Stopping, restarting or replacing a running coordinator (`orca stop`, `orca restart`). A second start only returns the receipt.
- Health-checking whether the coordinator in a receipt is still alive. The receipt is a record, not a liveness probe.
- Concurrency across different machines sharing one store over a network filesystem.
- Changing the Workflow context (steps, workflows, `RunRecord`, promotion).
- Implementing the merge into main. That belongs to the plan's deliver tasks, not to this feature's code.

## 6. Ambiguities and assumptions (resolved here, so downstream tasks do not guess)

- **A1. Run ID source.** The prompt must carry a "run ID", but no Orca Run exists before the coordinator starts, and a Run belongs to its coordinator. *Resolution*: `orca start` accepts an optional `--run RUN_ID`. When it is given, the prompt and the receipt carry it. When it is not, the template renders a **fixed** clause in its place ("create the Run with `orchestration run-create --objective "plan <id>" --environment local --json` and use its ID for every dispatch"), and the receipt's `run` is `null`. Both variants are deterministic and each gets a snapshot. *Design must confirm* whether Orca lets a Run created by another caller be coordinated by the new agent. If it does not, `--run` is dropped and only the fixed clause stays.
- **A2. "ask/approvals → human" vs the decision "No human in the loop: approvals pass on evidence."** The decision is later (2026-12-14) and says it "replace[s] the open questions". *Resolution*: the prompt follows the decision (R3.5), and keeps human escalation only for what the coordinator cannot answer from the plan.
- **A3. Consequential files outside "Paths in scope"**: `domain/entities/task.py` (`Dispatch.placement`, optional `repo`), `application/dtos/task_dto.py`, `workflow_handler.py` (`ReserveDispatch` carries placement), the persistence adapters (round-trip the new fields), `instructions_handler.py` (R1.8), `exceptions/planning_errors.py` (no new codes expected), `interfaces/cli/app.py` (`ORCA_PLANNER_PROJECT` global option if it is chosen), a new domain renderer module plus its template resource, a new `workspace_receipt` DTO and port, `tests/snapshots/cli_surface.json`, and the new snapshot file(s) under `tests/snapshots/`. Each is minimal and is needed by a stated requirement.
- **A4. Project root for coordinators (R4.4).** The user named only the store. Without the project root, `[orca] placement`/`agent`/`repo` are missing in the coordinator worktree, and dispatch fails with `missing_worker_agent`, or with `missing_orca_repo` for top-level. This would break the user's goal. *Resolution*: add `ORCA_PLANNER_PROJECT`. The alternative (deriving the root from the store's parent) is rejected because it changes behaviour for every existing `--store` user.
- **A5. Reconcile without half-saved state (R6.2).** AC3 wants exactly one Orca call, and AC9 wants nothing saved on failure. Locate-by-name reconciles without local state. *Design must verify* that Orca refuses or reports a duplicate worktree `--name` within a repo. If Orca allows duplicates, the handler runs `worktree show --worktree name:<name>` before creating, which costs one extra read-only call. In that case AC3's "calls Orca once" is read as "launches once", and the test counts `worktree create` calls.
- **A6. Coordinator effort and model.** `coordinator_effort` cannot reach Orca without `--model`. *Resolution*: when an effort is set for the coordinator, `orca start` also needs a model. Add the optional `[orca] coordinator_model`, or fail with `invalid_settings` ("coordinator_effort needs coordinator_model"). Recommended: add `coordinator_model` (it is one key, and the noesis decision requires it). Design picks one of the two. The same latent issue exists for worker `effort` today and is out of scope (§5).
- **A7. Program plus plan overlap (R2.7)**: one coordinator per subject, and a plan inside a started program is driven by the program coordinator.

## 7. Acceptance criteria → verification

All tests use the existing fake Orca CLI pattern (`FAKE_ORCA` script via `ORCA_CLI_COMMAND`, state in `FAKE_ORCA_STATE`), extended with a `worktree create` verb that records argv, prompt and env, plus a failure switch.

| AC (intake) | Requirement | Verification | Test / evidence |
|---|---|---|---|
| AC1 default placement → `--worktree new-child` | R1.1, R1.3 | Dispatch with no `placement` in config and no flag. The fake's recorded argv contains `--worktree new-child` and neither `new-top-level` nor `--repo`. | TC1 `tests/test_orca.py::test_default_placement_starts_worker_as_child` |
| AC1b placement values, flag override, `--repo` only for top-level | R1.2–R1.5, R1.8 | Parametrized: `current` → `--worktree current` (no `--repo`/`--base-branch`/`--name`). `top-level` → `--worktree new-top-level --repo …`. The flag beats the config. `top-level` without a repo → `missing_orca_repo`. `instructions` output with and without `--repo`. | TC9 `tests/test_orca.py` (parametrized), `tests/test_instructions.py` delta |
| AC2 invalid placement → `invalid_settings`, no worker-start | R1.6 | Config `placement = "sibling"` and flag `--placement sibling`: both exit 1 with code `invalid_settings`. The fake records no worker-start, and the plan shows the task still unclaimed. | TC2 `tests/test_orca.py::test_invalid_placement_is_invalid_settings` |
| AC3 one Orca call + receipt | R2.3, R2.6 | `orca start PLAN --yes`: the fake has exactly 1 call (`worktree create`) with `--name plan-<id> --no-parent --agent …`, and the receipt file exists with the fake's IDs. | TC3 `tests/test_orca_start.py::test_start_launches_once_and_saves_receipt` |
| AC4 second call → same receipt, no new call | R2.5 | Call twice. Both JSON outputs are equal, and the fake call count stays 1. | TC4 `tests/test_orca_start.py::test_second_start_returns_same_receipt` |
| AC5 program workspace `program-<id>` | R2.1, R2.7 | Compile a two-plan program, then `orca start --program P --yes`: the fake gets `--name program-P`, and the prompt uses `instructions --program P`. Then `orca start PLAN` for a member plan → `workflow_gate`. | TC10 `tests/test_orca_start.py::test_program_gets_one_workspace` |
| AC6 prompt content | R3.2–R3.6, R4.1 | String assertions on the prompt the fake received: it contains the plan ID, the absolute store path (`Path.is_absolute()` and equal to the resolved store), the run ID (or the fixed run clause), the preamble marker, and the loop steps in order. | TC5 part 1 `tests/test_orca_start.py::test_prompt_names_plan_store_run_and_loop` |
| AC7 determinism + snapshot, versioned template | R3.1, R3.2 | Render twice with the same inputs → equal bytes. Compare with `tests/snapshots/coordinator_prompt@1.plan.txt` (and `.program.txt`, `.no-run.txt`), with the store path set to a fixed absolute fixture path. The template version is in the text and the receipt. | TC5 part 2 `tests/test_orca_start.py::test_prompt_snapshot` |
| AC8 shared store from another directory | R4.1–R4.4 | Create a plan in tmp dir A. Start it, and read the store path from the receipt. `chdir` to an empty tmp dir B (no `.orca-planner`), then run `orca-planner --store <abs> plan show <id>` → exit 0 with the same tasks. Also, with `ORCA_PLANNER_PROJECT=<A>` set in B, `orca dispatch` resolves `[orca]` defaults from A. | TC6 `tests/test_orca_start.py::test_coordinator_elsewhere_sees_same_plan` |
| AC9 Orca unavailable → `orca_unavailable`, nothing half-saved, reconcilable | R6.1, R6.2 | The fake exits non-zero (and separately, `ORCA_CLI_COMMAND` points to a missing binary) → code `orca_unavailable`, with no receipt file or temporary file under `<store>/workspaces/`, and plan.json unchanged byte for byte. Then a fake that "created but lost the reply" → retry → the receipt is built from the located worktree, with 1 creation in total. | TC7 `tests/test_orca_start.py::test_orca_unavailable_saves_nothing` + `::test_lost_reply_is_reconciled_without_second_coordinator` |
| AC10 coordinator agent/effort precedence | R2.4, A6 | Config `agent=claude, effort=low` → start uses claude/low. Adding `coordinator_agent=codex, coordinator_effort=high` (+ model) → start uses codex/high, while `dispatch` in the same project still sends `--agent claude`. No agent → `missing_worker_agent`, with no Orca call. | TC11 `tests/test_orca_start.py::test_coordinator_agent_overrides_for_start_only`, `tests/test_orca_defaults.py` delta for the key validation |
| AC11 skill guide text | R5.1–R5.3 | A test (or a grep check in validation) asserts that `references/orca.md` contains "tackle plan" and `orca start` and "then stop", plus the preamble marker. `README.md` and `docs/cheatsheet.md` mention `orca start` and `placement`. | `tests/test_orca_start.py::test_skill_guide_documents_tackle_plan` (doc assertion) |
| AC12 guards | R7.1–R7.3 | Full `pytest` run green. The diff of `tests/test_orca.py` changes only the worktree flag expectations. `cli_surface.json` changes only for `orca start` and `--placement`. The `ddd-reviewer` / boundary check passes. | CI/`uv run pytest`, `ruff check`, reviewer report |
| Delivery | R7.4 | Merged into main directly, after the green suite. | The plan's deliver/merge task evidence |

## 8. Test design notes (for the next task)

- Write the tests first (sdd-workflow): TC1, TC2 and TC9 extend `tests/test_orca.py`, and TC3–TC7, TC10, TC11 go in the new `tests/test_orca_start.py`.
- Extend `FAKE_ORCA` with `worktree create` (its argv is `worktree create …`, not `orchestration …`, so the adapter's `_call` gains a sibling for non-orchestration verbs). It records `--name`, `--prompt`, `--agent`, `--effort`, `--model` and the environment, returns `{"ok": true, "result": {"worktree": {...}, "terminal": ...}}`, and has switches `FAKE_ORCA_FAIL` and `FAKE_ORCA_LOSE_RECEIPT`.
- Snapshot files live in `tests/snapshots/` beside `cli_surface.json`. Render with a fixed absolute store path such as `/store/.orca-planner`, so the snapshot does not depend on the machine.
- Domain unit tests for `WorkerPlacement` (valid and invalid values) and for the renderer (pure, no fixtures).
