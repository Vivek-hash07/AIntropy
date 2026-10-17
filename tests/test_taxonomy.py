import unittest

from aintropy_classifier.taxonomy import CLASSES, CLASS_SPEC, MAX_PAIR_COST, SILVER_MAP, pair_cost


class TaxonomyTests(unittest.TestCase):
    def test_every_class_has_a_chunker(self):
        self.assertEqual(set(CLASSES), set(CLASS_SPEC))

    def test_silver_map_only_uses_known_classes(self):
        self.assertTrue(set(SILVER_MAP.values()) <= set(CLASSES))

    def test_same_class_is_free(self):
        self.assertEqual(pair_cost("sports", "sports"), 0.0)

    def test_same_family_is_cheaper_than_underchunking(self):
        same_family = pair_cost("sports", "gameplay")
        under = pair_cost("sports", "podcast")
        self.assertLess(same_family, under)
        self.assertAlmostEqual(under, MAX_PAIR_COST)

    def test_underchunking_costs_more_than_overchunking(self):
        under = pair_cost("gameplay", "podcast")
        over = pair_cost("podcast", "gameplay")
        self.assertGreater(under, over)


if __name__ == "__main__":
    unittest.main()
