"""Read a local checkout. The desk does not call GitHub.

Markdown and Python files are the corpus. A symlink is skipped. A file over
200 KB is skipped. A checkout with no README is refused before a shot is built.
"""

from __future__ import annotations

from pathlib import Path


MAX_BYTES = 200_000
SUFFIXES = {".md", ".py", ".rst"}


class Refused(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def read_repo(root: Path) -> list[tuple[str, str]]:
    root = root.resolve()
    if not root.is_dir():
        raise Refused(f"repo is not a directory: {root.name}")
    readme = root / "README.md"
    if not readme.is_file():
        raise Refused("README.md is missing")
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
        if path.suffix.lower() not in SUFFIXES:
            continue
        if path.stat().st_size > MAX_BYTES:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        files.append((rel.as_posix(), text))
    if not any(path == "README.md" for path, _text in files):
        raise Refused("README.md is missing")
    readme_text = next(text for path, text in files if path == "README.md")
    if not readme_text.strip():
        raise Refused("README.md is empty")
    return files
