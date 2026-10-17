"""Cuts fixed before any retrieval score.

The camera is the Kinect side view. PNG names step one frame at a time and
the trace is treated as 30 fps, which is the rate that lines the wearable
timestamps up with the clip length. The sample keeps every sixth frame.
The impact cut is 2 g: gravity sits near 1, and a fall spike is the part
of the trace above 2. It was not fit to the precision numbers.
"""

from __future__ import annotations

FPS = 30.0
STRIDE = 6
IMPACT_G = 2.0
IMPACT_WINDOW_S = 2.0
TOP_K = 5
N_BOOT = 1000
SEED = 42
TIE = 0.01
CLIP_MODEL = "openai/clip-vit-base-patch32"

FALLS = tuple(f"fall-{index:02d}" for index in range(1, 11))
ADLS = tuple(f"adl-{index:02d}" for index in range(1, 11))
SEQUENCES = FALLS + ADLS

BASE = "https://fenix.ur.edu.pl/~mkepski/ds/data"

# family, text, expect_impact
QUERIES: tuple[tuple[str, str, bool], ...] = (
    ("fall_motion", "a person in the middle of falling to the floor", True),
    ("fall_motion", "someone losing their balance and going down", True),
    ("fall_motion", "a body tipping toward the ground", True),
    ("fall_floor", "a person lying on the floor after a fall", True),
    ("fall_floor", "someone down on the ground", True),
    ("fall_floor", "a patient lying on the floor", True),
    ("upright", "a person standing or walking upright", False),
    ("upright", "someone on their feet in the room", False),
    ("upright", "a person moving around while upright", False),
)

FAMILIES = ("fall_motion", "fall_floor", "upright")
