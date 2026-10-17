import json
import unittest
from pathlib import Path

from aintropy_intent.taxonomy import (
    CLASSES,
    CLASS_SPEC,
    MAX_PAIR_COST,
    SILVER_MAP,
    pair_cost,
)


class IntentTaxonomyTests(unittest.TestCase):
    def test_every_class_has_a_treatment_and_a_rank(self):
        self.assertEqual(set(CLASSES), set(CLASS_SPEC))
        ranks = {spec["rank"] for spec in CLASS_SPEC.values()}
        self.assertEqual(ranks, {0, 1, 2})

    def test_crosswalk_covers_every_video_mme_task_and_only_known_scopes(self):
        self.assertEqual(len(SILVER_MAP), 12)
        self.assertTrue(set(SILVER_MAP.values()) <= set(CLASSES))

    def test_sample_task_types_are_all_mapped(self):
        path = Path("data/video-mme-sample10/qa/test.jsonl")
        if not path.exists():
            self.skipTest("sample qa not downloaded")
        seen = set()
        with path.open() as handle:
            for line in handle:
                if line.strip():
                    seen.add(json.loads(line)["task_type"])
        self.assertEqual(seen, set(SILVER_MAP))

    def test_same_scope_is_free(self):
        self.assertEqual(pair_cost("frame", "frame"), 0.0)

    def test_missing_evidence_costs_more_than_a_wider_index(self):
        miss = pair_cost("whole_video", "frame")
        waste = pair_cost("frame", "whole_video")
        self.assertAlmostEqual(miss, MAX_PAIR_COST)
        self.assertGreater(miss, waste)
        self.assertGreater(pair_cost("whole_video", "section"), pair_cost("section", "whole_video"))

    def test_fanout_sits_between_a_small_waste_and_a_miss(self):
        from aintropy_intent.taxonomy import FANOUT_COST

        one_step_waste = pair_cost("section", "whole_video")
        one_step_miss = pair_cost("section", "frame")
        self.assertGreater(FANOUT_COST, one_step_waste)
        self.assertLess(FANOUT_COST, one_step_miss)


if __name__ == "__main__":
    unittest.main()
