"""Chunking classes, the Video-MME silver-label crosswalk, and the regret costs.

Video-MME labels a video by topic (domain, sub_category). This router labels it
by the chunker that should index it. The crosswalk below is a fixed proxy, not
a human chunking annotation. Every reported score uses that proxy.
"""

from __future__ import annotations

# Pre-registered before any benchmark numbers were computed.
# Predictions below this confidence are sent to the generic shot-boundary chunker.
ABSTAIN_TAU = 0.40

# Normalized chunking regret divides by this value. It is the cost of sending
# a dense-event video (rank 2) to a speech-sparse chunker (rank 0).
MAX_PAIR_COST = 2.40

# Flat cost of the generic chunker. Worse than a correct or same-family route,
# and far cheaper than under-chunking a sports or gameplay video.
GENERIC_COST = 0.35

CLASSES: tuple[str, ...] = (
    "gameplay",
    "sports",
    "egocentric",
    "podcast",
    "wildlife",
    "performance",
    "narrative",
    "news",
    "lifestyle",
)

# family: chunkers that can stand in for each other.
# rank: event density. Under-estimating rank is the expensive mistake,
# because the index then fails to perceive the events in the video.
CLASS_SPEC: dict[str, dict[str, object]] = {
    "gameplay": {
        "family": "play",
        "rank": 2,
        "strategy": (
            "Split on HUD-stable segments and action spikes (damage, objective, respawn). "
            "Sample densely and read the HUD. This is the route for action-state and collision checks."
        ),
    },
    "sports": {
        "family": "play",
        "rank": 2,
        "strategy": (
            "Split on play/break boundaries using drops in motion energy and scoreboard changes. "
            "Keep one rally, point, or down per chunk."
        ),
    },
    "egocentric": {
        "family": "interaction",
        "rank": 2,
        "strategy": (
            "Split on hand/object interactions and pauses in camera motion. "
            "Window length follows the action. This is the route for SLAM trajectory recovery."
        ),
    },
    "podcast": {
        "family": "speech",
        "rank": 0,
        "strategy": (
            "Take a sparse frame every several seconds and split on speaker turns and silence. "
            "Do not run shot detection on a talking head."
        ),
    },
    "wildlife": {
        "family": "observe",
        "rank": 1,
        "strategy": (
            "Pool frames slowly. Open a chunk when a new animal, landscape, or behavior appears "
            "and close it when motion settles."
        ),
    },
    "performance": {
        "family": "scene",
        "rank": 1,
        "strategy": (
            "Split on act, routine, or musical-phrase boundaries using audio onsets together with shot cuts."
        ),
    },
    "narrative": {
        "family": "scene",
        "rank": 1,
        "strategy": (
            "Detect shot boundaries, then merge adjacent shots into scenes when the picture stays similar."
        ),
    },
    "news": {
        "family": "speech",
        "rank": 0,
        "strategy": (
            "Split into story packages by alternating anchor shots and b-roll, "
            "using lower-third changes and speech pauses."
        ),
    },
    "lifestyle": {
        "family": "scene",
        "rank": 1,
        "strategy": (
            "Split when the location, outfit, or activity changes. "
            "Visual drift matters more than speech."
        ),
    },
}

# Video-MME sub_category -> chunking class. Topic labels are only a proxy for
# the filming structure that the chunker cares about.
SILVER_MAP: dict[str, str] = {
    "Esports": "gameplay",
    "Basketball": "sports",
    "Football": "sports",
    "Athletics": "sports",
    "Other Sports": "sports",
    "Exercise": "sports",
    "Handicraft": "egocentric",
    "Food": "egocentric",
    "Daily Life": "egocentric",
    "Humanity & History": "podcast",
    "Literature & Art": "podcast",
    "Biology & Medicine": "podcast",
    "Finance & Commerce": "podcast",
    "Astronomy": "podcast",
    "Law": "podcast",
    "Life Tip": "podcast",
    "Technology": "podcast",
    "Multilingual": "podcast",
    "Geography": "wildlife",
    "Stage Play": "performance",
    "Magic Show": "performance",
    "Variety Show": "performance",
    "Acrobatics": "performance",
    "Animation": "narrative",
    "Movie & TV Show": "narrative",
    "Documentary": "narrative",
    "News Report": "news",
    "Fashion": "lifestyle",
    "Travel": "lifestyle",
}


def family_of(label: str) -> str:
    return str(CLASS_SPEC[label]["family"])


def rank_of(label: str) -> int:
    return int(CLASS_SPEC[label]["rank"])


def pair_cost(true_label: str, pred_label: str) -> float:
    """Cost of indexing `true_label` with the chunker for `pred_label`.

    Same class is free. Same family is cheap, because the chunker still sees
    the right kind of boundary. A different family costs a base mismatch, plus
    a large penalty when the predicted chunker is too coarse for the video
    and a smaller penalty when it is finer than necessary.
    """
    if true_label == pred_label:
        return 0.0
    if family_of(true_label) == family_of(pred_label):
        return 0.25
    under = max(0, rank_of(true_label) - rank_of(pred_label))
    over = max(0, rank_of(pred_label) - rank_of(true_label))
    return 0.40 + 1.00 * under + 0.35 * over
