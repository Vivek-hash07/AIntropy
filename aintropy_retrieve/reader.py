"""Lexical reader. It picks an option from retrieved text and never sees the question."""

from __future__ import annotations

from collections import Counter


def predict(context: list[str] | tuple[str, ...], options: list[dict[str, object]]) -> str | None:
    """The option with the most of its tokens present in the context. A tie abstains."""
    if not context:
        return None
    counts: Counter[str] = Counter(context)
    scored: list[tuple[str, int]] = []
    for option in options:
        tokens = option["tokens"]
        score = sum(counts[token] for token in set(tokens))
        scored.append((str(option["letter"]), score))
    if not scored:
        return None
    best = max(score for _, score in scored)
    if best <= 0:
        return None
    winners = [letter for letter, score in scored if score == best]
    if len(winners) != 1:
        return None
    return winners[0]


def correct(letter: str | None, answer: str) -> int:
    return int(letter == answer)
