"""Compare the docs to the code and propose the signature edits.

An edit replaces one backtick span in the file where it was wrong. It does
not touch a longer span that merely starts with the same name, and it does
not touch a Python file.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from docdesk.parse import calls, functions, links
from docdesk.taxonomy import Flag, Sheet, Symbol, make_flag, removed_severity


def _docs(files: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return [(path, text) for path, text in files if path.endswith((".md", ".rst"))]


def _mentioned(name: str, docs: list[tuple[str, str]]) -> bool:
    pattern = re.compile(rf"\b{re.escape(name)}\b")
    return any(pattern.search(text) for _path, text in docs)


def _link_missing(doc_path: str, target: str, known: set[str]) -> bool:
    base = PurePosixPath(doc_path).parent
    resolved = PurePosixPath(target) if target.startswith("/") else base / target
    parts = []
    for part in resolved.parts:
        if part in {"", "."}:
            continue
        if part == "..":
            if not parts:
                return True
            parts.pop()
            continue
        parts.append(part)
    return "/".join(parts) not in known


def _span(symbol: str, params: tuple[str, ...]) -> str:
    return f"{symbol}({', '.join(params)})"


def evaluate(files: list[tuple[str, str]], plugins: list) -> Sheet:
    symbols = functions(files)
    by_name: dict[str, Symbol] = {}
    for symbol in symbols:
        by_name.setdefault(symbol.name, symbol)
    docs = _docs(files)
    known = {path for path, _text in files}
    flags: list[Flag] = []
    updates: list[dict] = []
    seen = set()

    for path, text in docs:
        for name, params in calls(text):
            if name.startswith("_"):
                item = make_flag(path, name, "private_call", _span(name, params))
                if item.key not in seen:
                    flags.append(item)
                    seen.add(item.key)
                continue
            code = by_name.get(name)
            if code is None:
                item = make_flag(path, name, "removed", _span(name, params), removed_severity(path))
                if item.key not in seen:
                    flags.append(item)
                    seen.add(item.key)
                continue
            if params != code.params:
                item = make_flag(path, name, "stale_signature", f"{_span(name, params)} -> {code.signature}")
                if item.key not in seen:
                    flags.append(item)
                    seen.add(item.key)
                    updates.append(
                        {
                            "file": path,
                            "symbol": name,
                            "old": _span(name, params),
                            "new": code.signature,
                        }
                    )
        for target in links(text):
            if _link_missing(path, target, known):
                item = make_flag(path, target, "dead_link", target)
                if item.key not in seen:
                    flags.append(item)
                    seen.add(item.key)

    doc_text_files = docs
    for symbol in symbols:
        if symbol.name.startswith("_"):
            continue
        if _mentioned(symbol.name, doc_text_files):
            continue
        item = make_flag(symbol.path, symbol.name, "undocumented", symbol.signature)
        if item.key not in seen:
            flags.append(item)
            seen.add(item.key)

    for plugin in plugins:
        extra = plugin(files)
        if isinstance(extra, Flag) and extra.key not in seen:
            flags.append(extra)
            seen.add(extra.key)

    updates.sort(key=lambda item: (item["file"], item["symbol"], item["old"]))
    return Sheet(flags=flags, updates=updates, symbols=symbols)


def apply_updates(files: list[tuple[str, str]], updates: list[dict]) -> list[tuple[str, str]]:
    """Return new file texts. Python files are copied through unchanged."""
    grouped: dict[str, list[dict]] = {}
    for item in updates:
        grouped.setdefault(item["file"], []).append(item)
    rewritten = []
    for path, text in files:
        if path.endswith(".py") or path not in grouped:
            rewritten.append((path, text))
            continue
        new_text = text
        for item in grouped[path]:
            old = f"`{item['old']}`"
            new = f"`{item['new']}`"
            if old == new:
                continue
            new_text = new_text.replace(old, new)
        rewritten.append((path, new_text))
    return rewritten
