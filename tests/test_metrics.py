import unittest

import numpy as np

from aintropy_classifier.metrics import (
    abstain_regret,
    chunking_regret,
    classification_report,
    underchunk_rate,
)
from aintropy_classifier.taxonomy import ABSTAIN_TAU, GENERIC_COST, MAX_PAIR_COST


class MetricsTests(unittest.TestCase):
    def test_perfect_predictions_have_zero_regret(self):
        y = np.array(["sports", "podcast", "wildlife"])
        self.assertEqual(chunking_regret(y, y), 0.0)
        self.assertEqual(underchunk_rate(y, y), 0.0)

    def test_regret_is_normalized(self):
        y_true = np.array(["sports"])
        y_pred = np.array(["podcast"])
        self.assertAlmostEqual(chunking_regret(y_true, y_pred), 1.0)

    def test_macro_f1_ignores_majority_dominance(self):
        y_true = np.array(["sports", "sports", "podcast"])
        y_pred = np.array(["sports", "sports", "sports"])
        report = classification_report(y_true, y_pred, ["sports", "podcast"])
        self.assertAlmostEqual(report["accuracy"], 2 / 3)
        self.assertAlmostEqual(report["macro_f1"], 0.4)

    def test_abstain_uses_the_generic_cost(self):
        y_true = np.array(["sports"])
        proba = np.array([[0.1, 0.2]])
        scored = abstain_regret(y_true, proba, ["podcast", "sports"], tau=ABSTAIN_TAU)
        self.assertEqual(scored["abstain_rate"], 1.0)
        self.assertAlmostEqual(scored["mean_pair_cost"], GENERIC_COST)
        self.assertAlmostEqual(scored["chunking_regret"], GENERIC_COST / MAX_PAIR_COST)


if __name__ == "__main__":
    unittest.main()
