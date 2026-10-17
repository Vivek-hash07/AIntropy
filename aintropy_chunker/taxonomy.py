"""Chunk policies. Fixed before the corpus run.

Each policy is a single forward pass over a fixed-rate sample. Nothing here
compares one video with another, so a larger corpus stays linear in duration.
"""

from __future__ import annotations

# Reference events are runs above this percentile of the raw signal.
# Production cuts use other percentiles, so the score is not the cutter
# looking at itself.
REF_Q = 0.80

# Activity hysteresis for play and speech. High starts a region, low ends it.
LEVEL_HIGH_Q = 0.60
LEVEL_LOW_Q = 0.35

# Surveillance events are rare. A lower percentile would turn wind into events.
SURV_HIGH_Q = 0.90
SURV_LOW_Q = 0.75

# Shot, slide, lower-third, and onset cuts. A sample must be a local peak
# and clear this percentile.
PEAK_Q = 0.90
SLIDE_Q = 0.93
HUD_Q = 0.93
LOWER_THIRD_Q = 0.95
WILD_PEAK_Q = 0.97

# How many reference events one chunk may hold before it counts as a merge.
# A scene is allowed to contain a few shots. A play is not.
MAX_EVENTS: dict[str, int] = {
    "gameplay": 1,
    "sports": 1,
    "egocentric": 1,
    "surveillance": 1,
    "podcast": 1,
    "meeting": 1,
    "meeting_screen": 1,
    "news": 1,
    "performance": 2,
    "narrative": 3,
    "lifestyle": 3,
    "wildlife": 2,
    "generic": 2,
}

# sample_fps is the decode rate. needs_audio adds one audio-only pass.
# min_s / max_s are the duration band after bridging.
# overlap_s is split across the two chunks that share a boundary so an
# action sitting on the cut is still inside a span.
# bridge_s joins active regions separated by a shorter gap.
# min_hold_s drops a flicker that never became a real region.
POLICIES: dict[str, dict[str, float | bool | str]] = {
    "gameplay": {
        "sample_fps": 4.0,
        "needs_audio": False,
        "min_s": 2.0,
        "max_s": 20.0,
        "overlap_s": 1.0,
        "bridge_s": 0.75,
        "min_hold_s": 0.5,
        "mode": "gameplay",
    },
    "sports": {
        "sample_fps": 4.0,
        "needs_audio": False,
        "min_s": 2.0,
        "max_s": 45.0,
        "overlap_s": 1.0,
        "bridge_s": 1.0,
        "min_hold_s": 0.75,
        "mode": "level",
    },
    "egocentric": {
        "sample_fps": 4.0,
        "needs_audio": False,
        "min_s": 2.0,
        "max_s": 30.0,
        "overlap_s": 1.0,
        "bridge_s": 0.5,
        "min_hold_s": 0.5,
        "mode": "level",
    },
    "surveillance": {
        "sample_fps": 2.0,
        "needs_audio": False,
        "min_s": 0.5,
        "max_s": 30.0,
        "overlap_s": 1.0,
        "bridge_s": 0.5,
        "min_hold_s": 0.4,
        "mode": "surveillance",
    },
    "podcast": {
        "sample_fps": 1.0,
        "needs_audio": True,
        "min_s": 5.0,
        "max_s": 90.0,
        "overlap_s": 0.4,
        "bridge_s": 0.35,
        "min_hold_s": 1.0,
        "mode": "speech",
    },
    "meeting": {
        "sample_fps": 1.0,
        "needs_audio": True,
        "min_s": 5.0,
        "max_s": 90.0,
        "overlap_s": 0.4,
        "bridge_s": 0.35,
        "min_hold_s": 1.0,
        "mode": "speech",
    },
    "meeting_screen": {
        "sample_fps": 2.0,
        "needs_audio": True,
        "min_s": 3.0,
        "max_s": 60.0,
        "overlap_s": 0.4,
        "bridge_s": 0.35,
        "min_hold_s": 0.8,
        "mode": "meeting_screen",
    },
    "news": {
        "sample_fps": 2.0,
        "needs_audio": True,
        "min_s": 4.0,
        "max_s": 90.0,
        "overlap_s": 0.4,
        "bridge_s": 0.35,
        "min_hold_s": 1.0,
        "mode": "news",
    },
    "performance": {
        "sample_fps": 2.0,
        "needs_audio": True,
        "min_s": 4.0,
        "max_s": 60.0,
        "overlap_s": 0.5,
        "bridge_s": 0.0,
        "min_hold_s": 0.0,
        "mode": "performance",
    },
    "narrative": {
        "sample_fps": 2.0,
        "needs_audio": False,
        "min_s": 2.0,
        "max_s": 45.0,
        "overlap_s": 0.0,
        "bridge_s": 0.0,
        "min_hold_s": 0.0,
        "mode": "peak",
    },
    "lifestyle": {
        "sample_fps": 2.0,
        "needs_audio": False,
        "min_s": 3.0,
        "max_s": 40.0,
        "overlap_s": 0.0,
        "bridge_s": 0.0,
        "min_hold_s": 0.0,
        "mode": "peak",
    },
    "wildlife": {
        "sample_fps": 1.0,
        "needs_audio": False,
        "min_s": 8.0,
        "max_s": 180.0,
        "overlap_s": 0.0,
        "bridge_s": 0.0,
        "min_hold_s": 0.0,
        "mode": "wildlife",
    },
    "generic": {
        "sample_fps": 2.0,
        "needs_audio": False,
        "min_s": 2.0,
        "max_s": 30.0,
        "overlap_s": 0.0,
        "bridge_s": 0.0,
        "min_hold_s": 0.0,
        "mode": "peak",
    },
}

# Names a caller may use. The router never emits these; the customer does.
ALIASES: dict[str, str] = {
    "concert": "performance",
    "meeting_no_screen": "meeting",
}

KIND_PAIR: dict[str, tuple[str, str]] = {
    "gameplay": ("play", "break"),
    "sports": ("play", "break"),
    "egocentric": ("act", "pause"),
    "surveillance": ("event", "idle"),
    "podcast": ("speech", "gap"),
    "meeting": ("speech", "gap"),
    "meeting_screen": ("speech", "gap"),
    "news": ("speech", "gap"),
    "performance": ("phrase", "phrase"),
    "narrative": ("scene", "scene"),
    "lifestyle": ("scene", "scene"),
    "wildlife": ("scene", "scene"),
    "generic": ("scene", "scene"),
}


def resolve(label: str) -> str:
    name = ALIASES.get(label, label)
    if name not in POLICIES:
        raise KeyError(f"no chunk policy for {label!r}")
    return name
