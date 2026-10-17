"""Read container metadata. The decision never decodes a frame."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_BITRATE_RE = re.compile(r"bitrate:\s*(\d+(?:\.\d+)?)\s*kb/s")
_VIDEO_RE = re.compile(
    r"Video:\s*(\w+)\s*(?:\(([^)]*)\))?.*?,\s*([0-9a-zA-Z]+).*?,\s*(\d+)x(\d+).*?,\s*"
    r"(\d+(?:\.\d+)?)\s*kb/s,\s*(\d+(?:\.\d+)?)\s*fps"
)
_AUDIO_RE = re.compile(
    r"Audio:\s*(\w+).*?,\s*(\d+)\s*Hz,.*?,\s*(\d+(?:\.\d+)?)\s*kb/s"
)


def ffmpeg_exe() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def parse_probe(text: str, path: str, nbytes: int) -> dict[str, object]:
    duration_m = _DURATION_RE.search(text)
    video_m = _VIDEO_RE.search(text)
    if not duration_m or not video_m:
        raise RuntimeError(f"could not read video metadata from {path}")
    hours, minutes, seconds = duration_m.groups()
    duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    codec, profile, pix_fmt, width, height, video_kbps, fps = video_m.groups()
    bitrate_m = _BITRATE_RE.search(text)
    audio_m = _AUDIO_RE.search(text)
    return {
        "video_id": Path(path).stem,
        "path": path,
        "bytes": nbytes,
        "duration_s": duration,
        "container_kbps": float(bitrate_m.group(1)) if bitrate_m else None,
        "codec": codec,
        "profile": profile,
        "pix_fmt": pix_fmt,
        "width": int(width),
        "height": int(height),
        "video_kbps": float(video_kbps),
        "fps": float(fps),
        "audio_codec": audio_m.group(1) if audio_m else None,
        "audio_kbps": float(audio_m.group(3)) if audio_m else 0.0,
    }


def probe_file(path: str | Path, ffmpeg: str | None = None) -> dict[str, object]:
    src = Path(path)
    exe = ffmpeg or ffmpeg_exe()
    proc = subprocess.run([exe, "-hide_banner", "-i", str(src)], capture_output=True, timeout=30)
    text = proc.stderr.decode("utf-8", "replace")
    return parse_probe(text, str(src), src.stat().st_size)
