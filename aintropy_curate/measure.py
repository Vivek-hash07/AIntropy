"""Contract, window labels, and the keep rules.

A source whose keys were inferred from velocity cannot host an
action-state score: the score would be the labeler agreeing with itself.
Clean sources are the ones that logged the keys. Blocked windows are alive
holds whose forward speed falls under the unobstructed curve. Null windows
are the dead and the unmatched. The gate keeps the first and drops the second.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from aintropy_curate.taxonomy import (
    BLOCKED_FRAC,
    BLOCKED_MIN_FRAMES,
    COLLISION_MAX_REPEAT,
    COLLISION_TARGET,
    DECAY_ACCEL,
    DECAY_DECEL,
    DECAY_TAIL,
    DECEL_DROP,
    DECEL_PREV_SPEED,
    FREE_FRAC,
    HOLD_MIN,
    KEY_A,
    KEY_D,
    KEY_S,
    KEY_W,
    LARGE_SHIFT_QUANTILE,
    MIN_HOLDS,
    MOVE_SPEED,
    N_BINS,
    NULL_WINDOW,
    ORIENT_A,
    ORIENT_AS,
    ORIENT_D,
    ORIENT_S,
    ORIENT_SD,
    ORIENT_W,
    ORIENT_WA,
    ORIENT_WD,
    POOL_MAGNITUDE,
    RARE_QUANTILE,
    STRIDE,
    SYMMETRY_HIGH,
    SYMMETRY_LOW,
    TEST_MOD,
    W_MIN_FRAMES,
    WINDOW,
)

NULL = 0
BLOCKED = 1
FREE = 2
OTHER = 3

_KEY_TO_ORIENT = {
    KEY_W: ORIENT_W,
    KEY_W | KEY_D: ORIENT_WD,
    KEY_D: ORIENT_D,
    KEY_S | KEY_D: ORIENT_SD,
    KEY_S: ORIENT_S,
    KEY_A | KEY_S: ORIENT_AS,
    KEY_A: ORIENT_A,
    KEY_W | KEY_A: ORIENT_WA,
}


@dataclass
class Contract:
    source: str
    clean: bool
    holds: int
    magnitude: float | None
    symmetry: float | None
    decay: float | None
    unobstructed: float | None
    scored: bool


def orient_bucket(rel: np.ndarray) -> np.ndarray:
    """Eight-way facing bucket. 0 is forward, then clockwise."""
    turn = np.pi / 4.0
    return np.floor((rel + turn / 2.0) / turn).astype(np.int16) % 8


def key_orient(keys: np.ndarray) -> np.ndarray:
    """Bucket implied by the WASD bits. -1 when the keys are not one direction."""
    out = np.full(keys.shape, -1, dtype=np.int16)
    for bits, bucket in _KEY_TO_ORIENT.items():
        out[keys == bits] = bucket
    return out


def runs(
    mask: np.ndarray,
    file_id: np.ndarray,
    frame: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Half-open runs of True. A run stops at a new recording or a missing frame."""
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        empty = np.empty(0, dtype=np.int64)
        return empty, empty
    if frame is None:
        frame = np.arange(mask.size)
    gap = idx[1:] != idx[:-1] + 1
    file_break = file_id[idx[1:]] != file_id[idx[:-1]]
    time_break = frame[idx[1:]] != frame[idx[:-1]] + 1
    breaks = np.flatnonzero(gap | file_break | time_break)
    starts = np.concatenate([idx[:1], idx[breaks + 1]])
    ends = np.concatenate([idx[breaks] + 1, idx[-1:] + 1])
    return starts.astype(np.int64), ends.astype(np.int64)


def _median(values: np.ndarray) -> float | None:
    if values.size == 0:
        return None
    return float(np.median(values))


def _hold_medians(fwd: np.ndarray, starts: np.ndarray, ends: np.ndarray, minimum: int) -> np.ndarray:
    kept = []
    for start, end in zip(starts, ends):
        if end - start >= minimum:
            kept.append(float(np.median(fwd[start:end])))
    if not kept:
        return np.empty(0, dtype=np.float64)
    return np.asarray(kept, dtype=np.float64)


def agreement(speed: np.ndarray, rel_bucket: np.ndarray, key_bucket: np.ndarray) -> tuple[int, int]:
    """Frames whose labeled direction matches velocity, over frames that have both."""
    usable = (speed > MOVE_SPEED) & (key_bucket >= 0)
    hit = usable & (key_bucket == rel_bucket)
    return int(hit.sum()), int(usable.sum())


def decel_key_counts(
    speed: np.ndarray,
    keys: np.ndarray,
    alive: np.ndarray,
    file_id: np.ndarray,
    frame: np.ndarray | None = None,
) -> dict[str, int]:
    """Key on a frame where speed fell by more than the labeler's own cut."""
    counts = {"w": 0, "a": 0, "s": 0, "d": 0, "none": 0, "other": 0, "frames": 0}
    if speed.size < 2:
        return counts
    if frame is None:
        frame = np.arange(speed.size)
    same = (file_id[1:] == file_id[:-1]) & (frame[1:] == frame[:-1] + 1)
    drop = (speed[1:] - speed[:-1]) < -DECEL_DROP
    was_moving = speed[:-1] > DECEL_PREV_SPEED
    live = alive[1:] == 1
    pick = np.flatnonzero(same & drop & was_moving & live)
    counts["frames"] = int(pick.size)
    chosen = keys[pick + 1]
    counts["none"] = int((chosen == 0).sum())
    pure = {
        "w": KEY_W,
        "a": KEY_A,
        "s": KEY_S,
        "d": KEY_D,
    }
    for name, bit in pure.items():
        counts[name] = int((chosen == bit).sum())
    named = (chosen == 0) | np.isin(chosen, list(pure.values()))
    counts["other"] = int((~named).sum())
    return counts


def contract_for(
    source: str,
    fwd: np.ndarray,
    keys: np.ndarray,
    alive: np.ndarray,
    clean: np.ndarray,
    file_id: np.ndarray,
    frame: np.ndarray | None = None,
) -> Contract:
    """Magnitude, symmetry, and post-release decay on independently logged keys."""
    if frame is None:
        frame = np.arange(fwd.size)
    is_clean = bool(clean.size and clean.min() == 1)
    if not is_clean:
        return Contract(source, False, 0, None, None, None, None, False)
    w_hold = (keys & KEY_W) != 0
    s_hold = (keys & KEY_S) != 0
    # A diagonal is not a pure forward hold.
    pure_w = w_hold & ((keys & (KEY_A | KEY_S | KEY_D)) == 0) & (alive == 1)
    pure_s = s_hold & ((keys & (KEY_W | KEY_A | KEY_D)) == 0) & (alive == 1)
    w_starts, w_ends = runs(pure_w, file_id, frame)
    long = (w_ends - w_starts) >= HOLD_MIN
    hold_mags = _hold_medians(fwd, w_starts[long], w_ends[long], HOLD_MIN)
    n_holds = int(hold_mags.size)
    if n_holds < MIN_HOLDS:
        return Contract(source, True, n_holds, None, None, None, None, False)
    midpoint = float(np.median(hold_mags))
    upper = hold_mags[hold_mags >= midpoint]
    unobstructed = float(np.median(upper))
    if unobstructed <= 0:
        return Contract(source, True, n_holds, None, None, None, None, False)
    magnitude = unobstructed
    s_starts, s_ends = runs(pure_s, file_id, frame)
    s_long = (s_ends - s_starts) >= HOLD_MIN
    s_mags = _hold_medians(-fwd, s_starts[s_long], s_ends[s_long], HOLD_MIN)
    s_upper = s_mags[s_mags >= np.median(s_mags)] if s_mags.size else s_mags
    s_mag = _median(s_upper)
    symmetry = None if s_mag is None else float(s_mag / magnitude)
    ratios = []
    for start, end in zip(w_starts[long], w_ends[long]):
        in_hold = float(np.median(fwd[end - DECAY_TAIL : end]))
        if in_hold < FREE_FRAC * unobstructed:
            continue
        tail = end + DECAY_TAIL
        if tail > fwd.size:
            continue
        if file_id[end] != file_id[tail - 1] or file_id[end - 1] != file_id[end]:
            continue
        if frame[tail - 1] != frame[end - 1] + DECAY_TAIL:
            continue
        if alive[end:tail].min() != 1:
            continue
        if np.any((keys[end:tail] & KEY_W) != 0):
            continue
        ratios.append(float(np.median(fwd[end:tail])) / in_hold)
    decay = _median(np.asarray(ratios, dtype=np.float64)) if ratios else None
    return Contract(source, True, n_holds, magnitude, symmetry, decay, unobstructed, True)


def _window_starts(n: int) -> np.ndarray:
    if n < WINDOW:
        return np.empty(0, dtype=np.int64)
    return np.arange(0, n - WINDOW + 1, STRIDE, dtype=np.int64)


def label_windows(
    fwd: np.ndarray,
    speed: np.ndarray,
    keys: np.ndarray,
    alive: np.ndarray,
    file_id: np.ndarray,
    unobstructed: float | None,
    allow_blocked: bool,
    frame: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """One row per window. Windows do not cross a recording."""
    pieces: list[dict[str, np.ndarray]] = []
    # file ids are sorted inside a source.
    if file_id.size == 0:
        return _empty_windows()
    if frame is None:
        frame = np.arange(file_id.size)
    boundary = np.r_[
        True,
        (file_id[1:] != file_id[:-1]) | (frame[1:] != frame[:-1] + 1),
        True,
    ]
    change = np.flatnonzero(boundary)
    for left, right in zip(change[:-1], change[1:]):
        starts = _window_starts(right - left)
        if starts.size == 0:
            continue
        view_fwd = fwd[left:right]
        view_keys = keys[left:right]
        view_alive = alive[left:right]
        view_speed = speed[left:right]
        blocked_run = _blocked_mask(view_fwd, view_keys, view_alive, unobstructed, allow_blocked)
        w = ((view_keys & KEY_W) != 0).astype(np.float64)
        null_frac = (_roll(view_alive == 0, starts) / WINDOW).astype(np.float32)
        speed_mean = (_roll(view_speed, starts) / WINDOW).astype(np.float32)
        w_count = _roll(w, starts)
        w_frames = w_count.astype(np.int16)
        w_shift = np.full(starts.shape, np.nan, dtype=np.float32)
        have = w_count > 0
        w_shift[have] = (_roll(view_fwd * w, starts)[have] / w_count[have]).astype(np.float32)
        blocked_frames = _roll(blocked_run, starts).astype(np.int16)
        label = _labels(null_frac, w_frames, w_shift, blocked_frames, unobstructed)
        pieces.append(
            {
                "file_id": np.full(starts.size, int(file_id[left]), dtype=np.int32),
                "start": starts.astype(np.int32),
                "w_shift": w_shift,
                "speed_mean": speed_mean,
                "null_frac": null_frac,
                "w_frames": w_frames,
                "blocked_frames": blocked_frames,
                "label": label,
            }
        )
    if not pieces:
        return _empty_windows()
    return {key: np.concatenate([piece[key] for piece in pieces]) for key in pieces[0]}


def _blocked_mask(
    fwd: np.ndarray,
    keys: np.ndarray,
    alive: np.ndarray,
    unobstructed: float | None,
    allow: bool,
) -> np.ndarray:
    out = np.zeros(fwd.shape, dtype=bool)
    if not allow or unobstructed is None:
        return out
    pure_w = ((keys & KEY_W) != 0) & ((keys & (KEY_A | KEY_S | KEY_D)) == 0) & (alive == 1)
    slow = pure_w & (fwd < BLOCKED_FRAC * unobstructed)
    # A single file, so the file id is constant and runs() will not split it.
    file_id = np.zeros(fwd.shape, dtype=np.int32)
    starts, ends = runs(slow, file_id)
    for start, end in zip(starts, ends):
        if end - start >= BLOCKED_MIN_FRAMES:
            out[start:end] = True
    return out


def _roll(values: np.ndarray, starts: np.ndarray) -> np.ndarray:
    cumulative = np.empty(values.shape[0] + 1, dtype=np.float64)
    cumulative[0] = 0.0
    np.cumsum(values, dtype=np.float64, out=cumulative[1:])
    return cumulative[starts + WINDOW] - cumulative[starts]


def _labels(
    null_frac: np.ndarray,
    w_frames: np.ndarray,
    w_shift: np.ndarray,
    blocked_frames: np.ndarray,
    unobstructed: float | None,
) -> np.ndarray:
    label = np.full(null_frac.shape, OTHER, dtype=np.uint8)
    if unobstructed is not None:
        free = (
            (w_frames >= W_MIN_FRAMES)
            & np.isfinite(w_shift)
            & (w_shift >= FREE_FRAC * unobstructed)
        )
        label[free] = FREE
    label[blocked_frames >= BLOCKED_MIN_FRAMES] = BLOCKED
    label[null_frac >= NULL_WINDOW] = NULL
    return label


def _empty_windows() -> dict[str, np.ndarray]:
    return {
        "file_id": np.empty(0, dtype=np.int32),
        "start": np.empty(0, dtype=np.int32),
        "w_shift": np.empty(0, dtype=np.float32),
        "speed_mean": np.empty(0, dtype=np.float32),
        "null_frac": np.empty(0, dtype=np.float32),
        "w_frames": np.empty(0, dtype=np.int16),
        "blocked_frames": np.empty(0, dtype=np.int16),
        "label": np.empty(0, dtype=np.uint8),
    }


def pool_reasons(reference: Contract, other: Contract) -> list[str]:
    """Why two scored contracts must not share a training mix."""
    reasons = []
    if reference.magnitude is None or other.magnitude is None:
        return ["unscored"]
    ratio = max(reference.magnitude, other.magnitude) / min(reference.magnitude, other.magnitude)
    if ratio > POOL_MAGNITUDE:
        reasons.append("magnitude")
    pair = (reference.symmetry, other.symmetry)
    if None not in pair:
        low = min(pair)
        high = max(pair)
        if low < SYMMETRY_LOW and high > SYMMETRY_HIGH:
            reasons.append("symmetry")
    pair = (reference.decay, other.decay)
    if None not in pair:
        if min(pair) < DECAY_DECEL and max(pair) > DECAY_ACCEL:
            reasons.append("decay")
    return reasons


def strategy_masks(windows: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Keep-sets on one window table. Thresholds are quantiles of that table."""
    label = windows["label"]
    n = label.size
    if n == 0:
        empty = np.empty(0, dtype=bool)
        return {name: empty for name in ("uncurated", "large_shift", "rare", "collision", "gate")}
    uncurated = np.ones(n, dtype=bool)
    measured = windows["w_frames"] >= 1
    shift = windows["w_shift"]
    if measured.any():
        cut = float(np.nanquantile(shift[measured], LARGE_SHIFT_QUANTILE))
        large = measured & (shift >= cut)
    else:
        large = np.zeros(n, dtype=bool)
    rare_cut = float(np.quantile(windows["speed_mean"], RARE_QUANTILE))
    rare = windows["speed_mean"] <= rare_cut
    collision = label == BLOCKED
    gate = label != NULL
    return {
        "uncurated": uncurated,
        "large_shift": large,
        "rare": rare,
        "collision": collision,
        "gate": gate,
    }


def bin_occupancy(w_shift: np.ndarray, kept: np.ndarray, edges: np.ndarray) -> int:
    """How many of the fixed free-motion bins the keep-set still touches."""
    values = w_shift[kept]
    values = values[np.isfinite(values)]
    if values.size == 0 or edges.size < 2:
        return 0
    # The rightmost edge is inclusive.
    placed = np.clip(np.searchsorted(edges, values, side="right") - 1, 0, edges.size - 2)
    return int(np.unique(placed).size)


def free_edges(w_shift: np.ndarray, label: np.ndarray) -> np.ndarray:
    values = w_shift[label == FREE]
    values = values[np.isfinite(values)]
    if values.size < N_BINS:
        return np.empty(0, dtype=np.float64)
    quantiles = np.linspace(0.0, 1.0, N_BINS + 1)
    edges = np.quantile(values, quantiles)
    edges[0] = -np.inf
    edges[-1] = np.inf
    return edges


def collision_weight(n_blocked: int, n_rest: int) -> int:
    """Integer repeat of each blocked window. 1 when the base rate already clears the target."""
    if n_blocked <= 0:
        return 1
    natural = n_blocked / (n_blocked + n_rest)
    if natural >= COLLISION_TARGET:
        return 1
    # w*B / (R + w*B) = target, so w = target/(1-target) * R/B.
    raw = (COLLISION_TARGET / (1.0 - COLLISION_TARGET)) * (n_rest / n_blocked)
    return int(max(1, min(COLLISION_MAX_REPEAT, round(raw))))


def is_test_file(file_id: int) -> bool:
    return int(file_id) % TEST_MOD == 0


def rate(numer: np.ndarray, denom: np.ndarray) -> float | None:
    total = float(denom.sum())
    if total <= 0:
        return None
    return float(numer.sum() / total)


def file_sums(file_id: np.ndarray, numer: np.ndarray, denom: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if file_id.size == 0:
        empty = np.empty(0, dtype=np.float64)
        return empty, empty
    order = np.argsort(file_id, kind="mergesort")
    fid = file_id[order]
    change = np.flatnonzero(np.r_[True, fid[1:] != fid[:-1]])
    return (
        np.add.reduceat(numer[order].astype(np.float64), change),
        np.add.reduceat(denom[order].astype(np.float64), change),
    )
