"""Metadata in, a keep / remux / re-encode decision out. No pixels are read."""

from __future__ import annotations

import math
from typing import Any

from aintropy_compress.taxonomy import (
    CPU_USD_PER_HOUR,
    EGRESS_USD_PER_GB,
    FPS_MAX_FRAMES,
    FPS_MIN_FRAMES,
    FRAME_FACTOR,
    FRAME_MAX_PIXELS,
    FRAME_MIN_PIXELS,
    GPU_USD_PER_HOUR,
    LINK_BYTES_PER_S,
    MONTHS,
    PIXEL_FACTOR,
    PROXY_BPP,
    READS,
    REALTIME_360,
    REALTIME_720,
    REMUX_BYTES_PER_S,
    SAMPLE_FPS,
    SELECTED_PIX_FMT,
    SELECTED_PRESET,
    STORAGE_USD_PER_GB_MONTH,
    TOTAL_PIXEL_BUDGET,
)

# Size and speed relative to the H.264 CRF 23 grid proxy. Scales are the
# worse of the 20 s clips (larger file, slower encode), so a rival that
# still loses is not winning on a friendly clip.
CANDIDATES: tuple[dict[str, Any], ...] = (
    {
        "id": "h264_yuv420p_crf23",
        "codec": "libx264",
        "crf": 23,
        "bpp_scale": 1.0,
        "time_scale": 1.0,
    },
    {
        "id": "h264_yuv420p_crf28",
        "codec": "libx264",
        "crf": 28,
        "bpp_scale": 0.60,
        "time_scale": 1.0,
    },
    {
        "id": "hevc_yuv420p_crf28",
        "codec": "libx265",
        "crf": 28,
        "bpp_scale": 0.58,
        "time_scale": 3.7,
    },
    {
        "id": "av1_yuv420p_crf32_preset8",
        "codec": "libsvtav1",
        "crf": 32,
        "preset": "8",
        "bpp_scale": 0.34,
        "time_scale": 3.7,
    },
)

_BY_ID = {cand["id"]: cand for cand in CANDIDATES}


def sampled_frames(duration_s: float, video_fps: float) -> int:
    """Frame count Qwen3-VL keeps. Mirrors smart_nframes in qwen-vl-utils."""
    if duration_s <= 0 or video_fps <= 0:
        return 0
    total = max(1, int(round(duration_s * video_fps)))
    target = duration_s * SAMPLE_FPS
    if target > total:
        target = float(total)
    max_frames = min(FPS_MAX_FRAMES, total)
    max_frames = max_frames - (max_frames % FRAME_FACTOR)
    if max_frames < FPS_MIN_FRAMES:
        return 0
    nframes = min(max(target, FPS_MIN_FRAMES), max_frames)
    nframes = math.floor(nframes / FRAME_FACTOR) * FRAME_FACTOR
    if nframes < FPS_MIN_FRAMES:
        return 0
    return int(nframes)


def frame_pixel_cap(nframes: int) -> float:
    """Per-frame pixel cap after the total-budget squeeze."""
    if nframes <= 0:
        return float(FRAME_MAX_PIXELS)
    squeezed = TOTAL_PIXEL_BUDGET / nframes * FRAME_FACTOR
    floor = int(FRAME_MIN_PIXELS * 1.05)
    return max(min(FRAME_MAX_PIXELS, squeezed), floor)


def output_size(width: int, height: int, max_pixels: float) -> tuple[int, int]:
    """Downscale onto the model's 32-pixel grid. Never upscale."""
    factor = PIXEL_FACTOR
    if width < factor or height < factor:
        return width - width % 2, height - height % 2

    def snap(w: float, h: float) -> tuple[int, int]:
        ww = max(factor, math.floor(w / factor) * factor)
        hh = max(factor, math.floor(h / factor) * factor)
        return int(ww), int(hh)

    if width * height <= max_pixels:
        return snap(width, height)
    beta = math.sqrt((width * height) / max_pixels)
    w, h = snap(width / beta, height / beta)
    while w * h > max_pixels and (w > factor or h > factor):
        if w >= h and w > factor:
            w -= factor
        elif h > factor:
            h -= factor
        else:
            break
    return w, h


def visual_tokens(nframes: int, width: int, height: int) -> int:
    """Tokens after a temporal patch of 2 and a 32x32 spatial merge."""
    if nframes < 2 or width < PIXEL_FACTOR or height < PIXEL_FACTOR:
        return 0
    return (nframes // 2) * (width // PIXEL_FACTOR) * (height // PIXEL_FACTOR)


def io_usd(
    nbytes: float,
    reads: int = READS,
    months: float = MONTHS,
    egress: float = EGRESS_USD_PER_GB,
) -> float:
    """Storage, egress, and GPU time blocked on the download."""
    gb = nbytes / 1e9
    wait_h = (nbytes / LINK_BYTES_PER_S) / 3600.0 * reads
    return gb * (egress * reads + STORAGE_USD_PER_GB_MONTH * months) + wait_h * GPU_USD_PER_HOUR


def net_usd_of(
    source_bytes: float,
    proxy_bytes: float,
    seconds: float,
    reads: int = READS,
    months: float = MONTHS,
    egress: float = EGRESS_USD_PER_GB,
) -> float:
    return io_usd(source_bytes, reads, months, egress) - io_usd(proxy_bytes, reads, months, egress) - encode_usd(seconds)


def encode_usd(seconds: float) -> float:
    return seconds / 3600.0 * CPU_USD_PER_HOUR


def break_even_reads(source_bytes: float, proxy_bytes: float, encode_seconds: float) -> float | None:
    """Reads at which the encode is paid back, with the month of storage kept.

    Zero means the month of storage alone covers the encode. None means a
    read does not save bytes.
    """
    delta = source_bytes - proxy_bytes
    if delta <= 0:
        return None
    per_read = (delta / 1e9) * EGRESS_USD_PER_GB + (delta / LINK_BYTES_PER_S) / 3600.0 * GPU_USD_PER_HOUR
    if per_read <= 0:
        return None
    fixed = (delta / 1e9) * STORAGE_USD_PER_GB_MONTH * MONTHS - encode_usd(encode_seconds)
    if fixed >= 0:
        return 0.0
    return (-fixed) / per_read


def _audio_bytes(meta: dict[str, Any]) -> float:
    kbps = meta.get("audio_kbps") or 0.0
    return float(kbps) * 1000.0 / 8.0 * float(meta["duration_s"])


def _proxy_seconds(meta: dict[str, Any]) -> float:
    realtime = REALTIME_360 if int(meta["height"]) <= 400 else REALTIME_720
    return float(meta["duration_s"]) / realtime


def _grid(meta: dict[str, Any]) -> dict[str, Any] | None:
    nframes = sampled_frames(float(meta["duration_s"]), float(meta["fps"]))
    if nframes <= 0:
        return None
    cap = frame_pixel_cap(nframes)
    width, height = output_size(int(meta["width"]), int(meta["height"]), cap)
    if width < 2 or height < 2:
        return None
    pixels = width * height
    return {
        "nframes": nframes,
        "width": width,
        "height": height,
        "max_pixels": cap,
        "fps": nframes / float(meta["duration_s"]),
        "tokens": visual_tokens(nframes, width, height),
        "base_bytes": nframes * pixels * PROXY_BPP / 8.0,
    }


def _option(
    option_id: str,
    source_bytes: float,
    proxy_bytes: float,
    seconds: float,
) -> dict[str, Any]:
    cost = encode_usd(seconds)
    net = net_usd_of(source_bytes, proxy_bytes, seconds)
    roi = (net / cost) if cost > 0 else None
    return {
        "id": option_id,
        "bytes": proxy_bytes,
        "seconds": seconds,
        "cost_usd": cost,
        "net_usd": net,
        "roi": roi,
        "break_even_reads": break_even_reads(source_bytes, proxy_bytes, seconds),
        "eligible": option_id != "keep" and proxy_bytes < source_bytes and net > 0,
    }


def ffmpeg_command(meta: dict[str, Any], action: str, grid: dict[str, Any] | None) -> str | None:
    src = meta.get("path") or "INPUT"
    if action == "remux_drop_audio":
        return f"ffmpeg -y -i {src} -c copy -an -movflags +faststart OUTPUT.mp4"
    cand = _BY_ID.get(action)
    if cand is None or grid is None:
        return None
    preset = cand.get("preset", SELECTED_PRESET)
    return (
        f"ffmpeg -y -i {src} -an "
        f"-vf fps={grid['fps']:.6f},scale={grid['width']}:{grid['height']}:flags=bicubic "
        f"-c:v {cand['codec']} -preset {preset} -crf {cand['crf']} "
        f"-pix_fmt {SELECTED_PIX_FMT} -movflags +faststart OUTPUT.mp4"
    )


def _chosen(options: dict[str, dict[str, Any]], action: str) -> dict[str, Any]:
    return options.get(action, options["keep"])


def project(meta: dict[str, Any], choice: dict[str, Any], action: str) -> dict[str, Any]:
    """Stamp a fleet action onto a per-video scorecard."""
    chosen = _chosen(choice["options"], action if action in choice["options"] else "keep")
    if not chosen["eligible"] and action != "keep":
        remux = choice["options"].get("remux_drop_audio")
        if remux is not None and remux["eligible"]:
            chosen = remux
        else:
            chosen = choice["options"]["keep"]
    stamped = dict(choice)
    stamped["action"] = chosen["id"]
    stamped["proxy_bytes"] = chosen["bytes"]
    stamped["saved_bytes"] = choice["source_bytes"] - chosen["bytes"]
    stamped["encode_s"] = chosen["seconds"]
    stamped["cost_usd"] = chosen["cost_usd"]
    stamped["net_usd"] = chosen["net_usd"]
    stamped["roi"] = chosen["roi"]
    stamped["break_even_reads"] = chosen["break_even_reads"]
    stamped["ffmpeg"] = ffmpeg_command(meta, chosen["id"], choice.get("grid"))
    return stamped


def select_fleet(rows: list[dict[str, Any]]) -> str:
    """One lossy format for the fleet: the candidate with the highest total net.

    A mixed AV1-and-H.264 path is not a format. Videos that miss the chosen
    format fall through to the audio remux inside project().
    """
    best_id = "remux_drop_audio"
    best_net = -1.0
    for cand in CANDIDATES:
        total = 0.0
        used = False
        for row in rows:
            opt = row["options"][cand["id"]]
            if opt["eligible"]:
                total += opt["net_usd"]
                used = True
                continue
            remux = row["options"].get("remux_drop_audio")
            if remux is not None and remux["eligible"]:
                total += remux["net_usd"]
        if used and total > best_net:
            best_net = total
            best_id = cand["id"]
    return best_id


def decide(meta: dict[str, Any]) -> dict[str, Any]:
    """Score keep, an audio-strip remux, and each lossy grid proxy.

    The per-video action is the highest net. The corpus benchmark then
    replaces that with one fleet format so the pipeline does not mix codecs.
    """
    source = float(meta["bytes"])
    audio = min(_audio_bytes(meta), source)
    grid = _grid(meta)
    tokens = 0 if grid is None else grid["tokens"]

    options: dict[str, dict[str, Any]] = {
        "keep": _option("keep", source, source, 0.0),
    }
    options["keep"]["eligible"] = False
    options["keep"]["net_usd"] = 0.0
    options["keep"]["roi"] = None

    if audio > 0 and source - audio < source:
        options["remux_drop_audio"] = _option(
            "remux_drop_audio",
            source,
            source - audio,
            source / REMUX_BYTES_PER_S,
        )
    if grid is not None:
        for cand in CANDIDATES:
            options[cand["id"]] = _option(
                cand["id"],
                source,
                grid["base_bytes"] * cand["bpp_scale"],
                _proxy_seconds(meta) * cand["time_scale"],
            )

    eligible = [opt for opt in options.values() if opt["eligible"]]
    if eligible:
        chosen = max(eligible, key=lambda opt: (opt["net_usd"], -opt["seconds"]))
        action = chosen["id"]
    else:
        action = "keep"
        chosen = options["keep"]

    return {
        "video_id": meta.get("video_id"),
        "action": action,
        "source_bytes": source,
        "proxy_bytes": chosen["bytes"],
        "audio_bytes": audio,
        "saved_bytes": source - chosen["bytes"],
        "encode_s": chosen["seconds"],
        "cost_usd": chosen["cost_usd"],
        "net_usd": chosen["net_usd"],
        "roi": chosen["roi"],
        "break_even_reads": chosen["break_even_reads"],
        "nframes": None if grid is None else grid["nframes"],
        "out_width": None if grid is None else grid["width"],
        "out_height": None if grid is None else grid["height"],
        "out_fps": None if grid is None else grid["fps"],
        "tokens": tokens,
        "ffmpeg": ffmpeg_command(meta, action, grid),
        "grid": grid,
        "options": options,
    }
