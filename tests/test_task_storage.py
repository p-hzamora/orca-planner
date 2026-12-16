"""Storage contract: every backend must pass the same suite (O2)."""

import asyncio
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

from orca_planner.bounded_context.planning.domain.entities.step import StepSpec
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.exceptions.planning_errors import InvalidIdentifier, StoreError, UnknownTask
from orca_planner.interfaces.cli.app import run
from orca_planner.interfaces.cli.bootstrap import make_storage


def store_path(tmp_path: Path, backend: str) -> Path:
    return tmp_path / ("plans.sqlite3" if backend == "sqlite" else "store")


async def create(backend: str, store: Path, task_id: str = "csv") -> None:
    async with make_storage(backend, store).write(create=True) as repository:
        await repository.save_task(Task.create(task_id, "Import CSV", hitl=True))


def test_round_trip(tmp_path: Path, backend: str) -> None:
    store = store_path(tmp_path, backend)
    asyncio.run(create(backend, store))
    shown = asyncio.run(make_storage(backend, store).show("csv"))
    assert (shown.id, shown.request, shown.next_step) == ("csv", "Import CSV", "decomposition")


def test_summaries_list_every_task_by_id(tmp_path: Path, backend: str) -> None:
    store = store_path(tmp_path, backend)
    storage = make_storage(backend, store)
    assert asyncio.run(storage.summaries()) == ()
    assert not store.exists()
    asyncio.run(create(backend, store, "zeta"))
    asyncio.run(create(backend, store, "alpha"))
    summaries = asyncio.run(storage.summaries())
    assert [s.id for s in summaries] == ["alpha", "zeta"]
    assert (summaries[0].next_step, summaries[0].statuses) == ("decomposition", {})


def test_missing_store_and_task_are_unknown(tmp_path: Path, backend: str) -> None:
    store = store_path(tmp_path, backend)
    storage = make_storage(backend, store)
    with pytest.raises(UnknownTask):
        asyncio.run(storage.show("csv"))

    async def write_without_create() -> None:
        async with storage.write():
            pass

    with pytest.raises(UnknownTask):
        asyncio.run(write_without_create())
    assert not store.exists()
    asyncio.run(create(backend, store))
    with pytest.raises(UnknownTask):
        asyncio.run(storage.show("other"))


def test_failed_use_case_saves_nothing(tmp_path: Path, backend: str) -> None:
    store = store_path(tmp_path, backend)
    asyncio.run(create(backend, store))

    async def fail_after_save() -> None:
        async with make_storage(backend, store).write() as repository:
            task = await repository.find_task("csv")
            assert task is not None
            task.request = "changed"
            await repository.save_task(task)
            raise RuntimeError("use case failed")

    with pytest.raises(RuntimeError):
        asyncio.run(fail_after_save())
    assert asyncio.run(make_storage(backend, store).show("csv")).request == "Import CSV"


def _append_cases(backend: str, store: str, count: int) -> None:
    async def append() -> None:
        async with make_storage(backend, Path(store)).write() as repository:
            task = await repository.find_task("csv")
            assert task is not None
            task.put(
                StepSpec(
                    id=f"t{os.getpid()}-{len(task.steps)}",
                    objective="o",
                    instructions="i",
                    inputs=(),
                    constraints=(),
                    outputs=("x",),
                    criteria=("c",),
                )
            )
            await repository.save_task(task)

    for _ in range(count):
        asyncio.run(append())


def test_concurrent_writers_never_lose_an_update(tmp_path: Path, backend: str) -> None:
    store = store_path(tmp_path, backend)
    asyncio.run(create(backend, store))
    with ProcessPoolExecutor(max_workers=4) as pool:
        for job in [pool.submit(_append_cases, backend, str(store), 10) for _ in range(4)]:
            job.result()
    assert len(asyncio.run(make_storage(backend, store).show("csv")).steps) == 40


@pytest.mark.parametrize("task_id", ["../escape", "a/b", ".hidden", "x" * 65, "CSV"])
def test_task_ids_are_portable_path_segments(task_id: str) -> None:
    with pytest.raises(InvalidIdentifier):
        Task.create(task_id, "Import CSV", hitl=True)


def test_file_store_never_reads_outside_its_root(tmp_path: Path) -> None:
    store = tmp_path / "store"
    asyncio.run(create("file", store))
    (tmp_path / "task.json").write_text("{}")
    with pytest.raises(UnknownTask):
        asyncio.run(make_storage("file", store).show(".."))


def test_file_store_that_is_a_file_is_a_store_error(tmp_path: Path) -> None:
    store = tmp_path / "store"
    store.write_text("not a directory")
    with pytest.raises(StoreError):
        asyncio.run(make_storage("file", store).show("csv"))
    with pytest.raises(StoreError):
        asyncio.run(create("file", store))


def test_file_commit_failure_keeps_the_saved_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = tmp_path / "store"
    asyncio.run(create("file", store))

    async def change() -> None:
        async with make_storage("file", store).write() as repository:
            task = await repository.find_task("csv")
            assert task is not None
            task.request = "changed"
            await repository.save_task(task)
            monkeypatch.setattr(os, "fsync", fail_fsync)

    def fail_fsync(fd: int) -> None:
        raise OSError("disk full")

    with pytest.raises(StoreError):
        asyncio.run(change())
    monkeypatch.undo()
    assert asyncio.run(make_storage("file", store).show("csv")).request == "Import CSV"
    assert [p.name for p in (store / "tasks" / "csv").iterdir()] == ["task.json"]


def test_file_store_layout(tmp_path: Path) -> None:
    store = tmp_path / "store"
    asyncio.run(create("file", store))
    document = json.loads((store / "tasks" / "csv" / "task.json").read_text())
    assert document["id"] == "csv"
    assert [p.name for p in (store / "tasks" / "csv").iterdir()] == ["task.json"]


class TestSelection:
    @pytest.fixture(autouse=True)
    def isolate(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        for name in ("ORCA_PLANNER_STORE", "ORCA_PLANNER_ENV_FILE", "ORCA_PLANNER_BACKEND"):
            monkeypatch.delenv(name, raising=False)
        Path("request").write_text("Import CSV")

    def create(self, *options: str) -> int:
        return run([*options, "plan", "create", "csv", "request", "--hitl", "--yes", "--json"])

    def test_default_is_file(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert self.create() == 0
        assert Path(".orca-planner/tasks/csv/task.json").is_file()

    def test_project_config_selects_sqlite(self) -> None:
        Path(".orca-planner").mkdir()
        Path(".orca-planner/config.toml").write_text('[storage]\nbackend = "sqlite"\n')
        assert self.create() == 0
        assert Path(".orca-planner/plans.sqlite3").is_file()
        assert not Path(".orca-planner/tasks").exists()

    def test_project_path_belongs_to_the_project_backend(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        Path(".orca-planner").mkdir()
        Path(".orca-planner/config.toml").write_text('[storage]\npath = "dir-store"\n')
        monkeypatch.setenv("ORCA_PLANNER_BACKEND", "sqlite")
        assert self.create() == 0
        assert Path(".orca-planner/plans.sqlite3").is_file()
        assert not Path("dir-store").exists()

    def test_project_config_path(self) -> None:
        Path(".orca-planner").mkdir()
        Path(".orca-planner/config.toml").write_text('[storage]\npath = "elsewhere"\n')
        assert self.create() == 0
        assert Path("elsewhere/tasks/csv/task.json").is_file()

    def test_option_beats_environment_beats_config(self, monkeypatch: pytest.MonkeyPatch) -> None:
        Path(".orca-planner").mkdir()
        Path(".orca-planner/config.toml").write_text('[storage]\nbackend = "file"\n')
        monkeypatch.setenv("ORCA_PLANNER_BACKEND", "sqlite")
        assert self.create() == 0
        assert Path(".orca-planner/plans.sqlite3").is_file()
        assert self.create("--backend", "file", "--store", "explicit") == 0
        assert Path("explicit/tasks/csv/task.json").is_file()

    @pytest.mark.parametrize(
        "config",
        ['[storage]\nbackend = "mongo"\n', "[storage\n", "storage = 1\n", "[storage]\npath = 1\n"],
    )
    def test_bad_config_is_a_usage_error(
        self, config: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        Path(".orca-planner").mkdir()
        Path(".orca-planner/config.toml").write_text(config)
        assert self.create() == 2
        assert json.loads(capsys.readouterr().out)["error"]["code"] == "invalid_settings"

    def test_unknown_backend_option(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert self.create("--backend", "mongo") == 2
        assert json.loads(capsys.readouterr().out)["error"]["code"] == "invalid_settings"
