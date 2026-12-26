# E8 — Original-language similarity by chunking level, and fused

Claude's lane in round 2, the successor to round 1's E3/E4. Generated from the CSVs by [`src/e8_report.py`](../src/e8_report.py); no figure below is transcribed by hand.

Benchmark: OpenBible cross-references, votes ≥ 5, 1000 queries per corpus, seed 42, query verse masked. Metrics at k=10. Fusion is RRF with k=60. Intervals are paired bootstrap, 1000 resamples, seed 42. Whole run: 68.7 s on an 8 GB Apple M1, vectors read from Gemini's UpCloud L40S run.

## What E8 decides

**1. Chunk at the verse level, and only the verse level.** Every single window and pericope row in every corpus is significantly *worse* than its own model's verse row. There is no corpus, model or metric where a larger chunk helps original-language similarity. The reason is structural: a window or pericope vector averages several verses, so the lexical signal the cross-reference benchmark rewards is diluted by neighbouring material.

**2. Fusing TF-IDF with the neural model helps in Hebrew, not in Greek.** This is the round-2 question the deliverable asks ("does fusing TF-IDF with SPhilBERTa or BEREL beat TF-IDF alone?") and the answer is split:

| Corpus | Fusion | Recall@10 | vs TF-IDF alone, 95% interval | Verdict |
|---|---|---|---|---|
| Hebrew OT (WLC) | L + M3 (BEREL 3.0), verse | 0.2223 | +0.0295 [+0.0153, +0.0435] | **use it** |
| Greek NT (SBLGNT) | L + M2 (SPhilBERTa), verse | 0.2139 | +0.0094 [-0.0032, +0.0216] ns | **not worth it** |

In Hebrew, L + BEREL at verse level reaches 0.2223, a gain of +0.0295 over TF-IDF alone whose interval excludes zero. In the Greek NT the same recipe with SPhilBERTa gains only +0.0094, interval [-0.0032, +0.0216] — it crosses zero, so by the round-2 decision rule it is not recommended. Keep the Greek side on TF-IDF alone and spend the complexity budget on Hebrew.

**3. Fusing *across levels* is a mistake.** Having established that windows and pericopes lose, folding them into the fusion drags it back down:

| Corpus | Verse-only fusion | All-three fusion | Δ |
|---|---|---|---|
| Hebrew OT (WLC) | 0.2223 | 0.1593 | -0.0630 |
| Greek NT (SBLGNT) | 0.2139 | 0.1983 | -0.0156 |
| Greek NT+LXX (SBLGNT+Swete) | 0.1388 | 0.1426 | +0.0038 |

The one exception is the NT+LXX corpus, where no TF-IDF index exists and the fusion is two neural models instead; there the all-levels variant is a hair ahead of verse-only, within noise of it.

## Results

### Hebrew OT (WLC)

1000 queries sampled from 12730 eligible; index holds 23213 verses; 5.627 cross-reference targets per query on average.

| Model | Level | Vectors | Recall@10 | Capped@10 | HitRate@10 | Δ vs M1 verse [95%] | Δ vs reference [95%] |
|---|---|---|---|---|---|---|---|
| L (Strong's TF-IDF) | verse | 23213 | 0.1929 | 0.1991 | 0.4090 | +0.0571 [+0.0409, +0.0745] | _(reference)_ |
| L (Strong's TF-IDF) | window | 11280 | 0.1019 | 0.1057 | 0.2310 | -0.0339 [-0.0513, -0.0167] | -0.0909 [-0.1096, -0.0731] |
| L (Strong's TF-IDF) | pericope | 4345 | 0.0525 | 0.0544 | 0.1120 | -0.0833 [-0.1015, -0.0652] | -0.1403 [-0.1614, -0.1196] |
| M3 (BEREL 3.0) | verse | 23213 | 0.1684 | 0.1753 | 0.3750 | +0.0326 [+0.0174, +0.0479] | -0.0244 [-0.0417, -0.0058] |
| M3 (BEREL 3.0) | window | 11280 | 0.0796 | 0.0830 | 0.1910 | -0.0562 [-0.0735, -0.0385] | -0.1132 [-0.1333, -0.0937] |
| M3 (BEREL 3.0) | pericope | 3622 | 0.0379 | 0.0397 | 0.0930 | -0.0979 [-0.1161, -0.0794] | -0.1549 [-0.1760, -0.1350] |
| M1 (bge-m3) | verse | 23213 | 0.1358 | 0.1405 | 0.3200 | _(reference)_ | -0.0571 [-0.0745, -0.0409] |
| M1 (bge-m3) | window | 11280 | 0.0747 | 0.0776 | 0.1910 | -0.0612 [-0.0770, -0.0455] | -0.1182 [-0.1369, -0.0999] |
| M1 (bge-m3) | pericope | 4345 | 0.0372 | 0.0390 | 0.0910 | -0.0986 [-0.1152, -0.0803] | -0.1557 [-0.1771, -0.1359] |
| L + M3 (BEREL 3.0) | verse (RRF verse) | — | **0.2223** | 0.2300 | 0.4510 | +0.0865 [+0.0688, +0.1037] | +0.0295 [+0.0153, +0.0435] |
| L + M3 (BEREL 3.0) | all_three (RRF all 3 levels) | — | 0.1593 | 0.1654 | 0.3530 | +0.0235 [+0.0069, +0.0402] | -0.0336 [-0.0496, -0.0185] |

Best in this corpus: **L + M3 (BEREL 3.0), verse** at Recall@10 0.2223.

### Greek NT (SBLGNT)

1000 queries sampled from 6297 eligible; index holds 7911 verses; 11.299 cross-reference targets per query on average.

| Model | Level | Vectors | Recall@10 | Capped@10 | HitRate@10 | Δ vs M1 verse [95%] | Δ vs reference [95%] |
|---|---|---|---|---|---|---|---|
| L (Strong's TF-IDF) | verse | 7911 | 0.2046 | 0.2407 | 0.6490 | +0.0650 [+0.0512, +0.0794] | _(reference)_ |
| L (Strong's TF-IDF) | window | 3720 | 0.1217 | 0.1448 | 0.4280 | -0.0178 [-0.0325, -0.0019] | -0.0829 [-0.0997, -0.0650] |
| L (Strong's TF-IDF) | pericope | 3394 | 0.1122 | 0.1332 | 0.3990 | -0.0274 [-0.0427, -0.0110] | -0.0924 [-0.1089, -0.0747] |
| M2 (SPhilBERTa) | verse | 7911 | 0.1566 | 0.1869 | 0.5570 | +0.0170 [+0.0047, +0.0293] | -0.0480 [-0.0630, -0.0327] |
| M2 (SPhilBERTa) | window | 3720 | 0.1118 | 0.1331 | 0.4080 | -0.0278 [-0.0428, -0.0116] | -0.0928 [-0.1101, -0.0734] |
| M2 (SPhilBERTa) | pericope | 1535 | 0.0753 | 0.0912 | 0.3010 | -0.0642 [-0.0813, -0.0474] | -0.1292 [-0.1472, -0.1104] |
| M1 (bge-m3) | verse | 7911 | 0.1396 | 0.1671 | 0.5190 | _(reference)_ | -0.0650 [-0.0794, -0.0512] |
| M1 (bge-m3) | window | 3720 | 0.1115 | 0.1326 | 0.4080 | -0.0280 [-0.0421, -0.0133] | -0.0931 [-0.1103, -0.0756] |
| M1 (bge-m3) | pericope | 3394 | 0.1046 | 0.1246 | 0.3840 | -0.0350 [-0.0500, -0.0196] | -0.1000 [-0.1174, -0.0827] |
| L + M2 (SPhilBERTa) | verse (RRF verse) | — | **0.2139** | 0.2544 | 0.6780 | +0.0744 [+0.0599, +0.0886] | +0.0094 [-0.0032, +0.0216] ns |
| L + M2 (SPhilBERTa) | all_three (RRF all 3 levels) | — | 0.1983 | 0.2341 | 0.6170 | +0.0587 [+0.0431, +0.0742] | -0.0063 [-0.0210, +0.0098] ns |

Best in this corpus: **L + M2 (SPhilBERTa), verse** at Recall@10 0.2139.

### Greek NT+LXX (SBLGNT+Swete)

1000 queries sampled from 6600 eligible; index holds 30602 verses; 13.194 cross-reference targets per query on average.

> No TF-IDF row: Swete's Septuagint has no openly licensed Strong's lemma mapping, so round 2 drops the LXX from the `L` baseline. The second reference column is SPhilBERTa at verse level instead.

| Model | Level | Vectors | Recall@10 | Capped@10 | HitRate@10 | Δ vs M1 verse [95%] | Δ vs reference [95%] |
|---|---|---|---|---|---|---|---|
| M2 (SPhilBERTa) | verse | 30602 | 0.1219 | 0.1480 | 0.4870 | +0.0056 [-0.0077, +0.0164] ns | _(reference)_ |
| M2 (SPhilBERTa) | window | 14591 | 0.0898 | 0.1095 | 0.3610 | -0.0265 [-0.0410, -0.0136] | -0.0321 [-0.0461, -0.0181] |
| M2 (SPhilBERTa) | pericope | 6159 | 0.0622 | 0.0764 | 0.2810 | -0.0541 [-0.0700, -0.0389] | -0.0597 [-0.0749, -0.0455] |
| M1 (bge-m3) | verse | 30602 | 0.1163 | 0.1433 | 0.4690 | _(reference)_ | -0.0056 [-0.0164, +0.0077] ns |
| M1 (bge-m3) | window | 14591 | 0.0955 | 0.1183 | 0.3880 | -0.0208 [-0.0349, -0.0073] | -0.0264 [-0.0401, -0.0107] |
| M1 (bge-m3) | pericope | 17433 | 0.0866 | 0.1088 | 0.3700 | -0.0297 [-0.0446, -0.0160] | -0.0353 [-0.0499, -0.0208] |
| M2 (SPhilBERTa) + M1 (bge-m3) | verse (RRF verse) | — | 0.1388 | 0.1698 | 0.5420 | +0.0225 [+0.0128, +0.0312] | +0.0170 [+0.0084, +0.0266] |
| M2 (SPhilBERTa) + M1 (bge-m3) | all_three (RRF all 3 levels) | — | **0.1426** | 0.1749 | 0.5370 | +0.0263 [+0.0123, +0.0397] | +0.0208 [+0.0075, +0.0353] |

Best in this corpus: **M2 (SPhilBERTa) + M1 (bge-m3), all_three** at Recall@10 0.1426.

`ns` marks an interval that includes zero. The reference column is TF-IDF at verse level where TF-IDF exists, SPhilBERTa at verse level otherwise.

## Thematic parallels: nothing works yet

The spec added 30 hand-picked thematic parallels that share no Strong's numbers with their targets, precisely because the cross-reference benchmark rewards lexical overlap. The result is a clean negative:

| Retrieval | HitRate@10 | Hits |
|---|---|---|
| L (Strong's TF-IDF), verse | 0.0000 | 0/30 |
| Neural (BEREL / SPhilBERTa), verse | 0.0667 | 2/30 |
| M1 (bge-m3), verse | 0.0333 | 1/30 |
| L + neural, RRF verse | 0.0333 | 1/30 |
| Neural, pericope as query | 0.1000 | 3/30 |

TF-IDF scores exactly **0/30**, which is the construction working as intended rather than a bug: with no shared Strong's number there is nothing for a bag-of-lemmas to match on. But the neural models barely do better. The hits were:

| Pair | Query | Targets | Found by |
|---|---|---|---|
| TP01 | `Isa.53.5` | `Isa.53.3`, `Isa.53.7`, `Isa.53.4`, `Isa.53.8` | neural verse, M1, L+neural fused, neural pericope |
| TP17 | `1Thess.5.17` | `Rom.12.12`, `Col.4.2`, `Luke.21.36` | neural verse |
| TP22 | `Phil.4.4` | `1Thess.5.17`, `Jas.1.2`, `Jas.1.3` | neural pericope |
| TP27 | `Matt.7.1` | `Rom.2.2`, `Luke.6.41`, `Rom.14.11` | neural pericope |

And one of those is not really a win: TP01's targets are the verses immediately around `Isa.53.5`, which any model retrieves from shared context, not from grasping the theme. Using the surrounding pericope as the query is the best of a bad set at 0.1000 — the only place in E8 where a larger chunk helps anything, and it is still three hits out of 30.

**Read this as a scope limit, not a tuning problem.** Step 4 of the pipeline — "where else does similar wording occur" — is well served by verse-level TF-IDF, fused with BEREL in Hebrew. The different question "where else does this *idea* occur, in different words" is not answered by any model, level or fusion measured here. A product that promises it would need a different mechanism: a curated cross-reference set, or a cross-lingual hop through the translation index, which E7 shows is the one step that does work well.

## NT → LXX quotation check

5/5 for SPhilBERTa and 5/5 for bge-m3, in the top 10 of the Swete LXX verse index:

| Quotation | Expected | M2 rank | M1 rank |
|---|---|---|---|
| Matthew 1:23 -> Isaiah 7:14 | `Isa.7.14` | 1 | 1 |
| Romans 4:3 -> Genesis 15:6 | `Gen.15.6` | 4 | 1 |
| Hebrews 10:5-7 -> Psalm 40:6-8 (LXX 39:7-9) | `Ps.39.7;Ps.39.8;Ps.39.9` | 7 | 1 |
| Acts 2:17 -> Joel 3:1 (LXX / Swete Joel 2:28) | `Joel.2.28` | 1 | 1 |
| Matthew 4:4 -> Deuteronomy 8:3 | `Deut.8.3` | 1 | 1 |

bge-m3 puts all five at rank 1; SPhilBERTa misses rank 1 on two of them (Romans 4:3 → Genesis 15:6 at 4, Hebrews 10:5-7 → Psalm 39:7-9 at 7) while still landing inside the top 10. Round 1 found the same pattern on a smaller check, and it is consistent with E8's NT+LXX rows, where SPhilBERTa's NT advantage does not carry into the Septuagint.

## Method notes

**Chunk file per model.** Each index was embedded from its own tokenizer's chunk file, because the long-pericope split threshold is counted with the model's own tokenizer. The pericope counts therefore diverge and the chunk file has to be chosen per model, or every pericope row is scored against the wrong chunks:

| Corpus | xlmr pericopes | model-specific |
|---|---|---|
| `wlc` | 4345 | 3622 (BEREL) |
| `sblgnt` | 3394 | 1535 (SPhilBERTa) |
| `lxx-swete` | 14039 | 4624 (SPhilBERTa) |

Verse and window counts are identical across tokenizers, so only pericope and all-levels rows were at risk. The mapping used here is `L` → `xlmr`, `bge-m3` → `xlmr`, `sphilberta` → `sphilberta`, `berel-3.0` → `berel`, and `Index.__init__` asserts that the vector count equals the chunk count so a future mismatch fails loudly instead of scoring silently.

**Query construction.** A query verse is looked up in the index being tested: at verse level that is one chunk, at window and pericope level the chunk(s) containing it, averaged and renormalised. Hits are expanded back to verses, keeping the best score per verse, and the query verse itself is masked. This matches round 1's E3 so the two rounds stay comparable.

**Adjacent verses are not excluded.** Only the query verse is masked, so a cross-reference pointing at a neighbour counts as a hit. That is how round 1 scored it and how OpenBible's data is actually shaped, but it does inflate window and pericope rows relative to a stricter mask — which makes those rows' losses to verse-only more striking, not less.

## Limitations

- **One benchmark, one notion of similar.** OpenBible cross-references encode what editors thought worth linking, which correlates with shared vocabulary. The thematic set above is the attempt to measure the other notion, and it shows how differently the models behave once lexical overlap is removed.
- **The NT+LXX rows are not strictly comparable to the NT rows**: the index is nearly four times larger (30602 vs 7911 verses), so recall falls for reasons that have nothing to do with the models.
- **No TF-IDF on the LXX**, by licence. If an openly licensed LXX lemma source appears, the strongest E8 result (verse-level lexical retrieval) could extend to the Septuagint and should be re-measured.
- **No Hungarian or English rows.** E8 is original-language only; the translation side is E6/E7.
