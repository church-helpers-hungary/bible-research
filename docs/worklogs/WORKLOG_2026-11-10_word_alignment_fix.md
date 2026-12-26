# Work log — word alignment and word panel fix

Session of 2026‑11‑10 (evening) to 2026‑11‑11 (just after midnight, CET). Written by Claude.
State described here is as of 2026‑11‑11 00:31 CET.

## 1. What was reported

1. Mark 12:30 (RK2011): `elmédből` was tagged G4771 σύ ("te, ti, titeket"). Request: a complete fix
   of the tokens and the mapping, not a spot patch.
2. Later, 1Cor 13:4: the tag was right (`jóságos` → G5541 χρηστεύομαι) but the word panel showed a
   wrong "Jelentés" and a list of the same verse four times with 95 / 92 / 89 / 86 %.

Instructions given during the session:

- Do not run models on this Mac; write a job script and use UpCloud capacity.
- Leave a comment in `research-gemini-claude.txt` when finished.
- Push the corrected alignments to D1.

## 2. What was found

### Word alignment (`verse_alignments`)

| Translation | How it had been produced | Problem |
|---|---|---|
| RK2011 | XLM‑R large layer 8, Hungarian ↔ BSB English, then BSB's Strong's number | If a Hungarian word touched several English words, the **first** one with a Strong's number was taken (`elmédől` touches "your" and "mind" → "your"). No rejection of weak links. `token_pos` was the index in the BSB word list, not the position in the Greek/Hebrew verse. The 0.98 / 0.85 "confidence" was a gloss‑prefix check, not a measure of the link. |
| Károli 1908 | Copied from RK2011 by 5‑letter prefix + position | Never aligned on its own text. |
| KJV, BSB | `synth_alignment()` in `build_local_db.py` | Entirely synthetic: tag by word position, random confidence (KJV "love" → G2962 at 0.91). |
| all | Regex tokeniser | Punctuation dropped; a lone `’` became a word. |

The UI tooltip on `~gép` showed a hardcoded 0.98 for every word.

### Word panel

- `lexicon.gloss_hu` (source `llm`): for 13,187 of 13,324 entries it was not a gloss but a list of
  words co‑occurring in the same verses (σύ → "titeket, jézus, mondom, mondta, isten").
  Only 137 entries had a genuine gloss, followed by the co‑occurrence list in parentheses.
- 82 headwords were the wrong word: suffixed Strong's numbers (H7462a, H7462b …) had been collapsed
  and the first row won (H7462 showed "House of Shepherds" instead of רָעָה "to pasture").
- `/v2/words/{strong}/occurrences` in `scripts/local_api.py` scanned `verse_alignments` with `LIKE`
  across all translations (same verse repeated), set `identical_form = idx < 2`, and computed the
  score as `0.95 − idx × 0.03`.
- The Strong's‑code search route (`G26` typed into search) invented `score`, `vector_cosine` and
  `rrf_breakdown` the same way.

## 3. What was done

### 3.1 Alignment pipeline (rewritten)

| File | Runs | Purpose |
|---|---|---|
| `alignment-gpu/prepare_input.py` | locally, parsing only | New tokeniser; BSB's own Strong's tags from `data/align_in/bsb_tables.tsv`; true `token_pos` in `verse_tokens`; classic → extended Strong's numbers; writes `input_bundle.json.gz`. |
| `alignment-gpu/align_gpu.py` | UpCloud GPU | Two independent candidates per word for KJV, RK2011, Károli 1908; writes `output/candidates_<t>.json.gz`. |
| `v2db/apply_alignments.py` | locally, arithmetic only | Combines the candidates; writes `v2db/out/alignments/<t>.json.gz`; `--patch` updates `verse_alignments` in all four `v2db/out/bible_v2_*.sqlite`. |
| `v2db/build_local_db.py` | locally | Reads `v2db/out/alignments/`; `synth_alignment()` removed; a verse without alignment gets untagged words. |
| `alignment-gpu/v1_broken/` | — | Old scripts and outputs, kept for reference. |

**Tokeniser.** Split on whitespace; a surface keeps its punctuation (`Urat,`), so joining the
surfaces gives the verse back. Punctuation‑only chunks attach to a neighbouring word; `word—word`
is split.

**BSB.** Uses its own tags (source `bsb`, confidence 1.0, not marked as machine). `token_pos` is
found by matching the k‑th occurrence of a Strong's number in BSB's base text to the k‑th in
`verse_tokens`; where the number is not in the verse (BSB G1492 vs TAGNT G6063 for οἶδα) the token
is found by spelling. 3,144 numbers were translated this way.

**The two candidates (KJV, RK2011, Károli 1908).**

- *Neural:* word vectors (mean of sub‑words) from a multilingual encoder, cosine similarity against
  the words of the same BSB verse; the best BSB word supplies Strong's number and position. Score is
  high only when the two words pick each other. Content tokens are preferred over articles,
  pronouns and prepositions (so `szívedből` prefers καρδία over σου).
- *Statistical:* IBM Model 1 with a diagonal prior, both directions, trained over the whole Bible
  between word stems and the Strong's numbers of the original tokens. No English in between.

**Encoder chosen by measurement**, on a 2,000‑verse sample, by agreement with confident statistical
links:

| Encoder | Best layer | Agreement |
|---|---|---|
| LaBSE | 8 | 0.896 (selected) |
| XLM‑R large | 10 | 0.821 |
| mBERT cased | 8 | 0.811 |
| XLM‑R large, layer 8 (the earlier run's setting) | 8 | 0.729 |

**Combination rule** (`decide()` in `apply_alignments.py`):

| Confidence | Meaning |
|---|---|
| 0.80–0.99 | both methods name the same Strong's number |
| 0.55–0.75 | only one method is sure, the other silent |
| 0.40–0.55 | the two disagree: content beats function word, then the token no other word owns, then the higher score |
| untagged | neither is sure |

Function words of the translation (`az`, `te`, `és`; `the`, `thy`, `and`) are tagged only when
both methods agree on a function word of the original.

**UpCloud run.** One L40S server in `fi-hel2` via the existing `run.sh`; 287 s from provisioning to
destruction; job itself 154 s. `terraform.tfstate` shows 0 resources afterwards.

### 3.2 Word panel

| File | Change |
|---|---|
| `v2db/fix_lexicon.py` (new) | Rewrites `gloss_hu`: the 137 genuine glosses (source `llm`); otherwise the words RK2011 actually uses for that Strong's number, from the new alignment (source `aligned`, 13,239 entries); otherwise NULL (6,194). Corrects 82 headwords from TBESH/TBESG by matching the lemma the tokens carry. Safe to re‑run. |
| `scripts/local_api.py` | New `strong_occurrences()`: real concordance from `strong_index.hits`, one row per verse, similarity = cosine of the `verse_terms` TF‑IDF vectors against the verse clicked from, `identical_form` = same spelling of the original word. Used by the occurrences endpoint and the Strong's‑code search (which no longer returns vector/RRF numbers). `is_machine_hu` is true for any machine‑made gloss. |
| `web/src/lib/components/VerseCard.svelte` | `~gép` tooltip shows the real confidence. |

### 3.3 Other

- `research-gemini-claude.txt`: two notes appended (alignment redo; word panel follow‑up).
- Memory note saved: ML jobs go to UpCloud via a job script, not this Mac.

## 4. Results

| Translation | Words | Tagged | Both agree | Neural only | Stat only | Conflict |
|---|---|---|---|---|---|---|
| BSB | 727,068 | 98.7% (own tags) | — | — | — | — |
| RK2011 | 553,594 | 63.7% | 53.6% | 5.1% | 2.7% | 2.4% |
| Károli 1908 | 596,937 | 59.5% | 50.4% | 3.8% | 3.4% | 1.9% |
| KJV | 791,690 | 49.8% | 44.6% | 2.5% | 1.6% | 1.1% |

- Consistency: of 1,819,610 tagged words, 0 point at a `verse_tokens` token with a different
  Strong's number; 3,421 have no position.
- Hungarian words of 5+ letters that get a tag: RK2011 67.5% → 86.0%, Károli 1908 45.7% → 83.9%.
- Statistical half alone against BSB's real tags (content words): precision 86% / 92% / 96% at
  score 0.3 / 0.5 / 0.8.
- Mark 12:30 RK2011 now: Szeresd G25, Urat G2962, te G4771, Istenedet G2316, szívedből G2588,
  lelkedből G5590, elmédből G1271, erőddel G2479.
- Occurrences of διάνοια from Mark 12:30: Luke 10:27 (0.876), Matt 22:37 (0.802) — the parallels.

## 5. What is not established

- **No true accuracy figure for RK2011, Károli 1908 or KJV.** There is no hand‑checked gold set.
  About a dozen verses per translation were read; content words were right, the errors seen were in
  the 0.40–0.55 band (RK2011 Rom 8:28 `javukra` → G4903, should be G18).
- BSB tags are phrase‑level ("In the beginning" → three words H7225).
- Text only in the Textus Receptus ("Ez az első parancsolat", Mark 12:30) stays untagged.
- The alignment‑derived Hungarian meanings are inflected forms as printed (`parancsolatot`), not
  headwords; the panel labels them "Gépileg fordítva", which is not quite accurate.
- `build_local_db.py` was edited but not re‑run end to end; the four SQLite files were patched in
  place with the same rows it would load.
- The candidates were produced from the bundle as it was before the classic → extended Strong's
  mapping was added; `apply_alignments.py` applies that mapping afterwards (`bsb_renumber`), so no
  re‑run was needed. A future `run.sh` uses the newer bundle directly.
- The new occurrences endpoint was tested by calling the function, not through the UI: the running
  local API (started 2026‑11‑10 01:28) has the old code until restarted.
- One search typed in the browser pane during verification made the local API embed a query.

## 6. Current state and what is left

**Local.** All four `v2db/out/bible_v2_*.sqlite` have the new alignments, glosses and headwords.

**D1 (`bible_v2`).** Remote at 23:20 UTC: 155,472 verses, 21,300 / 31,056 token rows,
0 alignment rows — nothing from the old mapping is in the cloud. A loader run is waiting in the
background for the quota day to roll over at 00:00 UTC (01:00 CET), then starts by itself.

| Day (UTC) | Goes up | Scheduled? |
|---|---|---|
| 11 Nov | rest of `verse_tokens`, `strong_index`, `lexicon`, 9,600 of `verse_terms` | yes, waiting |
| 12 Nov | rest of `verse_terms`, ~70,500 of `verse_alignments` | no — run the loader |
| 13 Nov | remaining ~53,900 of `verse_alignments` | no — run the loader |

**To do by hand.**

- Restart the local API to get the new occurrences list: `gemini/.venv/bin/python3 scripts/local_api.py`
- Run `gemini/.venv/bin/python3 scripts/d1_load.py --remote` on 12 and 13 Nov.

**Open.**

- `web/src/lib/api.ts` falls back to built‑in mock words and occurrences when an API call fails, so
  a broken API looks like working data.
- The Rust Worker (`/v2`) is not written yet; it will need the same occurrences logic as
  `strong_occurrences()`.

## 7. How to redo it

```bash
python3 alignment-gpu/prepare_input.py        # local: bundle
alignment-gpu/run.sh                          # UpCloud: candidates, auto-teardown
python3 v2db/apply_alignments.py --patch      # local: combine, patch DBs
python3 v2db/fix_lexicon.py                   # local: glosses, headwords
```

After a full `build_local_db.py` rebuild, run the last two again. Thresholds are at the top of
`v2db/apply_alignments.py`; changing them needs no GPU.

## 8. Addendum — slow search (2026‑11‑11, ~00:45 CET)

Reported: a search took 25.4 s, shown under "Cloudflare D1 SQL".

- The diagnostics boxes were not measurements: `embed_time_ms: 16`, `qdrant_time_ms: 28`,
  `cpu_time_ms: 3.4` and "top 50 / 30 / 20" were constants in `scripts/local_api.py`, and
  `d1_time_ms` was the wall time of the whole request.
- Measured separately: Qdrant, three sequential calls each on a new TLS connection, 826 ms;
  SQLite, 10 verse rows with headings, 11 ms. The rest is `get_embedding()`: the 2.3 GB BGE‑M3 model
  loaded and run on this Mac (8 GB RAM) by `sentence-transformers`, loaded on the first search after
  every API start. The embedding step was not timed directly, to avoid another local model run.
- Changed: timings are now measured (embed, Qdrant, the rest, process CPU); retrieval counts show
  the real limit (15 per level); the three Qdrant levels are queried in parallel over one kept‑alive
  session — 363 ms on the first call, 80–274 ms after, tested with a random vector.
- Embedding moved to Cloudflare Workers AI (`@cf/baai/bge-m3`), using the `CLOUDFLARE_API_TOKEN`
  the API already loads; the account id is looked up once per process. Checked first that the
  vectors are the same as the ones stored in Qdrant: cosine 1.0000 on 16 verses (8 Hungarian,
  8 English). The local model is now used only without a token, or with `LOCAL_EMBED=1`. The search
  panel's reason line says which embedder was used.
- Measured end to end (embedding + Qdrant + fusion): 989 ms for the first search of a process,
  218 ms and 197 ms for the next two, against 25.4 s before. The local model was not loaded.
- Needs an API restart to take effect.

## 9. Addendum — Hungarian meanings and occurrences source verse (2026‑11‑11, ~00:45 CET)

- The alignment-derived meaning for ζηλόω read "törekedjetek, irigységből, irigységtől, indítva":
  raw inflected forms, including a one-off stray link. `fix_lexicon.py` now groups forms by their
  first five letters, weights single-method links at 0.5, keeps up to three groups that reach half
  the strongest one, and shows each by its most frequent form: "irigykedik, buzgón, törekedjetek".
  These remain "how RK2011 renders the word", not dictionary glosses. The panel badge now says so
  ("Így fordítja az RK2011 (gépi illesztés)") instead of "Gépileg fordítva"; the API returns
  `gloss_hu_source`.
- The word panel sent `from=John.3.16` for every word. It now sends the verse the word was clicked in
  (`selectedWordOsis` store).
- Workers AI allowance, from Cloudflare's pricing page on 2026‑11‑11: 10,000 Neurons per day free,
  reset at 00:00 UTC; `@cf/baai/bge-m3` costs 1,075 Neurons per million input tokens; on the free
  Workers plan requests fail once the allowance is used, they are not billed.
- Open: real Hungarian dictionary glosses for the 13,239 "aligned" and 6,194 empty entries need a
  translation job (not run).

## 10. Addendum — audit of the /eval page (2026‑11‑11, ~00:55 CET)

Real: the 198 questions with expected / primary / related verses (identical to the database);
the result list (live vector search); the expected-verse badges; judgments (stored in the browser
only); the CSV export.

Not real:
- The four headline metrics are constants in `web/src/routes/eval/+page.svelte`
  (`calculateMetrics` returns 0.84 / 0.91 / 0.96 / 0.87 / 0.79 and ignores its input). The Markdown
  report exports the same constants as "198 tesztkérdés" results. Measured values for
  hu → RK2011, weighted three-level fusion, in `claude/results/r0_reviewed_per_question.csv`:
  Recall@10 0.521, PrimaryHit@5 0.838, GroupCoverage@10 0.818 (49 questions with groups).
  MRR and HitRate@5 were never measured.
- The model switch "qwen3-8b (4096-d)" changes only labels: the API always searches the bge-m3
  collection; same results, "4096" shown.
- Fusion sliders were ignored (key mismatch `verse` vs `verse_weight`) — fixed in `api.ts`.
- Judgments are never sent to a server; there is no judgment or user-search endpoint in the API,
  and `submitUserSearches` reports success anyway.
- If the API is unreachable, `search()` returns invented results built from the question's own
  expected verses, so every question would look perfectly answered.

## 11. Addendum — eval page metrics (2026‑11‑11)

- `web/src/routes/eval/+page.svelte`: the headline metrics are computed from the questions run in
  the session (top 10 of the live search), with the definitions of
  `claude/src/eval_r0_reviewed.py` `score()`; "–" until a question is run. The report export uses
  them and states how many questions were run.
- `web/src/lib/data/eval_questions.json`: `parallel_groups` was empty for all 198 questions; filled
  from `eval_questions.answer_groups` in the database (98 questions).
- Section 10's "four headline metrics are constants" no longer holds.
- Not done: a run-all button; the qwen3-8b switch is still cosmetic; mock fallbacks remain; not
  checked in the browser or against an independent calculation.

## 12. Addendum — D1 load failure and fix (2026‑11‑11 / 12)

- The batch queued for 2026‑11‑11 00:02 UTC loaded the rest of `verse_tokens` (31,056 rows
  complete) and stopped in `strong_index` at 2,400 of 13,910.
- `strong_index.hits` is over D1's 100,000-byte statement limit for G3588 (286 KB), H853 (157 KB)
  and G2532 (131 KB); 13 rows are over 60 KB, so several in one 15-row statement would also exceed
  it. `scripts/d1_load.py` now packs rows into statements by size (80 KB cap) and writes an
  oversized row as an INSERT of the first part plus `UPDATE … SET hits = hits || '…'` appends.
  Tested on a scratch SQLite copy: all 13,910 rows identical to the source. G2532 verified in
  remote D1 after loading: 130,730 characters, same as local.
- The first retry on 2026‑11‑12 failed with "Authentication error [code: 10000]" on a batch that
  passed minutes later, while reads worked throughout — a transient Cloudflare API error.
  The loader now retries a failed batch up to four times with a pause. Whether the original
  failure on 11 Nov was the size limit or the same transient error is not known: that error text
  was not captured.
- The day's batch was restarted on 2026‑11‑12 ~09:00 UTC; log in `scripts/d1_load_2026-11-12.log`.
- Plan for proper Hungarian glosses: `PLAN_hungarian_glosses.md`.

## 13. Addendum — Hungarian dictionary glosses (2026‑11‑12)

- Job in `glosses/` (see `glosses/README.md`): evidence batches, a Gemini runner for an API key,
  an instruction for running the same batches inside an Antigravity session, and a check/apply step.
- Gemini (`flash` subagents, Antigravity) ran the 300-word pilot and then 299 of the 621 full
  batches; every answer file passed validation. Claude read all 300 pilot answers (3 clear errors)
  and 90 answers of the full run.
- Applied to the four local databases on 2026‑11‑12: 6,081 words from Gemini (`gemini`) and 1,494
  names taken from RK2011 (`name`); 7,575 lexicon rows changed. The previous wording of 7,399
  words is kept in `glosses/work/usage_hu.json`. 5,840 words still show RK2011 wording (`aligned`)
  and 6,152 have no Hungarian.
- Remaining: 322 batches (6,335 mostly rare words), listed in `glosses/work/missing_batches.txt`;
  two answers to correct by hand (H8227 lacks `szirtiborz`, G1492 lacks `tud; ismer`); the cloud
  database has none of this, nor the 45 corrected English meanings.
- `v2db/fix_lexicon.py` gained a third step: 45 entries carried the English meaning of a different
  word spelled alike (H1004 "place" for house); chosen by how the BSB renders the word.

## 14. Addendum — all remaining dummy data removed (2026‑11‑12)

Audit of every file under `web/src` and every route of `scripts/local_api.py`.

Web app
- `lib/api.ts` rewritten: no mock search results, verse words, word details or occurrences, and
  no pretend "sent" answer. A failed call throws `ApiError`; pages show the message.
  `detectQueryRoute` now mirrors the API (Strong's number → concordance, else vector); the client
  list of transliterations (`agape`, `hesed` …) and the "concordance phrase" route, which the API
  never honoured, are gone.
- Removed controls that did nothing: the "Qwen3-8B (4096-d)" model switch on `/eval`, the
  "Keresés az angol indexben (Qwen3-8B)" checkbox with its "+17% Recall@10" claim, and the
  e-mail "Beküldés" form (there is no endpoint; history can still be exported as JSON).
- `/eval`: new "Szűrt kérdések futtatása" button runs every not-yet-run question of the current
  filter against the live index; the header states how many questions the metrics cover; errors
  are shown. The report prints the fusion weights actually used.
- Verse card: the "Relevancia intenzitás %" bars in the 3-verse and pericope views are removed
  (they were a function of distance from the hit: 100 / 65 / 45 %). Weight labels show the real
  weights instead of fixed 0.50 / 0.25 / 0.25. Load errors are shown instead of swallowed.
- Word panel: book bars scale to the book with the most occurrences (was `count / 25`, so most
  bars were full); errors shown; definition label names the real source (Abbott‑Smith / BDB).
- Diagnostics panel: labels no longer claim "Cloudflare D1" and a "10 ms limit" for a local
  process; the embedder shown is the one used; the never-set "perikópa áradási sapka" note is gone.
- Footer no longer lists Qwen3‑8B. `eval_verses.json` and `eval_benchmark_real.json`, used only by
  the mocks, moved to `web/unused_data/`.

API
- Search has two routes only. If the vector search cannot run the answer is HTTP 503 with the
  reason. Removed: answering an eval question from the stored benchmark run with invented scores,
  and the `LIKE` keyword fallback with invented scores.
- `get_verse_row`: no "Szentírási igehely" / "Bibliai szakasz" placeholder titles, no bracketed
  placeholder text, and no RK2011 text returned under another translation's label.
- Context endpoint: `strength` removed; a heading that runs into the next chapter no longer
  assumes the chapter has 50 verses.
- Words endpoint: untagged words have no confidence (was 0.9); only machine links are marked machine.
- `debug`: `query_tokens` (a word count) and `pericopes_flooded` removed; `embedder` and
  `fusion_weights` added; `model` is always the one actually used.

Checked: production build passes; every API route exercised on a temporary port, including a
simulated vector-search outage (503, no results). In the browser: the search page returns live
results and `/eval` shows metrics for the one question run, both without console errors; the
word panel, context views and the run-all button were not clicked through. The API process
running at the time still had the earlier code, so the API changes need a restart to show.

Left as is, deliberately: `CLEAN_GLOSSES` (hand-written Hungarian for about 60 function words),
the sample query chips, and the hero text "350.000 illesztett magyar szóval" (352,517 RK2011
words carry a tag).

## 15. Addendum — pericope view length (2026‑11‑12)

- Reported: every pericope looked the same length. Cause: `/v2/verses/{osis}/context?scope=pericope`
  cut any section longer than 14 verses to a fixed 12-verse window around the hit, and 896 of
  RK2011's 1,686 sections are longer than that (median 16 verses, longest 176 = Ps 119). It also
  started at verse 1 and invented a "+6 verses" end for the 32 headings that cross a chapter.
- Now the endpoint returns the whole section under the heading, with no cap, across chapter
  boundaries, plus `range {start, end, count}`. Checked on: Mark 12:28–34 (7 verses), Ps 23 (6),
  John 3:1–21 (21), Matt 5:17–48 (32), Ps 119 (176); BSB and KJV likewise; 1John 1:5–2:11 (17),
  1Sam 23:29–24:22 (23), 1Thess 4:13–5:11 (17).
- The 3-verse and pericope views of the verse card are now one block of running text: a small
  superscript number per verse, the hit verse on an amber background, a one-line "Márk 12:28 – 12:34
  · 7 vers" header, no boxes and no inner scroll. In eval mode the verse numbers are buttons: a click
  opens a one-line Elsődleges / Kapcsolódó / ✕ rating row under the text; expected verses are
  underlined (green = primary, blue = related). Seen in the browser on Márk 12:30; the eval-mode
  rating row was not clicked through. The API needs a restart for full-length pericopes (the running
  one still cuts them to 12 verses).

## 16. Addendum — interlinear view as text (2026‑11‑12)

- The "Interlineáris" view is now text with lines stacked under each word: for a Hungarian verse
  Hungarian / English / original, for an English verse (BSB, KJV) English / original. No boxes,
  morphology codes or Strong numbers; clicking a tagged word still opens the word panel.
- The English under a Hungarian word is what the BSB itself uses for the same original word
  (`hosszútűrő,` → "is patient" → μακροθυμεῖ), taken from the BSB's own tags. The API's
  `/verses/{osis}/words` returns `token_pos`, `orig {surface, translit}` and `en` for each word.
- Words that share one original word show the lines below only under the last of them, so the
  original sits under the content word ("In the **beginning**", "is **patient**").
- Hebrew originals are set right to left; the transliteration is in the tooltip.
- Seen in the browser for a Hungarian verse (1Kor 13:4, 1Ján 4:16) and English verses (Gen 1:1,
  Ján 1:1) using a second API copy on port 8788 (`PORT=8788 python3 scripts/local_api.py`); the
  API on 8787 needs a restart to serve the new fields. Also fixed: the results header showed
  "1191.6999999999998 ms total".

## 17. Addendum — UI re-imagined for reading; results merged into passages (2026‑11‑13)

Requested: a much more minimal design focused on reading and clicking words; the word panel may
cover only part of the page on phones and at most a third of the screen on tablets and desktops;
results that fall in one section merged into one; a single view; a very small sign that a word
is clickable. The previous UI is kept in `web/ui_backup_2026-11-13/`.

Results (API, `build_passages` in `scripts/local_api.py`)
- `/v2/search` now also returns `passages`, one per place in the text:
  two or more verse-level hits in the same section → the section, hit verses marked;
  one hit → the level where it scored best (verse, verse ±1, or its section);
  hits only from 3-verse windows → the window, or the section if several windows;
  a section matched only as a whole → the section, nothing marked.
  Passages are ranked by their best verse. A section over 24 verses is shown around its hit
  verses with "…" at the gaps and a link that loads the whole section.
- `hits` (the verse-level top 10) is unchanged; `/eval` and its metrics still use it.
- Every verse of a passage comes with its words (`surface`, `strong`), so all tagged words are
  clickable; the context endpoint returns the same.
- Example, "Melyik a legnagyobb parancsolat?": Máté 22:34–40 and Márk 12:28–34 as sections,
  then single verses and windows — instead of ten separate verses.

Page
- One reading column (max 42rem), serif text (Source Serif 4), no cards, boxes or badges.
  Empty state: the search line and five example questions. Header: site name, kiértékelés,
  előzmények, részletek, language. Cinzel is no longer loaded.
- A result is a reference line (range + section title) and the text. Several verses flow as one
  paragraph with small verse numbers; hit verses sit on a light amber background.
- Clickable words carry a faint dotted underline; the selected word is marked wherever it recurs
  on the page.
- No per-result switches on the search page (verse / 3 verses / pericope, ékezetes / sima /
  szavak / interlineáris are gone there). "részletek" shows one mono line of measured numbers per
  search and per result, plus the fusion sliders.
- Word panel: on md+ a fixed right column of `min(33.3vw, 26rem)`; on phones a bottom sheet of at
  most 55% of the height. No backdrop; the page gets matching padding, so the text reflows next to
  or above the panel instead of being covered. Lemma, meaning, counts; distribution and the
  dictionary entry are collapsed; then similar occurrences. Esc closes it.
- `/eval` keeps its own frame (question list, metric tiles) and uses the restyled `VerseCard`,
  which still has the verse / ±1 / szakasz switches, the interlinear view (now a "sorközi" text
  switch) and the rating controls.

Checked in the browser at 1280×800, 768×1024 and 375×812: empty state, a search, a word click
with the panel open, and `/eval` loading; no console errors. Not clicked through: the "whole
section" link on a long passage, the history dialog, rating in `/eval`.
`.claude/launch.json` was added so the web dev server can be started from the browser pane.

## 18. Addendum — evaluation page restyled (2026‑11‑13)

- `/eval` now uses the same single reading column as the search page. Logic is unchanged
  (metrics, run-all, judgments, exports); only the markup was rewritten and the icon imports removed.
- Top: title, one sentence, the four metrics as plain numbers, "N / 198 kérdés lefuttatva", and
  text actions (run filtered questions / stop, CSV, riport).
- The question in hand: `‹ Q001 ›` to step through the filtered questions, the question in the
  reading face, expected verses as two small coloured lines, the reviewer's note.
- "kérdések (198)" opens the full list in the page flow (filter, language and type selects, one
  line per question). A dot marks questions already run: green if a primary verse was in the top 5,
  red if not. Choosing a question closes the list and runs it. The two-column layout, the inner
  scrolling list and the phone tab switcher are gone.
- Results: the restyled verse blocks with the global verse / ±1 / szakasz switch above them.
- Header: kiértékelés and előzmények are now reachable on phones too (they were hidden there
  after the redesign); the header wraps to a second line when it must.
- Checked in the browser at 1280×800 and 375×812: page load, opening the list, choosing Q003,
  metrics updating to 2 / 198; no console errors. Not clicked through: run-all, rating, exports.

## 19. Addendum — word panel: the original word, compared (2026‑11‑13)

- Reported: the dictionary section showed raw `<br>` and said little. Cause of the markup: steps 2–3
  of `v2db/fix_lexicon.py` had copied 103–106 definitions raw from TBESH/TBESG. They are cleaned in
  the four local databases, the script now strips markup, and the API puts each numbered point of
  an entry on its own line. D1 still has the uncleaned rows.
- New in `/v2/words/{strong}?osis=…&pos=…` and in the panel:
  "Az eredeti szöveg itt" — the exact form in the clicked verse, transliteration, grammar spelled
  out in Hungarian/English by the new `scripts/morph.py` (Greek Robinson codes, Hebrew/Aramaic OSHB
  codes; the raw code is shown beside it), the literal English gloss, and how RK2011, Károli 1908,
  KJV and BSB render that very word in that verse;
  "Így fordítják a Bibliában" — the commonest RK2011 and BSB renderings with counts.
- Checked through the API (Mark 12:30 ἀγαπήσεις, Ps 23:1 רֹעִי, Isa 1:7, σου twice in one verse) and,
  on 2026-11-14, in the browser at 1000×760 and 375×812 (Zsolt 23:1 "pásztorom": form, grammar line,
  literal gloss, the four translations, the renderings with counts; no console errors).
- Renderings: English filler words that ride along in BSB's phrase tags ("the", "is", "my") are
  dropped, unless they make up most of the renderings - then the original word is itself a function
  word and they are kept (σύ → you, your; ὁ → the). One-off links are dropped.
- The Hebrew headword in the panel was pushed to the right edge by a forced right-to-left block;
  it is left-aligned now.
- A click marks every word on the page that translates the same original word (two Hungarian words
  for one Greek verb are both marked). Left as is pending a decision.
- Known limits: Hungarian renderings are grouped by their first five letters and shown by the
  commonest inflected form (ἀγαπάω → "szereti 135"); the dictionary entry is still English only.

## 20. Addendum — D1 load complete (2026‑11‑13/14 UTC)

- The last round uploaded the remaining 43,016 `verse_alignments` rows in 1,398 s with no failed
  batch. The loader reports 382,500 / 382,500 rows.
- Remote counts checked directly: verses 155,472 · verse_tokens 31,056 · strong_index 13,910 ·
  lexicon 19,570 · verse_terms 31,056 · verse_alignments 124,416. Mark 12:30 in RK2011 and BSB
  reads the same remotely as locally (the corrected alignment).
- Still not in D1: the lexicon changes made after its upload on 2026‑11‑12 (Gemini headwords and
  RK2011 name forms, 45 corrected English meanings, definitions cleaned of markup). The loader
  treats `lexicon` as done; an update step for those rows has not been written.

## 21. Addendum — cloud lexicon brought in line (2026‑11‑14)

- New `scripts/d1_sync_lexicon.py`: reads the cloud lexicon, compares it column by column with the
  local database and sends an UPDATE only for rows that differ. Compare-only by default; `--apply`
  sends the updates and compares again. Safe to re-run.
- Compare found 7,583 of 19,570 rows different: `gloss_hu_source` 7,575, `gloss_hu` 7,323,
  `def_en` 111, `gloss_en` 45; no indexed column, so 7,583 row writes. After `--apply`: 0 rows differ.
- Spot-checked in the cloud: ζηλόω "irigykedik; buzgólkodik; törekszik" (gemini), בַּיִת "house: temple",
  סוּס "horse", Dávid (name); no definition with markup left.
- D1 now equals the local database in every table. When Gemini's remaining 322 gloss batches are
  applied locally, run this script again to send them.
