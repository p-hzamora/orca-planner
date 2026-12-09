"""Loops in a flowchart: which edges go back to an earlier node."""

from collections.abc import Iterable


def _reaches(successors: dict[str, set[str]], start: str, goal: str) -> bool:
    seen: set[str] = set()
    stack = [start]
    while stack:
        node = stack.pop()
        if node == goal:
            return True
        if node not in seen:
            seen.add(node)
            stack.extend(successors.get(node, ()))
    return False


def loop_edges(
    nodes: Iterable[str], edges: Iterable[tuple[str, str, bool]]
) -> set[tuple[str, str]]:
    """The branches that go back to an earlier node.

    `edges` are (source, target, is_branch); only a branch (a labelled edge out of a decision
    or approval) can loop. Every other edge is kept. Branches then join one by one, those
    pointing to a node drawn later first; a branch that would close a cycle is a loop. What
    remains is acyclic unless plain edges form a cycle on their own, which callers report.
    """
    order = {key: i for i, key in enumerate(dict.fromkeys(nodes))}
    successors: dict[str, set[str]] = {}
    branches: list[tuple[str, str]] = []
    for source, target, branch in edges:
        if branch:
            branches.append((source, target))
        else:
            successors.setdefault(source, set()).add(target)

    def backwards(edge: tuple[str, str]) -> bool:
        return order.get(edge[1], len(order)) < order.get(edge[0], len(order))

    branches.sort(key=backwards)  # stable: branches to later nodes join first
    found: set[tuple[str, str]] = set()
    for source, target in branches:
        if _reaches(successors, target, source):
            found.add((source, target))
        else:
            successors.setdefault(source, set()).add(target)
    return found


def cyclic(nodes: Iterable[str], edges: Iterable[tuple[str, str]]) -> set[str]:
    """Nodes that lie on a cycle."""
    successors: dict[str, set[str]] = {}
    for source, target in edges:
        successors.setdefault(source, set()).add(target)
    return {
        key
        for key in nodes
        if any(_reaches(successors, nxt, key) for nxt in successors.get(key, ()))
    }
