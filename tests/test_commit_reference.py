"""CommitReference.parse: the whole stripped text must be `branch@sha`, else it is free text."""

import pytest
from _pending import pending

MODULE = "orca_planner.bounded_context.planning.domain.entities.commit_reference"
SHA = "0123456789abcdef0123456789abcdef01234567"

ACCEPTED = {
    "full-sha": (f"feat/x@{SHA}", "feat/x", SHA),
    "padded": (" main@abc1234 ", "main", "abc1234"),
    "remote-branch": ("origin/x@abc1234", "origin/x", "abc1234"),
    "seven-hex": ("main@abc1234", "main", "abc1234"),
    "forty-hex": ("main@" + "a" * 40, "main", "a" * 40),
    "punctuation": ("a.b-c_d@abc1234", "a.b-c_d", "abc1234"),
    "trailing-newline": ("main@abc1234\n", "main", "abc1234"),
}

REJECTED = {
    "free-text": "feat/x@abc1234 (files)",
    "uppercase": "main@ABC1234",
    "five-hex": "main@abc12",
    "six-hex": "main@abcdef",
    "leading-slash": "/main@abc1234",
    "leading-dot": ".x@abc1234",
    "absolute-path": "/abs/path/file.md",
    "none": "none",
    "url": "https://h/x@abc1234",
    "forty-one-hex": "main@" + "a" * 41,
    "empty": "",
    "blank": "   ",
    "second-line": "main@abc1234\nmore",
    "space-in-branch": "main @abc1234",
    "tilde": "feat~x@abc1234",
    "at-in-branch": "a@b@abc1234",
    "non-hex": "main@abc123g",
}


@pytest.mark.parametrize(("text", "branch", "commit"), ACCEPTED.values(), ids=ACCEPTED.keys())
def test_parse_accepts_branch_at_sha(text: str, branch: str, commit: str) -> None:
    """kind: new. A whole `branch@sha` text, stripped, becomes a CommitReference."""
    reference = pending(MODULE, "CommitReference")
    assert reference.parse(text) == reference(branch, commit)


@pytest.mark.parametrize("text", REJECTED.values(), ids=REJECTED.keys())
def test_parse_rejects_free_text(text: str) -> None:
    """kind: new. Anything that is not exactly `branch@sha` stays free text."""
    reference = pending(MODULE, "CommitReference")
    assert reference.parse(text) is None
