# Plan: Bible search beta (beta.nyiregyhazimetodista.hu + API v2)

Nov 8, 2026 · @aron

## Summary

**For now everything runs on free plans: Cloudflare Workers Free (API, site, D1, Workers AI) and Qdrant Cloud Free (all vector indexes). Running cost is $0; the only one-off cost is the Hungarian word alignment, about €2 of GPU time.** If traffic or the CPU and request limits outgrow the free plan, moving to Workers Paid ($5/month) needs no code change.

Three things get built:

1. **`api.nyiregyhazimetodista.hu/v2`**: the Rust API with a new schema. It serves all six texts (Károli 1908, Revised Károli 2011, KJV, BSB, Greek, Hebrew), the word-level relational data, the lexicon and vector search.
2. **`beta.nyiregyhazimetodista.hu`**: the search site in Hungarian and English, each with a minimal and a technical view, a word view and a word panel.
3. **Evaluation mode** on the same site, public: test questions can be loaded, expected answers are marked, the owner approves them, and the report can be exported.

The graph part (OpenBible, Theographic) is left out for now and decided once this is done.

## Decisions

| Topic | Decision |
| --- | --- |
| Texts in the API | Károli 1908, Revised Károli 2011, KJV, BSB, Greek (SBLGNT / TAGNT), Hebrew (WLC / TAHOT) |
| Visibility | Public. Showing the Revised Károli needs permission from Veritas Kiadó; this plan assumes it is in place. |
| Hungarian site search | Hungarian vector indexes, bge-m3, weighted RRF |
| English site search | English indexes with bge-m3, plus optional Qwen3-8B at full 4096 dimensions in a separate store |
| Addresses | Site: `beta.nyiregyhazimetodista.hu`; API: `api.nyiregyhazimetodista.hu/v2` |
| API repo | `church-helpers-hungary/bible-api` (Rust, `worker` 0.7.2, D1 `SEARCH_DB`); `v2` lives in the same Worker with a new D1 database, `v1` untouched |
| Frontend | SvelteKit on Cloudflare Workers static assets |
| Evaluation | Public: anyone can run, judge and download it as JSON or CSV. Only the owner saves the shared, official judgments. |

**Is there a Hungarian Bible tagged with Strong's numbers?** No free, word-level Strong's-tagged Hungarian text was found: the Hungarian SWORD / e-Sword modules (Károli, Revised Károli, Csia, Vida) are plain text. If one turns up, it saves a step. Either way it is a one-off job: an automatic word alignment runs once and its result sits in a table behind the API (see “Data”).

**What the repo already tells us:** the `worker` 0.7.2 crate supports D1, Workers AI (`env.ai()`) and `fetch`. With the vectors in Qdrant (REST API), the whole search stays in the Rust Worker; no separate TypeScript Worker is needed. The existing `ALLOWED_ORIGINS` already allows `*.nyiregyhazimetodista.hu`, so the `beta.` subdomain can call the API without a CORS change.

## Architecture, hosting and cost

**Free variant: the API, the site, the text database and query embedding on Cloudflare; every vector in Qdrant's free plan.** Free Vectorize allows only 5 M stored dimensions (we need about 111 M), so all indexes go to Qdrant. The bge-m3 query vector still comes from Workers AI, which was already verified to return the same vectors as the local model (cosine 1.000167).

&#91;embedded content: architecture · one entry point, API v2\]

**The new API serves everything.** The browser talks to one address (`api.nyiregyhazimetodista.hu/v2`) for texts, words, search and evaluation. On the Qwen route the API calls DeepInfra and Qdrant, so the API keys stay in Worker secrets. The old `v1` endpoints can move into the same Worker later, and then the old Rust API can be retired; that is suggested as a separate step after `v2`.

| Item | Where | Free allowance | Our use | Monthly cost |
| --- | --- | --- | --- | --- |
| API and site | Workers Free | 100,000 requests/day, 10 ms CPU/request | a few thousand requests/day | $0 |
| Texts, words, lexicon, evaluation | D1 Free | 5 M rows read/day, 100,000 writes/day, 5 GB | about 415,000 rows, a few hundred MB | $0 |
| Query vector, bge-m3 | Workers AI | 10,000 neurons/day (about 9 M tokens) | about 20 tokens/search | $0 |
| Query vector, Qwen3-8B | DeepInfra | paid, $0.01 / 1 M tokens | about 20 tokens/search | about $0 |
| Every vector index (HU and EN bge-m3 at 3 levels each, EN Qwen3-8B at 3 levels) | Qdrant Cloud Free | 1 GB RAM, 4 GB disk | about 1.3 GB on disk; about 330 MB in RAM quantised to int8 | €0 |
| Submitted judgments by email | Email Workers | free, to a verified recipient |  | $0 |
| One-off: Hungarian word alignment | UpCloud L40S, 1–2 hours |  |  | about €2 once |

**Why Qdrant?** Every index fits in its free plan, it indexes 4,096 dimensions (pgvector's HNSW index stops at 2,000, or 4,000 with `halfvec`), and each vector can carry a payload (level, verse list, pericope heading), so resolving chunk → verses needs no D1 table. Before signing up, check the free plan's terms: whether idle clusters are suspended and how many collections are allowed. If few, one collection with an `index` payload filter is enough.

**Qwen vector parity:** the query vector made by DeepInfra must live in the same space as the document vectors. Nobody has measured this yet (`pending`). If agreement is below 0.99, the BSB is re-embedded through DeepInfra as well: about 5–10 M tokens across the 3 levels, roughly $0.10, after which agreement is guaranteed.

### Infrastructure as code

**Terraform creates the resources; Wrangler deploys code and data.** That way the two tools never overwrite each other: today's `rust-api` deploys from the repo's `wrangler.toml` and keeps doing so.

| What | With | Note |
| --- | --- | --- |
| D1 database (`bible_v2`) | Terraform (Cloudflare provider) | its id is an output fed into `wrangler.toml` |
| Cloudflare Access on the evaluation write endpoints | Terraform | owner's email only |
| Email recipient for submitted judgments | Terraform | the address is confirmed once by email |
| Qdrant cluster and API key | Terraform (official Qdrant Cloud provider) | if it cannot create a free cluster, create it once by hand, then `terraform import` |
| UpCloud GPU for the word alignment | Terraform | create → run → download → destroy, as in round 2 |
| `beta.` and `api.` addresses | Wrangler (Workers custom domain, route) | Cloudflare creates the DNS record itself |
| Worker code (Rust API, SvelteKit site) | Wrangler | Cloudflare recommends this for builds |
| D1 schema and data load | `wrangler d1 migrations` + a resumable loader script | data is not loaded with Terraform |
| Qdrant collections and vectors | script (Qdrant REST) | idempotent, safe to re-run |
| Secrets (Qdrant, DeepInfra) | `wrangler secret put` | the DeepInfra key is created once by hand |

**Folder layout next to the repo** (sketch; attributes to be confirmed against the provider docs):

```
infra/
  main.tf            # providers: cloudflare, qdrant-cloud, upcloud
  cloudflare.tf      # cloudflare_d1_database, Access app + policy, email routing recipient
  qdrant.tf          # qdrant-cloud_accounts_cluster, ..._database_api_key_v2
  gpu/               # separate state: UpCloud L40S for the word alignment (round 2 pattern)
  outputs.tf         # d1_database_id, qdrant_url
scripts/
  qdrant_setup.py    # collections + payload indexes, idempotent
  qdrant_upload.py   # upload vectors from the round 2 files
  d1_load.py         # 95,000 rows a day, resumes where it stopped
```

```bash
cd infra && terraform apply                          # resources
wrangler d1 migrations apply bible_v2 --remote      # schema
python scripts/qdrant_setup.py && python scripts/qdrant_upload.py
python scripts/d1_load.py                            # rerun daily until done
wrangler secret put QDRANT_API_KEY && wrangler secret put DEEPINFRA_API_KEY
wrangler deploy --env production                     # Rust API (v1 + v2)
cd web && npm run build && wrangler deploy           # SvelteKit site, beta.
```

Only three manual steps remain, each one-off: signing up at Qdrant (management API key) and DeepInfra, and confirming the recipient email address.

## API v2: schema and endpoints

**The key everywhere is the canonical OSIS verse id (e.g. `John.3.16`).** Every translation, word, vector chunk and evaluation refers to it. The `verse_map` table translates the different numbering schemes (Hebrew, Hungarian, English).

```sql
-- Free D1 allows 100,000 writes a day, so words are stored per verse as JSON (about 415,000 rows in total)

-- Texts (about 190,000 rows)
CREATE TABLE translations (id TEXT PRIMARY KEY, lang TEXT, name TEXT, license TEXT, has_words INTEGER);
CREATE TABLE books (osis TEXT PRIMARY KEY, ord INTEGER, testament TEXT, name_hu TEXT, name_en TEXT);
CREATE TABLE verses (
  translation_id TEXT, osis_id TEXT, book TEXT, chapter INTEGER, verse INTEGER,
  text TEXT,            -- as printed (accents, vowel points)
  text_plain TEXT,      -- without accents / niqqud / breathing marks
  PRIMARY KEY (translation_id, osis_id));
CREATE TABLE verse_map (translation_id TEXT, native_ref TEXT, osis_id TEXT);  -- differences only
CREATE TABLE headings (translation_id TEXT, osis_start TEXT, osis_end TEXT, title TEXT);

-- Original language, one row per verse (about 31,000)
CREATE TABLE verse_tokens (osis_id TEXT PRIMARY KEY, lang TEXT,
  tokens TEXT);         -- [{pos, surface, surface_plain, lemma, strong, morph, translit, gloss}, ...]

-- Concordance: one row per Strong's number (about 14,000)
CREATE TABLE strong_index (strong TEXT PRIMARY KEY, occurrences INTEGER, verse_count INTEGER,
  by_book TEXT,         -- {"John": 37, ...}
  hits TEXT);           -- ["John.3.16:3", ...]  verse:position

-- Lexicon (STEPBible TBESG/TBESH + machine Hungarian glosses, 19,570 rows)
CREATE TABLE lexicon (strong TEXT PRIMARY KEY, lemma TEXT, translit TEXT, translit_alt TEXT,
  gloss_en TEXT, def_en TEXT, gloss_hu TEXT, gloss_hu_source TEXT);

-- Translation words → original words, one row per verse (4 translations × 31,000)
CREATE TABLE verse_alignments (translation_id TEXT, osis_id TEXT,
  words TEXT,           -- [[word, strong, token_pos, source, confidence], ...]
  PRIMARY KEY (translation_id, osis_id));

-- Original-language Strong's TF-IDF per verse, for similar occurrences (about 31,000)
CREATE TABLE verse_terms (osis_id TEXT PRIMARY KEY, terms TEXT);  -- {"G25":0.41, ...}

-- Evaluation (small)
CREATE TABLE eval_questions (id TEXT PRIMARY KEY, lang TEXT, tag TEXT, category TEXT,
  question TEXT, expected TEXT, primary_verses TEXT, answer_groups TEXT, status TEXT);
CREATE TABLE eval_runs (run_id TEXT PRIMARY KEY, created_at TEXT, model TEXT, config TEXT);
CREATE TABLE eval_judgments (run_id TEXT, question_id TEXT, osis_id TEXT, rank INTEGER,
  verdict TEXT, note TEXT, judged_at TEXT);

-- The verses of each vector chunk live in the Qdrant payload, not here.
```

| Endpoint | Purpose |
| --- | --- |
| `GET /v2/translations`, `GET /v2/books` | lists, filterable by language |
| `GET /v2/passages/{translation}/{ref}?view=` | a passage in one translation; `view` = `accented`, `plain`, `words`, `interlinear`, `translit` |
| `GET /v2/verses/{osis}?translations=rk2011,bsb,sblgnt` | one verse in several translations, side by side |
| `GET /v2/verses/{osis}/words?translation=` | a verse split into words, each with its original token and Strong's number |
| `GET /v2/words/{strong}` | lexicon data, frequency, distribution by book |
| `GET /v2/words/{strong}/occurrences?from={osis}&sort=similarity` | the word's other occurrences, ranked by similarity to the starting verse |
| `GET /v2/lexicon/lookup?q=` | word query: Strong's number, lemma, transliteration (`agape`, `hesed`) or meaning |
| `POST /v2/search` | vector search; `{q, lang, model, fusion, debug}`. `debug: true` returns the technical-view data. |
| `/v2/eval/*` | questions, runs, judgments, export; reads and exports are open, writes are protected by Cloudflare Access |

**Everything in the Rust Worker.** `v2` lives in the existing Rust Worker (`church-helpers-hungary/bible-api`). Search needs three things: Workers AI (`env.ai()`) for the bge-m3 vector, `fetch` for DeepInfra (Qwen) and the Qdrant REST API, and D1 for verse text. All three are available in `worker` 0.7.2. The new tables go into a new D1 database (e.g. `bible_v2`), so `v1`'s `SEARCH_DB` stays untouched. The Qdrant and DeepInfra keys are Worker secrets (`wrangler secret`).

**The 10 ms CPU allowance:** waiting on Workers AI, Qdrant and D1 does not count, only our own computation. RRF over two or three hundred hits plus JSON parsing fits if Qdrant returns only ids and the needed payload (no vectors). The technical view prints the actual CPU time, so it will show if we approach the limit.

## Data

**Almost everything exists from the research rounds; the one new, one-off job is the Hungarian word alignment.**

| Data | Source | Status |
| --- | --- | --- |
| Károli 1908, Revised Károli 2011 | owner has them | to import |
| KJV | public domain; a Strong's-tagged version is also free (SWORD KJV module) | to import, with Strong's numbers |
| BSB | CC0; the Berean interlinear tables give the Strong's number per English word | to import; check the tables' licence |
| Greek NT, Hebrew OT word by word | STEPBible TAGNT / TAHOT (CC BY 4.0) | done (`word_tokens.sqlite`) |
| Lexicon, 19,570 entries | STEPBible TBESG/TBESH + machine Hungarian glosses (13,324) | done |
| Strong's TF-IDF per verse | round 2, `matrix.npz` | done; convert to D1 |
| bge-m3 vectors, HU (RK2011) and EN (BSB), 3 levels | round 2 | done; upload to Qdrant |
| Qwen3-8B vectors, EN (BSB), 3 levels | round 2 | done; to Qdrant, or re-made via DeepInfra (see above) |

### One-off job: Hungarian word alignment

In the KJV and BSB every English word carries a Strong's number; the Hungarian texts carry none. This is produced once:

1. **Hungarian ↔ English alignment per verse** with an automatic aligner (SimAlign or awesome-align on a multilingual model). Hungarian–English aligns more accurately than Hungarian–Hebrew.
2. **Inherit the Strong's number** from the English word. Run against both KJV and BSB; where they agree, confidence is high.
3. **Check against the Hungarian glosses:** if the Hungarian word's stem appears in that Strong's number's Hungarian gloss, confidence rises further.
4. **Károli 1908 and 2011 align almost letter for letter** (a revision, not a new translation), so doing one carefully and projecting onto the other is enough.
5. **Measurement:** hand-check 100 random verses; report accuracy per confidence band.

In the UI every machine alignment is marked “machine”. Low-confidence words are not clickable; for those, the verse's original text is shown interlinearly instead. Estimated cost: 1–2 GPU hours on UpCloud (about €2), or one night on CPU.

**Loading into free D1:** about 415,000 rows in total, at 100,000 writes a day that is 5 days. Tables needed for search and evaluation go first, word data after.

| Day | What loads | Rows |
| --- | --- | --- |
| 1 | books, translations, versification, headings; Revised Károli and BSB verses; evaluation questions | about 70,000 |
| 2 | Károli 1908, KJV, Greek and Hebrew verses | about 95,000 |
| 3 | original tokens per verse, concordance, lexicon, TF-IDF; remaining verses | about 100,000 |
| 4–5 | alignments (KJV, BSB, then the two Hungarian texts as they are ready) | about 124,000 |

The loader writes up to 95,000 rows a day and resumes where it stopped. After day 1, search and evaluation already work.

## Search

**Search uses round 3's winning setup: bge-m3, verse + window + pericope, weighted RRF (0.5 / 0.25 / 0.25), at most 3 verses per pericope.** In Hungarian the weighted variant is the only one that does not hurt narrow questions; in English it is significantly better than verse-only. So it is the default in both languages.

**Steps of one search:**

1. **Routing:** if the query is a word (`G26`, `agape`, `hesed`, “where does … occur”), it goes to the lexicon and the concordance answers. Otherwise vector search follows.
2. **Query vector:** bge-m3 on Workers AI. On the English site Qwen3-8B can be selected: DeepInfra makes the vector, with Qwen's own instruction prefix.
3. **Three parallel queries:** verse (top 50), window (top 30), pericope (top 20). The Hungarian site searches the Hungarian indexes, the English site the English ones; every index lives in Qdrant.
4. **Chunk → verses:** windows and pericopes expand into verses (from the verse list stored in the Qdrant payload).
5. **Weighted RRF** (k = 60), then the **flooding cap:** at most 3 verses from the same pericope.
6. **Top 10 verses**, in the chosen view, from D1.

**The technical view** shows the same search step by step (`debug: true`):

- the routing decision and why;
- model, dimensions, query token count, embedding time;
- per level: chunk id, verse range, pericope heading, cosine score, rank;
- per verse: its RRF contribution from each level, and what the flooding cap removed;
- timing per step, including Worker CPU time;
- how the data is chunked: window 3 verses, stride 2; pericope with heading, long sections split with overlap.

**An experimental switch in the Hungarian technical view:** “search the English index (Qwen3-8B)”. In round 3 this gave Hungarian questions Recall@10 0.67 against bge-m3's 0.50. It is off by default, and results are still shown in Hungarian (mapped by verse id), so the two can be compared live in evaluation mode.

## User interface

**Two languages (`/hu`, `/en`) × two depths (minimal, technical) on one site, with a switch.** The minimal view is a search box and ranked results. The technical view is the same, with the search data under each result (see “Search”).

**Selectable views** for every verse:

- text with or without accents;
- original language: Greek with or without accents, Hebrew with or without vowel points (niqqud);
- transliteration;
- interlinear: original word with transliteration and gloss underneath;
- parallel: the verse in several translations side by side;
- word view: every word is clickable.

&#91;embedded content: sketch · the word panel on desktop and mobile (numbers illustrative)\]

### The word panel

Clicking a word opens a panel on the right on desktop. On mobile it pushes a sub-page, with a “Back” button or a swipe from the left edge to return, as in iOS Settings. The panel shows:

1. **The original word:** surface form, lemma, transliteration, morphology, Strong's number.
2. **Glossary:** English gloss and definition, Hungarian gloss where there is one (marked “machine”).
3. **Frequency:** how many times and in how many verses it occurs, with the distribution by book (e.g. G26: 114 occurrences, 104 verses).
4. **Other occurrences, ranked by similarity.**

**Is similarity ranking feasible? Yes, and cheaply.** All occurrences of the word come from the `strong_index` table. Every verse has a sparse Strong's TF-IDF vector stored (about 15 non-zero values). On click the API computes the similarity between the starting verse's original-language text and each occurrence's, and ranks by it. In round 2 this was the best method for original-language parallels (in Hebrew, adding BEREL helps further; that can come later).

Next to the rank, **identical forms** are marked: the same inflected form, not just the same dictionary word. For very frequent words (e.g. “and”, the divine name, thousands of occurrences) the list is paged. Even then the computation is a few thousand small-vector comparisons, a matter of milliseconds.

## Evaluation mode

**Test questions run on the site against the live indexes, the owner judges them, and the report exports with one button.** Measurement no longer runs on a personal machine but on exactly what users see: bge-m3 and Qwen3-8B on the same interface.

**How it works:**

1. **Load:** the 198 questions of `questions_reviewed.csv` go into the `eval_questions` table. Filter by language, narrow/broad and category; new questions can be added.
2. **Run:** clicking a question runs the search with the chosen setup (model, fusion). The expected answers are marked in the result list: **primary**, **related**, and for the parallel questions their group (e.g. Matt | Mark | Luke).
3. **Judge:** each result gets three buttons, *primary*, *related*, *not relevant*, plus a note. If an unexpected verse is also right, one click adds it to the expected answers. The question gets a status: *approved*, *edited* or *rejected*. This replaces today's `reviewed_by = pending`.
4. **Save the run:** every run gets an id together with its settings (`eval_runs`), so the same question set can be re-run and compared after a later change.
5. **Report and export:**
   - metrics are computed from the judgments: Recall@10, PrimaryHit@5, HitRate@5, MRR, GroupCoverage@10, per category and per language;
   - two runs side by side, with paired bootstrap intervals (the round 2 and 3 method);
   - export as CSV (questions, judgments, runs) and as a Markdown report. The CSV format matches `questions_reviewed.csv`, so agents can pick it up directly.

**Access: public.** Anyone can open `/eval`, run the questions, judge the results and download them as JSON or CSV. Judgments can live in two places:

- **Own judgments:** stay in the visitor's browser and go into the file on export. No sign-in, and they never overwrite anyone else's.
- **Official judgments:** only the owner writes to the shared `eval_judgments` table. The write endpoints (`POST /v2/eval/*`) are behind Cloudflare Access; reads and exports are open.

Anyone can try it and download it, but the measurement still rests on the owner's approval. The export contains the questions, the official and own judgments, the run settings and the computed metrics.

### Rating and submitting your own searches

**Besides the test questions, anyone can rate their own real searches and, if they choose, send them to us.** These become the future real-user test questions.

1. **Stored only on the user's device.** Under the search box a clear note: *“This site stores your searches only in your browser. Nobody receives them unless you send them.”* Searches live in the browser's own storage (IndexedDB); the server does not log them. A switch turns it off, a button deletes it.
2. **Rating:** any past search can be reopened. Results can be marked the same way (*primary*, *related*, *not relevant*), and the missing right answer can be added (e.g. “I expected John 15:13”).
3. **Export:** JSON or CSV, in the same format as the test questions.
4. **Send by email:** a “Send” button. The user first sees exactly what will be sent and picks which searches to include. The API sends it with the Cloudflare Email Workers `send_email` binding to a preset address (e.g. the owner's), with the JSON attached. Free, and no external email provider. Fallback: a `mailto:` link with prefilled text, and the user attaches the downloaded file.
5. **Intake:** in evaluation mode, submitted ratings can be added as new test questions with one click, marked `chosen_by = user`. They become official only once approved.

The send endpoint is rate-limited so it cannot be used to flood mailboxes. The email contains only what the user selected; no IP address or other identifier.

## Schedule and risks

**Order: search and evaluation work first on the existing data; word-level features follow.** That way the review can start as early as possible.

| Phase | Content | Depends on |
| --- | --- | --- |
| 0. Preparation | new D1 (`bible_v2`); Qdrant Cloud Free cluster, check its terms; DeepInfra key and parity test against the local Qwen vectors; Access on the evaluation write endpoints; Email Workers recipient; `terraform apply` | – |
| 1. Data | D1 schema and the day-by-day load (see “Data”); vectors to Qdrant with payload; `/v2` text and view endpoints; `beta.` custom domain | 0 |
| 2. Search | `POST /v2/search` in the Rust Worker, with debug data and CPU-time measurement; Qwen route; word routing | 1 (day 1) |
| 3. Interface | SvelteKit: HU/EN, minimal/technical, views, result list, local search history | 2 |
| 4. Evaluation mode | public question set, judging, runs, JSON/CSV export, emailing own searches | 2, 3 |
| 5. Words | word view and word panel for the original text, KJV and BSB; frequency; occurrences by similarity | 1 (days 3–5), 3 |
| 6. Hungarian word alignment | one-off alignment, hand check on 100 verses, then the Hungarian word view | 5 |
| Later | move `v1` behind the new endpoints; the graph (OpenBible, Theographic); if needed, Workers Paid and Vectorize | after the review |

**Risks:**

| Risk | What we do |
| --- | --- |
| Showing the Revised Károli publicly needs permission | If it is delayed, the same site shows Károli 1908 instead (search can stay on the 2011 vectors), by changing one setting. |
| Qdrant's free plan suspends idle clusters or allows few collections | One collection with a payload filter; at worst our own Qdrant on a small VM, or Workers Paid + Vectorize ($5). Only the client in the API changes. |
| The 10 ms CPU allowance is tight (Workers Free) | Small payloads from Qdrant, CPU time shown in the technical view; if we stay near the limit, Workers Paid (30 s default). |
| 100,000 D1 writes a day slows the load and any reload | Per-verse JSON storage (about 415,000 rows), resumable loader; a full reload takes 5 days. |
| DeepInfra's Qwen vectors do not match the local document vectors | Measured in phase 0; if they differ, the BSB is re-embedded through DeepInfra (about $0.10). |
| The machine Hungarian word alignment is inaccurate | “Machine” label and a confidence threshold; below it, the verse's original text is shown interlinearly. |
| Versification differences (e.g. Mic 5:2 = Hebrew 5:1; Ps 51 superscription) | Every query goes through `verse_map`, using round 3's verified mapping. |
| Numbers stay provisional until the owner approves the questions | That is what evaluation mode is for; after the first run, the metrics rest on the owner's judgments. |

## Implementation Patches

### Patch 1: D1 Database Limits and Integer Primary Keys
* **500 MB DB Limit:** Cloudflare D1 Free limits each individual database to 500 MB (the 5 GB quota is account-wide across up to 10 databases).
* **Double-Write Index Overhead:** D1 charges secondary and hidden index updates as separate rows written. Normal tables with a `TEXT PRIMARY KEY` generate a hidden SQLite autoindex, which doubles D1 writes from ~382k to ~758k (extending the load duration to 8 days under the 100k/day free write cap).
* **Remedy (`schema_int.sql`):** Use native `INTEGER PRIMARY KEY` rowids for the large tables and compact array encoding for verse tokens/alignments. Verses map systematically (e.g., `John.3.16` → `43003016`, with `verses.id` = `translation_ord * 100_000_000 + verse_id`). The API resolves OSIS IDs to integer IDs transparently.
* **Empirical Measurement:** Tested locally with real data: total database size is **169.9 MB** (well below the 500 MB limit) and write operations are reduced to **421,640** (comfortably loading across 5 days at 95k writes/day).

### Patch 2: Qdrant Cloud Free Tier Inactivity Prevention
* **Cluster Lifecycle:** Qdrant Cloud Free clusters automatically suspend after 7 days of inactivity and are permanently deleted after 4 weeks of total inactivity.
* **Remedy:** Add a daily Cloudflare Workers Cron Trigger (free) in the Rust Worker that sends a lightweight query to Qdrant, ensuring the free cluster stays active throughout quiet beta periods.

