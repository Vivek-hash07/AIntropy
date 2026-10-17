import unittest

import numpy as np

from aintropy_curate.load import frames_from_dict, source_of
from aintropy_curate.measure import (
    BLOCKED,
    FREE,
    NULL,
    OTHER,
    agreement,
    collision_weight,
    contract_for,
    decel_key_counts,
    is_test_file,
    key_orient,
    label_windows,
    orient_bucket,
    pool_reasons,
    runs,
    strategy_masks,
)
from aintropy_curate.measure import Contract
from aintropy_curate.taxonomy import KEY_S, KEY_W, MOVE_SPEED


def _contract(magnitude: float, symmetry: float, decay: float) -> Contract:
    return Contract("x", True, 40, magnitude, symmetry, decay, magnitude, True)


class RunTests(unittest.TestCase):
    def test_a_missing_frame_splits_the_run(self):
        mask = np.array([1, 1, 1], dtype=bool)
        file_id = np.array([1, 1, 1])
        frame = np.array([0, 1, 4])
        starts, ends = runs(mask, file_id, frame)
        self.assertEqual(starts.tolist(), [0, 2])
        self.assertEqual(ends.tolist(), [2, 3])

    def test_runs_do_not_cross_a_recording(self):
        mask = np.array([1, 1, 0, 1, 1, 1], dtype=bool)
        file_id = np.array([1, 1, 1, 1, 1, 2])
        starts, ends = runs(mask, file_id)
        self.assertEqual(starts.tolist(), [0, 3, 5])
        self.assertEqual(ends.tolist(), [2, 5, 6])


class OrientTests(unittest.TestCase):
    def test_forward_and_right_buckets(self):
        rel = np.array([0.0, np.pi / 2.0, np.pi / 4.0])
        self.assertEqual(orient_bucket(rel).tolist(), [0, 2, 1])

    def test_key_bits_map_to_the_same_buckets(self):
        keys = np.array([KEY_W, KEY_W | 8, 0])
        self.assertEqual(key_orient(keys).tolist(), [0, 1, -1])


class ContractTests(unittest.TestCase):
    def test_inferred_keys_are_not_scored(self):
        n = 400
        fwd = np.full(n, 200.0, dtype=np.float32)
        keys = np.full(n, KEY_W, dtype=np.uint8)
        alive = np.ones(n, dtype=np.uint8)
        clean = np.zeros(n, dtype=np.uint8)
        file_id = np.ones(n, dtype=np.int32)
        scored = contract_for("scraped", fwd, keys, alive, clean, file_id)
        self.assertFalse(scored.scored)
        self.assertFalse(scored.clean)

    def test_clean_holds_report_magnitude_and_decay(self):
        fwd, keys, alive, file_id = _holds()
        scored = contract_for("expert", fwd, keys, alive, np.ones(len(fwd), dtype=np.uint8), file_id)
        self.assertTrue(scored.scored)
        self.assertAlmostEqual(scored.magnitude, 200.0, places=3)
        self.assertAlmostEqual(scored.decay, 0.9, places=3)
        self.assertAlmostEqual(scored.symmetry, 0.8, places=3)

    def test_pool_refuses_a_magnitude_gap(self):
        reasons = pool_reasons(_contract(200.0, 0.8, 0.9), _contract(500.0, 0.8, 0.9))
        self.assertEqual(reasons, ["magnitude"])

    def test_pool_refuses_symmetry_and_decay_on_opposite_sides(self):
        reasons = pool_reasons(_contract(200.0, 0.26, 1.20), _contract(200.0, 0.80, 0.77))
        self.assertEqual(reasons, ["symmetry", "decay"])

    def test_pool_keeps_a_close_contract(self):
        self.assertEqual(pool_reasons(_contract(200.0, 0.8, 0.9), _contract(220.0, 0.75, 0.92)), [])


class WindowTests(unittest.TestCase):
    def test_each_file_is_its_own_window(self):
        fwd = np.concatenate(
            [
                np.full(64, 200.0),
                np.full(64, 10.0),
                np.zeros(64),
            ]
        ).astype(np.float32)
        keys = np.concatenate(
            [
                np.full(64, KEY_W, dtype=np.uint8),
                np.full(64, KEY_W, dtype=np.uint8),
                np.zeros(64, dtype=np.uint8),
            ]
        )
        alive = np.concatenate(
            [
                np.ones(64, dtype=np.uint8),
                np.ones(64, dtype=np.uint8),
                np.zeros(64, dtype=np.uint8),
            ]
        )
        file_id = np.repeat(np.array([1, 2, 3], dtype=np.int32), 64)
        windows = label_windows(fwd, np.abs(fwd), keys, alive, file_id, 200.0, True)
        self.assertEqual(windows["start"].tolist(), [0, 0, 0])
        self.assertEqual(windows["label"].tolist(), [FREE, BLOCKED, NULL])

    def test_a_window_does_not_span_two_recordings(self):
        fwd = np.full(128, 200.0, dtype=np.float32)
        keys = np.full(128, KEY_W, dtype=np.uint8)
        alive = np.ones(128, dtype=np.uint8)
        file_id = np.repeat(np.array([1, 2], dtype=np.int32), 64)
        windows = label_windows(fwd, fwd, keys, alive, file_id, 200.0, True)
        self.assertEqual(windows["file_id"].tolist(), [1, 2])
        self.assertTrue(np.all(windows["label"] == FREE))


class StrategyTests(unittest.TestCase):
    def test_gate_keeps_the_wall_and_drops_the_death(self):
        windows = {
            "label": np.array([NULL, BLOCKED, FREE, FREE], dtype=np.uint8),
            "w_shift": np.array([np.nan, 10.0, 180.0, 220.0], dtype=np.float32),
            "w_frames": np.array([0, 64, 64, 64], dtype=np.int16),
            "speed_mean": np.array([0.0, 10.0, 180.0, 220.0], dtype=np.float32),
        }
        masks = strategy_masks(windows)
        self.assertFalse(masks["gate"][0])
        self.assertTrue(masks["gate"][1])
        self.assertFalse(masks["large_shift"][1])
        self.assertTrue(masks["large_shift"][3])
        self.assertTrue(masks["collision"][1])
        self.assertFalse(masks["collision"][2])
        self.assertTrue(masks["rare"][0])
        self.assertEqual(int(masks["uncurated"].sum()), 4)

    def test_blocked_weight_caps_at_four(self):
        self.assertEqual(collision_weight(10, 90), 1)
        self.assertEqual(collision_weight(10, 990), 4)

    def test_test_files_are_every_fifth_recording(self):
        self.assertTrue(is_test_file(5))
        self.assertFalse(is_test_file(4))


class DecelTests(unittest.TestCase):
    def test_a_wall_stop_labeled_as_strafe_is_counted(self):
        speed = np.array([180.0, 180.0, 40.0], dtype=np.float32)
        keys = np.array([KEY_W, KEY_W, KEY_S], dtype=np.uint8)
        alive = np.ones(3, dtype=np.uint8)
        file_id = np.ones(3, dtype=np.int32)
        counts = decel_key_counts(speed, keys, alive, file_id)
        self.assertEqual(counts["frames"], 1)
        self.assertEqual(counts["s"], 1)

    def test_agreement_is_the_label_matching_the_velocity_bucket(self):
        speed = np.array([MOVE_SPEED + 10, MOVE_SPEED + 10], dtype=np.float32)
        rel_bucket = np.array([0, 0], dtype=np.int16)
        key_bucket = np.array([0, 4], dtype=np.int16)
        hits, base = agreement(speed, rel_bucket, key_bucket)
        self.assertEqual((hits, base), (1, 2))


class LoadTests(unittest.TestCase):
    def test_source_names(self):
        self.assertEqual(source_of("currvarsv2_dm_july2021_1_to_100.npy"), "scraped_dust2")
        self.assertEqual(source_of("currvarsv2_dm_july2021_expert_101_to_200.npy"), "expert_dust2")
        self.assertEqual(source_of("currvarsv2_aim_july2021_expert_1_to_100.npy"), "aim_expert")
        self.assertEqual(source_of("currvarsv2_dm_mirage_expert_1_to_100.npy"), "mirage_expert")
        self.assertIsNone(source_of("readme.txt"))

    def test_expert_row_is_clean_and_scraped_row_is_not(self):
        expert = frames_from_dict(
            {
                "file_num1_frame_0": [
                    {"vel_theta_rel": 0.0, "vel_mag": 100.0, "gsi_health": 100, "found_active": True, "obs_mode": 0, "tp_wasd": ["w"], "localpos1": 1.0, "localpos2": 2.0},
                    [["w"], 0.0, 0.0, 0, 0],
                    [0, 0],
                ]
            },
            1,
        )
        scraped = frames_from_dict(
            {
                "file_num2_frame_3": [
                    {"vel_theta_rel": np.pi, "vel_mag": 50.0, "gsi_health": 0, "found_active": True, "obs_mode": 4, "localpos1": 0.0, "localpos2": 0.0},
                    [["s"], 0.0, 0.0, 0, 0],
                    [0, 1],
                ]
            },
            0,
        )
        self.assertEqual(int(expert["clean"][0]), 1)
        self.assertEqual(int(expert["keys"][0]), KEY_W)
        self.assertAlmostEqual(float(expert["fwd"][0]), 100.0, places=3)
        self.assertEqual(int(scraped["clean"][0]), 0)
        self.assertEqual(int(scraped["health"][0]), 0)
        self.assertAlmostEqual(float(scraped["fwd"][0]), -50.0, places=3)
        self.assertEqual(int(scraped["file_id"][0]), 2)


def _holds() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Forty forward holds, forty backward holds, and the release tail the decay uses."""
    chunks = []
    for _ in range(40):
        chunks.append((np.full(10, 200.0), np.full(10, KEY_W, dtype=np.uint8)))
        chunks.append((np.full(4, 180.0), np.zeros(4, dtype=np.uint8)))
        chunks.append((np.full(10, -160.0), np.full(10, KEY_S, dtype=np.uint8)))
        chunks.append((np.zeros(4), np.zeros(4, dtype=np.uint8)))
    fwd = np.concatenate([chunk[0] for chunk in chunks]).astype(np.float32)
    keys = np.concatenate([chunk[1] for chunk in chunks])
    alive = np.ones(fwd.shape, dtype=np.uint8)
    file_id = np.ones(fwd.shape, dtype=np.int32)
    return fwd, keys, alive, file_id


class OtherLabelTests(unittest.TestCase):
    def test_idle_alive_is_other(self):
        fwd = np.zeros(64, dtype=np.float32)
        keys = np.zeros(64, dtype=np.uint8)
        alive = np.ones(64, dtype=np.uint8)
        file_id = np.ones(64, dtype=np.int32)
        windows = label_windows(fwd, fwd, keys, alive, file_id, 200.0, True)
        self.assertEqual(int(windows["label"][0]), OTHER)


if __name__ == "__main__":
    unittest.main()
