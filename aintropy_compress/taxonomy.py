"""Fixed rates, the Qwen3-VL sample grid, and the format that is allowed to win.

Every constant here was set from the model card and from short encode clips.
Nothing in this file is fit to the corpus decision.
"""

from __future__ import annotations

# qwen-vl-utils for Qwen3-VL (image_patch_size 16). The processor samples at
# 2 fps, keeps at most 768 frames, and refuses a frame above 768 * 32 * 32
# pixels. The total-pixel budget is 0.9 * 128000 * 32 * 32, so a long video
# is squeezed below the per-frame cap. See vision_process.py in Qwen3-VL.
PATCH_SIZE = 16
SPATIAL_MERGE = 2
PIXEL_FACTOR = PATCH_SIZE * SPATIAL_MERGE  # 32
SAMPLE_FPS = 2.0
FRAME_FACTOR = 2
FPS_MIN_FRAMES = 4
FPS_MAX_FRAMES = 768
VIDEO_MAX_TOKENS_PER_FRAME = 768
VIDEO_MIN_TOKENS_PER_FRAME = 128
MODEL_SEQ_LEN = 128_000
TOTAL_PIXEL_BUDGET = MODEL_SEQ_LEN * PIXEL_FACTOR * PIXEL_FACTOR * 0.9
FRAME_MAX_PIXELS = VIDEO_MAX_TOKENS_PER_FRAME * PIXEL_FACTOR * PIXEL_FACTOR
FRAME_MIN_PIXELS = VIDEO_MIN_TOKENS_PER_FRAME * PIXEL_FACTOR * PIXEL_FACTOR

# Worst measured bits per output pixel at H.264 CRF 23 when frames are far
# apart (0.25 fps, 1182x664, the long 2102 kb/s clip: 1.08 bpp). Planning
# uses 1.15 so the proxy is assumed larger than that clip. A video that still
# looks cheaper at 1.15 bpp is not an artifact of a friendly bitrate.
PROXY_BPP = 1.15

# Wall-clock source-seconds per second. The slowest 720p H.264 CRF 23 clip
# (2 fps, 20 s) ran at 71x, so the plan uses 70x. 360p decode ran near 400x;
# the plan uses 250x. Both bills are slower than the clips. Remux is a
# stream copy, billed at 200 MB/s.
REALTIME_720 = 70.0
REALTIME_360 = 250.0
REMUX_BYTES_PER_S = 200 * 1024 * 1024

# Planning prices. Storage and egress are the published S3 Standard and
# data-transfer-out rates. The CPU rate is a 4-vCPU encoder box for one
# wall-clock hour, because libx264 uses several cores. The GPU rate is one
# L4-class hour, which is enough for Qwen3-VL-8B. One caption reads the
# object once. The object is kept for a month.
STORAGE_USD_PER_GB_MONTH = 0.023
EGRESS_USD_PER_GB = 0.09
CPU_USD_PER_HOUR = 0.17
GPU_USD_PER_HOUR = 0.80
LINK_BYTES_PER_S = 100 * 1024 * 1024
READS = 1
MONTHS = 1

# The proxy byte model is an H.264 CRF 23 grid. Other codecs are a measured
# fraction of that size and a measured multiple of that encode time.
# yuv420p matches every file in the corpus and what a software decoder in the
# caption worker already accepts.
SELECTED_PRESET = "veryfast"
SELECTED_PIX_FMT = "yuv420p"
