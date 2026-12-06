"""Write scopes: repository paths and glob patterns such as `src/**` or `docs/*.md`.

A path without a pattern also covers everything below it, as a directory would.
"""

from fnmatch import fnmatchcase


def _segments(pattern: str) -> list[str]:
    return [s for s in pattern.strip().removeprefix("./").split("/") if s and s != "."]


def overlaps(a: str, b: str) -> bool:
    """Whether some file could fall under both patterns."""
    for x, y in zip(_segments(a), _segments(b), strict=False):
        if "**" in (x, y):
            return True
        if not (x == y or fnmatchcase(x, y) or fnmatchcase(y, x)):
            return False
    return True  # one is a directory that contains the other


def within(inner: str, outer: str) -> bool:
    """Whether every file under `inner` also falls under `outer`."""
    parts = _segments(inner)
    for i, segment in enumerate(_segments(outer)):
        if segment == "**":
            return True
        if i >= len(parts) or not fnmatchcase(parts[i], segment):
            return False
    return True


def conflicts(left: tuple[str, ...], right: tuple[str, ...]) -> list[tuple[str, str]]:
    return [(a, b) for a in left for b in right if overlaps(a, b)]
