import contextlib
import io
import os
import shutil
import tempfile
from pathlib import Path

import pytest


@pytest.fixture(autouse=True, params=["file", "sqlite"])
def backend(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """Run every test against each storage backend; subprocesses inherit the choice."""
    monkeypatch.setenv("ORCA_PLANNER_BACKEND", request.param)
    return str(request.param)


EXAMPLE = Path(__file__).parents[1] / "examples/feature-tdd"


_template: list[Path] = []


def install_feature_tdd() -> None:
    """Add the feature-tdd example to the user workflow store with the public commands, as
    `examples/feature-tdd/install.sh` does. The commands run once into a template folder;
    later calls copy it, which keeps the suite fast without changing what is installed."""
    if not _template:
        _template.append(_run_install(Path(tempfile.mkdtemp(prefix="feature-tdd-"))))
    shutil.copytree(_template[0], os.environ["ORCA_PLANNER_HOME"], dirs_exist_ok=True)


def _run_install(home: Path) -> Path:
    from orca_planner.interfaces.cli.app import run

    saved, cwd = os.environ.get("ORCA_PLANNER_HOME"), Path.cwd()
    os.environ["ORCA_PLANNER_HOME"] = str(home)
    os.chdir(home)
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            for file in sorted((EXAMPLE / "steps").glob("*.yaml")):
                code = run(["step", "create", file.stem, "--from", str(file), "--user", "--yes"])
                assert code == 0, out.getvalue()
            workflow = str(EXAMPLE / "feature-tdd.yaml")
            code = run(["workflow", "create", "feature-tdd", "--from", workflow, "--user", "--yes"])
            assert code == 0, out.getvalue()
    finally:
        os.chdir(cwd)
        if saved is None:
            os.environ.pop("ORCA_PLANNER_HOME", None)
        else:
            os.environ["ORCA_PLANNER_HOME"] = saved
    return home
