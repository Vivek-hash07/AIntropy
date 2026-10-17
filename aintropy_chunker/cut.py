"""Cut a sampled signal into spans. Every step is one pass over the samples."""

from __future__ import annotations

import numpy as np

from aintropy_chunker.taxonomy import (
    HUD_Q,
    KIND_PAIR,
    LEVEL_HIGH_Q,
    LEVEL_LOW_Q,
    LOWER_THIRD_Q,
    MAX_EVENTS,
    PEAK_Q,
    POLICIES,
    REF_Q,
    SLIDE_Q,
    SURV_HIGH_Q,
    SURV_LOW_Q,
    WILD_PEAK_Q,
    resolve,
)


def frame_mae(gray: np.ndarray, mask: np.ndarray | None = None) -> np.ndarray:
    """Mean absolute luma change. Index 0 is 0 because it has no predecessor."""
    n = len(gray)
    out = np.zeros(n, dtype=np.float64)
    if n < 2:
        return out
    diff = np.abs(gray[1:].astype(np.float32) - gray[:-1].astype(np.float32))
    if mask is None:
        out[1:] = diff.mean(axis=(1, 2))
        return out
    selected = diff[:, mask]
    out[1:] = selected.mean(axis=1) if selected.size else 0.0
    return out


def _center_mask(h: int, w: int) -> np.ndarray:
    mask = np.zeros((h, w), dtype=bool)
    y0, y1 = h // 4, h - h // 4
    x0, x1 = w // 4, w - w // 4
    if y1 <= y0 or x1 <= x0:
        mask[:] = True
        return mask
    mask[y0:y1, x0:x1] = True
    return mask


def _border_mask(h: int, w: int) -> np.ndarray:
    return ~_center_mask(h, w)


def _bottom_mask(h: int, w: int) -> np.ndarray:
    mask = np.zeros((h, w), dtype=bool)
    y0 = int(h * 0.8)
    if y0 >= h:
        y0 = h - 1
    mask[y0:, :] = True
    return mask


def _upper_mask(h: int, w: int) -> np.ndarray:
    return ~_bottom_mask(h, w)


def smooth(score: np.ndarray, width: int = 5) -> np.ndarray:
    if len(score) < width or width <= 1:
        return score.astype(np.float64, copy=True)
    kernel = np.ones(width, dtype=np.float64) / width
    return np.convolve(score.astype(np.float64), kernel, mode="same")


def _quantile(score: np.ndarray, q: float) -> float:
    if len(score) == 0:
        return 0.0
    return float(np.quantile(score, q))


def hysteresis(times: np.ndarray, score: np.ndarray, high: float, low: float) -> list[tuple[float, float]]:
    """Active regions. `high` opens one, `low` closes it."""
    if len(times) == 0:
        return []
    if high <= low:
        high = low + 1e-9
    regions: list[tuple[float, float]] = []
    active = False
    start = float(times[0])
    for t, value in zip(times, score):
        t = float(t)
        if not active and value >= high:
            active = True
            start = t
        elif active and value <= low:
            active = False
            if t > start:
                regions.append((start, t))
    if active:
        regions.append((start, float(times[-1])))
    return regions


def bridge_regions(regions: list[tuple[float, float]], gap: float) -> list[tuple[float, float]]:
    if not regions or gap <= 0:
        return list(regions)
    merged = [regions[0]]
    for start, end in regions[1:]:
        prev_s, prev_e = merged[-1]
        if start - prev_e <= gap:
            merged[-1] = (prev_s, max(prev_e, end))
        else:
            merged.append((start, end))
    return merged


def drop_brief(regions: list[tuple[float, float]], hold: float) -> list[tuple[float, float]]:
    if hold <= 0:
        return list(regions)
    return [(a, b) for a, b in regions if b - a >= hold]


def fill_timeline(duration: float, regions: list[tuple[float, float]]) -> list[tuple[float, float, str]]:
    spans: list[tuple[float, float, str]] = []
    cursor = 0.0
    for start, end in regions:
        start = min(max(start, cursor), duration)
        end = min(max(end, start), duration)
        if start - cursor > 1e-3:
            spans.append((cursor, start, "gap"))
        if end - start > 1e-3:
            spans.append((start, end, "active"))
        cursor = end
    if duration - cursor > 1e-3:
        spans.append((cursor, duration, "gap"))
    if not spans and duration > 0:
        spans.append((0.0, duration, "gap"))
    return spans


def merge_short(spans: list[tuple[float, float, str]], min_s: float) -> list[tuple[float, float, str]]:
    """Absorb a short gap into the previous span. Active regions are kept."""
    if len(spans) <= 1 or min_s <= 0:
        return list(spans)
    out: list[tuple[float, float, str]] = []
    for start, end, kind in spans:
        if kind == "gap" and end - start < min_s and out:
            prev_s, _prev_e, prev_k = out[-1]
            out[-1] = (prev_s, end, prev_k)
        else:
            out.append((start, end, kind))
    if len(out) >= 2 and out[0][2] == "gap" and out[0][1] - out[0][0] < min_s:
        _s, _e, kind = out[1]
        out[1] = (out[0][0], out[1][1], kind)
        out = out[1:]
    return out


def _quiet_cut(start: float, end: float, times: np.ndarray, score: np.ndarray) -> float | None:
    margin = min(1.0, (end - start) * 0.2)
    mask = (times > start + margin) & (times < end - margin)
    if not np.any(mask):
        return None
    index = np.flatnonzero(mask)
    chosen = int(index[int(np.argmin(score[index]))])
    cut = float(times[chosen])
    if cut - start < 0.5 or end - cut < 0.5:
        return None
    return cut


def split_long(
    spans: list[tuple[float, float, str]],
    max_s: float,
    times: np.ndarray,
    score: np.ndarray,
) -> list[tuple[float, float, str]]:
    """Split an over-long span at its quietest interior sample."""
    if max_s <= 0:
        return list(spans)
    pending = list(spans)
    done: list[tuple[float, float, str]] = []
    while pending:
        start, end, kind = pending.pop()
        if end - start <= max_s + 1e-3:
            done.append((start, end, kind))
            continue
        cut = _quiet_cut(start, end, times, score)
        if cut is None:
            cut = start + max_s
        pending.append((cut, end, kind))
        pending.append((start, cut, kind))
    done.sort(key=lambda span: span[0])
    return done


def expand_overlap(
    spans: list[tuple[float, float, str]],
    overlap: float,
    duration: float,
) -> list[tuple[float, float, str]]:
    if overlap <= 0:
        return list(spans)
    half = overlap / 2.0
    return [
        (max(0.0, start - half), min(duration, end + half), kind)
        for start, end, kind in spans
    ]


def peak_indices(score: np.ndarray, q: float) -> list[int]:
    if len(score) < 3:
        return []
    threshold = _quantile(score, q)
    if threshold <= 0 and float(np.ptp(score)) == 0:
        return []
    found: list[int] = []
    for i in range(1, len(score) - 1):
        value = float(score[i])
        if value >= threshold and value >= float(score[i - 1]) and value >= float(score[i + 1]) and value > 0:
            found.append(i)
    return found


def peak_times(times: np.ndarray, score: np.ndarray, q: float) -> list[float]:
    return [float(times[i]) for i in peak_indices(score, q)]


def spans_from_cuts(duration: float, cuts: list[float], kind: str = "scene") -> list[tuple[float, float, str]]:
    points = [0.0]
    for cut in sorted(cuts):
        if cut <= points[-1] + 0.05 or cut >= duration - 0.05:
            continue
        points.append(cut)
    points.append(duration)
    return [
        (points[i], points[i + 1], kind)
        for i in range(len(points) - 1)
        if points[i + 1] > points[i] + 1e-6
    ]


def insert_cuts(
    spans: list[tuple[float, float, str]],
    cuts: list[float],
    new_kind: str | None = None,
) -> list[tuple[float, float, str]]:
    out: list[tuple[float, float, str]] = []
    ordered = sorted(cuts)
    for start, end, kind in spans:
        points = [start]
        for cut in ordered:
            if start + 0.05 < cut < end - 0.05:
                points.append(cut)
        points.append(end)
        for i in range(len(points) - 1):
            piece_kind = new_kind if (new_kind and i > 0) else kind
            if points[i + 1] > points[i] + 1e-6:
                out.append((points[i], points[i + 1], piece_kind))
    return out


def runs_above(times: np.ndarray, score: np.ndarray, q: float, min_len: float = 0.4) -> list[tuple[float, float]]:
    if len(score) == 0 or float(np.ptp(score)) == 0:
        return []
    threshold = _quantile(score, q)
    regions: list[tuple[float, float]] = []
    start: float | None = None
    for t, value in zip(times, score):
        t = float(t)
        if value >= threshold and value > 0:
            if start is None:
                start = t
        elif start is not None:
            if t - start >= min_len:
                regions.append((start, t))
            start = None
    if start is not None and float(times[-1]) - start >= min_len:
        regions.append((start, float(times[-1])))
    return regions


def peak_intervals(times: np.ndarray, score: np.ndarray, q: float, half: float = 0.25) -> list[tuple[float, float]]:
    duration = float(times[-1]) if len(times) else 0.0
    return [
        (max(0.0, t - half), min(duration, t + half) if duration else t + half)
        for t in peak_times(times, score, q)
    ]


def _level_spans(
    duration: float,
    times: np.ndarray,
    score: np.ndarray,
    high_q: float,
    low_q: float,
    bridge: float,
    hold: float,
    min_s: float,
    max_s: float,
) -> list[tuple[float, float, str]]:
    smoothed = smooth(score)
    high = _quantile(smoothed, high_q)
    low = _quantile(smoothed, low_q)
    regions = hysteresis(times, smoothed, high, low)
    regions = drop_brief(regions, hold)
    regions = bridge_regions(regions, bridge)
    spans = fill_timeline(duration, regions)
    spans = merge_short(spans, min_s)
    return split_long(spans, max_s, times, smoothed)


def _rename(spans: list[tuple[float, float, str]], label: str) -> list[dict[str, float | str]]:
    active, gap = KIND_PAIR[label]
    renamed: list[dict[str, float | str]] = []
    for start, end, kind in spans:
        if kind == "active":
            name = active
        elif kind == "gap":
            name = gap
        else:
            name = kind
        renamed.append({"start": start, "end": end, "kind": name})
    return renamed


def _signals(gray: np.ndarray, rms: np.ndarray | None) -> dict[str, np.ndarray]:
    _n, h, w = gray.shape
    mae = frame_mae(gray)
    center = frame_mae(gray, _center_mask(h, w))
    border = frame_mae(gray, _border_mask(h, w))
    bottom = frame_mae(gray, _bottom_mask(h, w))
    upper = frame_mae(gray, _upper_mask(h, w))
    if rms is None:
        speech = np.zeros(len(gray), dtype=np.float64)
        onset = np.zeros(len(gray), dtype=np.float64)
    else:
        speech = rms.astype(np.float64)
        onset = np.zeros(len(speech), dtype=np.float64)
        if len(speech) > 1:
            onset[1:] = np.maximum(0.0, np.diff(speech))
    return {
        "mae": mae,
        "center": center,
        "border": border,
        "bottom": bottom,
        "upper": upper,
        "speech": speech,
        "onset": onset,
    }


def reference_events(
    label: str,
    times: np.ndarray,
    gray: np.ndarray,
    rms: np.ndarray | None,
) -> list[tuple[float, float]]:
    """Events the cutter is scored against. Percentile is REF_Q, not the cutter's."""
    name = resolve(label)
    signals = _signals(gray, rms)
    mode = str(POLICIES[name]["mode"])
    if mode in {"level", "gameplay", "surveillance"}:
        score = signals["center"] if mode == "gameplay" else signals["mae"]
        return runs_above(times, score, REF_Q)
    if mode in {"speech", "meeting_screen", "news"}:
        score = signals["speech"] if rms is not None else signals["mae"]
        events = runs_above(times, score, REF_Q)
        if mode == "meeting_screen":
            events = events + peak_intervals(times, signals["mae"], REF_Q)
        if mode == "news":
            events = events + peak_intervals(times, signals["bottom"], REF_Q)
        return events
    if mode == "performance":
        events = peak_intervals(times, signals["mae"], REF_Q)
        if rms is not None:
            events = events + peak_intervals(times, signals["onset"], REF_Q)
        return events
    if mode == "wildlife":
        return peak_intervals(times, signals["mae"], REF_Q)
    return peak_intervals(times, signals["mae"], REF_Q)


def uniform_chunks(duration: float, window: float) -> list[dict[str, float | str]]:
    if duration <= 0:
        return []
    window = max(window, 0.5)
    spans: list[dict[str, float | str]] = []
    start = 0.0
    while start < duration - 1e-6:
        end = min(duration, start + window)
        spans.append({"start": start, "end": end, "kind": "uniform"})
        start = end
    return spans


def generic_chunks(
    duration: float,
    times: np.ndarray,
    gray: np.ndarray,
) -> list[dict[str, float | str]]:
    """Scene peaks only. The same cutter for every class."""
    mae = frame_mae(gray)
    cuts = peak_times(times, mae, PEAK_Q)
    spans = spans_from_cuts(duration, cuts, "scene")
    spans = merge_short(spans, 2.0)
    spans = split_long(spans, 30.0, times, smooth(mae))
    return _rename(spans, "generic")


def chunk_signal(
    label: str,
    duration: float,
    times: np.ndarray,
    gray: np.ndarray,
    rms: np.ndarray | None = None,
) -> list[dict[str, float | str]]:
    """Return ordered spans covering `duration` for one known class."""
    name = resolve(label)
    if duration <= 0 or len(times) == 0 or len(gray) == 0:
        if duration <= 0:
            return []
        return [{"start": 0.0, "end": float(duration), "kind": KIND_PAIR[name][1]}]
    policy = POLICIES[name]
    signals = _signals(gray, rms)
    mode = str(policy["mode"])
    min_s = float(policy["min_s"])
    max_s = float(policy["max_s"])
    if mode == "level":
        spans = _level_spans(
            duration, times, signals["mae"],
            LEVEL_HIGH_Q, LEVEL_LOW_Q,
            float(policy["bridge_s"]), float(policy["min_hold_s"]), min_s, max_s,
        )
    elif mode == "gameplay":
        spans = _level_spans(
            duration, times, signals["center"],
            LEVEL_HIGH_Q, LEVEL_LOW_Q,
            float(policy["bridge_s"]), float(policy["min_hold_s"]), min_s, max_s,
        )
        low = _quantile(smooth(signals["center"]), LEVEL_LOW_Q)
        border = signals["border"]
        threshold = _quantile(border, HUD_Q)
        hud_cuts: list[float] = []
        for i in range(1, len(border) - 1):
            value = float(border[i])
            if value < threshold or value <= 0:
                continue
            if value < float(border[i - 1]) or value < float(border[i + 1]):
                continue
            if float(signals["center"][i]) <= low:
                hud_cuts.append(float(times[i]))
        spans = insert_cuts(spans, hud_cuts, "hud")
    elif mode == "surveillance":
        spans = _level_spans(
            duration, times, signals["mae"],
            SURV_HIGH_Q, SURV_LOW_Q,
            float(policy["bridge_s"]), float(policy["min_hold_s"]), min_s, max_s,
        )
    elif mode == "speech":
        score = signals["speech"] if rms is not None else signals["mae"]
        spans = _level_spans(
            duration, times, score,
            LEVEL_HIGH_Q, LEVEL_LOW_Q,
            float(policy["bridge_s"]), float(policy["min_hold_s"]), min_s, max_s,
        )
    elif mode == "meeting_screen":
        score = signals["speech"] if rms is not None else signals["mae"]
        spans = _level_spans(
            duration, times, score,
            LEVEL_HIGH_Q, LEVEL_LOW_Q,
            float(policy["bridge_s"]), float(policy["min_hold_s"]), min_s, max_s,
        )
        spans = insert_cuts(spans, peak_times(times, signals["mae"], SLIDE_Q), "slide")
        spans = split_long(spans, max_s, times, smooth(score))
    elif mode == "news":
        score = signals["speech"] if rms is not None else signals["mae"]
        spans = _level_spans(
            duration, times, score,
            LEVEL_HIGH_Q, LEVEL_LOW_Q,
            float(policy["bridge_s"]), float(policy["min_hold_s"]), min_s, max_s,
        )
        # A crawling ticker moves the bottom strip on every sample. A package
        # boundary is that change together with a shot change above the strip.
        scene_at = set(peak_indices(signals["upper"], PEAK_Q))
        lower_at = set(peak_indices(signals["bottom"], LOWER_THIRD_Q))
        package_cuts = [float(times[i]) for i in sorted(scene_at & lower_at)]
        spans = insert_cuts(spans, package_cuts, "package")
        spans = split_long(spans, max_s, times, smooth(score))
    elif mode == "performance":
        cuts = peak_times(times, signals["mae"], PEAK_Q)
        if rms is not None:
            cuts = cuts + peak_times(times, signals["onset"], PEAK_Q)
        spans = spans_from_cuts(duration, cuts, "active")
        spans = merge_short(spans, min_s)
        spans = split_long(spans, max_s, times, smooth(signals["mae"]))
    elif mode == "wildlife":
        spans = spans_from_cuts(duration, peak_times(times, signals["mae"], WILD_PEAK_Q), "active")
        spans = merge_short(spans, min_s)
        spans = split_long(spans, max_s, times, smooth(signals["mae"]))
    else:
        spans = spans_from_cuts(duration, peak_times(times, signals["mae"], PEAK_Q), "active")
        spans = merge_short(spans, min_s)
        spans = split_long(spans, max_s, times, smooth(signals["mae"]))
    spans = expand_overlap(spans, float(policy["overlap_s"]), duration)
    return _rename(spans, name)


def max_events_for(label: str) -> int:
    return MAX_EVENTS[resolve(label)]
