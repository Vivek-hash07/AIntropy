import unittest

from aintropy_intent.baseline import lexicon_rule
from aintropy_intent.features import FEATURE_NAMES, HAND_NAMES, N_HASH, extract_features, vectorize


class IntentFeatureTests(unittest.TestCase):
    def test_vector_is_finite_and_stable(self):
        feats = extract_features("How many bridges can be spotted in the video?")
        again = extract_features("How many bridges can be spotted in the video?")
        self.assertEqual(set(feats), set(FEATURE_NAMES))
        self.assertEqual(len(FEATURE_NAMES), len(HAND_NAMES) + N_HASH)
        self.assertEqual(len(vectorize(feats)), len(FEATURE_NAMES))
        self.assertEqual(feats, again)
        self.assertTrue(all(value == value and abs(value) != float("inf") for value in feats.values()))

    def test_empty_question_does_not_crash(self):
        feats = extract_features("")
        self.assertEqual(feats["n_tokens"], 0.0)
        self.assertEqual(len(vectorize(feats)), len(FEATURE_NAMES))

    def test_cues_follow_the_wording_not_a_label_field(self):
        self.assertFalse(any("task" in name or "domain" in name or "answer" in name for name in FEATURE_NAMES))
        counted = extract_features("How many bridges can be spotted in the video?")
        colored = extract_features("What color is the lava on the screen?")
        ordered = extract_features("Which of the following events happened after Polonius's death?")
        synopsis = extract_features("What is this video about?")
        self.assertGreater(counted["cue_count"], 0)
        self.assertGreater(colored["cue_attr"], 0)
        self.assertGreater(ordered["cue_temporal"], 0)
        self.assertGreater(synopsis["cue_whole"], 0)
        self.assertEqual(lexicon_rule(counted), "whole_video")
        self.assertEqual(lexicon_rule(colored), "frame")
        self.assertEqual(lexicon_rule(ordered), "section")
        self.assertEqual(lexicon_rule(synopsis), "whole_video")

    def test_a_mixed_cue_prefers_the_section_index(self):
        mixed = extract_features("What color is the lava after it cools?")
        self.assertEqual(lexicon_rule(mixed), "section")

    def test_hash_changes_when_the_content_words_change(self):
        left = extract_features("What color is the lava?")
        right = extract_features("What color is the glacier?")
        hash_names = [name for name in FEATURE_NAMES if name.startswith("hash_")]
        self.assertTrue(any(left[name] != right[name] for name in hash_names))


if __name__ == "__main__":
    unittest.main()
