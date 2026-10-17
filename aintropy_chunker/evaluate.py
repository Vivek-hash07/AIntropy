"""Chunk scores. Lower regret is better. There are no human boundaries here."""

from __future__ import annotations


def _inside(event: tuple[float, float], chunk: dict[str, float | str]) -> bool:
    return float(chunk["start"]) - 1e-6 <= event[0] and event[1] <= float(chunk["end"]) + 1e-6


def split_rate(chunks: list[dict[str, float | str]], events: list[tuple[float, float]]) -> float:
    """Share of reference events that no single chunk contains."""
    if not events:
        return 0.0
    kept = sum(1 for event in events if any(_inside(event, chunk) for chunk in chunks))
    return 1.0 - kept / len(events)


def merge_rate(
    chunks: list[dict[str, float | str]],
    events: list[tuple[float, float]],
    max_events: int,
) -> float:
    """Share of chunks whose interior holds more events than the class allows."""
    if not chunks:
        return 0.0
    bad = 0
    for chunk in chunks:
        start = float(chunk["start"])
        end = float(chunk["end"])
        count = 0
        for event in events:
            mid = (event[0] + event[1]) / 2.0
            if start <= mid < end:
                count += 1
        if count > max_events:
            bad += 1
    return bad / len(chunks)


def regret(
    chunks: list[dict[str, float | str]],
    events: list[tuple[float, float]],
    max_events: int,
) -> float:
    """Equal weight on bisecting an event and on packing two events into one chunk."""
    return 0.5 * split_rate(chunks, events) + 0.5 * merge_rate(chunks, events, max_events)


def coverage(chunks: list[dict[str, float | str]], duration: float, step: float = 0.5) -> float:
    if duration <= 0:
        return 1.0
    if not chunks:
        return 0.0
    hits = 0
    total = 0
    t = 0.0
    while t < duration:
        total += 1
        if any(float(chunk["start"]) - 1e-6 <= t <= float(chunk["end"]) + 1e-6 for chunk in chunks):
            hits += 1
        t += step
    return hits / total if total else 1.0


def band_rate(chunks: list[dict[str, float | str]], min_s: float, max_s: float, overlap: float) -> float:
    """Share of chunks inside the duration band, allowing the overlap pad."""
    if not chunks:
        return 1.0
    slack = overlap + 0.05
    good = 0
    for chunk in chunks:
        length = float(chunk["end"]) - float(chunk["start"])
        if length <= max_s + slack and (length + 1e-6 >= min_s or length + 1e-6 >= min_s - slack):
            good += 1
    return good / len(chunks)
