"""The plan file: `links:` replace the hand-written `diagram:` (contract 2.5, D5, D10, AC11).

CLI-level tests drive `plan compile`; the adapter tests call `PlanParserAdapter` directly.
"""

import importlib
from pathlib import Path
from typing import Any

import pytest
import yaml
from rename_support import call, link, plan_file
from rename_support import isolated as isolated  # noqa: F401  (fixture)

PARSER_MODULE = "orca_planner.bounded_context.planning.infrastructure.inbound.plan_parser"
TWO = {"a": "producer", "b": "consumer"}


def _refused(capsys: pytest.CaptureFixture[str], name: str) -> Any:
    error = call(capsys, "plan", "compile", name, "--yes", code=1)
    assert error["code"] == "invalid_plan_file"
    return error


def _nothing_saved(capsys: pytest.CaptureFixture[str], plan_id: str) -> None:
    assert call(capsys, "plan", "show", plan_id, code=1)["code"] == "unknown_plan"
    assert call(capsys, "task", "list")["tasks"] == []


def test_diagram_key_is_rejected_with_a_message_naming_links(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D10, AC11. A `diagram:` plan key is an `invalid_plan_file` that points at `links:`."""
    name = plan_file("old", TWO, [link("a", "b", ["contract"])])
    body = yaml.safe_load(Path(name).read_text())
    body["diagram"] = "flowchart TD\n  a --> b\n"
    Path(name).write_text(yaml.safe_dump(body))
    error = _refused(capsys, name)
    assert "'diagram' is no longer a plan key" in error["message"] + str(error["metadata"])
    assert "links:" in error["message"] + str(error["metadata"])
    _nothing_saved(capsys, "old")


def test_repeated_from_to_pair_is_rejected(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. Contract 2.5. One link per (from, to): the second names the pair."""
    name = plan_file("dup", TWO, [link("a", "b", ["contract"]), link("a", "b", mode="after-task")])
    error = _refused(capsys, name)
    text = str(error)
    assert "a" in text and "b" in text
    _nothing_saved(capsys, "dup")


def test_after_output_link_without_outputs_is_rejected(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D5. The default mode needs `outputs`; the message names them."""
    name = plan_file("noout", TWO, [link("a", "b")])
    error = _refused(capsys, name)
    assert "outputs" in str(error)
    _nothing_saved(capsys, "noout")


def test_unknown_mode_is_rejected_naming_both_modes(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D5. `mode: whenever` is refused; the message lists the two valid modes."""
    name = plan_file("mode", TWO, [link("a", "b", ["contract"], mode="whenever")])
    error = _refused(capsys, name)
    assert "after-output" in str(error) and "after-task" in str(error)
    _nothing_saved(capsys, "mode")


def test_after_task_link_without_outputs_compiles(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D5 (Q1). `after-task` may have no `outputs`."""
    name = plan_file(
        "ok", {"a": "producer", "b": "standalone"}, [link("a", "b", mode="after-task")]
    )
    outcome = call(capsys, "plan", "compile", name, "--yes")
    assert outcome["links"][0]["mode"] == "after-task"
    assert outcome["links"][0]["outputs"] == []


@pytest.mark.parametrize(
    ("mutation", "needle"),
    [
        pytest.param(
            {"links": [{"from": "a", "to": "b", "outputs": ["x"], "foo": 1}]},
            "a link must be a map",
            id="link",
        ),
        pytest.param({"links": [{"from": "a", "outputs": ["x"]}]}, "to", id="missing-to"),
        pytest.param({"links": [{"from": "a", "to": "b", "outputs": "x"}]}, "outputs", id="str"),
        pytest.param(
            {"links": [{"from": "a", "to": "b", "outputs": ["bad name"]}]}, "bad name", id="chars"
        ),
        pytest.param(
            {"links": [{"from": "a", "to": "b", "outputs": ["x"], "metadata": 3}]},
            "metadata",
            id="meta",
        ),
        pytest.param({"colour": "red"}, "colour", id="top-level"),
        pytest.param({"plans": {"a": {}}}, "plans", id="old-key"),
    ],
)
def test_malformed_plan_files_are_rejected_listing_the_problem(
    capsys: pytest.CaptureFixture[str], isolated: Path, mutation: dict[str, Any], needle: str
) -> None:
    """Kind: new. Contract 2.5. Parser errors are `invalid_plan_file` and name the offending key."""
    name = plan_file("bad", TWO, [link("a", "b", ["contract"])])
    body = yaml.safe_load(Path(name).read_text()) | mutation
    Path(name).write_text(yaml.safe_dump(body))
    error = _refused(capsys, name)
    assert needle in str(error)
    _nothing_saved(capsys, "bad")


def test_task_keys_follow_the_entity_id_grammar(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. Contract 1.A. A task key that is not a valid entity ID is refused by the parser."""
    name = plan_file("grammar", {"Bad Key": "producer"}, [])
    error = _refused(capsys, name)
    assert "Bad Key" in str(error)


def test_parser_adapter_builds_links_with_the_default_mode(isolated: Path) -> None:
    """Kind: new. D5. `PlanParserAdapter.parse` returns a `PlanSpecDto` whose links default to after-output."""
    adapter = importlib.import_module(PARSER_MODULE).PlanParserAdapter()
    name = plan_file("pp", TWO, [link("a", "b", ["contract"], metadata={"k": "v"})])
    spec = adapter.parse(Path(name).read_text(), Path.cwd())
    assert spec.id == "pp"
    assert sorted(task.id for task in spec.tasks) == ["a", "b"]
    [parsed] = spec.links
    assert (parsed.from_task, parsed.to_task, parsed.outputs) == ("a", "b", ("contract",))
    assert parsed.mode == "after-output"
    assert parsed.metadata == {"k": "v"}


def test_parser_adapter_lists_every_problem_in_one_error(isolated: Path) -> None:
    """Kind: new. Contract 2.5. `InvalidPlanFile` collects all problems, not just the first."""
    adapter = importlib.import_module(PARSER_MODULE).PlanParserAdapter()
    name = plan_file("pp", TWO, [link("a", "b"), link("a", "b", ["x"], mode="whenever")])
    with pytest.raises(Exception) as caught:
        adapter.parse(Path(name).read_text(), Path.cwd())
    assert caught.value.__error_code__ == "invalid_plan_file"  # type: ignore[attr-defined]
    assert len(caught.value.metadata["errors"]) >= 2  # type: ignore[attr-defined]
