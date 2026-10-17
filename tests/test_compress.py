import unittest

from aintropy_compress.decide import (
    break_even_reads,
    decide,
    frame_pixel_cap,
    output_size,
    project,
    sampled_frames,
    select_fleet,
    visual_tokens,
)
from aintropy_compress.probe import parse_probe
from aintropy_compress.taxonomy import FPS_MAX_FRAMES, FRAME_MAX_PIXELS


def _meta(**overrides: object) -> dict[str, object]:
    base = {
        "video_id": "example",
        "path": "example.mp4",
        "bytes": 20_000_000,
        "duration_s": 60.0,
        "codec": "h264",
        "pix_fmt": "yuv420p",
        "width": 1280,
        "height": 720,
        "video_kbps": 2000.0,
        "fps": 30.0,
        "audio_codec": "aac",
        "audio_kbps": 128.0,
    }
    base.update(overrides)
    return base


class GridTests(unittest.TestCase):
    def test_long_video_caps_at_768_frames(self):
        self.assertEqual(sampled_frames(3274.0, 30.0), FPS_MAX_FRAMES)

    def test_short_video_samples_at_2fps(self):
        self.assertEqual(sampled_frames(60.0, 30.0), 120)

    def test_output_never_upscales_or_exceeds_the_cap(self):
        cap = frame_pixel_cap(120)
        width, height = output_size(1280, 720, cap)
        self.assertLessEqual(width * height, FRAME_MAX_PIXELS)
        self.assertLessEqual(width * height, 1280 * 720)
        self.assertEqual(width % 32, 0)
        self.assertEqual(height % 32, 0)

    def test_long_cap_is_tighter_than_the_per_frame_max(self):
        self.assertLess(frame_pixel_cap(768), FRAME_MAX_PIXELS)

    def test_tokens_do_not_depend_on_bitrate(self):
        fat = decide(_meta(video_kbps=5000.0, bytes=900_000_000, duration_s=3000.0))
        thin = decide(_meta(video_kbps=100.0, bytes=40_000_000, duration_s=3000.0))
        self.assertEqual(fat["tokens"], thin["tokens"])
        self.assertEqual(fat["tokens"], visual_tokens(768, fat["out_width"], fat["out_height"]))


class DecisionTests(unittest.TestCase):
    def test_hour_scale_file_is_reencoded(self):
        choice = decide(
            _meta(
                bytes=914_000_000,
                duration_s=3274.0,
                video_kbps=2102.0,
                fps=29.84,
            )
        )
        self.assertEqual(choice["action"], "h264_yuv420p_crf28")
        self.assertLess(choice["proxy_bytes"], choice["source_bytes"] * 0.2)
        self.assertGreater(choice["net_usd"], 0)
        self.assertLess(choice["break_even_reads"], 1.0)
        self.assertIn("libx264", choice["ffmpeg"])
        self.assertIn("-crf 28", choice["ffmpeg"])
        self.assertIn("-an", choice["ffmpeg"])

    def test_crf23_proxy_is_larger_than_a_small_file(self):
        # 64 s, 6 MB. The CRF 23 grid is bigger than the file, so it cannot win.
        choice = decide(_meta(bytes=6_000_000, duration_s=64.0, video_kbps=650.0, audio_kbps=128.0))
        self.assertFalse(choice["options"]["h264_yuv420p_crf23"]["eligible"])
        self.assertGreater(
            choice["options"]["h264_yuv420p_crf23"]["bytes"],
            choice["source_bytes"],
        )

    def test_audio_strip_is_eligible_when_the_picture_is_already_small(self):
        choice = decide(_meta(bytes=6_000_000, duration_s=64.0, video_kbps=650.0, audio_kbps=128.0))
        remux = choice["options"]["remux_drop_audio"]
        self.assertTrue(remux["eligible"])
        self.assertGreater(remux["net_usd"], 0)

    def test_crf28_beats_slower_codecs_on_a_fat_file(self):
        choice = decide(_meta(bytes=914_000_000, duration_s=3274.0, video_kbps=2102.0))
        crf28 = choice["options"]["h264_yuv420p_crf28"]["net_usd"]
        self.assertGreater(crf28, choice["options"]["h264_yuv420p_crf23"]["net_usd"])
        self.assertGreater(crf28, choice["options"]["hevc_yuv420p_crf28"]["net_usd"])
        self.assertGreater(crf28, choice["options"]["av1_yuv420p_crf32_preset8"]["net_usd"])

    def test_fleet_is_one_format_and_falls_back_to_remux(self):
        fat = decide(_meta(video_id="fat", bytes=914_000_000, duration_s=3274.0, video_kbps=2102.0))
        small = decide(_meta(video_id="small", bytes=6_000_000, duration_s=64.0, video_kbps=650.0))
        self.assertEqual(select_fleet([fat, small]), "h264_yuv420p_crf28")
        stamped = project(_meta(bytes=6_000_000, duration_s=64.0), small, "h264_yuv420p_crf28")
        self.assertEqual(stamped["action"], "remux_drop_audio")
        self.assertIn("-c copy", stamped["ffmpeg"])

    def test_break_even_is_zero_when_storage_pays_the_encode(self):
        reads = break_even_reads(914_000_000, 40_000_000, 30.0)
        self.assertIsNotNone(reads)
        self.assertLess(reads, 1.0)


class ProbeTests(unittest.TestCase):
    def test_parse_youtube_style_header(self):
        text = """
Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'clip.mp4':
  Duration: 00:01:03.74, start: 0.000000, bitrate: 779 kb/s
  Stream #0:0(und): Video: h264 (Main) (avc1 / 0x31637661), yuv420p(tv, bt709, progressive), 1280x720 [SAR 1:1 DAR 16:9], 647 kb/s, 29.97 fps, 29.97 tbr, 30k tbn
  Stream #0:1(und): Audio: aac (LC) (mp4a / 0x6134706D), 44100 Hz, stereo, fltp, 127 kb/s
"""
        meta = parse_probe(text, "clip.mp4", 5_900_000)
        self.assertEqual(meta["codec"], "h264")
        self.assertEqual(meta["pix_fmt"], "yuv420p")
        self.assertEqual(meta["width"], 1280)
        self.assertEqual(meta["height"], 720)
        self.assertAlmostEqual(meta["video_kbps"], 647.0)
        self.assertAlmostEqual(meta["fps"], 29.97)
        self.assertAlmostEqual(meta["audio_kbps"], 127.0)
        self.assertAlmostEqual(meta["duration_s"], 63.74)


if __name__ == "__main__":
    unittest.main()
