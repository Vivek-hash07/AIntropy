"""Functions from the code, calls from the docs.

A call is a backtick span. `get(url)` and `client.get(url)` are both the
symbol get. The parameter list is the names between the parentheses, split
on commas. A default is dropped. A star is dropped.
"""

from __future__ import annotations

import re

from docdesk.taxonomy import Symbol


FUNC = re.compile(r"^def ([A-Za-z_][A-Za-z0-9_]*)\((.*?)\)\s*(?:->[^:]+)?:", re.M | re.S)
CALL = re.compile(r"`(?:[A-Za-z_][\w]*\.)*([A-Za-z_][\w]*)\(([^)`]*)\)`")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def param_names(text: str) -> tuple[str, ...]:
    names = []
    for part in text.split(","):
        part = part.strip()
        if not part or part in {"*", "/"}:
            continue
        if part.startswith("**"):
            part = part[2:]
        elif part.startswith("*"):
            part = part[1:]
        part = part.split("=", 1)[0].split(":", 1)[0].strip()
        if part and part != "self":
            names.append(part)
    return tuple(names)


def _docstring(src: str, end: int) -> str:
    rest = src[end:].lstrip()
    if not (rest.startswith('"""') or rest.startswith("'''")):
        return ""
    quote = rest[:3]
    body = rest[3:].split(quote, 1)[0]
    return " ".join(body.split())


def _skip_code(path: str) -> bool:
    parts = path.split("/")
    if "tests" in parts:
        return True
    return parts[-1].startswith("test_")


def functions(files: list[tuple[str, str]]) -> list[Symbol]:
    found = []
    for path, text in files:
        if not path.endswith(".py") or _skip_code(path):
            continue
        for match in FUNC.finditer(text):
            found.append(
                Symbol(
                    path=path,
                    name=match.group(1),
                    params=param_names(match.group(2)),
                    doc=_docstring(text, match.end()),
                )
            )
    return found


def calls(text: str) -> list[tuple[str, tuple[str, ...]]]:
    found = []
    for match in CALL.finditer(text):
        found.append((match.group(1), param_names(match.group(2))))
    return found


def links(text: str) -> list[str]:
    found = []
    for match in LINK.finditer(text):
        target = match.group(1).strip()
        if not target or target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        found.append(target.split("#", 1)[0])
    return [item for item in found if item]
