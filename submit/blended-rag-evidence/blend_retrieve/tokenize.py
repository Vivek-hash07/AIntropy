"""Lowercase tokens. BM25 drops stopwords. The router does not."""

from __future__ import annotations

import re

from blend_retrieve.taxonomy import STOPWORDS

_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str, drop_stop: bool = False) -> tuple[str, ...]:
    tokens = _TOKEN.findall(text.lower())
    if drop_stop:
        tokens = [token for token in tokens if token not in STOPWORDS]
    return tuple(tokens)
