# 4. Evaluation

Three rounds of experiments decided the design. The full reports are in [`docs/research`](../research/).

| Round | Question | Report |
|---|---|---|
| 1 | Which models work for Hungarian, English, Greek and Hebrew? | [report_round1.md](../research/report_round1.md) |
| 2 | Which model and chunk level answer real questions? | [report_round2.md](../research/report_round2.md) |
| 3 | Which pipeline steps earn their place? | [report.md](../research/report.md) |

## How we measure

- **198 questions**, 99 Hungarian and 99 English, tagged narrow or broad, with expected verses: [`questions_reviewed.csv`](../../evaluation/data/questions_reviewed.csv).
- **Metrics:** Recall@10, PrimaryHit@5 (is a verse that really answers it in the first five?), MRR, GroupCoverage@10.
- **Decision rule:** a change is adopted only if some type of question gains significantly and none loses significantly, using paired bootstrap intervals with 1,000
  resamples and seed 42.
- **Reports are generated from the CSV files**, so a number in the text cannot drift from the measurement.

## What was kept and what was rejected

| Idea | Result | Decision |
|---|---|---|
| Fuse verse + window + section | broad HitRate@5 0.40 → 0.88 | kept |
| Equal weights on Hungarian | narrow PrimaryHit@5 −0.068, significant | rejected, weighted 0.5 / 0.25 / 0.25 instead |
| Sections alone | loses everywhere | rejected |
| Reference in the verse text | −21 % to −46 % cross-book recall | rejected |
| bge-m3 sparse weights | −0.093 on Hungarian → BSB | rejected |
| BM25 with full weight | Recall@10 0.500 → 0.453 | rejected in round 3, later adopted with low weight ([hybrid search](08-hybrid-search.md)) |
| Cross-encoder reranker | broad PrimaryHit@5 −0.16, 1.1 s | rejected |
| Strong's TF-IDF for "similar verses in Greek or Hebrew" | beats every embedding model | kept |
| Embeddings for parallels that share no words | 3 of 30 at best | replaced by cross-references in the graph |
| Removing Greek accents | SPhilBERTa Recall@1 0.877 → 0.442 | never do it |

## Current scores

The 198 questions through the whole API ([`pipeline/scripts/run_benchmark.py`](../../pipeline/scripts/run_benchmark.py)):

| | Recall@10 | PrimaryHit@5 | MRR |
|---|---|---|---|
| Vectors and titles | 0.542 | 0.869 | 0.741 |
| **Plus keywords (current default)** | **0.587** | **0.904** | **0.782** |

## Read these numbers with care

- The question set was reviewed by an AI, not yet signed off by a person. **Treat all round 2 and 3 figures as provisional.**
- The keyword weights were tuned on the same 198 questions they are reported on.
- Tests for named passages, people and the router were written by the same author as the data, so they are upper estimates.
- Mistakes found along the way, and how each was corrected, are listed in [PROJECT_HISTORY.md, part 7](../history/PROJECT_HISTORY.md#7-corrections-retractions-and-disputes).

Next: [word mapping](05-word-mapping.md)
