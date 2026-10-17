"""Sample a handful of frames and a few seconds of audio, then summarize them.

The router never decodes a video end to end. It seeks to a fixed number of
timestamps, reads a tiny RGB frame at each one, and reads three short mono
audio windows. Everything after that is NumPy.
"""

from __future__ import annotations

import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np

FEATURE_VERSION = 3
FRAME_W = 96
FRAME_H = 54
N_FRAMES = 12
# Absolute luma step that counts as a shot cut. An adaptive threshold needs
# dozens of frame pairs; with a short sample it almost never fires.
CUT_MAE = 25.0
AUDIO_SR = 16000
AUDIO_SECONDS = 4.0
N_AUDIO_WINDOWS = 3

FEATURE_NAMES: tuple[str, ...] = (
    "log_duration",
    "has_audio",
    "luma_mean",
    "luma_std",
    "luma_temporal_std",
    "sat_mean",
    "green_ratio",
    "skin_mean",
    "skin_std",
    "skin_center_mean",
    "temporal_mae_mean",
    "temporal_mae_std",
    "temporal_mae_max",
    "cut_rate",
    "hist_intersect_mean",
    "colorfulness",
    "edge_mean",
    "border_center_edge_ratio",
    "center_motion_mae",
    "border_motion_mae",
    "motion_center_border_ratio",
    "global_shift_mean",
    "global_shift_std",
    "shift_confidence_mean",
    "flow_angle_concentration",
    "audio_rms_mean",
    "audio_rms_std",
    "audio_zcr_mean",
    "audio_centroid_mean",
    "audio_flatness_mean",
    "audio_silence_frac",
    "audio_mod_4hz",
    "audio_flux",
    *(
        f"grid_y{iy}_x{ix}_{channel}"
        for iy in range(3)
        for ix in range(4)
        for channel in ("r", "g", "b")
    ),
)

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


@dataclass(frozen=True)
class Probe:
    duration_s: float
    has_audio: bool


def ffmpeg_exe() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def probe_media(path: str, ffmpeg: str | None = None) -> Probe:
    exe = ffmpeg or ffmpeg_exe()
    proc = subprocess.run([exe, "-i", path], capture_output=True, timeout=30)
    text = proc.stderr.decode("utf-8", "replace")
    match = _DURATION_RE.search(text)
    if not match:
        raise RuntimeError(f"could not read duration from {path}")
    hours, minutes, seconds = match.groups()
    duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    return Probe(duration_s=duration, has_audio="Audio:" in text)


def _sample_times(duration: float, n: int, lo_frac: float = 0.08, hi_frac: float = 0.92) -> list[float]:
    if duration <= 0.2:
        return [0.0] * n
    lo = min(duration * lo_frac, max(0.0, duration - 0.25))
    hi = max(lo, min(duration * hi_frac, max(0.0, duration - 0.15)))
    if hi - lo < 1e-3:
        return [duration / 2.0] * n
    return [float(t) for t in np.linspace(lo, hi, n)]


def _read_frame(path: str, ts: float, ffmpeg: str) -> np.ndarray | None:
    cmd = [
        ffmpeg,
        "-ss",
        f"{ts:.3f}",
        "-i",
        path,
        "-frames:v",
        "1",
        "-an",
        "-vf",
        f"scale={FRAME_W}:{FRAME_H}:flags=fast_bilinear",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-v",
        "error",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=60)
    expected = FRAME_W * FRAME_H * 3
    if len(proc.stdout) < expected:
        return None
    return np.frombuffer(proc.stdout[:expected], dtype=np.uint8).reshape(FRAME_H, FRAME_W, 3).copy()


def _read_audio(path: str, ts: float, ffmpeg: str) -> np.ndarray | None:
    cmd = [
        ffmpeg,
        "-ss",
        f"{max(0.0, ts):.3f}",
        "-t",
        f"{AUDIO_SECONDS:.3f}",
        "-i",
        path,
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(AUDIO_SR),
        "-f",
        "f32le",
        "-v",
        "error",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=60)
    if len(proc.stdout) < AUDIO_SR:  # less than one second
        return None
    usable = len(proc.stdout) - (len(proc.stdout) % 4)
    return np.frombuffer(proc.stdout[:usable], dtype=np.float32).copy()


def _luma(frame: np.ndarray) -> np.ndarray:
    rgb = frame.astype(np.float32)
    return rgb[:, :, 0] * 0.299 + rgb[:, :, 1] * 0.587 + rgb[:, :, 2] * 0.114


def _skin_fraction(frame: np.ndarray, center: bool = False) -> float:
    view = frame
    if center:
        y0, y1 = FRAME_H // 4, 3 * FRAME_H // 4
        x0, x1 = FRAME_W // 4, 3 * FRAME_W // 4
        view = frame[y0:y1, x0:x1]
    r = view[:, :, 0].astype(np.int16)
    g = view[:, :, 1].astype(np.int16)
    b = view[:, :, 2].astype(np.int16)
    mask = (r > 95) & (g > 40) & (b > 20) & (r > g) & (r > b) & ((r - g) > 15)
    return float(mask.mean())


def _hist_intersection(a: np.ndarray, b: np.ndarray, bins: int = 16) -> float:
    ha, _ = np.histogram(a, bins=bins, range=(0.0, 255.0))
    hb, _ = np.histogram(b, bins=bins, range=(0.0, 255.0))
    ha = ha.astype(np.float64)
    hb = hb.astype(np.float64)
    ha /= ha.sum() + 1e-8
    hb /= hb.sum() + 1e-8
    return float(np.minimum(ha, hb).sum())


def _colorfulness(frame: np.ndarray) -> float:
    rgb = frame.astype(np.float32)
    rg = rgb[:, :, 0] - rgb[:, :, 1]
    yb = 0.5 * (rgb[:, :, 0] + rgb[:, :, 1]) - rgb[:, :, 2]
    return float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2))


def _grid_rgb(frame: np.ndarray, rows: int = 3, cols: int = 4) -> np.ndarray:
    """Mean RGB on a coarse grid, in row-major order. Values are in 0..1."""
    height, width, _ = frame.shape
    cells = []
    for iy in range(rows):
        for ix in range(cols):
            y0, y1 = iy * height // rows, (iy + 1) * height // rows
            x0, x1 = ix * width // cols, (ix + 1) * width // cols
            cells.append(frame[y0:y1, x0:x1].mean(axis=(0, 1)) / 255.0)
    return np.concatenate(cells)


def _edge_mean(luma: np.ndarray) -> float:
    dx = np.abs(np.diff(luma, axis=1)).mean()
    dy = np.abs(np.diff(luma, axis=0)).mean()
    return float(dx + dy)


def _border_center_edge(luma: np.ndarray) -> tuple[float, float]:
    margin_y = max(1, int(FRAME_H * 0.18))
    margin_x = max(1, int(FRAME_W * 0.18))
    center = luma[margin_y:-margin_y, margin_x:-margin_x]
    border = luma.copy()
    border[margin_y:-margin_y, margin_x:-margin_x] = np.nan
    return _edge_mean(center), float(np.nanmean(np.abs(np.diff(np.nan_to_num(border), axis=1))))


def _region_mae(diff: np.ndarray) -> tuple[float, float]:
    margin_y = max(1, int(FRAME_H * 0.18))
    margin_x = max(1, int(FRAME_W * 0.18))
    center = diff[margin_y:-margin_y, margin_x:-margin_x].mean()
    mask = np.ones(diff.shape, dtype=bool)
    mask[margin_y:-margin_y, margin_x:-margin_x] = False
    border = diff[mask].mean()
    return float(center), float(border)


def _phase_shift(a: np.ndarray, b: np.ndarray) -> tuple[float, float, float]:
    aa = a - a.mean()
    bb = b - b.mean()
    fa = np.fft.rfft2(aa)
    fb = np.fft.rfft2(bb)
    cross = fa * np.conj(fb)
    cross /= np.maximum(np.abs(cross), 1e-8)
    corr = np.fft.irfft2(cross, s=a.shape)
    peak = np.unravel_index(int(np.argmax(corr)), corr.shape)
    dy = int(peak[0])
    dx = int(peak[1])
    if dy > a.shape[0] // 2:
        dy -= a.shape[0]
    if dx > a.shape[1] // 2:
        dx -= a.shape[1]
    confidence = float(corr[peak] / a.size)
    return float(dx), float(dy), confidence


def _audio_summary(samples: np.ndarray) -> dict[str, float]:
    empty = {
        "audio_rms_mean": 0.0,
        "audio_rms_std": 0.0,
        "audio_zcr_mean": 0.0,
        "audio_centroid_mean": 0.0,
        "audio_flatness_mean": 0.0,
        "audio_silence_frac": 1.0,
        "audio_mod_4hz": 0.0,
        "audio_flux": 0.0,
    }
    if samples.size < AUDIO_SR // 2:
        return empty
    samples = np.nan_to_num(samples).astype(np.float32)
    win = int(0.025 * AUDIO_SR)
    hop = int(0.010 * AUDIO_SR)
    window = np.hanning(win).astype(np.float32)
    rms_frames: list[float] = []
    zcr_frames: list[float] = []
    centroid_frames: list[float] = []
    flat_frames: list[float] = []
    freqs = np.fft.rfftfreq(win, 1.0 / AUDIO_SR)
    for start in range(0, samples.size - win, hop):
        frame = samples[start : start + win]
        rms_frames.append(float(np.sqrt(np.mean(frame * frame) + 1e-12)))
        signs = np.sign(frame)
        signs[signs == 0] = 1
        zcr_frames.append(float(np.mean(np.abs(np.diff(signs))) / 2.0))
        spec = np.abs(np.fft.rfft(frame * window))
        power = spec / (spec.sum() + 1e-8)
        centroid_frames.append(float((freqs * power).sum()))
        geo = float(np.exp(np.mean(np.log(spec + 1e-8))))
        flat_frames.append(geo / (float(spec.mean()) + 1e-8))
    env = np.asarray(rms_frames, dtype=np.float64)
    centered = env - env.mean()
    spectrum = np.abs(np.fft.rfft(centered))
    env_freqs = np.fft.rfftfreq(env.size, hop / AUDIO_SR)
    band = (env_freqs >= 3.0) & (env_freqs <= 6.0)
    modulation = float(spectrum[band].sum() / (spectrum.sum() + 1e-8))
    flux = float(np.mean(np.abs(np.diff(env)))) if env.size > 1 else 0.0
    return {
        "audio_rms_mean": float(env.mean()),
        "audio_rms_std": float(env.std()),
        "audio_zcr_mean": float(np.mean(zcr_frames)),
        "audio_centroid_mean": float(np.mean(centroid_frames)),
        "audio_flatness_mean": float(np.mean(flat_frames)),
        "audio_silence_frac": float(np.mean(env < 0.02)),
        "audio_mod_4hz": modulation,
        "audio_flux": flux,
    }


def _mean_audio(summaries: list[dict[str, float]]) -> dict[str, float]:
    keys = list(summaries[0])
    return {key: float(np.mean([item[key] for item in summaries])) for key in keys}


def extract_features(path: str, ffmpeg: str | None = None) -> dict[str, float]:
    exe = ffmpeg or ffmpeg_exe()
    info = probe_media(path, exe)
    times = _sample_times(info.duration_s, N_FRAMES)
    audio_times = _sample_times(info.duration_s, N_AUDIO_WINDOWS, 0.12, 0.88) if info.has_audio else []
    with ThreadPoolExecutor(max_workers=N_FRAMES + N_AUDIO_WINDOWS) as pool:
        frame_jobs = [pool.submit(_read_frame, path, ts, exe) for ts in times]
        audio_jobs = [pool.submit(_read_audio, path, ts, exe) for ts in audio_times]
        frames = [job.result() for job in frame_jobs]
        audio_windows = [job.result() for job in audio_jobs]
    frames = [frame for frame in frames if frame is not None]
    if len(frames) < 2:
        raise RuntimeError(f"could not decode two frames from {path}")

    lumas = [_luma(frame) for frame in frames]
    sats = []
    greens = []
    skins = []
    skins_center = []
    edges = []
    colors = []
    grids = []
    border_edges = []
    center_edges = []
    for frame, luma in zip(frames, lumas):
        rgb = frame.astype(np.float32)
        max_c = rgb.max(axis=2)
        min_c = rgb.min(axis=2)
        sats.append(float(((max_c - min_c) / (max_c + 1e-6)).mean()))
        total = float(rgb.sum()) + 1e-6
        greens.append(float(rgb[:, :, 1].sum() / total))
        skins.append(_skin_fraction(frame))
        skins_center.append(_skin_fraction(frame, center=True))
        edges.append(_edge_mean(luma))
        colors.append(_colorfulness(frame))
        grids.append(_grid_rgb(frame))
        center_edge, border_edge = _border_center_edge(luma)
        center_edges.append(center_edge)
        border_edges.append(border_edge)

    maes = []
    intersections = []
    center_maes = []
    border_maes = []
    shifts = []
    confidences = []
    angles = []
    mags = []
    for prev, nxt in zip(lumas, lumas[1:]):
        diff = np.abs(prev - nxt)
        maes.append(float(diff.mean()))
        intersections.append(_hist_intersection(prev, nxt))
        center_mae, border_mae = _region_mae(diff)
        center_maes.append(center_mae)
        border_maes.append(border_mae)
        dx, dy, confidence = _phase_shift(prev, nxt)
        mag = float(np.hypot(dx, dy))
        shifts.append(mag)
        confidences.append(confidence)
        angles.append(float(np.arctan2(dy, dx)))
        mags.append(mag)

    mae_arr = np.asarray(maes, dtype=np.float64)
    weights = np.asarray(mags, dtype=np.float64) + 1e-6
    angle_arr = np.asarray(angles, dtype=np.float64)
    concentration = float(
        np.hypot(np.sum(np.cos(angle_arr) * weights), np.sum(np.sin(angle_arr) * weights))
        / np.sum(weights)
    )
    center_motion = float(np.mean(center_maes))
    border_motion = float(np.mean(border_maes))
    center_edge = float(np.mean(center_edges))
    border_edge = float(np.mean(border_edges))

    feats: dict[str, float] = {
        "log_duration": float(np.log1p(info.duration_s)),
        "has_audio": 1.0 if info.has_audio else 0.0,
        "luma_mean": float(np.mean([luma.mean() for luma in lumas])),
        "luma_std": float(np.mean([luma.std() for luma in lumas])),
        "luma_temporal_std": float(np.std([luma.mean() for luma in lumas])),
        "sat_mean": float(np.mean(sats)),
        "green_ratio": float(np.mean(greens)),
        "skin_mean": float(np.mean(skins)),
        "skin_std": float(np.std(skins)),
        "skin_center_mean": float(np.mean(skins_center)),
        "temporal_mae_mean": float(mae_arr.mean()),
        "temporal_mae_std": float(mae_arr.std()),
        "temporal_mae_max": float(mae_arr.max()),
        "cut_rate": float(np.mean(mae_arr > CUT_MAE)),
        "hist_intersect_mean": float(np.mean(intersections)),
        "colorfulness": float(np.mean(colors)),
        "edge_mean": float(np.mean(edges)),
        "border_center_edge_ratio": float(border_edge / (center_edge + 1e-6)),
        "center_motion_mae": center_motion,
        "border_motion_mae": border_motion,
        "motion_center_border_ratio": float(center_motion / (border_motion + 1e-6)),
        "global_shift_mean": float(np.mean(shifts)),
        "global_shift_std": float(np.std(shifts)),
        "shift_confidence_mean": float(np.mean(confidences)),
        "flow_angle_concentration": concentration,
    }
    audio_summaries = [_audio_summary(samples) for samples in audio_windows if samples is not None]
    feats.update(_mean_audio(audio_summaries) if audio_summaries else _audio_summary(np.zeros(0)))
    grid_mean = np.mean(np.vstack(grids), axis=0)
    grid_names = [name for name in FEATURE_NAMES if name.startswith("grid_")]
    for name, value in zip(grid_names, grid_mean):
        feats[name] = float(value)

    for name in FEATURE_NAMES:
        value = float(feats[name])
        if not np.isfinite(value):
            value = 0.0
        feats[name] = value
    return feats


def vectorize(feats: dict[str, float]) -> np.ndarray:
    return np.asarray([feats[name] for name in FEATURE_NAMES], dtype=np.float64)
