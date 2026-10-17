import unittest

import numpy as np

from aintropy_chunker.cut import chunk_signal, reference_events
from aintropy_chunker.evaluate import coverage, merge_rate, regret, split_rate
from aintropy_chunker.taxonomy import resolve


def _times(n: int, fps: float = 4.0) -> np.ndarray:
    return (np.arange(n, dtype=np.float64) + 0.5) / fps


def _gray(n: int, fill: int = 0, h: int = 8, w: int = 8) -> np.ndarray:
    return np.full((n, h, w), fill, dtype=np.uint8)


class PolicyTests(unittest.TestCase):
    def test_concert_uses_the_performance_cutter(self):
        self.assertEqual(resolve("concert"), "performance")

    def test_meeting_without_a_screen_is_speech(self):
        self.assertEqual(resolve("meeting_no_screen"), "meeting")


class CutTests(unittest.TestCase):
    def test_two_motion_bursts_become_two_plays(self):
        fps = 4.0
        n = 80  # 20 seconds
        gray = _gray(n)
        # Bursts of changing frames, with a quiet gap between them.
        for i in range(4, 16):
            gray[i] = (i * 40) % 255
        for i in range(40, 56):
            gray[i] = (i * 40) % 255
        chunks = chunk_signal("sports", n / fps, _times(n, fps), gray, None)
        plays = [chunk for chunk in chunks if chunk["kind"] == "play"]
        self.assertGreaterEqual(len(plays), 2)
        self.assertGreater(coverage(chunks, n / fps), 0.99)
        events = reference_events("sports", _times(n, fps), gray, None)
        self.assertLess(regret(chunks, events, 1), 0.5)

    def test_a_long_play_is_capped(self):
        fps = 4.0
        n = 200  # 50 seconds, sports max is 45 plus overlap
        gray = _gray(n)
        for i in range(n):
            gray[i] = (i * 17) % 255
        chunks = chunk_signal("sports", n / fps, _times(n, fps), gray, None)
        for chunk in chunks:
            self.assertLessEqual(float(chunk["end"]) - float(chunk["start"]), 45.0 + 1.05)

    def test_screen_share_splits_on_a_slide_and_speech_does_not(self):
        fps = 2.0
        n = 40  # 20 seconds
        gray = _gray(n, fill=20)
        gray[20:] = 220
        rms = np.full(n, 0.2, dtype=np.float64)
        duration = n / fps
        speech = chunk_signal("meeting", duration, _times(n, fps), gray, rms)
        screen = chunk_signal("meeting_screen", duration, _times(n, fps), gray, rms)
        self.assertTrue(any(chunk["kind"] == "slide" for chunk in screen))
        self.assertFalse(any(chunk["kind"] == "slide" for chunk in speech))
        self.assertGreater(len(screen), len(speech))

    def test_surveillance_marks_the_burst_and_keeps_the_idle_span(self):
        fps = 2.0
        n = 40
        gray = _gray(n)
        for i in range(16, 24):
            gray[i] = (i * 50) % 255
        chunks = chunk_signal("surveillance", n / fps, _times(n, fps), gray, None)
        kinds = {chunk["kind"] for chunk in chunks}
        self.assertIn("event", kinds)
        self.assertIn("idle", kinds)

    def test_hud_change_during_a_pause_is_its_own_cut(self):
        fps = 4.0
        n = 40
        gray = _gray(n, fill=10, h=8, w=8)
        # Flicker only the outer ring halfway through. The center stays put.
        gray[20, 0, :] = 255
        gray[20, -1, :] = 255
        gray[20, :, 0] = 255
        gray[20, :, -1] = 255
        chunks = chunk_signal("gameplay", n / fps, _times(n, fps), gray, None)
        self.assertTrue(any(chunk["kind"] == "hud" for chunk in chunks))

    def test_a_ticker_does_not_split_a_news_story(self):
        fps = 2.0
        n = 30
        gray = _gray(n, fill=30, h=10, w=8)
        rms = np.full(n, 0.3, dtype=np.float64)
        # Bottom rows crawl. The rest of the frame stays put.
        for i in range(n):
            gray[i, -2:, :] = (i * 20) % 255
        chunks = chunk_signal("news", n / fps, _times(n, fps), gray, rms)
        self.assertFalse(any(chunk["kind"] == "package" for chunk in chunks))

    def test_perfect_partition_has_zero_regret(self):
        chunks = [
            {"start": 0.0, "end": 5.0, "kind": "play"},
            {"start": 5.0, "end": 10.0, "kind": "play"},
        ]
        events = [(0.5, 4.0), (6.0, 9.0)]
        self.assertEqual(split_rate(chunks, events), 0.0)
        self.assertEqual(merge_rate(chunks, events, 1), 0.0)
        self.assertEqual(regret(chunks, events, 1), 0.0)


if __name__ == "__main__":
    unittest.main()
