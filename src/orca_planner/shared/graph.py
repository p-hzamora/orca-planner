"""Loops in a flowchart: which edges go back to an earlier node."""

from collections.abc import Iterable


def back_edges(nodes: Iterable[str], edges: Iterable[tuple[str, str]]) -> set[tuple[str, str]]:
    """Edges that close a cycle, found depth-first from the nodes in their drawn order.

    Removing them leaves the graph acyclic, so the rest gives the run order and these are
    the loops: an edge to a node still on the current path goes back to an earlier node.
    """
    order = list(dict.fromkeys(nodes))
    successors: dict[str, list[str]] = {key: [] for key in order}
    for source, sink in edges:
        successors.setdefault(source, []).append(sink)
        successors.setdefault(sink, [])
    found: set[tuple[str, str]] = set()
    done: set[str] = set()
    for root in [*order, *successors]:
        if root in done:
            continue
        path = {root}
        stack = [(root, iter(successors[root]))]
        while stack:
            node, rest = stack[-1]
            target = next(rest, None)
            if target is None:
                stack.pop()
                path.discard(node)
                done.add(node)
            elif target in path:
                found.add((node, target))
            elif target not in done:
                path.add(target)
                stack.append((target, iter(successors[target])))
    return found
