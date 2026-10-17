"""Untaught lexicon rule. Same cues as the linear model, no fitted weights.

A count or a synopsis phrase goes to the whole video. A still cue with no
span cue goes to frames. Anything else, including a mix, goes to the section
index, because a clip still contains the frames and a frame lookup would drop
the span.
"""

from __future__ import annotations


def lexicon_rule(feats: dict[str, float]) -> str:
    if feats["cue_count"] > 0 or feats["cue_whole"] > 0:
        return "whole_video"
    frameish = feats["cue_frame"] + feats["cue_text"] + feats["cue_attr"] + feats["cue_spatial"]
    sectionish = feats["cue_section"] + feats["cue_order"] + feats["cue_temporal"] + feats["cue_causal"]
    if frameish > 0 and sectionish == 0:
        return "frame"
    return "section"
