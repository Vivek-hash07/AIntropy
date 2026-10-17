import json
import tempfile
import unittest
from pathlib import Path

from aintropy_retrieve.index import BM25, Doc, build_docs
from aintropy_retrieve.judge import distinctive, hard_negatives, positives_for
from aintropy_retrieve.metrics import (
    choose_deployed,
    first_relevant,
    hit_at,
    mcc,
    ndcg_at,
    stratified_mean,
)
from aintropy_retrieve.reader import predict
from aintropy_retrieve.srt import parse_srt
from aintropy_retrieve.text import tokenize


def _doc(doc_id: str, video_id: str, granularity: str, tokens: list[str], corpus: str = "short") -> Doc:
    return Doc(
        doc_id=doc_id,
        video_id=video_id,
        corpus=corpus,
        granularity=granularity,
        start=0.0,
        end=8.0,
        text=" ".join(tokens),
        tokens=tuple(tokens),
        token_set=frozenset(tokens),
    )


def _question() -> dict:
    return {
        "question_id": "q1",
        "video_id": "v1",
        "corpus": "short",
        "scope": "section",
        "domain": "Knowledge",
        "sub_category": "Biology & Medicine",
        "task_type": "Object Reasoning",
        "question": "Why is the statue green?",
        "query_tokens": tuple(tokenize("Why is the statue green?")),
        "answer": "A",
        "options": [
            {"letter": "A", "body": "copper is rusty", "tokens": tuple(tokenize("copper is rusty"))},
            {"letter": "B", "body": "painted green", "tokens": tuple(tokenize("painted green"))},
            {"letter": "C", "body": "people disliked the color", "tokens": tuple(tokenize("people disliked the color"))},
            {"letter": "D", "body": "it is a replica", "tokens": tuple(tokenize("it is a replica"))},
        ],
    }


class RetrieveTests(unittest.TestCase):
    def test_music_cues_are_dropped_and_speech_is_kept(self):
        text = """1
00:00:03,770 --> 00:00:18,310
<font color="white">[Music]</font>

2
00:01:03,000 --> 00:01:07,000
the copper turned rusty
"""
        cues = parse_srt(text)
        self.assertEqual(len(cues), 1)
        self.assertEqual(cues[0].text, "the copper turned rusty")
        self.assertAlmostEqual(cues[0].start, 63.0)

    def test_windows_follow_the_cue_midpoint(self):
        from aintropy_retrieve.srt import Cue

        video = {"video_id": "v1", "corpus": "long"}
        cues = [Cue(1.0, 2.0, "alpha beta"), Cue(31.0, 32.0, "gamma delta")]
        docs = build_docs([video], {"v1": cues})
        section = [doc for doc in docs if doc.granularity == "section"]
        self.assertEqual(sorted(doc.start for doc in section), [0.0, 30.0])

    def test_distinctive_tokens_drop_the_question_and_the_distractors(self):
        marks = distinctive(_question())
        self.assertIn("copper", marks)
        self.assertIn("rusty", marks)
        self.assertNotIn("green", marks)
        self.assertNotIn("statue", marks)

    def test_a_window_that_only_mentions_the_distractor_is_not_positive(self):
        question = _question()
        docs = [
            _doc("v1:section:0", "v1", "section", ["copper", "rusty"]),
            _doc("v1:section:30", "v1", "section", ["painted"]),
        ]
        kept = positives_for(question, docs, "section")
        self.assertEqual([doc.doc_id for doc in kept], ["v1:section:0"])

    def test_shared_option_words_are_not_a_moment_label(self):
        question = _question()
        question["options"] = [
            {"letter": letter, "body": "statue green", "tokens": tuple(tokenize("statue green"))}
            for letter in ("A", "B", "C", "D")
        ]
        self.assertEqual(distinctive(question), set())
        self.assertEqual(positives_for(question, [], "section"), [])

    def test_bm25_ranks_the_matching_document_first_and_downweights_a_common_term(self):
        rare = _doc("rare", "v", "section", ["zebra"])
        common_docs = [_doc(f"c{i}", "v", "section", ["apple"]) for i in range(8)]
        index = BM25([rare, *common_docs])
        self.assertLess(index.idf["apple"], index.idf["zebra"])
        scores = index.score(["zebra"])
        self.assertGreater(scores[0], scores[1])

    def test_foreign_idf_still_scores_a_term_the_fit_corpus_never_saw(self):
        target = [_doc("t", "v", "section", ["zebra"])]
        fit = [_doc(f"f{i}", "w", "section", ["apple"], corpus="medium") for i in range(4)]
        index = BM25(target, fit)
        self.assertNotIn("zebra", index.idf)
        self.assertGreater(index.score(["zebra"])[0], 0.0)

    def test_reader_abstains_on_a_tie_and_picks_the_mentioned_option(self):
        options = _question()["options"]
        self.assertIsNone(predict(["copper", "painted"], options))
        self.assertEqual(predict(["copper", "rusty"], options), "A")
        self.assertIsNone(predict([], options))

    def test_perfect_ranking_has_hit_one_and_ndcg_one(self):
        self.assertEqual(first_relevant(["b", "a"], {"a"}), 2)
        self.assertEqual(hit_at(1, 5), 1)
        self.assertEqual(hit_at(6, 5), 0)
        self.assertAlmostEqual(ndcg_at(["a", "b"], {"a"}, 10), 1.0)

    def test_stratified_mean_gives_a_small_corpus_the_same_vote_as_a_large_one(self):
        rows = [{"corpus": "short", "scope": "frame", "hit_at_5": 1.0}]
        rows += [{"corpus": "long", "scope": "frame", "hit_at_5": 0.0} for _ in range(40)]
        self.assertAlmostEqual(stratified_mean(rows, "hit_at_5", ["short", "long"]), 0.5)

    def test_scopes_inside_one_corpus_are_equal(self):
        rows = [
            {"corpus": "short", "scope": "frame", "hit_at_5": 1.0},
            {"corpus": "short", "scope": "section", "hit_at_5": 0.0},
            {"corpus": "short", "scope": "section", "hit_at_5": 0.0},
        ]
        self.assertAlmostEqual(stratified_mean(rows, "hit_at_5", ["short"]), 0.5)

    def test_mcc_of_identical_bits_is_one(self):
        self.assertAlmostEqual(mcc([1, 0, 1, 0], [1, 0, 1, 0]), 1.0)
        self.assertIsNone(mcc([1, 1], [0, 1]))

    def test_deploy_keeps_the_lower_regret_unless_the_tie_band_says_otherwise(self):
        systems = {
            "routed": {"conditional_answer_regret": 0.20, "answer_accuracy": 0.40},
            "section": {"conditional_answer_regret": 0.21, "answer_accuracy": 0.55},
            "video": {"conditional_answer_regret": 0.50, "answer_accuracy": 0.90},
        }
        self.assertEqual(choose_deployed(systems), "section")
        systems["section"]["answer_accuracy"] = 0.30
        self.assertEqual(choose_deployed(systems), "routed")
        tied = {
            "routed": {"conditional_answer_regret": 0.20, "answer_accuracy": 0.40},
            "section": {"conditional_answer_regret": 0.20, "answer_accuracy": 0.40},
            "video": {"conditional_answer_regret": 0.20, "answer_accuracy": 0.40},
        }
        self.assertEqual(choose_deployed(tied), "video")

    def test_hard_negatives_exclude_the_source_and_respect_the_cap(self):
        videos = [
            {"video_id": f"v{i}", "corpus": "short" if i < 6 else "long", "sub_category": "News Report"}
            for i in range(12)
        ]
        chosen = hard_negatives("v0", "News Report", videos)
        self.assertEqual(len(chosen), 8)
        self.assertTrue(all(item["video_id"] != "v0" for item in chosen))
        self.assertTrue(any(item["corpus"] == "long" for item in chosen))

    def test_three_duration_corpora_are_required(self):
        from aintropy_retrieve.data import load_corpora

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            qa = root / "qa"
            qa.mkdir()
            row = {
                "video_id": "abc",
                "question_id": "001-1",
                "task_type": "Counting Problem",
                "question": "How many bridges are visible?",
                "options": ["A. One.", "B. Two.", "C. Three.", "D. Four."],
                "answer": "B",
                "duration": "short",
                "domain": "Knowledge",
                "sub_category": "Geography",
            }
            (qa / "test.jsonl").write_text(json.dumps(row) + "\n")
            with self.assertRaises(ValueError):
                load_corpora(root)
            rows = {
                "short": dict(row, duration="short", question_id="001-1"),
                "medium": dict(row, duration="medium", question_id="001-2", video_id="def"),
                "long": dict(row, duration="long", question_id="001-3", video_id="ghi"),
            }
            with (qa / "test.jsonl").open("w") as handle:
                for item in rows.values():
                    handle.write(json.dumps(item) + "\n")
            loaded = load_corpora(root)
            self.assertEqual(set(loaded), {"short", "medium", "long"})
            self.assertEqual(loaded["long"][0]["scope"], "whole_video")


if __name__ == "__main__":
    unittest.main()
