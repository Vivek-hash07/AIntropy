"""Download the room-camera PNGs and the wearable traces."""

from __future__ import annotations

import urllib.request
import zipfile
from pathlib import Path

from fall_retrieve.taxonomy import BASE, SEQUENCES

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw"


def _download(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".partial")
    urllib.request.urlretrieve(url, tmp)
    tmp.replace(dest)


def ensure_tables() -> tuple[Path, Path]:
    RAW.mkdir(parents=True, exist_ok=True)
    falls = RAW / "urfall-cam0-falls.csv"
    adls = RAW / "urfall-cam0-adls.csv"
    _download(f"{BASE}/urfall-cam0-falls.csv", falls)
    _download(f"{BASE}/urfall-cam0-adls.csv", adls)
    return falls, adls


def ensure_sequence(sequence: str) -> tuple[Path, Path]:
    """RGB zip and accelerometer CSV for one cam0 sequence."""
    RAW.mkdir(parents=True, exist_ok=True)
    rgb = RAW / f"{sequence}-cam0-rgb.zip"
    acc = RAW / f"{sequence}-acc.csv"
    _download(f"{BASE}/{sequence}-cam0-rgb.zip", rgb)
    _download(f"{BASE}/{sequence}-acc.csv", acc)
    return rgb, acc


def png_names(archive: Path) -> list[str]:
    with zipfile.ZipFile(archive) as handle:
        names = [
            name
            for name in handle.namelist()
            if name.lower().endswith(".png") and not name.endswith("/")
        ]
    return sorted(names)


def frame_number(name: str) -> int:
    stem = Path(name).stem
    return int(stem.rsplit("-", 1)[-1])


def extract_png(archive: Path, name: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as handle:
        dest.write_bytes(handle.read(name))


def ensure_sequences(sequences: tuple[str, ...] = SEQUENCES) -> None:
    ensure_tables()
    for sequence in sequences:
        ensure_sequence(sequence)
