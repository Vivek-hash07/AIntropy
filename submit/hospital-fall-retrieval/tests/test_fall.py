import tempfile
import unittest
from pathlib import Path

from fall_retrieve.benchmark import gate_order, height_order, rrf
from fall_retrieve.labels import Frame, impact_at, load_features, passes_gate, relevant, time_of
from fall_retrieve.metrics import macro, precision_at, ship


def _frame(frame_id: str, kind: str, label: int, height: float, impact: float) -> Frame:
    return Frame(
        frame_id=frame_id,
        sequence=frame_id.split(":")[0],
        kind=kind,
        frame_no=1,
        time_s=0.0,
        label=label,
        height=height,
        impact=impact,
        image=Path(frame_id),
    )


class FallTests(unittest.TestCase):
    def test_impact_is_the_peak_inside_the_window(self):
        samples = [(0.0, 1.0), (500.0, 1.1), (1500.0, 4.0), (4000.0, 6.0)]
        self.assertAlmostEqual(impact_at(samples, 2.0), 4.0)
        self.assertAlmostEqual(impact_at(samples, 0.6), 1.1)
        self.assertAlmostEqual(impact_at([], 1.0), 1.0)

    def test_floor_lying_is_not_the_couch(self):
        floor = _frame("fall-01:010", "fall", 1, 400.0, 3.0)
        couch = _frame("adl-01:010", "adl", 1, 500.0, 1.0)
        motion = _frame("fall-01:020", "fall", 0, 800.0, 4.0)
        self.assertTrue(relevant(floor, "fall_floor"))
        self.assertFalse(relevant(couch, "fall_floor"))
        self.assertTrue(relevant(motion, "fall_motion"))
        self.assertFalse(relevant(floor, "fall_motion"))
        self.assertTrue(relevant(couch, "upright") is False)
        self.assertTrue(relevant(_frame("adl-02:001", "adl", -1, 1700.0, 1.0), "upright"))

    def test_gate_uses_two_g(self):
        hard = _frame("fall-01:001", "fall", 0, 1.0, 2.4)
        quiet = _frame("adl-01:001", "adl", -1, 1.0, 1.2)
        self.assertTrue(passes_gate(hard, True))
        self.assertFalse(passes_gate(quiet, True))
        self.assertTrue(passes_gate(quiet, False))

    def test_height_puts_the_low_body_first_for_a_fall(self):
        frames = [
            _frame("fall-01:001", "fall", -1, 1800.0, 1.0),
            _frame("fall-01:040", "fall", 1, 300.0, 3.0),
        ]
        self.assertEqual(height_order(frames, "fall_floor")[0], "fall-01:040")
        self.assertEqual(height_order(frames, "upright")[0], "fall-01:001")

    def test_gate_drops_a_quiet_frame_and_rrf_rewards_agreement(self):
        by_id = {
            "a": _frame("fall-01:001", "fall", 1, 1.0, 3.0),
            "b": _frame("adl-01:001", "adl", 1, 1.0, 1.0),
        }
        self.assertEqual(gate_order(["b", "a"], by_id, True), ["a"])
        self.assertEqual(rrf([["a", "b"], ["a", "b"]])[0], "a")

    def test_precision_and_ship(self):
        self.assertEqual(precision_at(["a", "b", "c", "d", "e"], {"b", "e"}, 5), 0.4)
        self.assertAlmostEqual(macro({"fall_motion": 0.2, "fall_floor": 0.4, "upright": 0.6}), 0.4)
        winner = ship(
            [
                {"name": "clip", "precision5": 0.40, "mrr": 0.20},
                {"name": "height", "precision5": 0.395, "mrr": 0.80},
            ]
        )
        self.assertEqual(winner, "height")

    def test_feature_csv_and_frame_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "falls.csv"
            path.write_text("fall-01,7,-1,1,2,3,4,5,1500.5,6,7\n", encoding="utf-8")
            table = load_features(path)
            self.assertEqual(table[("fall-01", 7)], (-1, 1500.5))
        self.assertAlmostEqual(time_of(31), 1.0)


if __name__ == "__main__":
    unittest.main()
