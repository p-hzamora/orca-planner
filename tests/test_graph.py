"""Which edges of a flowchart loop back."""

from orca_planner.shared.graph import cyclic, loop_edges


def test_a_branch_back_past_parallel_work_is_the_loop() -> None:
    # contract splits into tests and impl; the check loops back to impl only.
    nodes = ["contract", "tests", "impl", "integrate", "verify", "checks", "approve"]
    edges = [
        ("contract", "tests", False),
        ("contract", "impl", False),
        ("tests", "integrate", False),
        ("impl", "integrate", False),
        ("integrate", "verify", False),
        ("verify", "checks", False),
        ("checks", "approve", True),
        ("checks", "impl", True),
    ]
    assert loop_edges(nodes, edges) == {("checks", "impl")}


def test_a_loop_drawn_before_the_forward_branch_still_loops() -> None:
    nodes = ["a", "b", "c"]
    edges = [("c", "a", True), ("a", "b", True), ("b", "c", False), ("a", "c", True)]
    assert loop_edges(nodes, edges) == {("c", "a")}


def test_plain_edges_never_loop() -> None:
    nodes = ["a", "b"]
    edges = [("a", "b", False), ("b", "a", False)]
    assert loop_edges(nodes, edges) == set()
    assert cyclic(nodes, [(s, t) for s, t, _ in edges]) == {"a", "b"}
