"""Score the gate on the Pearce deathmatch metadata.

Scraped Dust II is the corpus DIAMOND trained on. Expert Dust II logged the
keys. The two are not one action distribution, and the keep rules are
compared on the sources whose keys are real.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import numpy as np

from aintropy_curate.load import load_zip
from aintropy_curate.measure import (
    BLOCKED,
    FREE,
    NULL,
    Contract,
    agreement,
    bin_occupancy,
    collision_weight,
    contract_for,
    decel_key_counts,
    file_sums,
    free_edges,
    is_test_file,
    key_orient,
    label_windows,
    orient_bucket,
    pool_reasons,
    rate,
    strategy_masks,
)
from aintropy_curate.pipeline import explain
from aintropy_curate.taxonomy import (
    FPS,
    KEY_A,
    KEY_D,
    KEY_S,
    KEY_W,
    MIN_HOLDS,
    MOVE_SPEED,
    N_BOOT,
    REFERENCE_SOURCE,
    SEED,
    SOURCES,
    WINDOW,
)

DATASET = Path("data/csgo-deathmatch/dataset_metadata.zip")
CACHE = Path("data/csgo-deathmatch/frames.npz")

_LABELS = {NULL: "null", BLOCKED: "blocked", FREE: "free"}


def run_benchmark(data: Path, out_dir: Path) -> dict[str, object]:
    started = time.perf_counter()
    columns = load_zip(data, CACHE)
    loaded = time.perf_counter()
    report = _report(columns)
    report["seconds"] = {
        "load": round(loaded - started, 3),
        "measure": round(time.perf_counter() - loaded, 3),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    shard_path = out_dir / "curate_shard.jsonl"
    _write_shard(shard_path, report.pop("_shard_rows"))
    digest = hashlib.sha256(shard_path.read_bytes()).hexdigest()
    report["shard"]["sha256"] = digest
    report["shard"]["path"] = str(shard_path)
    path = out_dir / "curate_benchmark.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def _report(columns: dict[str, np.ndarray]) -> dict[str, object]:
    alive = (columns["health"] > 0) & (columns["found"] == 1)
    names = list(SOURCES)
    per_source: dict[str, dict[str, object]] = {}
    contracts: dict[str, Contract] = {}
    window_parts: list[tuple[str, dict[str, np.ndarray]]] = []
    for source_id, name in enumerate(names):
        mask = columns["source"] == source_id
        if not mask.any():
            continue
        part = {key: value[mask] for key, value in columns.items() if key != "source_names"}
        stats, contract, windows = _one_source(name, part, alive[mask])
        per_source[name] = stats
        contracts[name] = contract
        window_parts.append((name, windows))
    reference = contracts.get(REFERENCE_SOURCE)
    eligible, refused = _pool(reference, contracts)
    kept_parts = [(name, windows) for name, windows in window_parts if name in eligible]
    strategies, edges = _strategies(kept_parts)
    shard_rows, shard_meta = _shard(kept_parts)
    random_leak = _random_split_leak(kept_parts)
    return {
        "task": "control-contract gate",
        "dataset": "TeaPearce/CounterStrike_Deathmatch metadata",
        "fps": FPS,
        "pipeline": explain(),
        "sources": per_source,
        "pool": {
            "reference": REFERENCE_SOURCE,
            "eligible": sorted(eligible),
            "refused": refused,
        },
        "strategies": strategies,
        "free_bins": int(edges.size - 1) if edges.size else 0,
        "shard": shard_meta,
        "window_split_file_leak": random_leak,
        "_shard_rows": shard_rows,
    }


def _one_source(
    name: str,
    part: dict[str, np.ndarray],
    alive: np.ndarray,
) -> tuple[dict[str, object], Contract, dict[str, np.ndarray]]:
    file_id = part["file_id"]
    keys = part["keys"]
    speed = part["speed"]
    bucket = orient_bucket(part["rel"])
    labeled = key_orient(keys)
    hits, base = agreement(speed, bucket, labeled)
    contract = contract_for(name, part["fwd"], keys, alive, part["clean"], file_id, part["frame"])
    windows = label_windows(
        part["fwd"],
        speed,
        keys,
        alive.astype(np.uint8),
        file_id,
        contract.unobstructed,
        contract.scored,
        part["frame"],
    )
    n = int(alive.size)
    files = int(np.unique(file_id).size)
    null = alive == 0
    stats = {
        "frames": n,
        "files": files,
        "hours": round(n / FPS / 3600.0, 3),
        "clean_fraction": _fraction(part["clean"] == 1),
        "null_fraction": _ci(file_id, null.astype(np.float64), np.ones(n)),
        "playing_fraction": _fraction(part["obs_mode"] == 0),
        "spectating_fraction": _fraction(part["obs_mode"] == 4),
        "agreement": _agreement_ci(file_id, speed, bucket, labeled, hits, base),
        "decel_keys": decel_key_counts(speed, keys, alive.astype(np.uint8), file_id, part["frame"]),
        "forward_response": _forward_response(keys, speed, part["fwd"], alive, file_id),
        "contract": _contract_dict(contract),
        "windows": _window_counts(windows),
    }
    return stats, contract, windows


def _contract_dict(contract: Contract) -> dict[str, object]:
    return {
        "clean": contract.clean,
        "scored": contract.scored,
        "holds": contract.holds,
        "magnitude": _round(contract.magnitude),
        "symmetry": _round(contract.symmetry),
        "decay": _round(contract.decay),
        "unobstructed": _round(contract.unobstructed),
    }


def _window_counts(windows: dict[str, np.ndarray]) -> dict[str, int]:
    label = windows["label"]
    return {
        "windows": int(label.size),
        "null": int((label == NULL).sum()),
        "blocked": int((label == BLOCKED).sum()),
        "free": int((label == FREE).sum()),
        "other": int((label == 3).sum()),
    }


def _pool(
    reference: Contract | None,
    contracts: dict[str, Contract],
) -> tuple[set[str], list[dict[str, object]]]:
    refused: list[dict[str, object]] = []
    if reference is None or not reference.scored:
        for name, contract in contracts.items():
            refused.append({"source": name, "reasons": ["no reference contract"]})
        return set(), refused
    eligible = {REFERENCE_SOURCE}
    for name, contract in contracts.items():
        if name == REFERENCE_SOURCE:
            continue
        if not contract.scored:
            if not contract.clean:
                reason = "inferred actions"
            elif contract.holds < MIN_HOLDS:
                reason = "too few holds"
            else:
                reason = "no motion in the log"
            refused.append({"source": name, "reasons": [reason]})
            continue
        reasons = pool_reasons(reference, contract)
        if reasons:
            refused.append(
                {
                    "source": name,
                    "reasons": reasons,
                    "magnitude": _round(contract.magnitude),
                    "symmetry": _round(contract.symmetry),
                    "decay": _round(contract.decay),
                }
            )
            continue
        eligible.add(name)
    return eligible, refused


def _strategies(
    parts: list[tuple[str, dict[str, np.ndarray]]],
) -> tuple[dict[str, object], np.ndarray]:
    merged = _merge(parts)
    if merged["label"].size == 0:
        return {}, np.empty(0)
    edges = free_edges(merged["w_shift"], merged["label"])
    masks = strategy_masks(merged)
    out: dict[str, object] = {}
    for name, kept in masks.items():
        out[name] = _strategy_row(merged, kept, edges)
    return out, edges


def _strategy_row(
    windows: dict[str, np.ndarray],
    kept: np.ndarray,
    edges: np.ndarray,
) -> dict[str, object]:
    label = windows["label"]
    file_key = windows["file_key"]
    null = label == NULL
    blocked = label == BLOCKED
    free = label == FREE
    kept_f = kept.astype(np.float64)
    return {
        "kept": int(kept.sum()),
        "null_share": _ci(file_key, kept_f * null, kept_f),
        "blocked_recall": _ci(file_key, kept_f * blocked, blocked.astype(np.float64)),
        "free_recall": _ci(file_key, kept_f * free, free.astype(np.float64)),
        "bins_occupied": bin_occupancy(windows["w_shift"], kept & free, edges),
        "bins": int(edges.size - 1) if edges.size else 0,
        "null_kept": int((kept & null).sum()),
        "blocked_kept": int((kept & blocked).sum()),
        "free_kept": int((kept & free).sum()),
    }


def _shard(
    parts: list[tuple[str, dict[str, np.ndarray]]],
) -> tuple[list[dict[str, object]], dict[str, object]]:
    rows: list[dict[str, object]] = []
    n_blocked = 0
    n_rest = 0
    for _name, windows in parts:
        train = np.array([not is_test_file(int(file_id)) for file_id in windows["file_id"]])
        gate = windows["label"] != NULL
        keep = train & gate
        n_blocked += int(((windows["label"] == BLOCKED) & keep).sum())
        n_rest += int(((windows["label"] != BLOCKED) & keep).sum())
    weight = collision_weight(n_blocked, n_rest)
    for name, windows in parts:
        for i in range(windows["label"].size):
            file_id = int(windows["file_id"][i])
            if is_test_file(file_id) or int(windows["label"][i]) == NULL:
                continue
            label = int(windows["label"][i])
            shift = windows["w_shift"][i]
            rows.append(
                {
                    "source": name,
                    "file": file_id,
                    "start": int(windows["start"][i]),
                    "end": int(windows["start"][i]) + WINDOW,
                    "label": _LABELS.get(label, "other"),
                    "w_shift_mean": None if shift != shift else round(float(shift), 4),
                    "weight": weight if label == BLOCKED else 1,
                    "split": "train",
                }
            )
    test_files = {
        (name, int(file_id))
        for name, windows in parts
        for file_id in windows["file_id"]
        if is_test_file(int(file_id))
    }
    train_files = {(row["source"], row["file"]) for row in rows}
    meta = {
        "rows": len(rows),
        "effective": int(sum(int(row["weight"]) for row in rows)),
        "blocked_weight": weight,
        "train_files": len(train_files),
        "test_files": len(test_files),
        "file_overlap": len(train_files & test_files),
    }
    return rows, meta


def _random_split_leak(parts: list[tuple[str, dict[str, np.ndarray]]]) -> float | None:
    """Share of randomly held-out windows whose recording also appears in train."""
    merged = _merge(parts)
    n = merged["label"].size
    if n == 0:
        return None
    rng = np.random.default_rng(SEED)
    test = rng.random(n) < 0.2
    if not test.any() or test.all():
        return None
    train_files = set(merged["file_key"][~test].tolist())
    leaked = sum(1 for key in merged["file_key"][test] if key in train_files)
    return round(leaked / int(test.sum()), 4)


def _merge(parts: list[tuple[str, dict[str, np.ndarray]]]) -> dict[str, np.ndarray]:
    if not parts:
        return {
            "label": np.empty(0, dtype=np.uint8),
            "w_shift": np.empty(0, dtype=np.float32),
            "w_frames": np.empty(0, dtype=np.int16),
            "speed_mean": np.empty(0, dtype=np.float32),
            "file_key": np.empty(0, dtype=np.int64),
            "file_id": np.empty(0, dtype=np.int32),
        }
    labels = []
    shifts = []
    frames = []
    speeds = []
    keys = []
    file_ids = []
    for name, windows in parts:
        source_id = SOURCES.index(name)
        labels.append(windows["label"])
        shifts.append(windows["w_shift"])
        frames.append(windows["w_frames"])
        speeds.append(windows["speed_mean"])
        file_ids.append(windows["file_id"])
        keys.append(source_id * 100_000 + windows["file_id"].astype(np.int64))
    return {
        "label": np.concatenate(labels),
        "w_shift": np.concatenate(shifts),
        "w_frames": np.concatenate(frames),
        "speed_mean": np.concatenate(speeds),
        "file_id": np.concatenate(file_ids),
        "file_key": np.concatenate(keys),
    }


def _ci(file_id: np.ndarray, numer: np.ndarray, denom: np.ndarray) -> dict[str, float | int | None]:
    point = rate(numer, denom)
    nums, dens = file_sums(file_id, numer, denom)
    if nums.size == 0 or point is None:
        return {"value": point, "low": None, "high": None, "files": int(nums.size)}
    rng = np.random.default_rng(SEED)
    draw = rng.integers(0, nums.size, size=(N_BOOT, nums.size))
    n = nums[draw].sum(axis=1)
    d = dens[draw].sum(axis=1)
    sample = np.divide(n, d, out=np.zeros_like(n), where=d > 0)
    low, high = np.quantile(sample, [0.025, 0.975])
    return {
        "value": round(point, 4),
        "low": round(float(low), 4),
        "high": round(float(high), 4),
        "files": int(nums.size),
    }


def _agreement_ci(
    file_id: np.ndarray,
    speed: np.ndarray,
    bucket: np.ndarray,
    labeled: np.ndarray,
    hits: int,
    base: int,
) -> dict[str, object]:
    usable = (speed > MOVE_SPEED) & (labeled >= 0)
    matched = usable & (labeled == bucket)
    interval = _ci(file_id, matched.astype(np.float64), usable.astype(np.float64))
    return {"hits": hits, "frames": base, "rate": interval}


def _forward_response(
    keys: np.ndarray,
    speed: np.ndarray,
    fwd: np.ndarray,
    alive: np.ndarray,
    file_id: np.ndarray,
) -> dict[str, object]:
    pure = ((keys & KEY_W) != 0) & ((keys & (KEY_A | KEY_S | KEY_D)) == 0) & (alive == 1)
    n = int(pure.sum())
    if n == 0:
        return {"frames": 0, "stopped_fraction": None, "fwd_p50": None, "fwd_p90": None}
    values = fwd[pure]
    stopped = _ci(file_id[pure], (speed[pure] == 0).astype(np.float64), np.ones(n))
    return {
        "frames": n,
        "stopped_fraction": stopped,
        "fwd_p50": round(float(np.median(values)), 4),
        "fwd_p90": round(float(np.quantile(values, 0.9)), 4),
    }


def _fraction(mask: np.ndarray) -> float | None:
    if mask.size == 0:
        return None
    return round(float(mask.mean()), 4)


def _round(value: float | None) -> float | None:
    if value is None:
        return None
    return round(float(value), 4)


def _write_shard(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
