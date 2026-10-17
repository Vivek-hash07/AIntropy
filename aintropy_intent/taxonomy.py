"""Retrieval scopes, the Video-MME task-type crosswalk, and the regret costs.

Video-MME labels a question by the skill it tests. This router labels it by
the index that should answer it. The crosswalk below is a fixed proxy, not a
human retrieval annotation. Every reported score uses that proxy.

The three scopes are the whole universe of questions in the sample. All 12
Video-MME task types map onto one of them. Nothing is left over.
"""

from __future__ import annotations

# Pre-registered before any benchmark numbers were computed.
# Three-way chance is 1/3. 0.50 is a round step above that. It was not swept.
ABSTAIN_TAU = 0.50

# A fan-out queries every index. It costs more than a one-step over-retrieve
# (0.40) and less than a miss (0.85), so the router fans out only when it is
# unsure. The number was fixed before the run.
FANOUT_COST = 0.45

# Base mismatch plus the miss and waste rates below. The worst pair is a
# whole-video question sent to the frame index: 0.15 + 0.70 * 2 = 1.55.
BASE_COST = 0.15
MISS_PER_RANK = 0.70
WASTE_PER_RANK = 0.25
MAX_PAIR_COST = 1.55

# Narrower evidence has a higher rank. Predicting a higher rank than the
# truth drops evidence. That is the expensive mistake.
CLASSES: tuple[str, ...] = (
    "frame",
    "section",
    "whole_video",
)

CLASS_SPEC: dict[str, dict[str, object]] = {
    "frame": {
        "rank": 2,
        "treatment": (
            "Search the keyframe index and the OCR posting list. "
            "Return frames. Do not expand the hit in time."
        ),
    },
    "section": {
        "rank": 1,
        "treatment": (
            "Search clip embeddings and subtitle segments. "
            "Return the time span plus one neighboring chunk on each side."
        ),
    },
    "whole_video": {
        "rank": 0,
        "treatment": (
            "Search one summary embedding per video and the full transcript as a document. "
            "Return the video, not a frame."
        ),
    },
}

FANOUT_TREATMENT = (
    "Confidence is below 0.50. Query the frame, section, and whole-video indexes and merge. "
    "A frame hit inside a returned span is kept."
)

# Video-MME task_type -> retrieval scope.
# Perception of a still (text, layout, identity, appearance) is a frame.
# An action, a cause, or an order lives in a span.
# A synopsis or a count is wrong if any span is dropped, so it reads the whole video.
SILVER_MAP: dict[str, str] = {
    "OCR Problems": "frame",
    "Spatial Perception": "frame",
    "Object Recognition": "frame",
    "Attribute Perception": "frame",
    "Action Recognition": "section",
    "Action Reasoning": "section",
    "Temporal Perception": "section",
    "Temporal Reasoning": "section",
    "Spatial Reasoning": "section",
    "Object Reasoning": "section",
    "Information Synopsis": "whole_video",
    "Counting Problem": "whole_video",
}


def rank_of(label: str) -> int:
    return int(CLASS_SPEC[label]["rank"])


def treatment_of(route: str) -> str:
    if route == "fanout":
        return FANOUT_TREATMENT
    return str(CLASS_SPEC[route]["treatment"])


def pair_cost(true_label: str, pred_label: str) -> float:
    """Cost of answering `true_label` from the index for `pred_label`.

    Same scope is free. A narrower index than the question needs drops
    evidence and is expensive. A broader index wastes a lookup and is cheap.
    """
    if true_label == pred_label:
        return 0.0
    under = max(0, rank_of(pred_label) - rank_of(true_label))
    over = max(0, rank_of(true_label) - rank_of(pred_label))
    return BASE_COST + MISS_PER_RANK * under + WASTE_PER_RANK * over
