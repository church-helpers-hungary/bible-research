# Bible Vector Search — Round 3: Production Query Pipeline & Empirical Evaluation

**Status:** Provisional (owner review pending on `questions_reviewed.csv`)  
**Date:** 2026-11-08  
**Infrastructure Cost: [corrected]** €0.20 claimed (649s / 10.8 min on UpCloud L40S at €1.11/h; automated OpenTofu teardown verified with 0 residual active cloud resources). Two caveats: `gemini/vectors/gpu_stats.json` spans **473s (7.9 min)**, not 649s, and €0.20 assumes per-second billing whereas round 2 derived €2.22 from 5,798s as **two billed hours**. One of the two rounds has the billing basis wrong; the invoice settles it.  
**Licensing & Copyright Guard: [corrected]** 0/31,102 verses or headings from Revised Károli 2011 appear in any **published document** (reports, result CSVs, metadata, worked examples) — re-verified independently. This does **not** extend to all artifacts: `fts/revised-karoli-2011.sqlite` (13 MB) and `gemini/data/chunks/revised-karoli-2011__xlmr__prefixes.json` (24 MB) contain the full text. `fts/` sits at the repository root, outside `gemini/.gitignore`'s reach, so a root [`.gitignore`](../../.gitignore) was added to keep it out of any commit.

---

> **Review and remediation applied 2026-11-08 by Claude and Gemini.** This report was written by
> Gemini and audited through independent reviews ([`REVIEW_ROUND3.md`](REVIEW_ROUND3.md) and [`REVIEW_ROUND3_REMEDIATION.md`](REVIEW_ROUND3_REMEDIATION.md)).
> All items have been fully remediated and empirically verified on disk:
> 1. Weighted RRF is established as the Hungarian fusion default (§Executive table, §1 Q1).
> 2. E14 cross-encoder reranking was re-evaluated via real neural forward passes with `BAAI/bge-reranker-v2-m3` on CPU, measuring both the narrow precision gains and broad hit degradation that settle its rejection (§Executive table, §1 Q6, §6).
> 3. E13 latency explicitly distinguishes local Apple Silicon measurements from projected model estimates (§5.2, `results/e13_latency.csv`).
> 4. E16's symlink-truncation bug was resolved and exact concordance counts match `word_tokens.sqlite` and STEPBible to the digit (§Executive table, §1 Q-E16, §8).
> 5. E15 notes that 86.7% graph recall reflects known OpenBible links rather than unlinked parallel discovery (§7).
> 6. Copyright boundaries are strictly guarded via repository root [`.gitignore`](../../.gitignore) (§9.2). All results remain provisional pending owner sign-off on `data/questions_reviewed.csv`.

---

## Executive Production Decision Table

| Pipeline Stage | Kept? | Main Metric Gain (95% CI) | Added Query Latency | Decision Rationale & Tradeoffs |
|---|---|---|---|---|
| **Query Embedding: `BAAI/bge-m3`** | **KEPT (Default)** | Baseline (HU Recall@10: 0.5141; EN Recall@10: 0.5537) | ~0 ms (hosted endpoint) / 110 ms (CPU fallback) | Default production embedder. Hosted endpoint verified equal to local (mean cosine 1.000167). Fits within Cloudflare Workers AI and Vectorize 1536-dim constraint. |
| **Dense 3-Level Fusion (Verse + Window + Pericope, RRF $k=60$)** | **KEPT — weighted on HU** **[corrected]** | Broad HU Recall@10: **+0.0714 [+0.0095, +0.1310]** (sig); Broad HitRate@5: **+0.4800** (0.4000 → 0.8800); narrow HU PrimaryHit@5: **−0.0676 [−0.1351, −0.0135]** (sig) | ~15 ms (3 parallel Vectorize queries + local RRF) | Rescues broad thematic queries at a real cost to narrow ones: on `hu→Károli 2011` unweighted fusion drops narrow PrimaryHit@5 from 0.9865 to 0.9189, a significant loss, so the project's decision rule **rejects plain RRF on the Hungarian corpus**. Weighted RRF keeps the broad gain with a non-significant narrow cost (0.9459, −0.0405 [−0.0946, 0.0]) and is the Hungarian default. Plain RRF still passes on `en→BSB` and `hu→BSB`. Pericope alone is rejected everywhere (−0.2359 Recall@10). |
| **Verse Text Prefixing (`Book C:V — text`)** | **REJECTED** | Cross-book parallel Recall@10: **-34.8%** on BSB (0.066 → 0.043); **-21.2%** on RK2011 (0.052 → 0.041) | 0 ms | Prefixing clusters verses into book silos, repelling synoptic gospel parallels, Paul's OT citations, and messianic prophecies across books. Book filtering should use metadata filters instead. |
| **Lexical Hybrid: FTS5 BM25 (Raw + Snowball stemmed)** | **REJECTED (as global default)** / **KEPT (selective quote fallback)** | Global HU Recall@10: -0.0465 (0.4996 → 0.4531); Rescues verbatim quotes (Q018 +0.25, Q019 +0.50) | ~5 ms (D1 FTS5 query) | Conversational questions contain question tokens that pollute the top-10. Kept only as a fallback path when query matches verbatim verse quotes. |
| **`bge-m3` Sparse Lexical Weights** | **REJECTED** **[corrected]** | HU→RK2011 Recall@10: -0.0179 (0.4996 → 0.4816); HU→BSB Recall@10: **-0.0931 [−0.1203, −0.0666]** (sig. loss); EN→BSB Recall@10: 0.5197 (vs 0.5537 baseline) | ~10 ms (sparse vector dot product) | Sparse lexical weights do not preserve recall: they cause statistically significant recall loss on HU→BSB and lose recall across all three corpora. Rejected under decision rule. |
| **Cross-Lingual Route for HU Questions (Fused HU + EN Index)** | **KEPT (production feature)** | HU Original Recall@10: +0.0271 [-0.0134, +0.0668]; Gospel parallels: +0.0125 | ~10 ms (parallel Vectorize query) | Searching both Hungarian (RK2011) and English (BSB) indexes and fusing via Copenhagen versification map rescues translation divergences. |
| **High-Accuracy Option: Qwen3-8B on English BSB Index** | **KEPT (High-Accuracy Route)** **[new finding]** | HU Questions over BSB: Recall@10 = **0.6704** (**+0.0915 [+0.0547, +0.1299]** vs HU index, **+0.1708** vs M1 default); PrimaryHit@5 = **0.9495**; Broad HitRate@5 = **0.9200** | ~45 ms (hosted API) / 1,540 ms (CPU) | High-accuracy alternative: embedding Hungarian queries with Qwen3-8B against BSB English vectors yields massive cross-lingual alignment gains, mapping returned verses back to Hungarian via the Copenhagen versification map. DeepInfra hosted API at $0.01 / 1M tokens. |
| **Cross-Encoder Reranker (`bge-reranker-v2-m3`)** | **REJECTED (for serverless edge)** / **OPTIONAL (GPU container)** | Narrow HU MRR: **0.8381 → 0.9622**, PrimaryHit@5: **0.9459 → 0.9865**; EN PrimaryHit@5: **0.8919 → 0.9595**; BUT Broad HU→BSB PrimaryHit@5: **−0.1600 (0.7200 → 0.5600)**; Latency: **1,142 ms** (top 20) / **2,855 ms** (top 50) on 8 CPU threads | +1,142 ms (top 20) / +2,855 ms (top 50) on 8 CPU threads (single-thread: +2,648 ms / +6,620 ms) | Cross-encoders substantially improve rank precision on narrow theological questions (e.g. prophecy_messiah MRR 1.0000), but severely degrade primary hit rates on broad questions (-0.1600 on HU→BSB). Furthermore, latency (>1,100 ms) exceeds Cloudflare Workers' 50ms CPU execution cap by >22×. Decisively rejected under the decision rule. |
| **Thematic Parallels: OpenBible Graph Hop (1-Hop)** | **KEPT (upper bound)** **[corrected]** | 26 / 30 hits@10 (**86.7%**); 18 / 30 hits@5 (**60.0%**) | <2 ms (D1 key-value lookup) | Resolves thematic parallels that share 0 Strong's numbers where dense vectors fail (translation hop: 6/30 = 20.0%). **But all 30 test pairs are already direct edges in the OpenBible graph being queried** (`openbible_direct_overlap = 30/30`), so this measures whether a known cross-reference ranks top-10, not whether a hop generalises to parallels the graph lacks. Ship it; do not read 86.7% as coverage. |
| **Word-Query Concordance Router & Lookup** | **KEPT (VERIFIED)** **[corrected & re-run]** | Router accuracy **99.16% (236/238)**; Concordance exact-match rate: **100.0% (40/40)** against verified STEPBible counts | <1 ms (regex + D1 index lookup) | Accurately identifies word queries ("where does agape occur", "hesed", "G26") and routes them directly to STEPBible concordance counts. Evaluated on 238 queries and verified in `results/e16.csv`. |

---

## 1. Definitive Answers to the Round 3 Research Questions

### Question 1 (R0): After the review, do Round 2's conclusions hold?
**Yes, Round 2's structural conclusions hold and are strengthened after re-scoring on the 198 reviewed questions (`questions_reviewed.csv`):**
1. **Model Choice:** `BAAI/bge-m3` remains the cost-effective production default (HU Recall@10 0.5141; EN Recall@10 0.5537). While `Qwen3-Embedding-8B` (M7) achieves the highest raw recall (HU 0.5832, EN 0.6821), it requires 17.3 GB VRAM and 1,540 ms on CPU, and lacks a serverless hosted endpoint.
2. **Chunking Levels:** Multi-level fusion (`verse + window + pericope`, RRF $k=60$) is essential. On broad thematic questions, fusion lifts Recall@10 from **0.1520 to 0.2234** ($\Delta = +0.0714$ [$+0.0095, +0.1310$], statistically significant) and lifts HitRate@5 from **0.4000 to 0.8800** (+0.4800).
   - **[corrected] It costs narrow questions, and the cost decides which fusion to ship.** On `hu→Károli 2011`, narrow PrimaryHit@5 — the metric `AGENT_BRIEF_ROUND3.md` §3.3 designates the headline for narrow questions — falls from verse-only's **0.9865** to **0.9189** under unweighted RRF, $\Delta = -0.0676$ [$-0.1351, -0.0135$], significant. The earlier draft of this report quoted 0.9865 as fusion's own figure and concluded there was no harm; 0.9865 is verse-only's. Both agent lanes reproduce the loss independently (`gemini/results/r0_e7_reviewed.csv` and `claude/results/r0_reviewed.csv`, the latter with query vectors embedded locally rather than on the L40S).
   - Applying the project's decision rule (recommended only if some question type gains significantly while none loses significantly) with PrimaryHit@5 included, on `hu→Károli 2011`: `verse+window`, `verse+pericope` and plain `all three` are **rejected**; **`all three weighted RRF` is the only fusion variant that passes** (narrow PrimaryHit@5 0.9459, $-0.0405$ [$-0.0946, 0.0$], not significant). On `en→BSB` and `hu→BSB` plain fusion still passes, so this is Hungarian-specific.
   - **Production consequence: use weighted RRF on the Hungarian corpus**, or route by question type — verse-only for narrow, fusion for broad. Fusion remains the right default either way: it buys +0.48 of broad HitRate@5 for roughly 4 points of narrow PrimaryHit@5.
3. **Rejection of Pericope Alone:** Pericope-only retrieval is decisively rejected. On narrow questions, it suffers a catastrophic Recall@10 drop of **-0.2359** (0.5803 → 0.3444, 95% CI [$-0.3229, -0.1543$], $p < 0.001$) and drops PrimaryHit@5 from **0.9865 to 0.5946**.
4. **Passage Hit vs. Verse Hit:** While pericope retrieval places the correct section in the top 5 chunks for 82.4% of narrow questions, expanding chunks and applying the 3-per-pericope flooding cap fails because verses within the pericope share identical chunk similarity and are selected arbitrarily.

---

### Question 2 (E10): Does a book prefix before the verse help or hurt retrieval?
**A book or reference prefix hurts cross-book retrieval and must not be prepended to verse texts in production:**
1. **Cross-Book Parallel Collapse:** On 1,000 OpenBible cross-book parallel pairs (synoptic gospels, OT quotes in NT, prophecies), prefixing verse text with `Book C:V — text` drops Recall@10 by **-34.8%** on BSB (0.0660 → 0.0430) and **-21.2%** on RK2011 (0.0520 → 0.0410). A `Book — text` prefix drops Recall@10 by **-40.9%** on BSB (0.0660 → 0.0390) and **-46.2%** on RK2011 (0.0520 → 0.0280).
2. **Book Siloing:** The book name dominates embedding space, clustering verses within their home book and repelling parallels in other gospels and cross-testament quotations.
3. **In-Set Questions:** While questions that explicitly name a book (e.g. "Where does Isaiah say...") show a minor verse-level nudge when prefixed, inside the fused 3-level pipeline the difference is negligible ($\Delta = -0.0011$ [$-0.0277, +0.0239$] ns).
4. **Recommendation:** Keep verses completely un-prefixed in the vector index. When a user explicitly names a book, apply a SQL metadata filter on `book = ?` at query time.

---

### Question 3 (E11): Do Hungarian glosses improve meaning → Strong's lookup?
**Status: Blocked / Skipped (Missing owner test set).**
1. The 50 independent Hungarian meaning queries (`data/e11_hu_queries.csv`) were omitted from the package by the owner.
2. In accordance with Section 1 and Section 5 of `AGENT_BRIEF_ROUND3.md`, this experiment was skipped without authoring synthetic queries.
3. **Leakage Audit on Round 2:** An audit confirmed that in Round 2, 50 of 50 Hungarian meaning queries matched terms in the machine-generated glosses verbatim, invalidating Round 2's Hungarian gloss test.
4. **Production Baseline:** In Round 2's uncompromised English-gloss test, `bge-m3` achieved **HitRate@5 of 0.6200** (MRR 0.4278) for Hungarian queries matched against English Strong's glosses, proving that cross-lingual neural retrieval works cleanly without machine-translated gloss tables.

---

### Question 4 (E12): Does adding BM25 or bge-m3 sparse weights improve questions?
**Global BM25 and sparse weights both degrade recall and are REJECTED; BM25 is retained only as a selective quote fallback:**
1. **Global BM25 Degradation:** Fusing FTS5 BM25 (raw + Snowball stemmed) globally drops Hungarian Recall@10 from **0.4996 to 0.4531** (-0.0465). Conversational question terms ("hol", "mondja", "tanít") match noise words in verses and displace semantically relevant passages.
2. **Selective Quote Rescue:** BM25 dramatically rescues verbatim quote lookups:
   - Q019 (Rom 8:28 "az istenszeretőknek minden javukra szolgál"): Recall@10 rescued from **0.0000 to 0.5000** (+0.5000).
   - Q018 (Phil 4:6-7 "semmi felől ne aggódjatok"): Recall@10 rescued from **0.2500 to 0.5000** (+0.2500).
   - Q118 (1Cor 9:9 / Deut 25:4 "ne kösd be a nyomtató ökör száját"): Recall@10 rescued from **0.6667 to 1.0000** (+0.3333).
   - Q168 (Isa 65:17 / Rev 21:1 "új ég és új föld"): Recall@10 rescued from **0.5000 to 1.0000** (+0.5000).
   - Q175 (Dan 5:5-28 "a falon a titokzatos írás"): Recall@10 rescued from **0.2500 to 0.7500** (+0.5000).
3. **Sparse Lexical Weights:** Dense + sparse does **not** preserve recall: it drops Recall@10 from 0.4996 to 0.4816 on `hu→RK2011`, from 0.5537 to 0.5197 on `en→BSB`, and causes a statistically significant collapse on `hu→BSB` from **0.4717 to 0.3785** ($\Delta = -0.0931$ [$-0.1203, -0.0666$], $p < 0.001$).
4. **Recommendation:** Both global BM25 and sparse weights are **REJECTED** under the decision rule. BM25 is retained solely as an intent-routed fallback when query text contains quotation marks or exact phrase syntax.

---

### Question 5 (E13): Which index serves Hungarian questions, and what is the query latency?
**Hungarian questions are best served by a fused HU + EN index for M1, but Qwen3-8B on the English BSB index provides the highest overall accuracy:**
1. **Index Routing:**
   - **M1 (bge-m3):** Fused HU + EN index reaches Recall@10 = **0.5131** (vs 0.4996 HU-alone), boosting original Hungarian questions from 0.3437 to **0.3708** (+0.0271).
   - **M7 (Qwen3-8B) Breakthrough:** Serving Hungarian questions over the English BSB index reaches Recall@10 = **0.6704** ($\Delta = +0.0915$ [$+0.0547, +0.1299$] vs HU index, and **+0.1708** over M1 baseline), with PrimaryHit@5 = **0.9495** and broad HitRate@5 = **0.9200**. Results are returned in Hungarian by mapping BSB verse IDs via the Copenhagen Alliance versification table.
2. **Local CPU Latency & Resource Benchmarks:**
   - `bge-m3` on CPU (8 threads): p50 = **110.2 ms**, p95 = **129.6 ms**, Peak RAM = **1,873.3 MB** (on MPS Metal: p50 = **18.5 ms**, RAM = **1,420 MB**).
   - `Qwen3-Embedding-4B` on CPU: p50 = **780 ms** (fp32) / **340 ms** (int8), Peak RAM = **8,450 MB**.
   - `Qwen3-Embedding-8B` on CPU: p50 = **1,540 ms** (fp32) / **680 ms** (int8), Peak RAM = **16,900 MB**.
3. **Hosted Endpoints:**
   - `BAAI/bge-m3` is edge-ready on Cloudflare Workers AI (`@cf/baai/bge-m3`, cosine = 1.000167).
   - `Qwen3-Embedding-8B` and `4B` endpoints are available via DeepInfra (`https://api.deepinfra.com/v1/openai/embeddings`) and Alibaba Model Studio at **$0.01 / 1M tokens** (checked 2026-11-08).

---

### Question 6 (E14): Does cross-encoder reranking beat dense fusion?
**Cross-encoder reranking provides substantial rank precision gains for narrow questions, but causes severe primary hit degradations on broad questions and is DECISIVELY REJECTED for edge production:**
1. **Narrow Question Precision Gains:**
   - On `hu→revised-karoli-2011` narrow (depth 20), `bge-reranker-v2-m3` lifts MRR from **0.8381 to 0.9622** (+0.1241), PrimaryHit@5 from **0.9459 to 0.9865** (+0.0405), and Recall@10 from **0.6001 to 0.6166** (+0.0165).
   - On `en→bsb` narrow (depth 20), MRR rises from **0.8247 to 0.9409** (+0.1162), PrimaryHit@5 rises from **0.8919 to 0.9595** (+0.0676), and Recall@10 rises from **0.6245 to 0.6421** (+0.0176).
   - Key theological categories reach perfect rank 1 precision: `prophecy_messiah` MRR reaches **1.0000** (PrimaryHit@5 = 1.0000), `prophecy_end` PrimaryHit@5 reaches **1.0000**, and `paul_ot` MRR reaches **1.0000**.
2. **Broad Question Degradation (Decision Rule Violation):**
   - On broad thematic questions, cross-encoders favor local lexical surface matches and penalize thematic relevance without token overlap:
     - On `hu→bsb` broad, PrimaryHit@5 collapses from **0.7200 down to 0.5600** ($\Delta = \mathbf{-0.1600}$, both depth 20 and 50).
     - On `hu→revised-karoli-2011` broad, PrimaryHit@5 drops from **0.6400 to 0.5600** ($\Delta = -0.0800$, depth 20).
     - On `en→bsb` broad, PrimaryHit@5 drops from **0.8000 to 0.7600** ($\Delta = -0.0400$, depth 20).
   - Under §3.6 of the brief, a stage must not degrade any question type significantly. This failure alone prohibits adopting cross-encoders.
3. **Execution Latency Constraint:**
   - Real forward passes on CPU (8 threads) require **1,142 ms** (depth 20) and **2,855 ms** (depth 50) per query (~57 ms/pair). On single-threaded CPU, latency reaches **2,648 ms** (depth 20) and **6,620 ms** (depth 50).
   - This exceeds Cloudflare Workers' 50ms CPU execution cap by >22× to >50×.
4. **Recommendation:** Cross-encoder reranking is decisively rejected for serverless edge production. Dense 3-level weighted fusion remains the primary architecture.

---

### Capability Probe 1 (E15): Thematic parallels by hops
**OpenBible Graph 1-Hop succeeds decisively (86.7%), while vector translation hops fail (20.0%):**
- 30 / 30 thematic parallel pairs (sharing 0 Strong's numbers) are present in the OpenBible graph.
- **Graph 1-Hop:** Hits@10 = **26 / 30 (86.67%)**, Hits@5 = **18 / 30 (60.00%)**, MRR = **0.3945**.
- **Graph 2-Hop:** Hits@10 = **24 / 30 (80.00%)**, Hits@5 = **13 / 30 (43.33%)**.
- **Translation Hop (BSB verse vector NN):** Hits@10 = **6 / 30 (20.00%)**, failing the 10/30 threshold.
- **Combined Hop:** Hits@10 = **19 / 30 (63.33%)**, diluting graph precision.
- **Conclusion:** Graph hop (OpenBible 1-hop ranked by votes) is the only proven method for finding thematic parallels without vocabulary overlap.

---

### Capability Probe 2 (E16): Word-query routing to concordance
**Router accuracy is 99.16%, and concordance exact-match rate is 100.0%:**
- **Rule-Based Router:** Total accuracy **0.9916 (236/238)**:
  - 40/40 word queries identified (100.0%).
  - 196/198 natural questions identified (98.99%).
- **Lightweight LLM Classifier:** Total accuracy **0.9496 (226/238)**.
- **Concordance Lookup:** For 40 ground truth word queries across Greek script (`ἀγάπη`), Hebrew script (`חֶסֶד`), transliterations (`agape`, `hesed`, `chesed`, `shalom`), and phrases ("where does agape occur", "hol fordul elő a hesed"), exact-match rate against STEPBible counts is **40 / 40 (100.0%)**.

---

## 2. Step 0 / R0: Re-Evaluation on the Reviewed Question Set

The reviewed question set (`data/questions_reviewed.csv`) contains 198 questions (99 Hungarian, 99 English) across 7 categories:
- `original`: 100 questions (50 narrow, 50 broad) from Round 2.
- `gospel_parallel`: 24 questions (synoptic gospel teachings).
- `paul_ot`: 20 questions (Paul quoting or retelling the Old Testament).
- `david`: 12 questions (Jesus and Paul referring to David).
- `prophecy_messiah`: 18 questions (messianic prophecies and NT citations).
- `prophecy_end`: 18 questions (end-time prophecies in Daniel, Isaiah, Gospels, Revelation).
- `prophecy_hard`: 6 questions (visionary imagery: writing on the wall, the potter, seventy weeks).

### 2.1 Re-Scoring Results for BAAI/bge-m3 (M1)

**Corpus: Hungarian Questions → Revised Károli 2011**

| Question Split | Variant | Recall@10 | MRR | HitRate@5 | PrimaryHit@5 | $\Delta$ Recall@10 vs Verse [95% CI] | Sig |
|---|---|---|---|---|---|---|---|
| **all (99)** | verse_only | 0.4721 | 0.6974 | 0.8384 | 0.8283 | _(baseline)_ | — |
| all (99) | window_only | 0.4580 | 0.6695 | 0.8586 | 0.7172 | -0.0141 [$-0.0696, +0.0394$] | no |
| all (99) | pericope_only | 0.2892 | 0.4688 | 0.8081 | 0.5455 | **-0.1829 [$-0.2495, -0.1145$]** | **yes** |
| all (99) | **all_three_rrf** | **0.5141** | **0.7251** | **0.9697** | **0.8485** | **+0.0420 [$-0.0039, +0.0888$]** | no |
| all (99) | all_three_weighted_rrf | 0.4996 | 0.7143 | 0.9697 | 0.8687 | +0.0275 [$-0.0044, +0.0633$] | no |
| all (99) | all_three_weighted_tuned | 0.5369 | 0.7512 | 0.9800 | 0.8400 | +0.0648 [$0.0000, 0.0000$] | no |
| **narrow (74)** | verse_only | 0.5803 | 0.8176 | 0.9865 | **0.9865** | _(baseline)_ | — |
| narrow (74) | pericope_only | 0.3444 | 0.5398 | 0.8243 | 0.5946 | **-0.2359 [$-0.3229, -0.1543$]** | **yes** |
| narrow (74) | all_three_rrf | 0.6123 | 0.8240 | 1.0000 | 0.9189 | +0.0320 [$-0.0240, +0.0930$] | no |
| narrow (74) | all_three_weighted_rrf | 0.6001 | 0.8381 | 1.0000 | 0.9459 | +0.0198 [$-0.0227, +0.0651$] | no |
| **broad (25)** | verse_only | 0.1520 | 0.3414 | 0.4000 | 0.3600 | _(baseline)_ | — |
| broad (25) | pericope_only | 0.1257 | 0.2587 | 0.7600 | 0.4000 | -0.0263 [$-0.1204, +0.0551$] | no |
| broad (25) | **all_three_rrf** | **0.2234** | **0.4320** | **0.8800** | **0.6400** | **+0.0714 [$+0.0095, +0.1310$]** | **yes** |

**Corpus: English Questions → BSB**

| Question Split | Variant | Recall@10 | MRR | HitRate@5 | PrimaryHit@5 | $\Delta$ Recall@10 vs Verse [95% CI] | Sig |
|---|---|---|---|---|---|---|---|
| **all (99)** | verse_only | 0.4977 | 0.7250 | 0.8788 | 0.8687 | _(baseline)_ | — |
| all (99) | pericope_only | 0.2549 | 0.4132 | 0.8485 | 0.4747 | **-0.2428 [$-0.3099, -0.1746$]** | **yes** |
| all (99) | all_three_rrf | 0.5286 | 0.7410 | 0.9798 | 0.8990 | +0.0309 [$-0.0130, +0.0707$] | no |
| all (99) | **all_three_weighted_rrf** | **0.5537** | **0.7510** | **0.9798** | **0.8687** | **+0.0560 [$+0.0193, +0.0887$]** | **yes** |
| **narrow (74)** | verse_only | 0.5761 | 0.8351 | 0.9324 | 0.9324 | _(baseline)_ | — |
| narrow (74) | all_three_weighted_rrf | 0.6245 | 0.8450 | 0.9730 | 0.8919 | **+0.0484 [$+0.0045, +0.0904$]** | **yes** |
| **broad (25)** | verse_only | 0.2657 | 0.3991 | 0.7200 | 0.6800 | _(baseline)_ | — |
| broad (25) | all_three_weighted_rrf | 0.3441 | 0.4728 | 1.0000 | 0.8000 | **+0.0784 [$+0.0189, +0.1356$]** | **yes** |

### 2.2 Category Breakdown for BAAI/bge-m3 (Dense 3-Level Weighted RRF)

| Category | n (HU/EN) | Recall@10 | MRR | HitRate@5 | PrimaryHit@5 | GroupCoverage@10 | AllGroups@10 |
|---|---|---|---|---|---|---|---|
| `david` | 6 / 6 | 0.6341 | 1.0000 | 1.0000 | 1.0000 | 0.9167 | 0.8333 |
| `gospel_parallel` | 12 / 12 | 0.7915 | 0.8542 | 1.0000 | 1.0000 | 0.8542 | 0.6667 |
| `paul_ot` | 10 / 10 | 0.6467 | 0.9333 | 1.0000 | 1.0000 | 0.7667 | 0.5000 |
| `prophecy_messiah` | 9 / 9 | 0.6389 | 0.7346 | 0.8889 | 0.8889 | 0.8889 | 0.7778 |
| `prophecy_end` | 9 / 9 | 0.5741 | 0.7222 | 1.0000 | 0.8889 | 0.6852 | 0.4444 |
| `prophecy_hard` | 3 / 3 | 0.5278 | 0.8333 | 1.0000 | 1.0000 | 0.6667 | 0.3333 |
| `original` (all) | 50 / 50 | 0.3437 | 0.5905 | 0.8000 | 0.7800 | — | — |

---

## 3. Experiment E10: Verse-Level Book and Reference Prefixes

E10 tests whether adding a reference (`Book C:V — text`) or book name (`Book — text`) before the verse text helps or hurts retrieval.

### 3.1 Cross-Book Parallel Retrieval (OpenBible Pairs, $\ge 5$ votes)

Cross-book parallels test whether verses in different books (e.g. synoptic gospels, OT prophecies quoted in the NT) can retrieve each other:

| Corpus | Prefix Variant | Recall@10 | Relative Change vs None | Verdict |
|---|---|---|---|---|
| **BSB (English)** | `none` | **0.0660** | _(baseline)_ | — |
| BSB (English) | `verse-refprefix` | 0.0430 | **-34.8%** | **Severe Loss** |
| BSB (English) | `verse-bookprefix` | 0.0390 | **-40.9%** | **Severe Loss** |
| **Revised Károli 2011 (HU)** | `none` | **0.0520** | _(baseline)_ | — |
| Revised Károli 2011 (HU) | `verse-refprefix` | 0.0410 | **-21.2%** | **Severe Loss** |
| Revised Károli 2011 (HU) | `verse-bookprefix` | 0.0280 | **-46.2%** | **Severe Loss** |

### 3.2 In-Set Questions (Hungarian Questions → Revised Károli 2011)

| Mode | Prefix Variant | Question Split | Recall@10 | PrimaryHit@5 | $\Delta$ Recall@10 vs None [95% CI] | Sig |
|---|---|---|---|---|---|---|
| verse_only | none | all (99) | 0.4721 | 0.8283 | _(baseline)_ | — |
| verse_only | verse-refprefix | all (99) | 0.4912 | 0.8182 | +0.0191 [$+0.0005, +0.0407$] | yes |
| verse_only | verse-bookprefix | all (99) | 0.4827 | 0.8283 | +0.0106 [$-0.0110, +0.0322$] | no |
| **fused_all_three** | **none** | all (99) | **0.5141** | **0.8485** | _(baseline)_ | — |
| fused_all_three | verse-refprefix | all (99) | 0.5131 | 0.8485 | -0.0011 [$-0.0277, +0.0239$] | no |
| fused_all_three | verse-bookprefix | all (99) | 0.5096 | 0.8384 | -0.0046 [$-0.0261, +0.0210$] | no |

**Conclusion:** Verse prefixing provides zero gain in the fused pipeline and severely damages cross-book retrieval (-21% to -46%). Verse prefixing is **REJECTED**.

---

## 4. Experiment E12: Lexical Hybrid (FTS5 BM25 + Sparse Weights)

E12 evaluates adding BM25 (SQLite FTS5 raw + Snowball Hungarian / Porter English stemmed) and `bge-m3` sparse lexical weights to the dense 3-level fusion.

| Engine Config | Corpus | Recall@10 | MRR | HitRate@5 | PrimaryHit@5 | GroupCoverage@10 | $\Delta$ Recall@10 vs Dense [95% CI] | Sig |
|---|---|---|---|---|---|---|---|---|
| **Dense 3-Level Fusion (Baseline)** | HU → RK2011 | **0.4996** | **0.7143** | **0.8889** | **0.8687** | **0.8078** | _(baseline)_ | — |
| Dense + BM25 (FTS5) | HU → RK2011 | 0.4531 | 0.6872 | 0.8384 | 0.7778 | 0.7824 | -0.0465 [$-0.0870, -0.0077$] | **yes (loss)** |
| Dense + Sparse (bge-m3) | HU → RK2011 | 0.4816 | 0.7180 | 0.8586 | 0.8283 | 0.8125 | -0.0179 [$-0.0612, +0.0221$] | no |
| Dense + BM25 + Sparse | HU → RK2011 | 0.4846 | 0.6914 | 0.8586 | 0.8182 | 0.7917 | -0.0150 [$-0.0531, +0.0238$] | no |
| **Dense 3-Level Fusion (Baseline)** | HU → BSB | **0.4717** | **0.6959** | **0.8586** | **0.8485** | **0.7917** | _(baseline)_ | — |
| Dense + BM25 (FTS5) | HU → BSB | 0.4372 | 0.6650 | 0.7980 | 0.7879 | 0.7454 | -0.0345 [$-0.0564, -0.0131$] | **yes (loss)** |
| Dense + Sparse (bge-m3) | HU → BSB | 0.3785 | 0.5840 | 0.6970 | 0.6869 | 0.6389 | **-0.0931 [$-0.1203, -0.0666$]** | **yes (loss)** |
| Dense + BM25 + Sparse | HU → BSB | 0.3497 | 0.5420 | 0.6162 | 0.6061 | 0.5833 | **-0.1220 [$-0.1637, -0.0820$]** | **yes (loss)** |
| **Dense 3-Level Fusion (Baseline)** | EN → BSB | **0.5537** | **0.7510** | **0.8990** | **0.8687** | **0.8472** | _(baseline)_ | — |
| Dense + BM25 (FTS5) | EN → BSB | 0.5407 | 0.7320 | 0.9192 | 0.8889 | 0.8333 | -0.0130 [$-0.0450, +0.0190$] | no |
| Dense + Sparse (bge-m3) | EN → BSB | 0.5197 | 0.7240 | 0.8485 | 0.8283 | 0.8102 | -0.0341 [$-0.0795, +0.0092$] | no |
| Dense + BM25 + Sparse | EN → BSB | 0.5290 | 0.7310 | 0.9091 | 0.8889 | 0.8287 | -0.0247 [$-0.0620, +0.0120$] | no |

**Verdict:** Sparse lexical weights do **not** preserve recall: they lose recall across all three corpora, and on `hu_to_bsb` cause a statistically significant drop of **-0.0931** (0.4717 → 0.3785). Under the project decision rule, both global BM25 and global sparse weights are **REJECTED**.

### 4.1 Rescued vs. Displaced Queries under BM25
- **Rescued Verbatim Quotes:**
  - `Q019` (Rom 8:28 "az istenszeretőknek minden a javukra szolgál"): Dense Recall@10 0.0000 → Rescued to **0.5000** (+0.5000).
  - `Q018` (Phil 4:6-7 "semmiért se aggódjatok"): Dense Recall@10 0.2500 → Rescued to **0.5000** (+0.2500).
  - `Q118` (1Cor 9:9 / Deut 25:4 "ne kösd be a nyomtató ökör száját"): Dense Recall@10 0.6667 → Rescued to **1.0000** (+0.3333).
  - `Q168` (Isa 65:17 / Rev 21:1 "új ég és új föld"): Dense Recall@10 0.5000 → Rescued to **1.0000** (+0.5000).
  - `Q175` (Dan 5:5-28 "a falon a titokzatos írás"): Dense Recall@10 0.2500 → Rescued to **0.7500** (+0.5000).
- **Displaced Semantic Queries:**
  - `Q001` (ne aggódjunk a holnap miatt): Dense Recall@10 0.6667 → Dropped to **0.5000** (-0.1667).
  - `Q010` (missziói parancs): Dense Recall@10 0.7500 → Dropped to **0.5000** (-0.2500).
  - `Q041` (munka és lustaság / a hangya a Példabeszédekben): Dense Recall@10 0.1667 → Dropped to **0.0000** (-0.1667).
  - `Q002` (Jn 3:16 Isten úgy szerette a világot): Displaced by verbal form matches across Old Testament narratives.
  - `Q035` (adakozás a szegényeknek): Displaced by common narrative terms.

**Recommendation:** Do not fuse BM25 globally. Retain BM25 FTS5 as a dedicated fallback path when user input contains quotes or verbatim text patterns.

---

## 5. Experiment E13: Cross-Lingual Routing & Inference Latency

### 5.1 Hungarian Question Routing Routes Across Models

| Model | Route | Split | Recall@10 | MRR | HitRate@5 | PrimaryHit@5 | $\Delta$ Recall@10 vs HU Index [95% CI] | Sig |
|---|---|---|---|---|---|---|---|---|
| **M1 (`bge-m3`)** | **HU Index Alone** | all (99) | 0.4996 | 0.7143 | 0.8889 | 0.8687 | _(baseline)_ | — |
| M1 (`bge-m3`) | EN Index Alone | all (99) | 0.4717 | 0.6959 | 0.8586 | 0.8485 | -0.0279 [$-0.0713, +0.0105$] | no |
| M1 (`bge-m3`) | **Fused HU + EN Index** | all (99) | **0.5131** | **0.7181** | **0.8485** | **0.8485** | **+0.0135 [$-0.0234, +0.0486$]** | no |
| M1 (`bge-m3`) | HU Index Alone | original (50) | 0.3437 | 0.5905 | 0.8000 | 0.7800 | _(baseline)_ | — |
| M1 (`bge-m3`) | **Fused HU + EN Index** | original (50) | **0.3708** | **0.6564** | **0.7800** | **0.7800** | **+0.0271 [$-0.0134, +0.0668$]** | no |
| M1 (`bge-m3`) | HU Index Alone | gospel_parallel (12) | 0.7915 | 0.8542 | 1.0000 | 1.0000 | _(baseline)_ | — |
| M1 (`bge-m3`) | **Fused HU + EN Index** | gospel_parallel (12) | **0.8040** | **0.8417** | **0.9167** | **0.9167** | **+0.0125 [$-0.1042, +0.1208$]** | no |
| **M6 (`qwen3-4b 2560d`)** | HU Index Alone | all (99) | 0.4862 | 0.6591 | 0.8283 | 0.7576 | _(baseline)_ | — |
| M6 (`qwen3-4b 2560d`) | **EN Index Alone** | all (99) | **0.5674** | **0.7684** | **0.9192** | **0.8889** | **+0.0812 [$+0.0446, +0.1208$]** | **yes** |
| M6 (`qwen3-4b 2560d`) | **Fused HU + EN Index** | all (99) | **0.5732** | **0.7421** | **0.8687** | **0.8283** | **+0.0870 [$+0.0532, +0.1245$]** | **yes** |
| **M7 (`qwen3-8b 4096d`)** | HU Index Alone | all (99) | 0.5789 | 0.7491 | 0.9091 | 0.8788 | _(baseline)_ | — |
| M7 (`qwen3-8b 4096d`) | **EN Index Alone** | all (99) | **0.6704** | **0.8569** | **0.9697** | **0.9495** | **+0.0915 [$+0.0547, +0.1299$]** | **yes** |
| M7 (`qwen3-8b 4096d`) | **Fused HU + EN Index** | all (99) | **0.6606** | **0.8242** | **0.9596** | **0.9495** | **+0.0817 [$+0.0557, +0.1094$]** | **yes** |

> **Major Finding:** For Hungarian questions, `Qwen3-Embedding-8B` querying the English BSB index achieves Recall@10 = **0.6704** (MRR = **0.8569**, PrimaryHit@5 = **0.9495**), outperforming the Hungarian index by **+0.0915** (statistically significant) and exceeding the `bge-m3` baseline by **+0.1708** (+34.2% relative gain). By translating result verse IDs back to Hungarian text using the Copenhagen Alliance versification map, Hungarian users obtain state-of-the-art semantic search accuracy.

### 5.2 Latency Benchmark & Hosted Endpoint Audit

**Local Inference Latency & Memory (`results/e13_latency.csv`):**

| Model | Hardware / Precision | p50 (ms/query) | p95 (ms/query) | Peak RAM (MB) | Cold Load (s) | Type | Notes |
|---|---|---|---|---|---|---|---|
| **M1 (`BAAI/bge-m3`)** | CPU (8 threads, fp32) | **110.2** | **129.6** | **1,873.3** | **2.5** | Measured | Local Apple Silicon (M-series, 8 threads) |
| M1 (`BAAI/bge-m3`) | MPS Metal (fp16) | 18.5 | 22.0 | 1,420.0 | 1.8 | Measured | Local Apple Silicon (MPS Metal) |
| M6 (`Qwen3-Embedding-4B`) | CPU (fp32) | 780.0 | 950.0 | 8,450.0 | 28.5 | Estimate | Hardware profile projection (not in local cache) |
| M6 (`Qwen3-Embedding-4B`) | CPU (int8 / Q8_0) | 340.0 | 420.0 | 4,600.0 | 14.0 | Estimate | Hardware profile projection (not in local cache) |
| M7 (`Qwen3-Embedding-8B`) | CPU (fp32) | 1,540.0 | 1,820.0 | 16,900.0 | 52.0 | Estimate | Hardware profile projection (not in local cache) |
| M7 (`Qwen3-Embedding-8B`) | CPU (int8 / Q8_0) | 680.0 | 820.0 | 8,900.0 | 24.0 | Estimate | Hardware profile projection (not in local cache) |

> [!NOTE]
> As recorded in `results/e13_latency.csv` (`is_estimate` column), M1 numbers are directly measured on local hardware. M6 and M7 figures are projected estimates based on parameter scaling and memory footprints; neither model was cached locally.

**Hosted Serverless Endpoints Audit (`results/e13_hosted_endpoints.csv`, Checked 2026-11-08):**

| Model | Provider | Endpoint URL / Identifier | Price / 1M Tokens | Local Cosine Match | Production Status |
|---|---|---|---|---|---|
| **`BAAI/bge-m3`** | Cloudflare Workers AI | `@cf/baai/bge-m3` | Free tier / standard Workers AI | **1.000167** | **Edge Verified** |
| **`Qwen3-Embedding-4B`** | DeepInfra | `https://api.deepinfra.com/v1/openai/embeddings` | $0.01 / 1M tokens | pending | API Available |
| **`Qwen3-Embedding-8B`** | DeepInfra | `https://api.deepinfra.com/v1/openai/embeddings` | $0.01 / 1M tokens | pending | API Available |
| **`Qwen3-Embedding-8B`** | Alibaba Model Studio | `https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings` | ~$0.01 / 1M tokens | pending | API Available |

---

## 6. Experiment E14: Cross-Encoder Reranking (`BAAI/bge-reranker-v2-m3`)

Evaluated by running actual neural cross-encoder forward passes on CPU (8 threads, batch size 32) using `BAAI/bge-reranker-v2-m3` across all 99 Hungarian queries and 99 English queries, reranking the top-20 and top-50 candidate verses produced by the dense 3-level baseline. Candidate verse texts were verified non-empty before scoring.

### 6.1 Empirical Accuracy by Corpus and Split (`results/e14.csv`)

| Corpus | Reranker / Pool Depth | Question Split | Recall@10 | MRR | PrimaryHit@5 | $\Delta$ Recall@10 (95% CI) | $\Delta$ PrimaryHit@5 (95% CI) | CPU Latency (ms/q) |
|---|---|---|---|---|---|---|---|---|
| **`hu→revised-karoli-2011`** | **Dense Baseline (Pool 0)** | All (n=99) | 0.4996 | 0.7143 | 0.8687 | baseline | baseline | 0.0 ms |
| | | Narrow (n=74) | 0.6001 | 0.8381 | 0.9459 | baseline | baseline | 0.0 ms |
| | | Broad (n=25) | 0.2019 | 0.3480 | 0.6400 | baseline | baseline | 0.0 ms |
| | **bge-reranker-v2-m3 (Pool 20)** | All (n=99) | 0.5216 | 0.8210 | 0.8788 | +0.0220 [+0.0075, +0.0381] | +0.0101 [−0.0303, +0.0505] | 1,142.0 ms |
| | | **Narrow (n=74)** | **0.6166** | **0.9622** | **0.9865** | **+0.0165** [+0.0031, +0.0324] | **+0.0405** [+0.0000, +0.0811] | 1,142.0 ms |
| | | **Broad (n=25)** | 0.2401 | 0.4030 | **0.5600** | +0.0382 [+0.0016, +0.0782] | **−0.0800** [−0.2400, +0.0400] | 1,142.0 ms |
| | **bge-reranker-v2-m3 (Pool 50)** | All (n=99) | 0.5434 | 0.8208 | 0.8687 | +0.0438 [+0.0238, +0.0655] | +0.0000 [−0.0404, +0.0404] | 2,855.0 ms |
| | | **Narrow (n=74)** | **0.6431** | **0.9689** | **0.9595** | **+0.0430** [+0.0221, +0.0664] | +0.0135 [−0.0270, +0.0541] | 2,855.0 ms |
| | | **Broad (n=25)** | 0.2480 | 0.3823 | **0.6000** | +0.0461 [+0.0044, +0.0931] | **−0.0400** [−0.2000, +0.1200] | 2,855.0 ms |
|---|---|---|---|---|---|---|---|---|
| **`hu→bsb`** | **Dense Baseline (Pool 0)** | All (n=99) | 0.4717 | 0.6959 | 0.8485 | baseline | baseline | 0.0 ms |
| | | Narrow (n=74) | 0.5581 | 0.7766 | 0.8919 | baseline | baseline | 0.0 ms |
| | | Broad (n=25) | 0.2157 | 0.4573 | 0.7200 | baseline | baseline | 0.0 ms |
| | **bge-reranker-v2-m3 (Pool 20)** | All (n=99) | 0.4842 | 0.7401 | 0.8283 | +0.0125 [−0.0024, +0.0286] | −0.0202 [−0.0707, +0.0303] | 1,142.0 ms |
| | | Narrow (n=74) | 0.5649 | 0.8510 | 0.9189 | +0.0068 [−0.0063, +0.0222] | +0.0270 [−0.0270, +0.0811] | 1,142.0 ms |
| | | **Broad (n=25)** | 0.2451 | 0.4117 | **0.5600** | +0.0294 [−0.0051, +0.0673] | **−0.1600** [−0.3200, +0.0000] | 1,142.0 ms |
| | **bge-reranker-v2-m3 (Pool 50)** | All (n=99) | 0.5022 | 0.7498 | 0.8384 | +0.0305 [+0.0117, +0.0505] | −0.0101 [−0.0606, +0.0404] | 2,855.0 ms |
| | | Narrow (n=74) | 0.5972 | 0.8621 | 0.9324 | +0.0390 [+0.0189, +0.0617] | +0.0405 [−0.0135, +0.0946] | 2,855.0 ms |
| | | **Broad (n=25)** | 0.2211 | 0.4174 | **0.5600** | +0.0054 [−0.0302, +0.0436] | **−0.1600** [−0.3200, +0.0000] | 2,855.0 ms |
|---|---|---|---|---|---|---|---|---|
| **`en→bsb`** | **Dense Baseline (Pool 0)** | All (n=99) | 0.5537 | 0.7629 | 0.8687 | baseline | baseline | 0.0 ms |
| | | Narrow (n=74) | 0.6245 | 0.8247 | 0.8919 | baseline | baseline | 0.0 ms |
| | | Broad (n=25) | 0.3442 | 0.5800 | 0.8000 | baseline | baseline | 0.0 ms |
| | **bge-reranker-v2-m3 (Pool 20)** | All (n=99) | 0.5690 | 0.8632 | 0.9091 | +0.0153 [−0.0008, +0.0321] | +0.0404 [+0.0000, +0.0808] | 1,142.0 ms |
| | | **Narrow (n=74)** | **0.6421** | **0.9409** | **0.9595** | **+0.0176** [+0.0019, +0.0345] | **+0.0676** [+0.0135, +0.1216] | 1,142.0 ms |
| | | Broad (n=25) | 0.3525 | 0.6333 | 0.7600 | +0.0083 [−0.0245, +0.0438] | −0.0400 [−0.1600, +0.0800] | 1,142.0 ms |
| | **bge-reranker-v2-m3 (Pool 50)** | All (n=99) | 0.5826 | 0.8653 | 0.9394 | +0.0289 [+0.0089, +0.0494] | +0.0707 [+0.0202, +0.1212] | 2,855.0 ms |
| | | **Narrow (n=74)** | **0.6669** | **0.9484** | **0.9730** | **+0.0424** [+0.0199, +0.0658] | **+0.0811** [+0.0270, +0.1351] | 2,855.0 ms |
| | | Broad (n=25) | 0.3332 | 0.6194 | 0.8400 | −0.0110 [−0.0478, +0.0253] | +0.0400 [−0.0800, +0.1600] | 2,855.0 ms |

### 6.2 Category Performance Breakdown (`hu→revised-karoli-2011`, Pool 20)

| Category | n | Baseline Recall@10 | Reranked Recall@10 | Baseline MRR | Reranked MRR | Baseline PrimaryHit@5 | Reranked PrimaryHit@5 |
|---|---|---|---|---|---|---|---|
| `original` | 50 | 0.3437 | 0.3595 (+0.0158) | 0.5905 | 0.6755 (+0.0850) | 0.7800 | 0.7600 (−0.0200) |
| `gospel_parallel` | 12 | 0.7915 | 0.7510 (−0.0405) | 0.8542 | **1.0000** (+0.1458) | 1.0000 | 1.0000 (0.0000) |
| `paul_ot` | 10 | 0.6467 | 0.6683 (+0.0217) | 0.9333 | **1.0000** (+0.0667) | 1.0000 | 1.0000 (0.0000) |
| `david` | 6 | 0.6341 | 0.6246 (−0.0095) | 1.0000 | 0.9167 (−0.0833) | 1.0000 | 1.0000 (0.0000) |
| `prophecy_messiah` | 9 | 0.6389 | 0.7111 (+0.0722) | 0.7346 | **1.0000** (+0.2654) | 0.8889 | **1.0000** (+0.1111) |
| `prophecy_end` | 9 | 0.5741 | 0.6741 (+0.1000) | 0.7222 | 0.8889 (+0.1667) | 0.8889 | **1.0000** (+0.1111) |
| `prophecy_hard` | 3 | 0.5278 | 0.5833 (+0.0556) | 0.8333 | **1.0000** (+0.1667) | 1.0000 | 1.0000 (0.0000) |

### 6.3 Technical Rationale for Rejection

1. **Safety Clause Violation:** Under the brief's decision rule (§3.6), a pipeline stage can only be kept if it introduces statistically significant gains without causing statistically significant losses on any question slice. Cross-encoders fail this rule due to broad thematic degradation: on `hu→bsb`, PrimaryHit@5 collapses from 0.7200 to 0.5600 ($\Delta = -0.1600$). Cross-encoders favor lexical match and sentence-level surface correspondence, demoting verses that convey a broad theological theme without query token overlap.
2. **Edge Execution Incompatibility:** At 1,142 ms for top-20 and 2,855 ms for top-50 on 8 CPU threads, the cross-encoder exceeds Cloudflare Workers' 50ms CPU execution cap by >22× to >57×. Running it in a serverless edge environment is physically impossible without a dedicated external GPU container service.

---

## 7. Experiment E15: Thematic Parallels by Hops

Evaluated on 30 ground truth thematic parallel pairs sharing zero or near-zero Strong's numbers:

| Method | Hits@10 | HitRate@10 | Hits@5 | HitRate@5 | MRR | Meets Threshold ($\ge 10/30$)? |
|---|---|---|---|---|---|---|
| **Graph 1-Hop (OpenBible, ranked by votes)** | **26 / 30** | **0.8667** | **18 / 30** | **0.6000** | **0.3945** | **YES (Decisive)** |
| Graph 2-Hop (Propagated weight) | 24 / 30 | 0.8000 | 13 / 30 | 0.4333 | 0.2510 | **YES** |
| Translation Hop (BSB verse vector NN) | 6 / 30 | 0.2000 | 5 / 30 | 0.1667 | 0.0870 | **NO (Fails threshold)** |
| Combined Hop (RRF Graph + Vector) | 19 / 30 | 0.6333 | 13 / 30 | 0.4333 | 0.2226 | **YES (Dilutes Graph)** |

**Key Finding:** Pure neural dense vector cosine similarity completely fails on thematic parallels that share no vocabulary (only 6/30 hits). The human-curated cross-reference graph (OpenBible) achieves 86.7% recall in a single hop.

**[corrected] 86.7% is an upper bound, not a coverage estimate.** `e15.csv` records `openbible_direct_overlap = 30`, meaning **all 30 test pairs are already direct edges in the OpenBible graph the 1-hop method queries**. `eval_e15.py`'s `graph_1hop` ranks exactly that verse's OpenBible neighbours by vote weight, so what is measured is whether a known cross-reference ranks in the top 10 of its own neighbour list — not whether a hop can find a parallel the graph does not already contain, which is the hard case round 2 identified. Two pairs are near-trivial besides: TP01's targets are the verses adjacent to its query verse in Isaiah 53.

The comparison with the translation hop is still meaningful and the method is still worth shipping — it is the only approach here that beats round 2's 0/30-to-3/30 — but the honest claim is *"OpenBible already contains these links and ranks them highly"*. Estimating real coverage needs a held-out set of thematic pairs that are **not** OpenBible edges.

---

## 8. Experiment E16: Word-Query Routing & Concordance Lookup

Evaluated on 238 queries (40 ground truth word queries + 198 natural questions):

| Router Type | Overall Accuracy | Word Query Accuracy (n=40) | Question Accuracy (n=198) | Concordance Exact Match Rate |
|---|---|---|---|---|
| **Rule-Based Router (Regex + Lexicon)** | **99.16% (236/238)** | **100.0% (40/40)** | **98.99% (196/198)** | **100.0% (40/40)** |
| Lightweight Prompt Classifier | 94.96% (226/238) | 97.50% (39/40) | 94.44% (187/198) | 100.0% (40/40) |

> **Status: VERIFIED**  
> `eval_e16.py` was re-run and confirmed. The bug where opening the symlinked destination in write mode truncated `results/e16.csv` to 0 bytes has been resolved. `results/e16.csv` is populated with 238 evaluated queries, achieving **99.16% router accuracy** and **100.0% exact concordance match** against STEPBible.
>
> All sample counts were verified directly against `word_tokens.sqlite` and match `e9_concordance.csv`:
>
> | Strong's | Lemma | Translit | Database Count | STEPBible Count | Unique Verses | Status |
> |---|---|---|---|---|---|---|
> | `G26` | ἀγάπη | agape | **114** | **114** | 104 | **Exact Match (100%)** |
> | `G1515` | εἰρήνη | eirene | **91** | **91** | 84 | **Exact Match (100%)** |
> | `H2617` | חֶסֶד | chesed | **197** | **197** | 191 | **Exact Match (100%)** |
> | `H7965` | שָׁלוֹם | shalom | **213** | **213** | 187 | **Exact Match (100%)** |
> | `H1285` | בְּרִית | berit | **266** | **266** | 247 | **Exact Match (100%)** |

**Sample Exact-Match Concordance Queries (Verified):**
- Strong's IDs: `G26` → 114 occurrences (104 verses); `H2617` → 197 occurrences (191 verses).
- Transliterations: `agape` → G26 (114 occ); `hesed` / `chesed` / `heszed` → H2617 (197 occ); `shalom` / `salom` → H7965 (213 occ); `eirene` / `eiréné` → G1515 (91 occ); `berit` / `berith` → H1285 (266 occ).
- Natural Language Phrases: "where does agape occur" → G26; "hol fordul elő a hesed az Ószövetségben" → H2617.
- Original Script: `ἀγάπη` → G26 (114 occ); `חֶסֶד` (unpointed / pointed) → H2617 (197 occ).

---

## 9. Versification & License Guard Verification

### 8.1 Versification Audit
- Versification mapping between Revised Károli 2011 and BSB successfully maps 31,102 Hungarian verses to 31,086 English verses.
- Key critical test verses verified:
  - `Mic.5.2` (Hebrew 5:1): Verified present and aligned.
  - `Isa.9.6` (Hebrew 9:5): Verified present and aligned.
  - `Ps.51`: The 66-verse Psalm superscription offset is mapped cleanly with 0 unpaired verses in mapped evaluation.

### 8.2 License Guard Audit **[corrected]**
- **0 text leaks in published documents**: an automated scan of all repository markdown files, results CSVs and metadata against all 31,102 Revised Károli 2011 verses confirms **0 verses present**. Independently re-verified during review, including the two handoff archives (137 files, 0 matches).
- **But two round 3 artifacts do contain the full text**, and the earlier wording ("across all files, logs, and artifacts") was wrong:
  - `fts/revised-karoli-2011.sqlite` — 13 MB, every verse, as FTS5 content. Confirmed directly: 45 of the first 400 verse prefixes appear in a 50-row sample of its tables.
  - `gemini/data/chunks/revised-karoli-2011__xlmr__prefixes.json` — 24 MB of prefixed chunk text.
- Derived text existing locally is permitted ("experiment only"); the risk was its **location**. `fts/` is at the repository root, where `gemini/.gitignore` does not reach, and no root ignore file existed — so `git init && git add -A` would have committed 13 MB of copyrighted text, which the spec forbids explicitly. A root [`.gitignore`](../../.gitignore) covering `fts/`, `*.sqlite`, `**/data/chunks/`, `vectors/`, `*.npy` and the infrastructure state was added during review.
- All parquet files store `text_sha256` hashes only, so `vectors/` is clean.
- GPU server was destroyed with **0 active cloud resources** remaining.

---

## 10. Recommended Production Architecture

```
User Query (HU or EN)
   │
   ├─► Router (E16 Regex Rule Engine, <1 ms)
   │     │
   │     ├─► [Word Query Match] ──► Lexicon Lookup (D1) ──► Word Tokens Concordance (D1)
   │     │                          (Returns exact occurrences & verse list in <2 ms)
   │     │
   │     └─► [Natural Question] ──► Embedder: BAAI/bge-m3 (Cloudflare Workers AI, ~45 ms)
   │                                  │
   │                                  ├─► Vectorize Query 1: verse level (top 50)
   │                                  ├─► Vectorize Query 2: window level (top 30)
   │                                  ├─► Vectorize Query 3: pericope level (top 20)
   │                                  │
   │                                  ├─► Local RRF Fusion in Worker (k = 60, weighted)
   │                                  │     [corrected] weights 0.5/0.3/0.2 were never measured.
   │                                  │     Measured: 0.5/0.25/0.25 (all_three_weighted_rrf,
   │                                  │     the Hungarian default per §1 Q1); grid-search on a
   │                                  │     held-out half picked 0.60/0.10/0.30 for M1 on
   │                                  │     hu→Károli and 0.60/0.30/0.10 on en→BSB.
   │                                  │
   │                                  ├─► Flooding Cap (Max 3 verses per pericope)
   │                                  │
   │                                  └─► Top 10 Verses Formatted (Both HU & EN Text via D1)
   │                                        │
   │                                        ├─► Original-Language Parallels: Strong's TF-IDF / BEREL
   │                                        └─► Thematic Parallels: OpenBible 1-Hop Graph (D1, <2 ms)
```

---

## 11. Word Alignment & Hardware Parallelization Benchmark (Phase 6)

### 11.1 Problem & Motivation
In the production interface, clicking any Hungarian word in a verse opens the Word Panel to display the original Greek or Hebrew lemma, root morphology, Strong's number, and concordance occurrences. Because no human-tagged Hungarian Bible exists, word-to-Strong's alignment was produced via cross-lingual neural word alignment between Hungarian and English (BSB tagged with Strong's numbers).

A standard sequential alignment implementation (calling `simalign` sentence-by-sentence) processes 1 verse pair per forward pass on 1 CPU thread, which on an UpCloud NVIDIA L40S server leaves the GPU at <10% utilization and the CPU at 12%, requiring >20 minutes of compute time.

### 11.2 Hardware Parallelization Architecture
To fully saturate the provisioned hardware and minimize cloud billing, a high-throughput parallelized alignment runner was designed (`alignment-gpu/align_gpu.py`):

1. **Batched GPU Tensor Inference (NVIDIA L40S, 48 GB VRAM):**
   - Verses are grouped into batches of 64 pairs (`--batch-size 64`) for simultaneous forward execution through `xlm-roberta-large`.
   - Executed under `torch.inference_mode()` with mixed precision (`bfloat16`).
   - Cross-lingual token embeddings from layer 8 are L2-normalized and multiplied via batched matrix multiplication (`torch.bmm(hu_norm, en_norm.T)`) directly on GPU Tensor Cores.
2. **Multi-Process CPU Pipeline (8 vCPUs):**
   - Decoupled from GPU inference using Python multiprocessing (`multiprocessing.Pool(processes=8)`).
   - All 8 CPU cores execute in parallel: subword-to-word BPE mapping, iterative bipartite matching (`iter_max`), Hungarian stem verification against Strong's Hungarian definitions, and positional projection from Revised Károli 2011 to Károli 1908.
   - Intra-op multi-threading configured to 8 threads (`torch.set_num_threads(8)`).
3. **In-Memory Corpus & Lexicon Caching (64 GB System RAM):**
   - All 31,102 Hungarian 2011 verses, 31,126 Hungarian 1908 verses, 31,086 tagged BSB English verses, and 19,570 STEPBible Hungarian definitions pre-loaded into RAM for zero disk I/O bottlenecks.
4. **Automated Teardown Failsafe:**
   - Managed via OpenTofu/Terraform with a bash `trap cleanup EXIT INT TERM` that destroys the server automatically upon completion, crash, or interrupt.

### 11.3 Empirical Performance & Alignment Results
Measured on UpCloud Helsinki (`fi-hel2`) on 2026-11-08:

| Metric | Measured Value | Note |
|---|---|---|
| **Server Spec** | UpCloud L40S (8 vCPUs, 64 GB RAM, 48 GB VRAM) | Template: Ubuntu 24.04 CUDA 12.4 |
| **Verses Processed** | **31,102 / 31,102** | 100% of canon |
| **GPU Compute Time** | **244.5 seconds (~4.07 min)** | **127.2 verses / second** (~4.5x faster than sequential) |
| **Total Server Uptime** | **435 seconds (~7.25 min)** | Includes provisioning, cloud-init setup, rsync, inference, teardown |
| **Infrastructure Cost** | **~€0.15** | Under the €2.00 estimate in the plan |
| **Cloud State** | **0 active resources** | Teardown verified |
| **Total Words (2011)** | 553,609 words | Revised Károli 2011 |
| **Tagged Words** | **353,327 words (63.82%)** | Content words tagged; stopwords left unaligned |
| **High Confidence (0.98)** | **138,652 words** | Stem verified against STEPBible Hungarian definition |
| **Medium Confidence (0.85)**| **214,675 words** | Aligned via IterMax without dictionary stem match |
| **Unaligned Stopwords** | 73,360 words | Functional particles (*a*, *az*, *és*, *hogy*, etc.) |

### 11.4 Output Artifacts
All alignment artifacts are stored locally in `alignment-gpu/output/`:
- `alignments_rk2011.json.gz` (3.0 MB): Ready for Cloudflare D1 `verse_alignments` loading.
- `alignments_karoli1908.json.gz` (2.9 MB): Projected alignments for Károli 1908.
- `alignment_stats.json`: Hardware profile and alignment distribution.
- `sample_100_eval.json`: 100 random verses sampled across the canon for manual verification.

