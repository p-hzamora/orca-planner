"""Compact plan.json (file backend): defaults are not written, old full files still load.

Every plan is built through the public CLI in a temporary project; the store is
`<tmp>/.orca-planner` (or an explicit `--store` under tmp_path), never the real one.
"""

import asyncio
import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from conftest import install_feature_tdd
from pydantic import TypeAdapter

from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.interfaces.cli.app import run
from orca_planner.interfaces.cli.bootstrap import make_storage

BUILD = """id: build
version: 1
kind: task
description: Build the change on an integration branch.
inputs: [request]
outputs: [integration_branch]
writes: [src/**]
prompt: Build it.
done_when: [the branch builds]
"""

CHECK = """id: check
version: 1
kind: task
description: Check the branch and conclude.
inputs: [integration_branch]
outputs: [conclusion]
prompt: Run the tests.
done_when: [all tests pass]
"""

SHIP = """id: ship
version: 1
kind: task
description: Ship the checked change.
inputs: [conclusion]
outputs: [release]
prompt: Tag and publish the release.
done_when: [the release is published]
"""

LOOP = """id: fix-loop
description: Build, check, and go back to the build until the checks pass.
diagram: |
  flowchart TD
    impl[Build] --> verify[Check]
    verify --> pass{Tests pass?}
    pass -->|pass| ship[Ship]
    pass -->|fail| impl
nodes:
  impl: {uses: build@1}
  verify: {uses: check@1}
  pass:
    uses: delivery-choice@1
    by: agent
    max_loops: 2
    when: {pass: every test passes, fail: a test fails and the build needs a fix}
  ship: {uses: ship@1}
"""

PLAN_ID = "csv"
_ADAPTER: TypeAdapter[Task] = TypeAdapter(Task)


@pytest.fixture(autouse=True)
def backend(monkeypatch: pytest.MonkeyPatch) -> str:
    """Compact output is a file-backend concern: override the suite-wide backend matrix."""
    monkeypatch.setenv("ORCA_PLANNER_BACKEND", "file")
    return "file"


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    install_feature_tdd()
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    Path("request.md").write_text("Add CSV import. Empty files import 0 rows.")
    for name, text in (("build", BUILD), ("check", CHECK), ("ship", SHIP)):
        Path(f"{name}.yaml").write_text(text)
        assert (
            run(["step-definition", "create", name, "--from", f"{name}.yaml", "--yes", "--json"])
            == 0
        )
    Path("w.yaml").write_text(LOOP)
    assert run(["workflow", "create", "fix-loop", "--from", "w.yaml", "--yes", "--json"]) == 0


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def create_plan(capsys: pytest.CaptureFixture[str], hitl: str, *store: str) -> Any:
    return call(
        capsys, *store, "plan", "create", PLAN_ID, "request.md",
        "--workflow", "fix-loop", hitl, "--yes",
    )  # fmt: skip


def attempt(capsys: pytest.CaptureFixture[str], key: str, n: int, *options: str) -> None:
    plan = call(
        capsys, *options, "step", "claim", PLAN_ID, key, f"{key}-{n}", "--worker", "w", "--yes"
    )
    definition = plan["steps"][key]["spec"]
    payload = {
        "outputs": {name: f"artifacts/{key}/{name}" for name in definition["outputs"]},
        "criteria": {check: f"logs/{key}.txt" for check in definition["criteria"]},
    }
    path = Path(f"{key}.{n}.evidence.json")
    path.write_text(json.dumps(payload))
    call(capsys, *options, "step", "complete", PLAN_ID, key, f"{key}-{n}", str(path), "--yes")


def plan_file(store: Path | None = None) -> Path:
    root = store if store is not None else Path(".orca-planner")
    return root / "tasks" / PLAN_ID / "task.json"


def load(store: Path | None = None) -> Task:
    storage = make_storage("file", store if store is not None else Path(".orca-planner"))

    async def find() -> Task:
        async with storage.write() as repository:
            plan = await repository.find_task(PLAN_ID)
            assert plan is not None
            return plan

    return asyncio.run(find())


def save(plan: Task, store: Path | None = None) -> None:
    storage = make_storage("file", store if store is not None else Path(".orca-planner"))

    async def put() -> None:
        async with storage.write() as repository:
            await repository.save_task(plan)

    asyncio.run(put())


def full_dump(plan: Task) -> str:
    return _ADAPTER.dump_json(plan, indent=2).decode()


def _default_of(field: dataclasses.Field[Any]) -> tuple[bool, Any]:
    if field.default is not dataclasses.MISSING:
        return True, field.default
    if field.default_factory is not dataclasses.MISSING:
        return True, field.default_factory()
    return False, None


def default_keys(obj: Any, raw: Any, path: str = "") -> list[str]:
    """Paths of keys written in `raw` whose model value equals the field default."""
    found: list[str] = []
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        for field in dataclasses.fields(obj):
            has_default, default = _default_of(field)
            value = getattr(obj, field.name)
            if has_default and value == default:
                if isinstance(raw, dict) and field.name in raw:
                    found.append(f"{path}/{field.name}")
            elif isinstance(raw, dict) and field.name in raw:
                found += default_keys(value, raw[field.name], f"{path}/{field.name}")
    elif isinstance(obj, dict) and isinstance(raw, dict):
        for key, value in obj.items():
            if key in raw:
                found += default_keys(value, raw[key], f"{path}/{key}")
    elif isinstance(obj, (list, tuple)) and isinstance(raw, list):
        for index, (value, item) in enumerate(zip(obj, raw, strict=False)):
            found += default_keys(value, item, f"{path}/{index}")
    return found


def strip_defaults(obj: Any, raw: Any) -> Any:
    """Copy of `raw` without any key whose model value equals the field default."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type) and isinstance(raw, dict):
        out: dict[str, Any] = {}
        for field in dataclasses.fields(obj):
            if field.name not in raw:
                continue
            has_default, default = _default_of(field)
            value = getattr(obj, field.name)
            if has_default and value == default:
                continue
            out[field.name] = strip_defaults(value, raw[field.name])
        return out
    if isinstance(obj, dict) and isinstance(raw, dict):
        return {k: strip_defaults(v, raw[k]) if k in raw else v for k, v in obj.items()}
    if isinstance(obj, (list, tuple)) and isinstance(raw, list):
        return [strip_defaults(v, r) for v, r in zip(obj, raw, strict=False)]
    return raw


def looped_plan(capsys: pytest.CaptureFixture[str], *options: str) -> None:
    """Create the loop plan, run it through one loop-back and leave the check pending."""
    create_plan(capsys, "--no-hitl", *options)
    attempt(capsys, "impl", 1, *options)
    attempt(capsys, "verify", 1, *options)
    why = "test_import fails on empty files"
    call(capsys, *options, "decision", "resolve", PLAN_ID, "pass", "fail", "--reason", why, "--yes")
    attempt(capsys, "impl", 2, *options)


def test_a_saved_plan_has_no_default_valued_keys(capsys: pytest.CaptureFixture[str]) -> None:
    """A. kind: new. Fresh plan: no key written whose value equals the field default, and
    the file is shorter than the full-field dump; reloading gives the same plan."""
    create_plan(capsys, "--no-hitl")
    plan = load()
    raw = json.loads(plan_file().read_text())
    assert default_keys(plan, raw) == []
    assert len(plan_file().read_text().splitlines()) < len(full_dump(plan).splitlines())
    assert load() == plan


def test_a_plan_with_attempts_and_loops_has_no_default_valued_keys(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A. kind: new. Same check after claims, a loop-back and completed attempts."""
    looped_plan(capsys)
    plan = load()
    assert default_keys(plan, json.loads(plan_file().read_text())) == []
    assert len(plan_file().read_text().splitlines()) < len(full_dump(plan).splitlines())


def test_old_full_field_file_loads_and_is_saved_smaller(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """B, load part. kind: guard. A plan.json written by the previous version loads equal."""
    looped_plan(capsys)
    plan = load()
    plan_file().write_text(full_dump(plan))
    assert load() == plan


def test_old_full_field_file_is_smaller_after_a_save(capsys: pytest.CaptureFixture[str]) -> None:
    """B, size part. kind: new. Saving a plan read from a full-field file shrinks the file."""
    looped_plan(capsys)
    plan = load()
    plan_file().write_text(full_dump(plan))
    old_size = plan_file().stat().st_size
    save(load())
    assert plan_file().stat().st_size < old_size
    assert load() == plan


def test_non_default_values_are_kept(capsys: pytest.CaptureFixture[str]) -> None:
    """C. kind: guard. Non-empty lists, set values and loops stay in the file and reload equal."""
    looped_plan(capsys)
    plan = load()
    raw = json.loads(plan_file().read_text())
    assert len(raw["steps"]["impl"]["attempts"]) == 2
    assert raw["steps"]["impl"]["spec"]["outputs"] == ["integration_branch"]
    assert raw["steps"]["verify"]["spec"]["requires"] == ["impl"]
    assert raw["gates"]["pass"]["loops"] == {"fail": ["impl"]}
    assert raw["gates"]["pass"]["branches"] == {"pass": ["ship"], "fail": []}
    assert load() == plan


def test_show_json_is_identical_for_full_and_compact_files(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """D. kind: guard. `plan show --json` is byte for byte the same on both file shapes."""
    full_store, compact_store = tmp_path / "full", tmp_path / "compact"
    looped_plan(capsys, "--store", str(full_store))
    plan = load(full_store)
    plan_file(compact_store).parent.mkdir(parents=True)
    plan_file(compact_store).write_text(plan_file(full_store).read_text())
    record = Path("plans") / PLAN_ID / "plan.json"
    if (full_store / record).exists():
        (compact_store / record).parent.mkdir(parents=True)
        (compact_store / record).write_text((full_store / record).read_text())
    save(load(compact_store), compact_store)
    plan_file(full_store).write_text(full_dump(plan))
    run(["--store", str(full_store), "task", "show", PLAN_ID, "--json"])
    full_out = capsys.readouterr().out
    run(["--store", str(compact_store), "task", "show", PLAN_ID, "--json"])
    compact_out = capsys.readouterr().out
    assert full_out == compact_out
    assert json.loads(full_out)["result"]["id"] == PLAN_ID


@pytest.mark.parametrize("hitl", ["--hitl", "--no-hitl"])
def test_document_without_default_valued_keys_loads_with_the_defaults(
    capsys: pytest.CaptureFixture[str], hitl: str
) -> None:
    """Default stability. kind: guard. Strip every default-valued key from the full document
    (gate decider, max_loops, label, sealed, empty collections...): the load restores them."""
    create_plan(capsys, hitl)
    attempt(capsys, "impl", 1)
    plan = load()
    stripped = strip_defaults(plan, json.loads(full_dump(plan)))
    assert stripped != json.loads(full_dump(plan))
    assert default_keys(plan, stripped) == []
    assert _ADAPTER.validate_json(json.dumps(stripped)) == plan


def test_explicit_empty_exports_and_bindings_round_trip(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Explicit empties. kind: guard. None and {} are distinct: {} must survive a save."""
    create_plan(capsys, "--no-hitl")
    plan = load()
    plan.exports = {}
    first = next(iter(plan.steps.values()))
    first.spec = dataclasses.replace(first.spec, bindings={})
    save(plan)
    raw = json.loads(plan_file().read_text())
    assert raw["exports"] == {}
    assert raw["steps"][first.spec.id]["spec"]["bindings"] == {}
    reloaded = load()
    assert reloaded.exports == {}
    assert reloaded.steps[first.spec.id].spec.bindings == {}
    assert reloaded == plan


def test_split_tasks_and_gate_with_loops_round_trip_equal(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Split round trip. kind: guard. Tasks, a gate with a loop and attempts survive a re-save."""
    looped_plan(capsys)
    plan = load()
    save(plan)
    reloaded = load()
    assert reloaded == plan
    assert reloaded.gates["pass"].loops == plan.gates["pass"].loops
    assert plan.gates["pass"].loops
    assert {k: t.attempts for k, t in reloaded.steps.items()} == {
        k: t.attempts for k, t in plan.steps.items()
    }
