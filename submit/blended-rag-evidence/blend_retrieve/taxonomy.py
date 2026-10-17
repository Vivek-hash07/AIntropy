"""Constants fixed before the NFCorpus run.

The route rules and the fusion weights are a reading of the query, not a
search over the test qrels. A one-word nutrient is a lexical lookup. A
question is a paraphrase. A headline is both.
"""

from __future__ import annotations

K1 = 1.2
B = 0.75
RRF_K = 60
TOP_K = 100
EVAL_K = (5, 10)
N_BOOT = 1000
SEED = 42
TIE = 0.01

DENSE_MODEL = "BAAI/bge-small-en-v1.5"
SPARSE_MODEL = "prithivida/Splade_PP_en_v1"
CHROMA_COLLECTION = "nfcorpus-passages"

# fastembed applies the BGE query instruction inside query_embed.
# passage_embed does not. The strings here are the model ids only.

ZIP_URL = "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/nfcorpus.zip"

QUESTION_START = frozenset(
    {
        "how",
        "does",
        "do",
        "what",
        "why",
        "can",
        "is",
        "are",
        "should",
        "which",
        "did",
        "who",
        "whom",
        "was",
        "were",
    }
)

# Reciprocal-rank weights. A lexical query leans on SPLADE expansion,
# because the abstract often uses the other name of the same compound.
# A question leans on the dense index. A headline uses all three.
WEIGHTS = {
    "lexical": {"bm25_best": 2.0, "splade": 3.0, "dense": 1.0},
    "semantic": {"bm25_best": 1.0, "splade": 2.0, "dense": 3.0},
    "hybrid": {"bm25_best": 1.0, "splade": 1.0, "dense": 1.0},
}

STOPWORDS = frozenset(
    """
    a an the of and or to for in on at by from with as is are was were be
    been being it its this that these those into over under about than then
    not no nor but if so such than too very can may just than via per
    do does did doing done have has had having you your we our they their
    i me my what which who whom how why when where there here than
    """.split()
)
