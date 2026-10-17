import json
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from blend_retrieve.bm25 import BM25
from blend_retrieve.fuse import rrf, route
from blend_retrieve.load import load_corpus, load_qrels, load_test_queries
from blend_retrieve.metrics import graded_ndcg, per_query, ship
from blend_retrieve.taxonomy import B, K1
from blend_retrieve.tokenize import tokenize


class BlendTests(unittest.TestCase):
    def test_router_covers_the_three_shapes(self):
        self.assertEqual(route("Phytates"), "lexical")
        self.assertEqual(route("Vitamin D3"), "lexical")
        self.assertEqual(route("Are avocados good for you?"), "semantic")
        self.assertEqual(route("How long to detox from fish before pregnancy?"), "semantic")
        self.assertEqual(route("Breast Cancer Cells Feed on Cholesterol"), "hybrid")

    def test_question_wins_over_a_digit(self):
        self.assertEqual(route("Is vitamin D3 preferable to D2?"), "semantic")

    def test_bm25_matches_the_lucene_formula(self):
        docs = [("alpha",), ("alpha", "alpha", "beta")]
        index = BM25(docs, k1=K1, b=B)
        scores = index.score(("alpha",))
        idf = math.log(1.0 + (2 - 2 + 0.5) / (2 + 0.5))
        avgdl = 2.0

        def expected(tf: float, dl: float) -> float:
            norm = K1 * (1.0 - B + B * dl / avgdl)
            return idf * (tf * (K1 + 1.0)) / (tf + norm)

        self.assertAlmostEqual(scores[0], expected(1, 1))
        self.assertAlmostEqual(scores[1], expected(2, 3))

    def test_stopwords_are_dropped_for_bm25_only(self):
        self.assertEqual(tokenize("Are avocados good for you?", drop_stop=True), ("avocados", "good"))
        self.assertIn("are", tokenize("Are avocados good for you?", drop_stop=False))

    def test_rrf_prefers_the_document_both_lists_rank(self):
        order = rrf([(["d1", "d2"], 1.0), (["d2", "d3"], 1.0)], k=60)
        self.assertEqual(order[0], "d2")
        self.assertEqual(order, ["d2", "d1", "d3"])

    def test_weight_zero_drops_a_list(self):
        order = rrf([(["d1"], 0.0), (["d2"], 1.0)], k=60)
        self.assertEqual(order, ["d2"])

    def test_graded_ndcg_is_one_for_the_ideal_order(self):
        grades = {"a": 2, "b": 1}
        self.assertAlmostEqual(graded_ndcg(["a", "b"], grades, 10), 1.0)
        self.assertLess(graded_ndcg(["b", "a"], grades, 10), 1.0)

    def test_hit_ignores_grade_zero_and_ship_breaks_ties_on_ndcg(self):
        scores = per_query(["miss", "hit"], {"hit": 1})
        self.assertEqual(scores["hit5"], 1.0)
        self.assertAlmostEqual(scores["rr"], 0.5)
        winner = ship(
            [
                {"name": "a", "hit5": 0.50, "ndcg10": 0.10},
                {"name": "b", "hit5": 0.495, "ndcg10": 0.40},
                {"name": "c", "hit5": 0.20, "ndcg10": 0.90},
            ]
        )
        self.assertEqual(winner, "b")

    def test_loader_reads_a_fixture_and_strips_crlf(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "corpus.jsonl").write_text(
                json.dumps({"_id": "MED-1", "title": "Iron", "text": "Coffee blocks absorption."}) + "\n",
                encoding="utf-8",
            )
            (folder / "queries.jsonl").write_text(
                "\n".join(
                    [
                        json.dumps({"_id": "Q1", "text": "Does coffee block iron?"}),
                        json.dumps({"_id": "Q-train", "text": "ignored"}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            qrels = folder / "qrels"
            qrels.mkdir()
            (qrels / "test.tsv").write_text(
                "query-id\tcorpus-id\tscore\r\nQ1\tMED-1\t2\r\n",
                encoding="utf-8",
            )
            docs = load_corpus(folder)
            queries = load_test_queries(folder)
            grades = load_qrels(folder)
            self.assertEqual(docs[0]["id"], "MED-1")
            self.assertEqual([row["id"] for row in queries], ["Q1"])
            self.assertEqual(grades["Q1"]["MED-1"], 2)

    def test_best_field_keeps_a_title_hit_the_long_abstract_dilutes(self):
        titles = [("zebra",), ("other",)]
        texts = [("note",), ("zebra",) + ("filler",) * 30]
        title_scores = BM25(titles).score(("zebra",))
        text_scores = BM25(texts).score(("zebra",))
        best = np.maximum(title_scores, text_scores)
        self.assertGreater(text_scores[1], text_scores[0])
        self.assertGreater(best[0], best[1])


if __name__ == "__main__":
    unittest.main()
