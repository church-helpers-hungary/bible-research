# Hybrid search: BM25 keywords next to bge-m3 vectors

Status (2026-11-17): built and measured in the Rust API (`bible-api`, branch `v2-port-impl`, worktree
`.claude/worktrees/v2-port-impl-35c0d4`). It runs on the local Worker and local D1 mirror only.
The online D1 is not loaded yet, and the changes are not committed.

---

## 1. The problem

Searching **"Vette a kenyeret"** ("he took the bread") returned the anointing at Bethany (Mt 26:7,
*kenet*, "ointment") and the Kenites (*kéniek*). The Last Supper verses, which contain the phrase
almost word for word, did not appear at all.

### Diagnosis

The search was dense only. The query is embedded with **bge-m3** (Workers AI) and matched in Qdrant
on three levels (verse, window, pericope), merged with weighted RRF. Measured on the query:

| Verse | Cosine with "Vette a kenyeret" |
|---|---|
| Mt 26:7 (anointing, *kenet*) | **0.458** |
| Mt 26:26 (Last Supper, *vette a kenyeret*) | 0.355 |

- For a short phrase, bge-m3 leans on the surface sound of the Hungarian word pieces: *kenyeret*
  and *kenet* share tokens.
- Even capitalisation moves the vector: "Kenyér" and "kenyér" give vectors only 0.557 similar.
- The Python API showed the same thing, so it was not a porting bug.

### Why a reranker could not fix it

- **The right verses were never candidates.** The Last Supper verses were not in the top 1,000 vector
  matches, and a reranker can only reorder what retrieval brings back.
- **There is no good Hungarian reranker on Workers AI.** Its only reranker,
  `@cf/baai/bge-reranker-base`, was tested on Hungarian:
  - It got the literal phrase right.
  - It was wrong on real questions. It put the feeding of the 5,000 above the Last Supper, and the
    anointing-oil recipe (Ex 30) above the anointing.

The missing signal was the words themselves. That calls for a **keyword retrieval leg** next to the
vectors: hybrid search.

---

## 2. Design overview

```
            query ─────────────┬──────────────────────────────┐
                               │                              │
                    bge-m3 embed (Workers AI)      keyword::search (D1, verse_fts)
                               │                     ├─ exact phrase  ─┐ BM25, top 15
                               │                     └─ prefix words  ─┘ (one D1 batch)
                      Qdrant: verse / window /                │
                      pericope (+ titles)                     │
                               │                              │
                               └──────── weighted RRF ────────┘
                                 vector levels: w / (60 + rank)
                                 phrase list:   2.0 / (60 + rank)
                                 word list:     0.5 / (60 + rank)
                                               │
                                     passages (verse / window / section)
```

- The keyword search runs **at the same time** as the embedding call (`futures_util::future::join`),
  so it adds no noticeable time.
- The keyword leg returns **two ranked lists**, each with its own weight:
  1. **Exact phrase.** Verses that contain the whole query word for word. This is strong evidence,
     because the user is quoting a verse. Default weight 2.0.
  2. **Content words.** Verses that contain the query's content words, matched by prefix so Hungarian
     endings still match. Ranked by BM25. Default weight 0.5.
- Both lists are merged into the **same weighted RRF** that already merges the three vector levels
  and the title matches. Nothing downstream needed to change apart from one filter (section 5.4).

---

## 3. The index: `verse_fts`

### Schema (migration `migrations_v2/0008_verse_fts.sql`)

```sql
CREATE VIRTUAL TABLE IF NOT EXISTS verse_fts
  USING fts5(text, content='', tokenize='unicode61 remove_diacritics 2');
```

- **FTS5 is built into SQLite**, so it works in D1 with no extra service.
- **`content=''` (contentless).** The index stores only the tokens, not the text again; the text
  already lives in `verses`. That keeps the D1 size small. The cost is that rows cannot be updated
  or replaced, only rebuilt.
- **`remove_diacritics 2`** folds accents: *kenyér* = *kenyer*, *Jézus* = *jezus*. The query side
  folds the same way (section 4), so both sides meet in plain ASCII.
- **`rowid` = the verse row id** from `verses`: translation ord × 10⁸ + book ord × 10⁶ + chapter ×
  1000 + verse. A query keeps to one translation with a `rowid BETWEEN` range, so there is no
  join and no extra column.

### Contents

| Translation | Language | Ord | Verses |
|---|---|---|---|
| rk2011 (Revised Károli 2011) | hu | 2 | 31,102 |
| bsb (Berean Standard Bible) | en | 4 | 31,086 |
| **Total** | | | **62,188** |

These are the two translations `/v2/search` searches by default (`hu` → rk2011, `en` → bsb).

### How it is built

- **Local mirror:** `python3 pipeline/v2db/build_verse_fts.py [--db pipeline/v2db/out/bible_v2_d1_mirror.sqlite]`
  - Drops and recreates `verse_fts`, fills it with `INSERT … SELECT id, text FROM verses` for each
    translation, and prints a probe query.
  - Refuses to touch the source database (`bible_v2_int_compact.sqlite`).
- **Online D1:** `pipeline/scripts/v2_remote_load_sql.py --set m16` (in `bible-api`).
  - Writes 132 statements, one per book per translation (66 × 2), each
    `INSERT INTO verse_fts (rowid, text) SELECT id, text FROM verses WHERE id BETWEEN lo AND lo+999999`.
  - It copies from `verses`, which is already in D1, so no verse text is uploaded again.
  - **Not idempotent:** contentless FTS5 rows cannot be replaced. Run it once, on an empty table.
  - `checks_m16.sql` counts the rows afterwards (expect 62,188).

---

## 4. Building the query (`src/v2/search/keyword.rs`)

`fts_query(q, lang)` turns the user's text into two FTS5 `MATCH` expressions.

1. **Fold** the query with the shared `fold()` (`src/v2/fold.rs`): lowercase, strip accents, and turn
   every run of characters outside `[a-z0-9 ]` into one space. This matches the tokenizer, and it
   makes injection impossible: no quotes, `*`, `(`, `:` or `-` survive, so the phrase needs no
   escaping. FTS5 operators typed by the user (`OR`, `NEAR`) become plain lowercase words.
2. **Content words.** Skip a word if:
   - it is shorter than 3 letters,
   - it is a stop word (a Hungarian list for `hu` and an English list for `en`, both including
     question words such as *hogyan*/*how* and *biblia*/*bible*), or
   - it is all digits.
3. **Stem by prefix.** Hungarian is agglutinative, and there is no Hungarian stemmer in FTS5. Instead,
   each word is cut to a prefix and searched as `prefix*`:
   - Words of 4 letters or fewer are kept whole.
   - Longer words keep `len − 2` letters, clamped to between 4 and 7.

   | Word | Term | Also matches |
   |---|---|---|
   | kenyeret | `kenyer*` | kenyér, kenyerek, kenyerét |
   | vette | `vett*` | vettek, vettétek |
   | tanítványoknak | `tanitva*` | tanítvány, tanítványai |
   | Kenyér | `keny*` | kenyér, kenyerek |

   The terms are joined with `OR`, and BM25 ranks verses with more (and rarer) matching terms first.
4. **Exact phrase.** If the query has 2 or more words, the whole folded query in quotes, stop words
   included (`"vette a kenyeret"`). A one-word query has no phrase list.
5. If no content word is left (for example "a ki az"), the keyword leg is skipped.

Examples (from the unit test `keyword::tests::queries`):

| Query | Phrase | Words |
|---|---|---|
| Vette a kenyeret | `"vette a kenyeret"` | `vett* OR kenyer*` |
| Ki kente fel Jézus fejét? | `"ki kente fel jezus fejet"` | `kent* OR jezu* OR feje*` |
| a ki az | (none) | (none: leg skipped) |
| "quoted" OR NEAR | `"quoted or near"` | `quot* OR near*` |

### The D1 query

`keyword::search(db, q, lang, trans)` sends both lists in **one D1 batch**:

```sql
SELECT rowid AS id FROM verse_fts
WHERE verse_fts MATCH ?1 AND rowid BETWEEN ?2 AND ?3
ORDER BY bm25(verse_fts) LIMIT ?4          -- LIMIT = 15
```

- `?2 .. ?3` is the search translation's id range (`ord × 10⁸ .. ord × 10⁸ + 10⁸ − 1`).
- The result ids are turned back into OSIS refs (`osis_of`), giving `(phrase_hits, word_hits)`.
- 15 hits per list is about as many as one vector level contributes to the top of the fusion.

---

## 5. Fusion (`src/v2/search/rrf.rs`, `src/v2/search/mod.rs`)

### 5.1 Weighted RRF

The vector levels already used weighted Reciprocal Rank Fusion, with k = 60:

    score(verse) = Σ over lists  weight_list / (60 + rank_in_list)

The new method `Fused::add_keywords(verses, weight)` adds a keyword list to the same sum:

- Each verse at 1-based rank *r* gets `weight / (60 + r)`.
- **A verse already found by the vectors** gets the contribution added to its score.
- **A verse only the keywords found** is added as a new candidate, with cosine 0.
- The verse's details record level `"keyword"`: its best rank and summed contribution. The debug
  output shows them.
- `add_keywords` is called twice: once for the phrase list (weight `pw`) and once for the word list
  (weight `kw`). A verse in both lists gets both contributions.

What the weights mean in practice:

- **Phrase list, 2.0:** the first phrase hit gets 2/61 ≈ 0.033. That is more than any single vector
  rank-1 contribution. So a verse quoted word for word lands at or near the top, unless the vectors
  strongly disagree on every level.
- **Word list, 0.5:** a word-list hit gets at most 0.5/61 ≈ 0.008. That is enough to lift a verse
  the vectors already liked, or to bring in a verse they missed, but not enough on its own to
  outrank strong semantic matches.

### 5.2 Order of operations in `search::run`

1. Validate and route the request; work out `kw` and `pw` (section 6).
2. `join(vector::embed(q), keyword::search(q))` runs both at once. If both weights are 0, the
   keyword search is not run.
3. Qdrant search (three levels plus titles) and the sermon search run side by side.
4. `rrf::fuse` over the vector levels, then `add_titles`, then `add_keywords(phrase, pw)`, then
   `add_keywords(words, kw)`, then `sort`.
5. Passage assembly as before.

### 5.3 `best_level`

`best_level()` labels a hit by the level that contributed most. A hit found mainly by the keyword
lists counts as **`"verse"`**, because the keyword leg finds single verses. So the result is shown as
a verse view, not a section.

### 5.4 Passage filter (`src/v2/passages.rs`)

Passage assembly keeps verses that were hits at verse level (or that belong to a short named
passage). Keyword hits had to be let through as well:

```rust
d.has("verse") || d.has("keyword") || d.named
```

Without this, a verse found only by the keywords would be ranked but then dropped from the page.

---

## 6. Configuration and the API

| Setting | Default | Where |
|---|---|---|
| Word-list weight | 0.5 | `keyword::WEIGHT`; the `KEYWORD_WEIGHT` var; the request's `fusion.keyword_weight` |
| Phrase-list weight | 2.0 | `keyword::PHRASE_WEIGHT`; the `PHRASE_WEIGHT` var; the request's `fusion.phrase_weight` |
| Hits per list | 15 | `keyword::LIMIT` (compile-time) |

- A request value overrides the var, and the var overrides the default.
- **A weight of 0 turns that list off.** Both 0 means pure dense search, as before.
- Request example:

  ```json
  { "q": "Vette a kenyeret", "lang": "hu", "debug": true,
    "fusion": { "keyword_weight": 0.5, "phrase_weight": 2.0 } }
  ```

- **Validation** (`src/v2/validate.rs`): `SearchRequest` has `keyword: Option<f64>` and
  `phrase: Option<f64>`, parsed from `fusion.keyword_weight` and `fusion.phrase_weight`. Each must be
  a finite number ≥ 0; otherwise the API answers 400 ("Érvénytelen fúziós súly").
- **Cache:** the search cache key (`src/v2/mod.rs`) includes `kw`, `pw` and `fts: 1`. So results
  cached before the change, or with other weights, are not reused.
- **Debug output** (`debug: true`) adds `keyword_weight`, `keyword_hits` (OSIS list), `phrase_weight`
  and `phrase_hits`.
- **`route_reason`** now reads: *"Hibrid keresés: vektor három szinten (vers + ablak + perikópa) +
  kulcsszó (BM25, pontos kifejezés), súlyozott RRF fúzióval"*.

---

## 7. Evaluation

### 7.1 Question sets

- **The 198 evaluation questions** (99 hu, 99 en), the existing benchmark. These are
  natural-language questions ("Who anointed Jesus' head?"), not quotes.
- **A new quote set: 60 verbatim fragments** (30 hu from rk2011, 30 en from bsb), made by
  `pipeline/scripts/make_quote_set.py`:
  - 3–5 consecutive words from the middle of a random verse, fixed seed `20261117`.
  - This mimics someone typing a half-remembered line, like "vette a kenyeret".
  - Expected verses: every verse of that translation containing the fragment (FTS5 phrase match on
    the mirror). The primary verse is the source verse.
  - Written to `results/quote_set.json`.

### 7.2 Benchmark runner changes (`pipeline/scripts/run_benchmark.py`)

- `--fusion '<json>'` is sent as the request's `fusion` object, so weights can be varied per run
  without restarting the Worker.
- `--questions <file>` runs another question set (the quote set).
- `--workers 4` runs requests in a thread pool, with 3 retries per request.

### 7.3 The grid

Six weight settings were run against the local Rust Worker (port 8790), on both sets:

| keyword / phrase | Recall@10 | PrimaryHit@5 | MRR | GroupCov@10 | Quotes Hit@5 |
|---|---|---|---|---|---|
| 0 / 0 (before) | 0.542 | 0.869 | 0.741 | 0.785 | 0.283 |
| **0.5 / 2 (default)** | **0.587** | **0.904** | **0.782** | **0.859** | **0.983** |
| 0.25 / 2 | 0.568 | 0.889 | 0.774 | 0.836 | 0.983 |
| 0.5 / 0 | 0.587 | 0.904 | 0.782 | 0.859 | 0.367 |
| 0 / 2 | 0.542 | 0.869 | 0.741 | 0.785 | 0.983 |
| 1 / 3 | 0.554 | 0.894 | 0.781 | 0.862 | 1.000 |

The first four metric columns are on the 198 questions; GroupCov@10 is over the 98 questions that
have answer groups. Per-language split for the default (0.5 / 2):

| | Recall@10 | PrimaryHit@5 | MRR | GroupCov@10 | Quotes Hit@5 |
|---|---|---|---|---|---|
| hu | 0.584 (was 0.547) | 0.899 (0.869) | 0.748 (0.724) | 0.855 (0.804) | 1.000 (0.333) |
| en | 0.591 (was 0.536) | 0.909 (0.869) | 0.816 (0.757) | 0.862 (0.765) | 0.967 (0.233) |

All runs: 0 failed requests. Raw results are in `results/hybrid/q_kw*_pw*.json` (questions) and
`results/hybrid/quotes_kw*_pw*.json` (quotes).

### 7.4 What the numbers say

- **The phrase list does nothing on questions and everything on quotes.** 0/2 is the same as the
  baseline on the questions, because no verse contains a question word for word. Yet it takes quotes
  from 28% to 98%. So it is free to keep on.
- **The word list helps the questions too.** 0.5/0 matches the default on questions: Recall@10
  +0.045, MRR +0.041, GroupCov +0.074. Questions often name the key word (*kenet*, *bárka*,
  *Goliát*) that the vectors under-weight. On quotes alone it only reaches 37%: individual words are
  too common.
- **Weight 0.5 is the sweet spot for words.** 0.25 gains less. At 1.0 Recall@10 drops back to 0.554,
  because keyword hits start crowding out good semantic matches.
- 1/3 reaches 100% on quotes but is worse on the questions, so **0.5 / 2 was chosen as the default.**

### 7.5 Caveats

- **The quote set favours this method.** Its expected verses were found with the same FTS5 phrase
  match the phrase list uses. The 98–100% is an upper bound for "user types an exact fragment". The
  198 questions, built independently, are the neutral evidence.
- **Typos and other translations are not covered.** A fragment remembered from another Hungarian
  translation (for example the old Károli) or misspelled will not phrase-match. It falls back to the
  word list and the vectors.
- **The weights were tuned on the same 198 questions they are reported on.** With six settings the
  risk of overfitting is small, but it is not zero.

### 7.6 Checked on the site

On the local site (dev server 5173 → Rust Worker 8790), "Vette a kenyeret" now opens with:

1. Lk 24:30
2. Jn 21:13
3. 1Kor 11:23
4. Mt 26:26
5. Lk 22:19

The anointing (Mt 26:7) dropped to 6th.

---

## 8. Reproducing

All commands run from `bible-research` unless noted. Nothing here runs a model on this Mac: embedding
goes to Workers AI.

```bash
# 1. Build the index into the local D1 mirror
python3 pipeline/v2db/build_verse_fts.py
```

```bash
# 2. Run the Rust Worker locally (in the bible-api worktree)
npx wrangler dev --port 8790 --ip 127.0.0.1
```

```bash
# 3. Rust unit tests (in the bible-api worktree; 114 pass)
cargo test
```

```bash
# 4. Make the quote set
python3 pipeline/scripts/make_quote_set.py
```

```bash
# 5. Benchmark one weight setting on the questions
python3 pipeline/scripts/run_benchmark.py --api http://127.0.0.1:8790 --fusion '{"keyword_weight":0.5,"phrase_weight":2}' --out evaluation/experiments/results/hybrid/q_kw0.5_pw2.json
```

```bash
# 6. The same on the quote set
python3 pipeline/scripts/run_benchmark.py --api http://127.0.0.1:8790 --questions evaluation/experiments/results/quote_set.json --fusion '{"keyword_weight":0.5,"phrase_weight":2}' --out evaluation/experiments/results/hybrid/quotes_kw0.5_pw2.json
```

Run the grid with a bash loop, not zsh: zsh does not word-split `set -- $cfg`, and every run then
fails with a JSON error.

---

## 9. Going live (not done)

Run in the `bible-api` worktree. Each step writes to the production database, so it is the owner's
step.

```bash
# 1. Create the table in the online D1 (migration 0008; 0007 is the word links)
npx wrangler d1 migrations apply bible_v2 --remote
```

```bash
# 2. Generate the fill statements
python3 pipeline/scripts/v2_remote_load_sql.py --set m16
```

```bash
# 3. Fill it: run once, on an empty table
npx wrangler d1 execute bible_v2 --remote --file remote_load/m16_01_verse_fts_01.sql
```

```bash
# 4. Check: expect 62,188 rows
npx wrangler d1 execute bible_v2 --remote --file remote_load/checks_m16.sql
```

After that, deploy the Worker. If the fill must be redone, `DROP TABLE verse_fts`, re-run the
migration's `CREATE`, then repeat step 3. Contentless rows cannot be overwritten.

---

## 10. Files

| Repo | File | What |
|---|---|---|
| bible-api | `migrations_v2/0008_verse_fts.sql` | the FTS5 table (new) |
| bible-api | `src/v2/search/keyword.rs` | query building, D1 search, tests (new) |
| bible-api | `src/v2/search/rrf.rs` | `add_keywords`; `best_level` treats keyword as verse |
| bible-api | `src/v2/search/mod.rs` | parallel keyword + embed, fusion, debug fields, route_reason |
| bible-api | `src/v2/passages.rs` | keyword hits pass the passage filter |
| bible-api | `src/v2/validate.rs` | `fusion.keyword_weight`, `fusion.phrase_weight` |
| bible-api | `src/v2/mod.rs` | `KEYWORD_WEIGHT` / `PHRASE_WEIGHT` vars; cache key |
| bible-api | `pipeline/scripts/v2_remote_load_sql.py` | load set `m16` |
| bible-research | `pipeline/v2db/build_verse_fts.py` | builds `verse_fts` in the mirror (new) |
| bible-research | `pipeline/scripts/make_quote_set.py` | the 60-fragment quote set (new) |
| bible-research | `pipeline/scripts/run_benchmark.py` | `--fusion`, `--questions`, `--workers` |
| bible-research | `results/quote_set.json`, `results/hybrid/` | the question set and the results |
| bible-research | `WORKLOG_2026-11-15_graph_phase.md` §31 | worklog entry |

---

## 11. Possible next steps

- **Search all translations,** not just rk2011 and bsb, so a fragment from the old Károli also
  phrase-matches. That means more rows in `verse_fts` and a per-query choice of range.
- **Fuzzy matching for typos,** for example an FTS5 trigram table next to the word table.
- **A real Hungarian stemmer** (Snowball/Hunspell) on both sides, instead of fixed-length prefixes.
  Prefixes over-match short stems (`keny*` also hits *kenyszerit*, from *kényszerít*) and miss
  stem changes (*ló* / *lovat*, *mű* / *művet*).
- **Re-tune the weights** if the question set grows or gains quote-like questions.
