"""Subtitle cues. Sound tags and empty lines are not evidence."""

from __future__ import annotations

import html
import re
from typing import NamedTuple

from aintropy_retrieve.taxonomy import CUE_DROPS

_TAG = re.compile(r"<[^>]+>")
_BRACKET = re.compile(r"\[[^\]]*\]")
_BLOCK = re.compile(r"\n\s*\n")


class Cue(NamedTuple):
    start: float
    end: float
    text: str


def _clock(text: str) -> float:
    body = text.strip().split()[0].replace(".", ",")
    hours, minutes, rest = body.split(":")
    if "," in rest:
        seconds, millis = rest.split(",", 1)
    else:
        seconds, millis = rest, "0"
    millis = millis[:3].ljust(3, "0")
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000.0


def clean_cue(text: str) -> str | None:
    raw = html.unescape(text)
    raw = _TAG.sub(" ", raw)
    raw = _BRACKET.sub(" ", raw)
    raw = " ".join(raw.split())
    if not raw or raw.casefold() in CUE_DROPS:
        return None
    return raw


def parse_srt(text: str) -> list[Cue]:
    normalized = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    cues: list[Cue] = []
    for block in _BLOCK.split(normalized):
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        time_i = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if time_i is None or time_i + 1 >= len(lines):
            continue
        left, right = lines[time_i].split("-->", 1)
        start = _clock(left)
        end = _clock(right)
        if end <= start:
            continue
        body = clean_cue(" ".join(lines[time_i + 1 :]))
        if body is None:
            continue
        cues.append(Cue(start, end, body))
    return cues
