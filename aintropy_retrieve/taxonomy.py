"""Fixed retrieval protocol. Nothing here was chosen after seeing a score.

The Video-MME 10% sample is three corpora: short, medium, and long. They
share a question format and nothing else that a retriever can rely on. A
short clip and an hour-long recording are different datasets.
"""

from __future__ import annotations

# BM25, Robertson-Sparck Jones. Not swept.
K1 = 1.2
B = 0.75

# The reader sees this many hits. Hit@1 and hit@10 are reported, not used to pick K.
HEADLINE_K = 5
REPORT_KS = (1, 5, 10)

# Non-overlapping windows. Overlap would copy one cue into two documents and inflate hit rate.
FRAME_WINDOW_S = 8.0
SECTION_WINDOW_S = 30.0

# Scope from the intent crosswalk -> which index a question is allowed to search.
GRANULARITY = {
    "frame": "frame",
    "section": "section",
    "whole_video": "video",
}

CORPORA = ("short", "medium", "long")

HARD_NEGATIVE_CAP = 8
TIE = 0.01
N_BOOT = 1000
SEED = 42

# Query and option words that do not name evidence. "video" is on almost every question.
STOPWORDS = frozenset(
    {
        "a", "an", "the", "of", "and", "or", "to", "in", "on", "for", "with", "from", "by",
        "at", "as", "is", "are", "was", "were", "be", "been", "being", "it", "its", "this",
        "that", "these", "those", "what", "which", "who", "whom", "whose", "when", "where",
        "why", "how", "does", "do", "did", "doing", "can", "could", "should", "would", "may",
        "might", "will", "shall", "than", "then", "into", "about", "after", "before",
        "between", "during", "without", "within", "over", "under", "again", "further",
        "once", "here", "there", "all", "each", "few", "more", "most", "other", "some",
        "such", "no", "nor", "not", "only", "own", "same", "so", "too", "very", "just",
        "because", "based", "following", "video", "videos", "clip", "shown", "show",
        "shows", "according", "information", "provided", "mentioned", "statement",
        "statements", "option", "options", "you", "your", "we", "they", "them", "their",
        "his", "her", "she", "he", "him", "our", "i", "me", "my", "if", "but", "also",
        "any", "have", "has", "had", "having", "one", "two", "many", "much",
    }
)

# Whole-cue captions YouTube inserts when it has no speech.
CUE_DROPS = frozenset({"music", "applause", "laughter", "foreign", "silence"})
