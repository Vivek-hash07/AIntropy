"""Turn a question into a fixed vector. No video is opened.

The work does not grow with the corpus. A question is a few dozen tokens
whether the index holds 90 videos or 90 million. Closed-class cues (counts,
temporal order, color, on-screen text) are counted by hand. Content words
go through a hashing trick so a paraphrase is not limited to a frozen list.
"""

from __future__ import annotations

import re

import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer

FEATURE_VERSION = 1
N_HASH = 128

# Function words stay in the hand cues. The hash keeps content unigrams and
# bigrams. "how many" would otherwise be deleted as two stopwords, and the
# count cue would have nowhere to live.
_HASHER = HashingVectorizer(
    n_features=N_HASH,
    alternate_sign=True,
    ngram_range=(1, 2),
    norm=None,
    lowercase=True,
    stop_words="english",
    token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z']+\b",
)

_TOKEN_RE = re.compile(r"[a-z0-9']+")
_WS_RE = re.compile(r"\s+")

# Synopsis and global-count wording. "in the video" is on almost every
# question in this set, so it is not a cue. "how much" and "number of" are
# shared with on-screen figures, so they are not count cues either.
_WHOLE_PHRASES: tuple[str, ...] = (
    "what does the video depict",
    "does the video depict",
    "what is this video about",
    "what is the video about",
    "this video about",
    "what is happening in the video",
    "happening in the video",
    "what is happening",
    "primary focus",
    "main topic",
    "main idea",
    "main purpose",
    "primary purpose",
    "purpose of the video",
    "the video's main",
    "best describes the video",
    "throughout the video",
    "entire video",
    "whole video",
)

_COUNT_PHRASES: tuple[str, ...] = (
    "how many",
    "how often",
    "exact number",
)

_FRAME_PHRASES: tuple[str, ...] = (
    "what color",
    "which color",
    "what colour",
    "which colour",
    "color of",
    "colour of",
    "dress like",
    "dressed",
    "wearing",
    "written on",
    "is written",
    "written in",
    "what is written",
    "on the screen",
    "on screen",
    "on the left",
    "on the right",
    "to the left",
    "to the right",
    "in the background",
    "in the foreground",
    "look like",
    "looks like",
    "the sign",
)

_SECTION_PHRASES: tuple[str, ...] = (
    "what happens",
    "what happened",
    "happened after",
    "happened before",
    "at the start",
    "at the beginning",
    "at the end",
    "in the end",
    "at first",
    "first few seconds",
    "first half",
    "second half",
    "how did",
    "how does",
    "how do",
    "why did",
    "why does",
    "why is",
    "why are",
    "why was",
    "the reason",
    "followed by",
    "just before",
    "just after",
    "right after",
    "what time",
    "when does",
    "when did",
)

_ORDER_PHRASES: tuple[str, ...] = (
    "chronological",
    "sequence",
    "the order",
    "in which order",
    "ranking",
)

_TEMPORAL_WORDS: tuple[str, ...] = (
    "after",
    "before",
    "then",
    "while",
    "during",
    "first",
    "next",
    "earlier",
    "later",
    "start",
    "beginning",
    "end",
    "when",
    "until",
    "once",
    "finally",
)

_SPATIAL_WORDS: tuple[str, ...] = (
    "left",
    "right",
    "above",
    "below",
    "behind",
    "front",
    "background",
    "foreground",
    "top",
    "bottom",
    "between",
    "beside",
    "under",
    "over",
    "where",
)

_ATTR_WORDS: tuple[str, ...] = (
    "color",
    "colour",
    "red",
    "blue",
    "green",
    "black",
    "white",
    "yellow",
    "wearing",
    "worn",
    "dress",
    "dressed",
    "shirt",
    "coat",
    "hat",
    "gloves",
    "dark",
    "bright",
)

_TEXT_WORDS: tuple[str, ...] = (
    "written",
    "text",
    "subtitle",
    "caption",
    "logo",
    "sign",
    "title",
    "label",
    "screen",
)

_CAUSAL_WORDS: tuple[str, ...] = (
    "why",
    "because",
    "reason",
    "cause",
    "explain",
    "explanation",
)

_WH_WORDS: tuple[str, ...] = ("what", "why", "how", "when", "where", "which", "who")

HAND_NAMES: tuple[str, ...] = (
    "log_chars",
    "log_tokens",
    "n_tokens",
    "avg_token_len",
    "upper_ratio",
    "digit_frac",
    "has_quote",
    "clause_marks",
    "q_what",
    "q_why",
    "q_how",
    "q_when",
    "q_where",
    "q_which",
    "q_who",
    "cue_whole",
    "cue_count",
    "cue_frame",
    "cue_section",
    "cue_order",
    "cue_temporal",
    "cue_spatial",
    "cue_attr",
    "cue_text",
    "cue_causal",
)

HASH_NAMES: tuple[str, ...] = tuple(f"hash_{index:03d}" for index in range(N_HASH))
FEATURE_NAMES: tuple[str, ...] = HAND_NAMES + HASH_NAMES


def _compile(phrases: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(rf"\b{re.escape(phrase)}\b") for phrase in phrases)


_WHOLE_RE = _compile(_WHOLE_PHRASES)
_COUNT_RE = _compile(_COUNT_PHRASES)
_FRAME_RE = _compile(_FRAME_PHRASES)
_SECTION_RE = _compile(_SECTION_PHRASES)
_ORDER_RE = _compile(_ORDER_PHRASES)
_TEMPORAL_RE = _compile(_TEMPORAL_WORDS)
_SPATIAL_RE = _compile(_SPATIAL_WORDS)
_ATTR_RE = _compile(_ATTR_WORDS)
_TEXT_RE = _compile(_TEXT_WORDS)
_CAUSAL_RE = _compile(_CAUSAL_WORDS)


def normalize(text: str) -> str:
    text = text.strip().lower()
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    return _WS_RE.sub(" ", text)


def _hits(text: str, patterns: tuple[re.Pattern[str], ...]) -> float:
    return float(sum(1 for pattern in patterns if pattern.search(text)))


def extract_features(question: str, with_hash: bool = True) -> dict[str, float]:
    raw = "" if question is None else str(question)
    text = normalize(raw)
    tokens = _TOKEN_RE.findall(text)
    n_tokens = len(tokens)
    letters = [char for char in raw if char.isalpha()]
    upper_ratio = (sum(char.isupper() for char in letters) / len(letters)) if letters else 0.0
    n_chars = len(raw.strip())
    wh = ""
    for token in tokens[:8]:
        if token in _WH_WORDS:
            wh = token
            break
    feats: dict[str, float] = {
        "log_chars": float(np.log1p(n_chars)),
        "log_tokens": float(np.log1p(n_tokens)),
        "n_tokens": float(n_tokens),
        "avg_token_len": float(np.mean([len(token) for token in tokens])) if tokens else 0.0,
        "upper_ratio": float(upper_ratio),
        "digit_frac": float(sum(char.isdigit() for char in raw) / n_chars) if n_chars else 0.0,
        "has_quote": 1.0 if ("'" in raw or '"' in raw or "\u201c" in raw) else 0.0,
        "clause_marks": float(raw.count(",") + raw.count(";") + text.count(" and ")),
        "q_what": 1.0 if wh == "what" else 0.0,
        "q_why": 1.0 if wh == "why" else 0.0,
        "q_how": 1.0 if wh == "how" else 0.0,
        "q_when": 1.0 if wh == "when" else 0.0,
        "q_where": 1.0 if wh == "where" else 0.0,
        "q_which": 1.0 if wh == "which" else 0.0,
        "q_who": 1.0 if wh == "who" else 0.0,
        "cue_whole": _hits(text, _WHOLE_RE),
        "cue_count": _hits(text, _COUNT_RE),
        "cue_frame": _hits(text, _FRAME_RE),
        "cue_section": _hits(text, _SECTION_RE),
        "cue_order": _hits(text, _ORDER_RE),
        "cue_temporal": _hits(text, _TEMPORAL_RE),
        "cue_spatial": _hits(text, _SPATIAL_RE),
        "cue_attr": _hits(text, _ATTR_RE),
        "cue_text": _hits(text, _TEXT_RE),
        "cue_causal": _hits(text, _CAUSAL_RE),
    }
    if with_hash:
        hashed = _HASHER.transform([text]).toarray().ravel()
        for index, value in enumerate(hashed):
            feats[HASH_NAMES[index]] = float(value)
    return feats


def vectorize(feats: dict[str, float], names: tuple[str, ...] | list[str] = FEATURE_NAMES) -> np.ndarray:
    return np.asarray([float(feats[name]) for name in names], dtype=np.float64)
