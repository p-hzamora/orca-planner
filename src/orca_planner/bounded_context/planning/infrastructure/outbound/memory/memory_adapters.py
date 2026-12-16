"""Memory adapters: a local keyword index, nothing at all, or the user's own commands."""

import json
import os
import re
import shlex
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from orca_planner.bounded_context.planning.application.ports.i_memory import ConclusionDto
from orca_planner.exceptions.planning_errors import MemoryUnavailable

_WORD = re.compile(r"[a-z0-9][a-z0-9_-]{2,}")
TIMEOUT = 60


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


class FileMemory:
    """`memory/index.jsonl` with one line per conclusion; recall is keyword overlap."""

    def __init__(self, root: Path) -> None:
        self.root = root / "memory"
        self.index = self.root / "index.jsonl"

    def _entries(self) -> dict[str, dict[str, Any]]:
        if not self.index.is_file():
            return {}
        entries: dict[str, dict[str, Any]] = {}
        try:
            for line in self.index.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    entry = json.loads(line)
                    entries[entry["task_id"]] = entry  # the latest conclusion of a task wins
        except (OSError, ValueError, KeyError) as error:
            raise MemoryUnavailable(f"Cannot read {self.index}: {error}") from error
        return entries

    def recall(self, query: str, limit: int) -> list[str]:
        wanted = _words(query)
        scored = [
            (len(wanted & _words(entry["text"])), i, entry["text"])
            for i, entry in enumerate(self._entries().values())
        ]
        ranked = sorted((s for s in scored if s[0]), key=lambda s: (-s[0], -s[1]))
        return [text for _, _, text in ranked[:limit]]

    def remember(self, conclusion: ConclusionDto) -> str:
        previous = self._entries().get(conclusion.task_id)
        reference = str(self.root / f"{conclusion.task_id}.md")
        if previous and previous["text"] == conclusion.text:
            return reference
        entry = {
            "task_id": conclusion.task_id,
            "workflow": conclusion.workflow,
            "outcome": conclusion.outcome,
            "text": conclusion.text,
            "created": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            Path(reference).write_text(conclusion.text, encoding="utf-8")
            with self.index.open("a", encoding="utf-8") as file:
                file.write(json.dumps(entry) + "\n")
        except OSError as error:
            raise MemoryUnavailable(f"Cannot write to {self.root}: {error.strerror}") from error
        return reference


class NoMemory:
    def recall(self, query: str, limit: int) -> list[str]:
        return []

    def remember(self, conclusion: ConclusionDto) -> str:
        return ""


def _notes(stdout: str) -> list[str]:
    """A JSON list of strings or objects, a JSON object holding such a list, or plain text."""
    try:
        data = json.loads(stdout)
    except ValueError:
        return [stdout.strip()] if stdout.strip() else []
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), [])
    notes: list[str] = []
    for item in data if isinstance(data, list) else []:
        if isinstance(item, str):
            notes.append(item)
        elif isinstance(item, dict):
            text = next(
                (item[k] for k in ("text", "content", "body", "summary", "title") if k in item),
                None,
            )
            notes.append(str(text) if text is not None else json.dumps(item))
    return notes


class CommandMemory:
    """Runs the configured commands without a shell, for example noesis.

    `{query}` and `{limit}` in the recall command and `{path}` (a file holding the
    conclusion) in the remember command are replaced inside single arguments, so values are
    never re-parsed. Either command may be omitted to turn that direction off.
    """

    def __init__(self, recall: str | None, remember: str | None) -> None:
        self.recall_command = recall
        self.remember_command = remember

    @staticmethod
    def _run(template: str, values: dict[str, str]) -> str:
        args = shlex.split(template)
        for key, value in values.items():
            args = [arg.replace("{" + key + "}", value) for arg in args]
        try:
            process = subprocess.run(
                args, capture_output=True, text=True, timeout=TIMEOUT, check=False
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise MemoryUnavailable(f"Memory command {args[0]!r} failed: {error}") from error
        if process.returncode != 0:
            detail = (process.stderr or process.stdout).strip()[:400]
            raise MemoryUnavailable(
                f"Memory command {args[0]!r} exited with {process.returncode}: {detail}"
            )
        return process.stdout

    def recall(self, query: str, limit: int) -> list[str]:
        if not self.recall_command:
            return []
        return _notes(self._run(self.recall_command, {"query": query, "limit": str(limit)}))[:limit]

    def remember(self, conclusion: ConclusionDto) -> str:
        if not self.remember_command:
            return ""
        fd, path = tempfile.mkstemp(prefix=f"{conclusion.task_id}-", suffix=".md")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                file.write(conclusion.text)
            return self._run(self.remember_command, {"path": path}).strip()
        finally:
            Path(path).unlink(missing_ok=True)


class LocalArtifacts:
    """Outputs are paths (relative to the project) or the text itself."""

    def read(self, reference: str) -> str:
        path = Path(reference).expanduser()
        try:
            if path.is_file():
                return path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise MemoryUnavailable(f"Cannot read {reference}: {error}") from error
        if "\n## " in f"\n{reference}":
            return reference
        raise MemoryUnavailable(f"The conclusion {reference!r} is neither a file nor Markdown.")
