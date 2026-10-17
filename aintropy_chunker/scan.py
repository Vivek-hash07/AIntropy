"""One forward decode. Frame count is duration times a fixed rate."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass

import numpy as np

FRAME_W = 48
FRAME_H = 27
AUDIO_SR = 8000

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


@dataclass
class Sample:
    duration_s: float
    times: np.ndarray
    gray: np.ndarray
    rms: np.ndarray | None
    decode_s: float


def ffmpeg_exe() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def probe_duration(path: str, ffmpeg: str | None = None) -> float:
    exe = ffmpeg or ffmpeg_exe()
    proc = subprocess.run([exe, "-hide_banner", "-i", path], capture_output=True, timeout=30)
    text = proc.stderr.decode("utf-8", "replace")
    match = _DURATION_RE.search(text)
    if not match:
        raise RuntimeError(f"could not read duration from {path}")
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _rms_frames(audio: np.ndarray, n: int, fps: float) -> np.ndarray:
    frame = max(1, int(AUDIO_SR / fps))
    need = n * frame
    if len(audio) < need:
        audio = np.pad(audio, (0, need - len(audio)))
    clips = audio[:need].reshape(n, frame)
    return np.sqrt(np.mean(clips * clips, axis=1)).astype(np.float64)


def sample_video(
    path: str,
    fps: float,
    need_audio: bool,
    ffmpeg: str | None = None,
    duration_s: float | None = None,
) -> Sample:
    import time

    exe = ffmpeg or ffmpeg_exe()
    duration = duration_s if duration_s is not None else probe_duration(path, exe)
    timeout = max(180.0, duration)
    started = time.perf_counter()
    video = subprocess.run(
        [
            exe,
            "-v",
            "error",
            "-i",
            path,
            "-an",
            "-vf",
            f"fps={fps},scale={FRAME_W}:{FRAME_H}:flags=fast_bilinear",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "pipe:1",
        ],
        capture_output=True,
        timeout=timeout,
    )
    if video.returncode != 0:
        err = video.stderr.decode("utf-8", "replace")[-400:]
        raise RuntimeError(f"video sample failed for {path}: {err}")
    frame_bytes = FRAME_W * FRAME_H
    raw = video.stdout[: len(video.stdout) - (len(video.stdout) % frame_bytes)]
    if not raw:
        gray = np.zeros((0, FRAME_H, FRAME_W), dtype=np.uint8)
    else:
        gray = np.frombuffer(raw, dtype=np.uint8).reshape(-1, FRAME_H, FRAME_W).copy()
    n = len(gray)
    times = (np.arange(n, dtype=np.float64) + 0.5) / fps
    rms = None
    if need_audio:
        audio_proc = subprocess.run(
            [
                exe,
                "-v",
                "error",
                "-i",
                path,
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(AUDIO_SR),
                "-f",
                "f32le",
                "pipe:1",
            ],
            capture_output=True,
            timeout=timeout,
        )
        if audio_proc.returncode == 0 and audio_proc.stdout:
            usable = len(audio_proc.stdout) - (len(audio_proc.stdout) % 4)
            if usable >= 4 and n > 0:
                audio = np.frombuffer(audio_proc.stdout[:usable], dtype=np.float32).copy()
                rms = _rms_frames(audio, n, fps)
    elapsed = time.perf_counter() - started
    return Sample(duration_s=duration, times=times, gray=gray, rms=rms, decode_s=elapsed)
