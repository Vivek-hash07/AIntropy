"""Read a local checkout. The desk does not call GitHub."""

from __future__ import annotations

from pathlib import Path


MAX_BYTES = 200_000
CODE_SUFFIXES = {".py"}
DOC_SUFFIXES = {".md", ".rst"}


class Refused(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def read_repo(root: Path) -> list[tuple[str, str]]:
    root = root.resolve()
    if not root.is_dir():
        raise Refused(f"repo is not a directory: {root.name}")
    files: list[tuple[str, str]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            rel = path.resolve().relative_to(root)
        except ValueError:
            continue
        if any(part.startswith(".") or part == "__pycache__" for part in rel.parts):
            continue
        if path.suffix.lower() not in CODE_SUFFIXES | DOC_SUFFIXES:
            continue
        if path.stat().st_size > MAX_BYTES:
            continue
        files.append((rel.as_posix(), path.read_text(encoding="utf-8", errors="replace")))
    if not files:
        raise Refused("the checkout has no markdown and no Python")
    return files
