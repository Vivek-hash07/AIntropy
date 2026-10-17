# Nutrition evidence desk

A dietitian searches the nutrition literature with three kinds of line. "Phytates" is a compound name, and the abstract often uses the other name. "Are avocados good for you?" is a question, and those words are not in the paper. "Breast Cancer Cells Feed on Cholesterol" is a headline, and it is both a bag of terms and a claim.

The corpus is [NFCorpus](https://www.cl.uni-heidelberg.de/statnlpgroup/nfcorpus/) in the BEIR packaging: 3,633 PubMed abstracts, and the 323 test queries that NutritionFacts.org wrote as titles. Each abstract keeps a title field and a body field. The grade in the qrels is 1 or 2. This pass does not train a ranker.

## Commands

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m unittest discover -s tests -v
python -m blend_retrieve benchmark
python -m blend_retrieve explain
```

`make setup`, `make test`, `make benchmark`, and `make explain` run the same steps.

`benchmark` downloads the BEIR zip, embeds the abstracts, and writes `results/blend_benchmark.json`. The first run downloads BGE-small and SPLADE. Passage encoding is the slow part, about 24 minutes here, almost all of it SPLADE.

## What gets indexed

BM25 is three indexes. The title, the abstract, and the bag of both. Stopwords are dropped for BM25 and not for the router. k1 is 1.2 and b is 0.75. Lucene's idf. No stemming.

- **best field** is the max of the title score and the abstract score.
- **most fields** is the sum.
- **cross** is the bag.

Dense kNN is `BAAI/bge-small-en-v1.5`. Passages go through `passage_embed`, queries through `query_embed`, which is where fastembed applies BGE's query instruction. The vectors live in a Chroma collection, cosine, and the search is a Chroma query. SPLADE is `prithivida/Splade_PP_en_v1`, passage and query encoders, its own inverted index. Neither model was fine-tuned on this corpus.

Fusion is reciprocal rank, k = 60, over the top 100 of each list.

The router reads the string and nothing else. A question mark or a leading question word is semantic. One token, or any digit, is lexical. Everything else is a hybrid headline. That split is 105, 46, and 172 on this test set. Weights, fixed before the run: lexical is SPLADE 3, best-field BM25 2, dense 1. Semantic is dense 3, SPLADE 2, BM25 1. Hybrid is 1, 1, 1, which is the same list as equal fusion.

The ship rule was fixed first. Highest Hit@5. A gap under 0.01 is broken by nDCG@10.

## Scores

323 queries. Hit@5 is a query with at least one relevant abstract in the top 5. nDCG@10 uses the grades. The interval is a bootstrap over queries, 1000 draws.

| System | Hit@5 | nDCG@10 | MRR |
| --- | ---: | ---: | ---: |
| BM25 title | 0.508 | 0.221 | 0.423 |
| BM25 most fields | 0.622 | 0.308 | 0.512 |
| BM25 best field | 0.635 | 0.311 | 0.523 |
| BM25 abstract | 0.638 | 0.308 | 0.518 |
| BM25 cross (one bag) | 0.641 | 0.313 | 0.528 |
| Dense kNN | 0.650 | 0.339 | 0.536 |
| SPLADE + best field | 0.659 | 0.336 | 0.560 |
| Dense + best field | 0.669 | 0.351 | 0.568 |
| SPLADE | 0.675 | 0.345 | 0.563 |
| Equal fusion of the three | 0.678 | 0.355 | 0.580 |
| Routed | **0.678** | **0.355** | **0.583** |

Routed Hit@5 95% interval: 0.628 to 0.724. nDCG@10 interval: 0.324 to 0.390. The bag's Hit@5 interval is 0.591 to 0.693. The intervals overlap. The point estimate is 219 queries in the top 5 for both fusion rows, and 207 for the bag (0.641). SPLADE alone is 218. Fusion adds one hit and moves nDCG from 0.345 to 0.355.

Equal fusion and the router have the same Hit@5, because the hybrid slice is 172 of the 323 queries and the hybrid weights are equal fusion. The tie break is nDCG, 0.3555 against 0.3551. That is not a product decision. The router does move the question slice: semantic nDCG is 0.430 against 0.421 for equal fusion and 0.416 for dense alone. On one-word queries it does not: lexical nDCG is 0.398 against 0.400 for equal fusion. Same 68 hits either way.

Best field does not win here. The paper's best-field result was on a corpus whose fields were the ones a question names. These queries are headlines, and the relevant text is the abstract. A title score can outrank the abstract and the max then keeps the wrong field. The bag, which lets the abstract keep its term frequency, is the BM25 that should be in the fusion. Title alone is the miss: Hit@5 0.508.

| Route | n | Bag Hit@5 | Dense Hit@5 | SPLADE Hit@5 | Routed Hit@5 | Routed nDCG |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lexical | 105 | 0.638 | 0.619 | 0.648 | 0.648 | 0.398 |
| Semantic | 46 | 0.804 | 0.891 | 0.848 | 0.870 | 0.430 |
| Hybrid | 172 | 0.599 | 0.605 | 0.645 | 0.645 | 0.310 |

Questions are where the dense index earns the extra weight. One-word queries are where SPLADE's expansion earns it, and BM25 is already close. Headlines are where a single list is not enough, and they are half the test set.

Lookup after the vectors exist is 1.1 ms median for the three BM25 indexes together, 1.5 ms for the Chroma query, 1.5 ms for the SPLADE inverted index. Those numbers are not the online cost. Query encoding was batched before the loop. Building the passage vectors took 1,420 seconds.

## Limitations

The test queries are short. The median is two tokens, and the longest is twelve. A router built for paragraph questions has little room to work, which is why it ties equal fusion on Hit@5.

nDCG's interval for the routed list still covers the bag. Shipping the blend is the pre-registered rule applied to the point estimate, not a claim that 323 queries separated them.

SPLADE and BGE are general English models. A medical synonym that neither model expands is still a miss. There is no learned sparse model trained on this corpus, and no ELSER service behind the SPLADE row.

Chroma's HNSW is approximate. `search_ef` is 1,000 on 3,633 vectors, so the dense list is close to exact and not guaranteed.

Per-route scores: `results/blend_benchmark.json`.
