import unittest

import numpy as np

from aintropy_intent.metrics import (
    abstain_regret,
    classification_report,
    retrieval_regret,
    underretrieve_rate,
)
from aintropy_intent.model import choose_deployed, decide
from aintropy_intent.taxonomy import ABSTAIN_TAU, FANOUT_COST, MAX_PAIR_COST


class IntentMetricTests(unittest.TestCase):
    def test_perfect_predictions_have_zero_regret(self):
        y = np.array(["frame", "section", "whole_video"])
        self.assertEqual(retrieval_regret(y, y), 0.0)
        self.assertEqual(underretrieve_rate(y, y), 0.0)

    def test_the_worst_pair_normalizes_to_one(self):
        y_true = np.array(["whole_video"])
        y_pred = np.array(["frame"])
        self.assertAlmostEqual(retrieval_regret(y_true, y_pred), 1.0)
        self.assertEqual(underretrieve_rate(y_true, y_pred), 1.0)

    def test_a_wider_index_is_not_an_under_retrieve(self):
        y_true = np.array(["frame"])
        y_pred = np.array(["whole_video"])
        self.assertEqual(underretrieve_rate(y_true, y_pred), 0.0)
        self.assertLess(retrieval_regret(y_true, y_pred), 1.0)

    def test_macro_f1_does_not_treat_the_majority_as_perfect(self):
        y_true = np.array(["section", "section", "frame"])
        y_pred = np.array(["section", "section", "section"])
        report = classification_report(y_true, y_pred, ["frame", "section", "whole_video"])
        self.assertAlmostEqual(report["accuracy"], 2 / 3)
        self.assertLess(report["macro_f1"], report["accuracy"])

    def test_fanout_uses_the_fixed_cost(self):
        y_true = np.array(["whole_video"])
        proba = np.array([[0.2, 0.3, 0.34]])
        scored = abstain_regret(y_true, proba, ["frame", "section", "whole_video"], tau=ABSTAIN_TAU)
        self.assertEqual(scored["abstain_rate"], 1.0)
        self.assertAlmostEqual(scored["mean_pair_cost"], FANOUT_COST)
        self.assertAlmostEqual(scored["retrieval_regret"], FANOUT_COST / MAX_PAIR_COST)

    def test_low_confidence_fans_out(self):
        route, predicted, confidence = decide(["frame", "section"], np.array([0.55, 0.45]), ABSTAIN_TAU)
        self.assertEqual(predicted, "frame")
        self.assertEqual(route, "frame")
        self.assertAlmostEqual(confidence, 0.55)
        route, predicted, _ = decide(["frame", "section"], np.array([0.49, 0.48]), ABSTAIN_TAU)
        self.assertEqual(predicted, "frame")
        self.assertEqual(route, "fanout")

    def test_deploy_rule_keeps_the_hash_unless_the_lexicon_wins_clearly(self):
        self.assertEqual(choose_deployed(full_regret=0.22, hand_regret=0.20), "hand")
        self.assertEqual(choose_deployed(full_regret=0.22, hand_regret=0.21), "full")
        self.assertEqual(choose_deployed(full_regret=0.22, hand_regret=0.30), "full")


if __name__ == "__main__":
    unittest.main()
