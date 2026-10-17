import subprocess
import tempfile
import unittest
from pathlib import Path

from aintropy_classifier.features import FEATURE_NAMES, extract_features, ffmpeg_exe


def _write_clip(path: Path, source: str, seconds: float = 2.0) -> None:
    cmd = [
        ffmpeg_exe(),
        "-y",
        "-f",
        "lavfi",
        "-i",
        source,
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:duration={seconds}",
        "-t",
        str(seconds),
        "-shortest",
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        str(path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


class FeatureTests(unittest.TestCase):
    def test_motion_exceeds_a_still_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            still = root / "still.mp4"
            moving = root / "moving.mp4"
            _write_clip(still, "color=c=red:s=320x240:r=10")
            _write_clip(moving, "testsrc=size=320x240:rate=10")
            still_feats = extract_features(str(still))
            moving_feats = extract_features(str(moving))
            self.assertGreater(moving_feats["temporal_mae_mean"], still_feats["temporal_mae_mean"])
            self.assertEqual(set(still_feats), set(FEATURE_NAMES))
            self.assertTrue(all(np_ok(value) for value in still_feats.values()))


def np_ok(value: float) -> bool:
    return value == value and value not in (float("inf"), float("-inf"))


if __name__ == "__main__":
    unittest.main()
