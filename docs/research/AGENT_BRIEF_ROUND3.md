# Bible vector search evaluation: round 3 agent brief

Owner: Aron · Prepared 2026-11-08 · Read this whole file before starting.

This file is the complete brief for round 3. It contains:

1. How to start, and what this package contains
2. Background: what rounds 1 and 2 found (enough to work without the earlier docs)
3. The round 3 task: Step 0, the experiments E10–E16, compute, output, decision rule, done-when
4. The question file: schema and scoring rules
5. Rules that must never be broken

---

## 1. How to start

**Inputs:**

| What | Where |
|---|---|
| This brief | `AGENT_BRIEF_ROUND3.md` |
| Reviewed question set, 198 rows | `data/questions_reviewed.csv` (in this package) |
| Round 2 handoff: code, chunk files, vectors, results, lexicon | `bible-research-handoff-2026-11-08/` (provided separately by the owner) |
| Revised Károli 2011 text | provided by the owner; copyrighted, see section 5 |

**Put `data/questions_reviewed.csv` into the round 2 handoff tree at `data/questions_reviewed.csv`.** All paths below are relative to the handoff root.

**Owner inputs that may still be missing when you start:**

| File | Needed by | If missing |
|---|---|---|
| `reviewed_by = owner` on rows of `questions_reviewed.csv` | R0 final numbers | Run everything on the file as it is; label every result "provisional: owner review pending". |
| `data/e11_hu_queries.csv` (50 Hungarian meaning queries) | E11 | Skip E11 and say so in the report. Do not write these queries yourself: they must be independent of the gloss table. |
| 20 owner-written questions (`chosen_by = owner`) | R0 extra slice | Skip the slice. |

Do not wait for the owner; run what can run and list what is blocked.

---

## 2. Background: rounds 1 and 2

The project is a multilingual Bible search (Hungarian, English, Greek, Hebrew) combining vector search with a graph and a concordance. Production target: Cloudflare Workers + D1 + Vectorize (max 1536 dims), extending UMC-Hungary/bible-api.

### 2.1 Texts and indexes

- Hungarian: **Revised Károli 2011** (copyrighted, experiment only). Károli 1908 was replaced; 2011 wins on all 7 model configs (bge-m3 hu→en Recall@1 0.913 → 0.962).
- English: **Berean Standard Bible (BSB)**, CC0, with section headings.
- Greek NT: SBLGNT via STEPBible TAGNT (CC BY 4.0). Greek LXX: Swete (CC BY-SA 4.0), surface forms only.
- Hebrew: Westminster Leningrad Codex via STEPBible TAHOT / morphhb.
- Three chunk levels per text: **verse**; **window** (3 verses, stride 2, never crossing a pericope edge); **pericope** (section with heading; long ones split with one-verse overlap). Revised Károli under the XLM-R tokenizer: 31,102 + 15,119 + 9,562 = 55,783 vectors. Chunk counts differ per tokenizer (Qwen3: 16,406 pericope chunks), so chunk files are per tokenizer.
- One index per model × text × level, never two in one file: `vectors/<model>/<text>/<level>/{vectors.npy, chunks.parquet, meta.json}`.

### 2.2 Models

| ID | Model | Dim | Notes |
|---|---|---|---|
| M1 | `BAAI/bge-m3` | 1024 | Default. Hosted endpoint verified equal to local (mean cosine 1.000167). |
| M2 | `bowphs/SPhilBerta` | 768 | Greek / Latin / English |
| M3 | `dicta-il/BEREL_3.0` | 768 | Hebrew, frozen, mean pooling |
| M4 | `intfloat/multilingual-e5-large` | 1024 | `query:` / `passage:` prefixes |
| M5 | `Qwen/Qwen3-Embedding-0.6B` | 1024 | Fails in Hungarian |
| M6 | `Qwen/Qwen3-Embedding-4B` | 2560 (also 1024, 1536 truncated) | |
| M7 | `Qwen/Qwen3-Embedding-8B` | 4096 | Most accurate; no hosted query path yet |
| L | Strong's TF-IDF (sparse) | – | Original-language baseline |

### 2.3 Round 2 answers (100 unreviewed questions; provisional)

| # | Question | Answer |
|---|---|---|
| 1 | Model for HU/EN questions | bge-m3 default (HU→Károli Recall@10 0.4073, all three levels RRF). M7 best everywhere (0.5073; HU→BSB 0.6037; EN→BSB 0.6190) but needs a GPU at query time. M6 not significantly better than M1 on HU→Károli. |
| 2 | Levels | Verse + window + pericope, RRF k = 60. Pericope alone loses significantly on narrow questions everywhere and on all 21 model × corpus topic cells. Broad HU→Károli HitRate@5: 0.36 (verse) → 0.84 (fused). |
| 3 | Headings before pericopes | Help only bge-m3 (+0.005 / +0.020 / +0.031 Recall@10). |
| 4 | Revised Károli 2011 vs 1908 | 2011 wins 7 of 7. |
| 5 | TF-IDF + neural fusion, original languages | Hebrew yes (L + BEREL 0.1929 → 0.2223, +0.0295 [+0.0153, +0.0435]). Greek NT no (+0.0094 ns). Verse level only: window and pericope are significantly worse in every original-language corpus. |
| 6 | Hungarian meaning → Strong's | HitRate@5 0.62 with bge-m3 over **English glosses** (EN queries 0.90; char TF-IDF in HU 0.04). Hungarian-gloss variant unscoreable: test queries leaked into the glosses. Adding the lexicon definition to the index drops EN HitRate@5 0.90 → 0.26. |

Other round 2 facts you need:

- **Thematic parallels fail**: on 30 pairs sharing no Strong's numbers, TF-IDF 0/30, neural 2/30, fused 1/30, pericope-as-query 3/30.
- **NT → LXX quotations work**: 5/5 in top 10 for SPhilBERTa and bge-m3.
- **Concordance is exact by Strong's number** (20/20 match STEPBible; G26 agape: 114 occurrences, 104 verses). Lemma search over-returns in Hebrew (H6944: 619 vs 424). Strong's number is the key.
- **Cost**: 55.5 GPU minutes on an UpCloud L40S (€1.11/h), 70 index builds, about €2.22. Most server time was model download and upload.

### 2.4 Known defects carried into round 3

- `gemini/src/eval_e7.py` flooding-cap bug: `chunk_id.split("__p")[0]` treats every pericope as one, capping the whole top 10 at 3 verses. `claude/results/e7_fixed.csv` is the corrected re-score; Gemini's own `e6.csv`, `e7.csv` and report still carry the bug.
- `gemini/results/examples.md` quotes Revised Károli 2011 verbatim: never publish it.
- The E9 Hungarian gloss test leaked (queries written from the same term list as the glosses).
- Revised Károli versification was mapped with the edition's own shift markers (121 unpaired verses → 16), not the Copenhagen Alliance mapping.

---

## 3. Round 3 task

### 3.1 Goal

**Turn round 2's provisional answers into a production query pipeline: confirm levels and model on the reviewed question set, then test what round 2 left open.** Most of it runs on CPU against the round 2 vectors; only E10 and E12 need new embeddings.

Answer these, each with a number and a 95% paired-bootstrap interval:

1. After the review, do round 2's conclusions hold: bge-m3 + verse/window/pericope RRF default, pericope alone rejected? (R0)
2. Does a book-and-reference prefix before the verse text help or hurt verse-level retrieval? (E10)
3. Do the machine-made Hungarian glosses improve Hungarian meaning → Strong's lookup, on an independent test set? (E11)
4. Does adding BM25 (FTS5) or bge-m3's sparse weights to the dense fusion improve HU and EN questions? (E12)
5. Is a Hungarian question better served by the English index, the Hungarian index or both, and can Qwen3-4B/8B embed a query fast enough on CPU? (E13)
6. Does a cross-encoder reranker on the top 50 beat the best fusion, and at what latency? (E14)

Plus two capability probes: thematic parallels by hops (E15), and routing word queries to the concordance (E16).

### 3.2 Candidate query pipeline

```
Question (HU or EN)
  └─ Query embedding: bge-m3 default; Qwen3-4B/8B if fast enough on CPU (E13)
       ├─ Dense, 3 levels                (kept from round 2; E10 tests a verse prefix)
       ├─ BM25 / FTS5, raw + stemmed     (E12, test)
       ├─ bge-m3 sparse lexical weights  (E12, test)
       └─ English index for HU questions (E13, test)
  └─ Fuse by verse_id: RRF k = 60       (kept)
  └─ Rerank top 50                      (E14, test)
  └─ Top 10 verses, both translations   (output)
       ├─ Original-language parallels: verse_id → Strong's TF-IDF (+ BEREL in Hebrew)  (kept)
       └─ Thematic hops: OpenBible graph or translation-index hop                        (E15, test)

Word query ("where does agape occur", "G26", "hesed")
  └─ Router (E16) → lexicon (transliteration / lemma / Strong's) → concordance SQL
```

Each test stage is kept only if it passes the decision rule (3.6).

### 3.3 Step 0 / R0: fixes and re-run on the reviewed set

- [ ] Use `data/questions_reviewed.csv` (schema in section 4). Score Recall@10 against `expected_verses` as before, and add **PrimaryHit@5** (at least one primary verse in the top 5). For narrow questions PrimaryHit@5 is the headline metric.
- [ ] For rows with `answer_groups`, add **GroupCoverage@10** and **AllGroups@10** (section 4.3). Report every `category` as its own slice.
- [ ] English rows mirror Hungarian rows (`mirror_of`). For HU vs EN comparisons bootstrap over pairs, not over independent questions.
- [ ] Fix `gemini/src/eval_e7.py`: replace `chunk_id.split("__p")[0]` with `re.sub(r"__p\d+$", "", chunk_id)` in both places. Confirm it reproduces `claude/results/e7_fixed.csv` on the old 100-question file before using it.
- [ ] Re-run E6, E6-topics and E7 for M1, M4, M6 and M7 on the reviewed set. Report new numbers beside round 2's and list which conclusions changed. Score owner-written questions (`chosen_by = owner`) as a separate slice when present.
- [ ] Check the versification of Mic 5:2 (Hebrew 5:1), Isa 9:6 (Hebrew 9:5) and Ps 51 (superscription shift) in the Revised Károli map; all three are expected answers.
- [ ] Move `gemini/results/examples.md` out of the tree.

### 3.4 Experiments

| ID | Question | Variants | Corpora | Main metric | Compute |
|---|---|---|---|---|---|
| E10 | Book prefix at verse level | none · `Book C:V — text` · `Book — text` | RK2011, BSB | PrimaryHit@5, Recall@10 narrow; cross-book parallel rank | ~124k short chunks, bge-m3 |
| E11 | Hungarian glosses, clean test | EN gloss · EN + HU gloss · HU gloss | E9 lexicon | HitRate@5, MRR | queries only |
| E12 | Lexical hybrid | dense · + BM25 · + bge-m3 sparse · + both | HU→RK2011, HU→BSB, EN→BSB | Recall@10, HitRate@5, GroupCoverage@10 | sparse pass over 2 texts |
| E13 | Cross-lingual route + query cost | HU index · EN index · both fused; M1, M6, M7 | HU questions | Recall@10; p50/p95 ms | queries only |
| E14 | Reranker | none · bge-reranker-v2-m3 · Qwen3-Reranker-0.6B, top 50 | all 3 question corpora | Recall@10, nDCG@10, PrimaryHit@5; ms/query | CPU |
| E15 | Thematic parallels | graph hop · translation hop · both | WLC, SBLGNT | hits@10 | CPU |
| E16 | Word-query routing | rules · small LLM | 40 word queries + question set | router accuracy; exact-match vs STEPBible | CPU |

**E10: book name before the verse.** Tests an unmeasured claim: that a reference prefix pulls a verse toward its book and away from parallels in other books.

- Re-embed the verse level of Revised Károli 2011 (Hungarian book names) and BSB (English names) with bge-m3 in two prefixed forms; the plain form exists.
- Score the questions at verse level and inside the three-level fusion.
- Cross-book test: OpenBible pairs with votes ≥ 5 whose verses are in different books (synoptic parallels, OT quotations in the NT); measure the partner verse's rank with and without the prefix. The `gospel_parallel`, `paul_ot`, `david` and `prophecy_*` slices are the in-set version of this test.
- Score questions that name a book separately, and compare against a metadata filter on `book` (no re-embedding).
- Save as `vectors/M1/<text>/verse-refprefix/` and `verse-bookprefix/`.

**E11: Hungarian glosses on an independent test.** Uses the owner's 50 queries (`data/e11_hu_queries.csv`).

- First run round 2's leakage audit on the new queries and report how many appear verbatim in an expected gloss.
- Index variants: English glosses; English + Hungarian; Hungarian alone. Engines: bge-m3 and char TF-IDF.
- Report HitRate@5 and MRR per variant, split by Strong's entries with and without a Hungarian gloss (13,324 vs 6,246). Keep definitions out of the index.

**E12: lexical hybrid.** Round 2 never tested BM25 on real questions.

- FTS5 over Revised Károli 2011 with two columns: `unicode61 remove_diacritics 0` on the raw text, and the same text stemmed with Snowball Hungarian (stem queries the same way). BSB with `porter`.
- bge-m3 sparse lexical weights (`BGEM3FlagModel(..., return_sparse=True)`), verse level, stored as CSR.
- Fuse each with the dense three-level list by RRF k = 60, and all together. List which questions BM25 rescued and which it pushed out.

**E13: which index serves a Hungarian question.** Round 2: M7 reaches 0.60 Recall@10 for HU questions over BSB against 0.51 over Revised Károli.

- Routes per model (M1, M6 2560d, M7): Hungarian index; English index; both fused by RRF on verse ID after the Revised Károli ↔ BSB versification map.
- Embed all questions on CPU with M1, M6, M7 in fp32 and 8-bit (ONNX int8 or GGUF Q8 via llama.cpp, whichever loads). Report p50 / p95 ms per query and peak RAM in `results/e13_latency.csv`.
- Search for hosted Qwen3-Embedding-4B / 8B endpoints. For each: provider, price per million tokens, date checked, and a vector check against local (mean cosine ≥ 0.99 on 100 verses). Do not assume an endpoint exists.

**E14: reranking the top 50.** Map the best fused list to verses, take the top 50, rerank with `BAAI/bge-reranker-v2-m3` and `Qwen/Qwen3-Reranker-0.6B`. Rerank Hungarian questions against Hungarian verse text. Report metrics per corpus, question type and category, and CPU ms per query. Also try top 20.

**E15: thematic parallels by hops.**

- Graph hop: OpenBible neighbours of the source verse, 1 and 2 hops, ranked by votes.
- Translation hop: source verse's BSB vector → nearest BSB verses (bge-m3, verse level) → back to the original by verse ID.
- The 30 pairs are in `gemini/questions/thematic_parallels.csv`. Before scoring, report how many pairs are in OpenBible: those score the graph hop for free. Add new pairs only from outside OpenBible.
- Score hits@10 per method. If neither hop reaches 10 of 30, record the capability as absent and stop.

**E16: route word queries to the concordance.** "where does agape occur" fails on every vector and BM25 index: "agape" is in neither the BSB nor Greek script. It is a word lookup.

- Router labels each query `word` (Strong's number, lemma, transliteration or surface form, alone or inside "where does X occur" / "hol fordul elő X") or `question`. Rules first, then a small LLM call; report both.
- `word` → lexicon lookup (transliteration / lemma / Strong's) → `SELECT verse_id FROM word_tokens WHERE strong = ?`. Offer related numbers (G26 → G25) as an option, not by default.
- Test set: write 40 word queries (20 HU, 20 EN; Strong's numbers, Greek and Hebrew script, transliterations such as `agape`, `hesed`, `chesed`, `shalom`) and run them with the question set. Report router accuracy and, for word queries, the exact-match rate against STEPBible counts.

### 3.5 Compute and output

**Run on CPU; rent the UpCloud GPU only if the E10 + E12 embedding pass would take more than 3 hours.** If needed, reuse `gemini/infra/run.sh` unchanged: apply, upload, embed, download, `sha256sum -c`, destroy, with the `trap` destroying the server on every exit path. UpCloud is only for embedding; vectors come back to local disk.

```
vectors/M1/<text>/verse-refprefix/{vectors.npy, chunks.parquet, meta.json}
vectors/M1/<text>/verse-bookprefix/...
vectors/M1-sparse/<text>/verse/{matrix.npz, vocab.json, meta.json}
fts/<text>.sqlite                      # FTS5, raw + stemmed columns
results/r0_e7_reviewed.csv            # same columns as e7_fixed.csv + PrimaryHit@5, GroupCoverage@10, AllGroups@10, category
results/e10.csv ... results/e16.csv
results/e13_latency.csv               # model, precision, p50_ms, p95_ms, peak_ram_mb
report.md                             # the answers first, then one section per experiment
manifest.sha256
```

### 3.6 Scoring and decision rule

- Same as round 2: Recall@10, MRR, nDCG@10, HitRate@5, flooding cap of 3 verses per pericope, paired bootstrap 1,000 resamples, seed 42. New: PrimaryHit@5, GroupCoverage@10, AllGroups@10.
- Report narrow and broad questions separately, and every category separately; never only the pooled number.
- **Keep a variant only if** some question type gains significantly on Recall@10, HitRate@5 or PrimaryHit@5 against its baseline **and** no question type loses significantly on any of them. Latency goes next to the gain; the owner decides whether it is worth it.

### 3.7 Done when

- [ ] Owner review status stated (confirmed, or results labelled provisional)
- [ ] `eval_e7.py` fixed in both places; both lanes give the same numbers
- [ ] R0 re-run on the reviewed set, with a list of conclusions that changed
- [ ] E10–E16 results in `results/`, each with narrow / broad and per-category rows and intervals (E11 marked blocked if owner queries are missing)
- [ ] E11 leakage audit printed before its results
- [ ] E13 latency table and the hosted-endpoint check, with the date checked
- [ ] E15 OpenBible overlap reported
- [ ] `report.md` opens with the answers and one production-pipeline table: each kept stage, its gain with interval, its added latency
- [ ] No Revised Károli 2011 text in any shared file; `examples.md` regenerated from the indexes and withholding Hungarian text
- [ ] `manifest.sha256` verifies; if a GPU was used, Terraform state holds zero resources

---

## 4. The question file: `data/questions_reviewed.csv`

### 4.1 Contents

198 questions, all with English mirrors of Hungarian rows:

| Category | Rows (HU + EN) | Tag | Source |
|---|---|---|---|
| `original` | 100 | 50 narrow, 50 broad | round 2 set, pre-reviewed: 54 approved, 46 edited |
| `gospel_parallel` | 24 | narrow | the same teaching of Jesus in several gospels, worded differently |
| `paul_ot` | 20 | narrow | Paul quoting or retelling the Old Testament |
| `david` | 12 | narrow | Jesus (or Paul) referring to David |
| `prophecy_messiah` | 18 | narrow | prophecies about the Messiah and their NT citations |
| `prophecy_end` | 18 | narrow | end-time prophecies in Daniel, Isaiah, the gospels, Revelation |
| `prophecy_hard` | 6 | narrow | hard visions (writing on the wall, the potter, seventy years) |

The prophecy questions ask **where** a text is, never what it means: no interpretation of the seventy weeks, the thousand years or the beasts is built into the test.

### 4.2 Columns

| Column | Meaning |
|---|---|
| `question_id` | Q001–Q198 |
| `lang` | `hu` or `en` |
| `tag` | `narrow` (one passage answers) or `broad` (a theme) |
| `question` | the query text |
| `expected_verses` | all relevant verses (primary + related), OSIS ids, `;`-separated. Use for Recall@10. |
| `primary_verses` | verses that actually answer the question. Use for PrimaryHit@5. |
| `related_verses` | on topic but not the answer |
| `answer_groups` | new categories only: groups separated by `\|`, verses in a group by `;`. One group = one witness (one gospel, Paul's verse, the OT source). |
| `category` | see 4.1 |
| `mirror_of` | for EN rows: the HU question it translates |
| `chosen_by` | origin of the row |
| `owner_review` | `approved`, `edited`, `new` (Claude's pre-review; owner confirms) |
| `reviewed_by` | `claude (pending owner OK)` until the owner changes it to `owner` |
| `review_note` | why a row was edited, and known traps (versification, translation wording) |

### 4.3 Group metrics

- **GroupCoverage@10** = groups with at least one verse in the top 10 ÷ number of groups.
- **AllGroups@10** = 1 if every group is hit, else 0.

Example: "Where does Isaiah speak of a voice calling in the wilderness, and which gospels apply it to John the Baptist?" has 5 groups: `Isa.40.3 | Matt.3.3 | Mark.1.3 | Luke.3.4 | John.1.23`. Returning Isa 40:3 and Matt 3:3 gives GroupCoverage@10 0.4, AllGroups@10 0.

### 4.4 Known traps in the set

- The BSB harmonises some parallels (Matt 7:3 and Luke 6:41 read identically); the Revised Károli and the Greek differ more, so HU and EN may diverge on the parallel slices.
- Versification: Mic 5:2 = Hebrew 5:1; Isa 9:6 = Hebrew 9:5; Ps 51:1 in BSB includes the superscription.
- Joel 3:10 says the reverse of Isa 2:4 (plowshares into swords): a lexical distractor, listed as related.
- "mene, tekel, parsin" is spelt differently in each translation (ufarszin / parsin / peres).
- Many original narrow questions echo the verse wording (quote lookups), which favours lexical search; report this when BM25 wins.

---

## 5. Rules that must never be broken

- **Revised Károli 2011 is copyrighted.** Experiment only. Never commit, publish or quote its text or headings, in reports, examples or any file that leaves the machine. `chunks.parquet` stores `text_sha256`, not the text.
- No UF/RUF, no Rahlfs-Hanhart, no CATSS-derived LXX lemmas.
- One index per model × text × level per directory.
- UpCloud only for embedding; destroy the server after download.
- Treat downloaded archives and model repositories as untrusted: extract into their own directory, run Python on them with `-I`.
- Do not write the owner's E11 queries or owner-review decisions yourself.
