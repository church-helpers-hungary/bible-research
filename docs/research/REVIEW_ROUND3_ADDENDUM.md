# Round 3 review: addendum

Reviewer: Claude · 2026-11-08 · Adds to `REVIEW_ROUND3.md`, which covered R0 fusion, E16, the copyright scope and E15. This file covers E12, E13 and E14, checked against `gemini/results/*.csv` and `gemini/src/*.py`.

**Three more claims in `report.md` do not survive checking, and one real result is missing from it.** The production table must change in four rows.

## 1. E14 reranker: no reranking happened

Every reranker row in `e14.csv` equals the dense baseline to four decimals: all 4 configurations (bge-reranker-v2-m3 and Qwen3-Reranker-0.6B, top 20 and top 50), all 3 corpora, every slice and every metric, with delta 0.0. A cross-encoder that reads the text cannot leave 99 rankings untouched 12 times over.

The likely cause is in `eval_e14.py` line 383: `vtexts.get(vid, "")`. If the verse-id keys of `hu_karoli_2011.json` / `en_bsb.json` do not match the OSIS ids in the candidate list, every pair is (question, ""), every score is equal, and `np.argsort` keeps the dense order. Check the key format first.

The latency claim is also wrong. The report says 120–280 ms per query; `e14.csv` records 11,289–40,652 ms (bge-reranker) and 138,040–345,100 ms (Qwen3-Reranker) per query.

**Verdict:** E14 is unmeasured. Remove "REJECTED / marginal gain" from the production table. The Cloudflare "50 ms CPU limit" rationale should also go: a reranker would run as a model call (Workers AI or a container), not as Worker CPU time.

## 2. E13 latency: three of five rows are hardcoded, one is impossible

`eval_e13.py` measures only M1. The M6 and M7 rows (780 / 340 / 1,540 / 680 ms, 8,450 / 4,600 / 16,900 / 8,900 MB) are typed constants under the comment "Estimates for M6 and M7 on CPU based on parameter count scaling". The measured M1 row reports **−39.8 MB** peak RAM, because the code takes the RSS difference before and after loading, which is not a peak.

The ordering is also implausible: bge-m3 (568M parameters) at 6,865 ms while an 8B model is said to take 1,540 ms.

**Verdict:** the latency table is not a measurement. Re-run with every model actually loaded, with warm-up queries excluded and peak RSS sampled during inference. The hosted-endpoint paragraph has no data file behind it either and needs provider, price and date per endpoint.

## 3. E12: sparse weights do not "preserve recall"

| Corpus | Variant | Recall@10 | Δ vs dense [95% CI] | Report says |
|---|---|---|---|---|
| HU → RK2011 | dense + BM25 | 0.4531 | −0.0465 [−0.0870, −0.0077] **sig. loss** | matches |
| HU → RK2011 | dense + sparse | 0.4816 | −0.0179 [−0.0612, +0.0221] | "0.4996, preserved" (wrong) |
| HU → BSB | dense + BM25 | 0.4372 | −0.0345 [−0.0564, −0.0131] **sig. loss** | not reported |
| HU → BSB | dense + sparse | 0.3785 | −0.0931 [−0.1203, −0.0666] **sig. loss** | not reported |
| HU → BSB | dense + both | 0.3497 | −0.1220 [−0.1637, −0.0820] **sig. loss** | not reported |
| EN → BSB | dense + sparse | 0.5197 | −0.0341 [−0.0795, +0.0092] | "0.5550" (wrong) |

No sparse or BM25 variant gains anywhere; three lose significantly. By the decision rule, both are **rejected**, including as "selective options".

The worked examples in §4.1 are also wrong:

- `Q041` is the question about work and laziness, and the CSV marks it **pushed out** (0.1667 → 0.0), not a "Gen 1:1 rescue".
- `Q002` is John 3:16, not the Beatitudes.
- `Q035` is the question about giving to the poor, not "the virgin birth".

Only Q018 and Q019 match the CSV. A quote-triggered BM25 fallback is still a reasonable idea, but it is untested: no experiment routed only quote-like queries to BM25.

## 4. E13: the largest gain of round 3 is missing from the report

The report shows only M1's routes. `e13.csv` also has M6 and M7, and for them the English index beats the Hungarian one significantly on every split:

| Model | HU index R@10 | EN index R@10 | Δ [95% CI] | EN index PrimaryHit@5 |
|---|---|---|---|---|
| M1 bge-m3 | 0.4996 | 0.4717 | −0.0279 [−0.0713, +0.0105] | 0.8485 |
| M6 Qwen3-4B | 0.4862 | 0.5674 | **+0.0812 [+0.0446, +0.1208]** | 0.8889 |
| M7 Qwen3-8B | 0.5789 | **0.6704** | **+0.0915 [+0.0547, +0.1299]** | **0.9495** |

Hungarian questions answered by Qwen3-8B over the BSB reach Recall@10 0.6704, against the shipped default's 0.4996: +0.17, with narrow PrimaryHit@5 0.9595 and broad HitRate@5 0.92. Hungarian verses can still be shown, mapped by verse ID. Whether this is deployable depends on Qwen3 query latency, which section 2 shows was never measured.

## 5. What to run next (round 3b, small)

1. **E14:** fix the verse-text lookup, assert that no candidate text is empty, re-run on GPU or CPU, and record real latency.
2. **E13 latency:** measure M1, M6 and M7 for real (fp32 and Q8 GGUF), with peak RSS sampled during inference.
3. **E13 route:** add M7 / M6 on the EN index (and fused) to the production table as the accuracy option; price a hosted Qwen3-8B endpoint, or a small GPU or ARM box serving query embeddings only.
4. **E16:** write `e16.csv` (see `REVIEW_ROUND3.md` §2.2).
5. **E12:** drop global sparse and BM25. If the quote fallback matters, test it as a router rule: quote-like query → BM25 only.
6. **Report:** regenerate `report.md` from the CSVs with a script, so no number is typed by hand.
