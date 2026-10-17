"""Tokens for queries, subtitles, and answer options. One function, used everywhere."""

from __future__ import annotations

import re

from aintropy_retrieve.taxonomy import STOPWORDS

_TOKEN = re.compile(r"[a-z0-9]+")
_OPTION = re.compile(r"^([A-Da-d])[\.\)]\s*(.*)$", re.DOTALL)


def tokenize(text: str) -> list[str]:
    folded = text.casefold().replace("'", "")
    out: list[str] = []
    for token in _TOKEN.findall(folded):
        if token in STOPWORDS:
            continue
        if any(ch.isdigit() for ch in token):
            if len(token) >= 2:
                out.append(token)
            continue
        if len(token) >= 3:
            out.append(token)
    return out


def split_option(text: str) -> tuple[str | None, str]:
    match = _OPTION.match(text.strip())
    if match is None:
        return None, text.strip()
    return match.group(1).upper(), match.group(2).strip()
