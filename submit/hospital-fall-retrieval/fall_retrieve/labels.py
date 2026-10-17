"""Depth-map labels, wearable impact, and which frames a query is allowed to hit."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from fall_retrieve.taxonomy import FPS, IMPACT_G, IMPACT_WINDOW_S


@dataclass(frozen=True)
class Frame:
    frame_id: str
    sequence: str
    kind: str
    frame_no: int
    time_s: float
    label: int
    height: float
    impact: float
    image: Path


def kind_of(sequence: str) -> str:
    if sequence.startswith("fall-"):
        return "fall"
    if sequence.startswith("adl-"):
        return "adl"
    raise ValueError(sequence)


def load_features(path: Path) -> dict[tuple[str, int], tuple[int, float]]:
    """Map (sequence, frame number) to (posture label, body height).

    The published CSV has no header. Column 2 is the posture label and
    column 8 is H, the body height in millimetres.
    """
    table: dict[tuple[str, int], tuple[int, float]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.reader(handle):
            if len(row) < 9:
                continue
            sequence = row[0].strip()
            frame_no = int(row[1])
            label = int(float(row[2]))
            height = float(row[8])
            table[(sequence, frame_no)] = (label, height)
    return table


def load_accel(path: Path) -> list[tuple[float, float]]:
    """Millisecond timestamp and the total acceleration in g."""
    samples: list[tuple[float, float]] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.reader(handle):
            if len(row) < 2:
                continue
            samples.append((float(row[0]), float(row[1])))
    samples.sort()
    return samples


def impact_at(samples: list[tuple[float, float]], time_s: float, window_s: float = IMPACT_WINDOW_S) -> float:
    """Peak g in the window that ends at this frame. Quiet traces stay near 1."""
    if not samples:
        return 1.0
    hi = time_s * 1000.0
    lo = hi - window_s * 1000.0
    peak = None
    for timestamp, value in samples:
        if lo <= timestamp <= hi:
            peak = value if peak is None else max(peak, value)
    if peak is None:
        return 1.0
    return peak


def time_of(frame_no: int) -> float:
    return (frame_no - 1) / FPS


def relevant(frame: Frame, family: str) -> bool:
    if family == "fall_motion":
        return frame.kind == "fall" and frame.label == 0
    if family == "fall_floor":
        return frame.kind == "fall" and frame.label == 1
    if family == "upright":
        return frame.label == -1
    raise ValueError(family)


def passes_gate(frame: Frame, expect_impact: bool, cut: float = IMPACT_G) -> bool:
    if expect_impact:
        return frame.impact >= cut
    return frame.impact < cut
