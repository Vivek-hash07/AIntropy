"""Read Pearce currvarsv2 metadata into one row per frame.

The zip is the metadata release of TeaPearce/CounterStrike_Deathmatch:
5.5 million scraped Dust II frames plus the expert captures. Each frame is
a dict. This module keeps the columns the gate needs and drops the weapon
tree. The cache is a numpy archive so the parse runs once.
"""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import numpy as np

from aintropy_curate.taxonomy import KEY_A, KEY_D, KEY_S, KEY_W, SOURCES

CACHE_VERSION = 1

_MOVEMENT = {"w": KEY_W, "a": KEY_A, "s": KEY_S, "d": KEY_D}


def source_of(name: str) -> str | None:
    """Map a zip member name onto a source. Expert is matched before scraped."""
    base = Path(name).name
    if not base.startswith("currvarsv2_") or not base.endswith(".npy"):
        return None
    if "expert" in base and "july2021" in base and "aim" not in base and "mirage" not in base and "inferno" not in base and "nuke" not in base:
        return "expert_dust2"
    if base.startswith("currvarsv2_dm_july2021_"):
        return "scraped_dust2"
    if "aim" in base:
        return "aim_expert"
    if "inferno" in base:
        return "inferno_expert"
    if "mirage" in base:
        return "mirage_expert"
    if "nuke" in base:
        return "nuke_expert"
    return None


def _key_bits(names: object) -> int:
    bits = 0
    if not isinstance(names, (list, tuple)):
        return 0
    for name in names:
        bits |= _MOVEMENT.get(name, 0)
    return bits


def _parse_key(key: str) -> tuple[int, int] | None:
    # file_num12_frame_3
    if not key.startswith("file_num"):
        return None
    cut = key.find("_frame_")
    if cut < 0:
        return None
    try:
        return int(key[8:cut]), int(key[cut + 7 :])
    except ValueError:
        return None


def frames_from_dict(blob: dict, source_id: int) -> dict[str, np.ndarray]:
    """One metadata dict, 100 recordings, into column arrays."""
    n = len(blob)
    file_id = np.empty(n, dtype=np.int32)
    frame = np.empty(n, dtype=np.int32)
    health = np.empty(n, dtype=np.int16)
    found = np.empty(n, dtype=np.uint8)
    obs_mode = np.empty(n, dtype=np.int16)
    clean = np.empty(n, dtype=np.uint8)
    keys = np.empty(n, dtype=np.uint8)
    rel = np.empty(n, dtype=np.float32)
    fwd = np.empty(n, dtype=np.float32)
    speed = np.empty(n, dtype=np.float32)
    pos_x = np.empty(n, dtype=np.float32)
    pos_y = np.empty(n, dtype=np.float32)
    kept = 0
    for raw_key, val in blob.items():
        parsed = _parse_key(raw_key)
        if parsed is None or not isinstance(val, (list, tuple)) or len(val) < 2:
            continue
        curr = val[0]
        infer = val[1]
        if not isinstance(curr, dict) or not isinstance(infer, (list, tuple)) or not infer:
            continue
        file_n, frame_n = parsed
        try:
            angle = float(curr["vel_theta_rel"])
            mag = float(curr["vel_mag"])
        except (KeyError, TypeError, ValueError):
            continue
        file_id[kept] = file_n
        frame[kept] = frame_n
        health[kept] = int(curr.get("gsi_health") or 0)
        found[kept] = 1 if curr.get("found_active") else 0
        obs_mode[kept] = int(curr.get("obs_mode") or 0)
        clean[kept] = 1 if "tp_wasd" in curr else 0
        key_names = infer[0] if infer else []
        keys[kept] = _key_bits(key_names)
        rel[kept] = np.float32(angle)
        fwd[kept] = np.float32(mag * np.cos(angle))
        speed[kept] = np.float32(mag)
        pos_x[kept] = np.float32(curr.get("localpos1") or 0.0)
        pos_y[kept] = np.float32(curr.get("localpos2") or 0.0)
        kept += 1
    return {
        "source": np.full(kept, source_id, dtype=np.uint8),
        "file_id": file_id[:kept],
        "frame": frame[:kept],
        "health": health[:kept],
        "found": found[:kept],
        "obs_mode": obs_mode[:kept],
        "clean": clean[:kept],
        "keys": keys[:kept],
        "rel": rel[:kept],
        "fwd": fwd[:kept],
        "speed": speed[:kept],
        "x": pos_x[:kept],
        "y": pos_y[:kept],
    }


def _concat(parts: list[dict[str, np.ndarray]]) -> dict[str, np.ndarray]:
    keys = parts[0].keys()
    return {key: np.concatenate([part[key] for part in parts]) for key in keys}


def _sort(columns: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    order = np.lexsort((columns["frame"], columns["file_id"], columns["source"]))
    return {key: value[order] for key, value in columns.items()}


def load_zip(path: Path, cache: Path | None = None) -> dict[str, np.ndarray]:
    """Load every currvarsv2 member. Writes a cache archive when asked."""
    if cache is not None and cache.exists():
        with np.load(cache) as saved:
            if int(saved["version"]) == CACHE_VERSION:
                return {key: saved[key] for key in saved.files if key != "version"}
    names = {name: index for index, name in enumerate(SOURCES)}
    parts: list[dict[str, np.ndarray]] = []
    with zipfile.ZipFile(path) as archive:
        members = [name for name in archive.namelist() if source_of(name) is not None]
        for index, name in enumerate(members, start=1):
            source = source_of(name)
            assert source is not None
            print(f"load {index}/{len(members)} {name}", file=sys.stderr)
            with archive.open(name) as handle:
                blob = np.load(io.BytesIO(handle.read()), allow_pickle=True).item()
            parts.append(frames_from_dict(blob, names[source]))
            del blob
    columns = _sort(_concat(parts))
    columns["source_names"] = np.array(SOURCES)
    if cache is not None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.savez(cache, version=np.int32(CACHE_VERSION), **columns)
    return columns
