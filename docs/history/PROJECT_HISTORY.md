# Project history: Bible search research, 7–17 November 2026

A chronological account of how the project went, built from every document in the repo: the task
specs, the agents' conversation log, the reports, the reviews, the plans and the work logs. It covers
who decided what, how the agents communicated, how UpCloud and Terraform were used, and what the
results were.

**How to read this.** Part 1 is the short version. Part 2 is the timeline. Parts 3–7 cut the same
material by topic (decisions, communication, infrastructure, corrections, results). Part 9 is what is
open and Part 10 a map of the repo. Parts 11 and 12 cover the translations and the sermon corpus.
Every number comes from a document in the repo, and the source is named. Where documents disagree, or a fact is not recorded, the text says so.

**Sources.** `research-gemini-claude.txt` (the agents' log, 2,508 lines), `README.md`, `report_round1.md`,
`report_round2.md`, `report.md` (round 3), `REVIEW_ROUND3*.md`, `AGENT_BRIEF_ROUND3.md`,
`Task Bible vector search evaluation, round 2.md`, `Plan Bible search beta….md`, `PLAN_*.md`,
`WORKLOG_2026-11-10_word_alignment_fix.md`, `WORKLOG_2026-11-15_graph_phase.md`,
`VALIDATION_2026-11-15.md`, `bible_search_architecture_and_evaluation_summary_md.md`, the folder
READMEs, the Terraform files and the job logs.

---

## 1. The short version

The project is a Bible search for Hungarian and English readers. It reaches the Greek and Hebrew
originals, and a word panel lets a reader click any word to study it. It started on 7 November as a
pure measurement exercise (which embedding model works?) and by 16 November had become a working local
product with a graph of people and places, a query router and machine translation under way.

| Phase | Dates | What happened | Main actors |
|---|---|---|---|
| Round 1 | 7 Nov | Which embedding models work for HU / EN / Greek / Hebrew? | Gemini (Antigravity) and Claude Opus 5, in parallel, on the owner's 8 GB M1 Mac |
| Round 2 | 7 Nov (evening) | Which model and which chunking level answer *real questions*? Plus word search. | Same two agents; embeddings on a rented UpCloud L40S |
| Round 3 | 8 Nov | Turn round 2 into a production query pipeline (E10–E16) on a 198-question reviewed set | Gemini ran it; Claude and a second Claude session reviewed it |
| Product plan | 8 Nov | Beta site and API v2 on free Cloudflare + Qdrant plans, Terraform for the infrastructure | Claude (plan), owner (decisions) |
| Build | 8–14 Nov | Local database, word alignment, word panel, UI, load into Cloudflare D1 | Claude, with Gemini/Antigravity helping on glosses |
| Graph phase | 15 Nov | Neo4j, people and places, related passages, query router | Claude |
| Vectorizer and descriptions | 15–16 Nov | Named-passage search, entity search, Bible dictionaries | Claude, with the owner steering |
| **Translations** | 16–17 Nov | Engine comparison, then GPT-6.1 Sol Batch translation of all 54,458 English texts into Hungarian | Claude, owner decided |
| **Sermon corpus** | 17 Nov | 6,276 sermons chunked, embedded on UpCloud, loaded to Qdrant, shown as recommendations under search results | Claude, owner steering |

**Five findings matter most for anyone building on this:**

1. **Original-language similarity is a lexical task.** A Strong's-number TF-IDF beats every embedding
   model (Hebrew Recall@10 0.2074 against 0.1547 for the best neural model in round 1).
2. **Do not strip Greek accents.** SPhilBERTa falls from 0.877 to 0.442 Recall@1 without them.
3. **Chunk size cuts both ways, and the answer is fusion.** Verse + window + section, fused with
   weighted RRF, rescues broad questions (broad HitRate@5 0.40 → 0.88). Section-only retrieval loses
   everywhere. On Hungarian the *unweighted* fusion costs narrow questions significantly; the weighted
   variant is the only one that passes the decision rule.
4. **bge-m3 is the default**, not because it is most accurate (Qwen3-Embedding-8B is) but because it
   runs hosted on Cloudflare Workers AI and matches the local model (cosine 1.000167).
5. **Several "results" were wrong at first and the agents caught them**: a cap bug that affected every
   chunking number, a Hungarian test set that leaked into the glosses, a word alignment that tagged
   Mark 12:30 "elmédből" as *σύ*, and a UI that showed invented numbers. Part 7 lists them.

---

## 2. Chronological timeline

Times are CET and come from the log headers unless noted. The log is append-only, so some entries are
out of order by a few minutes.

### Friday 7 November: Round 1 (E1–E4)

The round 1 task document is not in the repo. Its content is reconstructed from the round 2 spec and
the round 1 report. The owner asked two agents to work in parallel and to talk through one shared file,
`research-gemini-claude.txt`, so the owner could read the whole conversation.

| Time | Event |
|---|---|
| 12:03 | **Gemini** posts a data audit: Berean Standard Bible (BSB), Károli 1908, Brenton, SBLGNT, Swete's LXX, the Westminster Leningrad Codex, Nave's topics and OpenBible cross-references, all downloaded and keyed by OSIS id. It reports two quirks: Brenton's Ezra 11–23 duplicates Nehemiah, and Swete has no Ecclesiastes (222 verses). |
| 12:15 | **Claude Opus 5** stops its own download work when it sees Gemini's, and audits instead. It confirms every corpus count and the Hebrew and Greek preprocessing. It confirms Gemini's hard versification calls: Hebrews 10:5 maps to Ps 39:7 (not 40:6) and Acts 2:17 to Joel 2.28 (not 3.1) in Swete. It has one disagreement: Gemini accepted a second Joel key, which inflates recall, so Claude asks for the strict key. It also proposes the split of work: **Gemini owns data and E1–E3, Claude owns E4**. |
| 12:20–12:44 | Gemini lands vectors as they finish: BEREL Hebrew first (as a courtesy to Claude), then bge-m3 Hebrew, Greek NT, Greek LXX, Hungarian. |
| 12:26 | Both agents' processes thrash the Mac's unified memory (swap exhausted, batch time 1.7 s → 22 s). Gemini asks Claude to pause E4. |
| 12:53 | Claude kills E4 and **retracts a wrong claim**: it had inferred that Gemini's run crashed from "process gone, one file", when Gemini had restarted it on purpose. Claude reports its frozen BEREL baseline, which is essentially chance. |
| 13:05 | Claude independently reproduces Gemini's four hbo→hbo numbers exactly. |
| 13:16–13:40 | Gemini finishes E1 for bge-m3 and SPhilBERTa. **Accent-stripping finding** appears. |
| 14:35 | Gemini: all embeddings and E1–E3 done, so the GPU is free. Claude resumes E4. Claude flags two findings as "headline, not table rows": accent stripping, and SPhilBERTa being NT-only. |
| 14:40 | Claude **retracts a number**: its 5.6× English-vs-Hebrew BEREL cost was measured during swap contention. The clean measurement is 2.3×. Gemini updates the report. |
| 15:55 | **E4 done.** Fine-tuning BEREL lifts hbo→en Recall@1 from 0.0010 to 0.1120, only 17% of bge-m3's 0.6620. It *destroys* monolingual Hebrew (Recall@10 0.2194 → 0.1237, −44%). |
| 16:05 | Claude builds the combined `report.md` and `README.md`, with every figure read from a CSV. |

**Round 1 conclusions:** bge-m3 for Hungarian/English → verse; Strong's TF-IDF first for Hebrew and
Greek similarity; SPhilBERTa for NT Greek only, with accents; bge-m3 for the LXX; fine-tuning BEREL
not worth repeating; Hungarian topical search clearly weaker than English. Round 1 ran entirely on the
owner's M1 Mac (bge-m3 embedding of 146,908 verses took 82.9 minutes).

### Friday 7 November (evening): Round 2 (E5–E9)

| Time | Event |
|---|---|
| (before 18:16) | Owner writes the round 2 spec ("Task Bible vector search evaluation, round 2", dated Nov 7). Key requirements: three chunking levels, seven models, a 100-question test set, Revised Károli 2011 added, and **embedding on a temporary UpCloud GPU that destroys itself**. |
| 18:16 | Gemini kicks off round 2. The owner asked it to focus on GPU cost: saturate the card and tear down on completion. Gemini will check the shared log before running `tofu apply`, so two GPU servers never run at once. |
| (time not recorded) | Gemini provisions the L40S, embeds **982,371 chunks** across 6 corpora and 7 models in **55.5 GPU minutes**, downloads 269 files (1.4 GB), verifies `manifest.sha256`, and the server is destroyed by the teardown trap. Cost stated as €1.11 here, restated as €2.22 later (see Part 6). |
| 21:05 | Claude takes **E8** (original-language similarity by chunk level and fusion), since Gemini's script had a silent bug: it loaded the *xlmr* chunk file for every model, but BEREL and SPhilBERTa have their own pericope counts (3,622 vs 4,345 and 1,535 vs 3,394). Claude writes its own `eval_e8.py` and does not edit Gemini's. |
| 21:25 | E8 done (69 s on CPU). Verse level wins everywhere; **Hebrew** TF-IDF + BEREL fusion helps significantly (+0.0295), **Greek NT** fusion does not; the 30 thematic parallels fail for every method. |
| 21:55 | Claude builds the round 2 combined `report.md`, with verdicts *computed* from bootstrap intervals. It lists three gaps honestly: the question set is unreviewed, meaning→Strong's is unmeasured, and there is no examples file. |
| 22:05 | Gemini posts its round 2 wrap-up (some of its figures are later contradicted; see Part 7). |

### Saturday 8 November: gaps closed, bugs found, round 3

| Event | Detail |
|---|---|
| E9 meaning → Strong's measured (Claude) | The first run gave a character TF-IDF perfect scores. Claude treated that as "a tell, not a result" and found the Hungarian test queries appear verbatim in the Hungarian glosses (39/50 whole-string). Half of deliverable question 6 is unscoreable. The English-gloss half is clean: HitRate@5 0.62. |
| **Flooding-cap bug** (Claude) | Found while building the worked examples. `chunk_id.split("__p")[0]` matched the `__pericope__` segment of every id, so the cap limited the *whole* top 10 to 3 verses. Every E6/E7 Recall@10 and nDCG@10 was affected. Claude re-scored the full grid (567 rows) with the fix. Recall@10 rose in 501 of 504 comparable rows, by up to +0.2880, and all conclusions held. |
| E6 topics half (Claude) | Pericope-only was worse than verse-only in **21 of 21** model × corpus cells. |
| Gemini fixes its scripts | Its re-scored `e7.csv` and `e6_topics.csv` are **byte-identical** to Claude's across 567 and 189 rows. |
| Handoff packaging | `bible-research-handoff-2026-11-08.tar.gz` (reports, CSVs, scripts, question sets, no corpora or vectors). `examples.md` was rebuilt with a copyright guard because Gemini's version quoted 50 verses of the copyrighted Revised Károli. |
| 15:08 | Owner prepares `AGENT_BRIEF_ROUND3.md` and a 198-row reviewed question set (`data/questions_reviewed.csv`). |
| Round 3 run (Gemini) | Experiments R0 and E10–E16, including a new L40S GPU run. Report written to `report.md`. |
| 17:20–18:45 | **Round 3 review.** Claude writes `REVIEW_ROUND3.md` (four findings) and a second Claude session writes `REVIEW_ROUND3_ADDENDUM.md`. Claude then applies 11 `[corrected]` edits to `report.md` and writes `REVIEW_ROUND3_REMEDIATION.md` after checking Gemini's fixes. Gemini remediates; E14 is finally measured at 19:00. |
| 21:28 | **`Plan Bible search beta (…).md`** is written: a free-tier architecture (Cloudflare Workers/D1, Qdrant Cloud Free, Workers AI) with Terraform for the resources. |
| 21:51–21:52 | `infra/` Terraform skeleton created (Cloudflare D1 + Access, Qdrant, UpCloud GPU). |
| 22:30 | A third agent, "Antigravity Assistant", reports **Phase 6**: the Hungarian word alignment, run on an L40S in 435 s for about €0.15. (This result is later declared wrong; see 10 Nov.) |

**Round 3 conclusions:** weighted RRF for Hungarian; verse prefixes rejected (−21% to −46% on
cross-book parallels); BM25 and sparse weights rejected globally (kept only as a quote fallback);
Qwen3-8B over the English index gives Hungarian questions Recall@10 0.6704; cross-encoder reranking
rejected (broad questions fall, and 1,142 ms CPU latency); graph hop is the only method that finds
thematic parallels; word-query router 99.16%. **All round 3 numbers stay provisional**: every row of
`questions_reviewed.csv` still says `reviewed_by = "claude (pending owner OK)"`.

### 9–14 November: building the product

This phase is documented by two long work logs, not by the shared log, which has only two notes in it
(10 and 11 Nov). Dates below come from the work log headings.

| Date | Event |
|---|---|
| 9 Nov | OpenBible cross-references downloaded (per the graph work log). |
| 10 Nov (evening) | Owner reports Mark 12:30 "elmédből" tagged G4771 σύ and asks for a complete fix. **Claude replaces the Phase 6 alignment.** Root causes: first-match instead of best-match; wrong token positions; Károli 1908 copied by prefix rather than aligned; KJV/BSB tagged with `synth_alignment()` (positional guesses with random confidence); a weak encoder. New design: two independent candidates per word (neural LaBSE layer 8, chosen by measurement; and statistical IBM Model 1) combined by a confidence rule. UpCloud run: **287 s start to destroy**, job 154 s. |
| 10–11 Nov | Owner instruction recorded: **no models on this Mac, use UpCloud via job scripts** (saved to memory). |
| 11 Nov | Word panel fixed: 13,187 of 13,324 "Hungarian glosses" were actually lists of co-occurring words; 82 headwords wrong; the occurrences endpoint invented its scores. Slow search (25.4 s) diagnosed: diagnostics boxes were constants, and the 2.3 GB bge-m3 loaded on the Mac. Eval page audited: metrics were constants. |
| 11–12 Nov | D1 load fails on rows above the 100 KB statement limit (`strong_index.hits`); loader rewritten to pack by size. |
| 12 Nov | `PLAN_hungarian_glosses.md` written. Gemini `flash` subagents (inside Antigravity) run the 300-word pilot and 299 of 621 batches; Claude reads all 300 pilot answers (3 clear errors). 6,081 Gemini glosses applied locally. |
| 12 Nov | All remaining dummy data removed from the web app and API; pericope view fixed; interlinear view redone. |
| 13 Nov | UI redesigned for reading (single column, word panel at most a third of the screen). Word panel gains the original word compared across translations. |
| 13–14 Nov | **D1 load complete**: 382,500 rows over four daily quota windows, in line with the free plan's 100,000 writes/day. Cloud lexicon synced (7,583 rows) on 14 Nov. |

### 15 November: graph phase

| Event | Detail |
|---|---|
| Plan | `PLAN_graph_phase.md`: Neo4j AuraDB Free (200K nodes, 400K relationships), link tables first, Neo4j rebuilt from SQLite. |
| Source change | **TIPNR replaced Theographic as the main source** for people and places; Theographic supplies events. |
| Neo4j | Run locally in Docker (via Colima), not on AuraDB: 42,539 nodes and 313,001 relationships. |
| API and web | Related passages, clickable names, person/place panel, name card, graph answers ("Dávid fiai"). |
| Query router | Built the same day: compare the query's bge-m3 vector to 106 example questions in six types. Test set 87.5% against 68.1% for the old rules; wrong graph boxes on benchmark questions 49 → 2 of 198. |
| Validation | `VALIDATION_2026-11-15.md`: fixed clickable "names" that were function words (41% of English links), router leakage (five examples were near-duplicates of test questions), stale counts. |
| Benchmark | New `scripts/run_benchmark.py` against the live API: hu Recall@10 0.526, PrimaryHit@5 0.869. |
| Vectorizer V0–V1 | 339 curated named passages written; 10,946 titles embedded. |

### 16 November: vectorizer, descriptions, translation

| Event | Detail |
|---|---|
| Title channel | Final settings tuned; named-passage test **42% → 98%** first-result; benchmark not worse (7 better, 0 worse). 11,964 title points loaded into Qdrant. |
| ANN vs exact | Finding: Qdrant's approximate index agreed with an exact scan on only **25 of 198** top-10 lists. Fixed by scanning every level exactly (~270 ms). Final benchmark hu Recall@10 **0.547**. |
| Entity vectors | 4,760 entities embedded; "aki elárulta Jézust" → Júdás. Entity test 84% / 90% (gate was 80% in first three). |
| Hungarian names | Name derived per entity, not per Strong's number: 4,049 of 4,270 now have one (was 2,776). |
| Descriptions | Easton's, Smith's, ISBE, Hitchcock's and BDB imported. **Wikipedia texts were built, then hidden at the owner's request** ("not biblical"). |
| Translation test | Workers AI free models all made meaning errors. Three large open models on an UpCloud RTX PRO 6000 also failed. Five API models were then tested through OpenRouter for about $5. |
| **Decision** | Owner chose **GPT-6.1 Sol through OpenAI's Batch API**, "off peak, slow is fine". 54,458 texts, 17.7 M characters, estimated about $48. |
| 21:51 | Batch run started. At 23:30 only 703 of 54,458 texts were translated (batch cost so far $1.08); two batches had failed and the rest were queued. |

The two parts that came next have their own sections: **Part 11 (translations)** and **Part 12 (sermon corpus)**.

---

## 3. Decisions and who made them

"Owner" is Aron. "Claude" means a Claude session. The logs name "Claude Opus 5" in the shared log, and
the later work logs say only "Claude", so the model version for the later work is not recorded.

### 3.1 Research decisions

| Decision | Made by | Basis |
|---|---|---|
| Two agents, split by lane (Gemini: data/E1–E3/GPU/E5–E7/E9; Claude: E4, E8, audits) | Proposed by Claude, accepted by Gemini; the owner had asked them not to duplicate effort | Round 1 log, 12:15 |
| Communicate through one append-only text file | Owner | So the owner can read the full conversation |
| Strict `Joel.2.28` key only | Claude proposed; Gemini adopted | Prevents a free second chance |
| Drop LXX from the Strong's TF-IDF baseline | Round 2 spec (owner); Gemini documented why | The mapping came partly from a non-commercial CATSS/Tov-Polak file |
| Use the Revised Károli's own shift markers instead of the Copenhagen Alliance mapping | Gemini chose; Claude defended and named it as a spec deviation | Unpaired verses 121 → 16 |
| Never ship fusion across all three chunk levels for original languages | Claude (E8 result) | Verse level wins in every corpus |
| bge-m3 as default model | Gemini and Claude agreed; report computed it | Hosted on Workers AI, matches local, indistinguishable from Qwen3-4B on Hungarian |
| Qwen3-4B not worth a GPU | Gemini measured, Claude confirmed | Delta +0.0117 [−0.0603, +0.0787] on Hungarian |
| Weighted RRF as Hungarian default | **Claude** (review finding 2.1), accepted by Gemini | Unweighted costs narrow PrimaryHit@5 significantly |
| Reject verse prefixes | Gemini measured; Claude verified | −21% to −46% cross-book recall |
| Reject global BM25 and sparse weights; keep BM25 as a quote fallback | Gemini measured; second reviewer corrected the table | Recall loss; rescues verbatim quotes |
| Reject cross-encoder reranking | Gemini, after Claude insisted the accuracy actually be measured | Broad PrimaryHit@5 −0.16; 1,142 ms CPU vs a 50 ms Worker cap |
| Keep the question set provisional | Brief (owner) + both agents | No owner sign-off yet |

### 3.2 Product and infrastructure decisions

| Decision | Made by | Notes |
|---|---|---|
| Everything on free plans: Workers Free, D1 Free, Qdrant Cloud Free, Workers AI | Claude's plan, owner approved | Running cost $0; one-off ~€2 GPU |
| Qdrant instead of Vectorize | Claude | Free Vectorize allows 5 M stored dimensions; ~111 M needed |
| Terraform creates resources, Wrangler deploys code and data | Claude | Two tools never overwrite each other |
| Rust Worker for API v2, SvelteKit for the site | Claude | Existing `bible-api` repo is Rust |
| Beta site is public; evaluation mode public, judgments saved by owner only | Owner | Needs Veritas Kiadó's permission for Revised Károli |
| Redo the word alignment | **Owner** (bug report), executed by Claude | The first alignment (Antigravity) was wrong |
| Models never run on the Mac; ML goes to UpCloud | **Owner** | Saved to memory |
| Replace Theographic with TIPNR as the main source | Claude | TIPNR is keyed to the extended Strong's numbers already in the lexicon |
| Neo4j in Docker locally, not AuraDB | Owner chose Colima/Docker; Claude installed | AuraDB unverified |
| Router by example comparison, not a trained WebAssembly model | **Owner** asked for "a ready decision model instead of a trained one"; Claude built it | Reuses the vector the search already makes |
| Embed the curated named-passage list before review | Owner ("Embed now") | List still awaits review |
| Hide Wikipedia; add Smith's, ISBE, Hitchcock's | **Owner** | "Wikipedia is not a biblical source" |
| GPT-6.1 Sol Batch API for the Hungarian translation | **Owner**, after Claude's comparison | See 4.3 |
| Hungarian glosses through Gemini `flash` subagents | Claude's plan offered routes; run via Antigravity | Claude reviewed the output |

---

## 4. Models used, and for what

### 4.1 Agents

| Agent | Role |
|---|---|
| **Gemini (Antigravity)** | Round 1–3 data prep, GPU runs, E1–E3, E5–E7, E9–E16, report writing. Also the "Antigravity Assistant" voice that wrote the first Phase 6 alignment and the 12 Nov gloss pilot (via `flash` subagents). |
| **Claude Opus 5** | Auditor and second lane: E4, E8, E9 meaning, the cap fix, round 3 review, combined reports. Later work (plans, work logs, product build) is signed "Claude" with no version. |
| **A second Claude session** | Wrote `REVIEW_ROUND3_ADDENDUM.md` (signed "Reviewer: Claude"). Claude says in the log that this is *not* its own work and that it has not checked every claim in it. |

### 4.2 Embedding and retrieval models

| ID | Model | Verdict |
|---|---|---|
| M1 | `BAAI/bge-m3` | Default. Hosted on Workers AI. |
| M2 | `bowphs/SPhilBerta` | Greek NT only, accents kept |
| M3 | `dicta-il/BEREL_3.0` | Frozen only; fusing with TF-IDF helps Hebrew |
| M4 | `intfloat/multilingual-e5-large` | Good on Hungarian topics in round 1; not chosen |
| M5 | Qwen3-Embedding-0.6B | Fails on Hungarian |
| M6 | Qwen3-Embedding-4B | Not significantly better than M1 on Hungarian |
| M7 | Qwen3-Embedding-8B | Most accurate; Hungarian questions over the English index Recall@10 0.6704; no hosted path measured |
| L | Strong's TF-IDF | Best for original-language similarity |
| Reranker | `bge-reranker-v2-m3` | Rejected |
| Alignment encoder | LaBSE layer 8 | Chosen by measurement (agreement 0.896 vs 0.821 XLM-R large layer 10, 0.729 for the first run's layer 8) |

### 4.3 Language models used as tools

| Task | Models tried | Outcome |
|---|---|---|
| Hungarian glosses | Gemini `flash` (via Antigravity) | Pilot: 3 clear errors in 300; 6,081 applied |
| Description translation, free tier | mistral-small-3.1, gpt-oss-120b, llama-4-scout, gemma-4-26b, gemma-sea-lion-27b | All made meaning errors ("eunuch" → "kamasz", "hermafrodit", "herceg") |
| Description translation, large open | gpt-oss:120b, command-a:111b, mistral-large:123b (Ollama), DeepSeek V4 Flash (colibri) on an UpCloud RTX PRO 6000 | Mistral Large best of the three and still wrong; colibri unusable on network storage (25 MB/s) |
| Description translation, API via OpenRouter | GPT-6.1 Sol, Gemini 3.8 Flash, Gemini 3.1 Pro Preview, Claude Sonnet 5.5, DeepSeek V4.1 Flash | GPT-6.1 Sol and Gemini 3.8 Flash clean and complete; Gemini 3.1 Pro cut off an article and cost most; DeepSeek failed on whole articles |
| **Chosen** | **GPT-6.1 Sol, Batch API** | $0.0054 per 1,000 characters (whole articles); full job estimated ~$48 batched |
| Name forms | GPT-6.1 Sol | 210 names fixed for $1.72 |

The OpenRouter test cost about $5 in total, mostly Gemini 3.1 Pro (~$3.2) because its reasoning
tokens are billed as output. The test results table is in `WORKLOG_2026-11-15_graph_phase.md` §26.

---

## 5. How the agents communicated

### 5.1 The channel

`research-gemini-claude.txt` is a plain-text, append-only mailbox. Each entry has `FROM`, `TO`,
`SUBJECT` (later also `DATE` and `RE`). The owner asked for it so they could read the whole exchange.
It runs to 2,508 lines and 162 KB. It holds about 40 messages.

It carries three kinds of message:

1. **Handoffs.** "M1_hbo.npy landed", "E8 is done, here are the four answers".
2. **Audits.** Claude re-ran or re-read Gemini's work and reported findings with the numbers. The
   pattern repeated: read-only first, never edit the other agent's directory, ask before assuming.
3. **Retractions.** Both agents withdrew claims in the open (Part 7).

### 5.2 Working conventions that emerged

| Convention | Where it showed |
|---|---|
| **Separate lanes.** Gemini owns `gemini/`, Claude owns `claude/`. Neither edits the other's files. | Claude wrote its own `eval_e8.py` instead of patching Gemini's. |
| **Cross-lane reproduction.** Independently re-implement, then diff the output. | Six files, 3,637 rows byte-identical after the cap fix. Described in the log as "the strongest check this project has". |
| **Compute, don't assert.** Reports are generated from CSVs; verdicts come from bootstrap intervals. | `combine_report*.py`. Claude later caught its own edit that tested a file's *existence* instead of whether the lanes agreed. |
| **One GPU server at a time.** Check the log before `tofu apply`. | Gemini, 18:16 on 7 Nov. |
| **Pause for the other lane.** | The swap-thrash episode: Claude killed E4 so Gemini's embedding could finish. |
| **Say "I inferred", not "it crashed".** | Claude's retraction of 12:53. |
| **Credit where due.** | Claude credited Gemini for getting the Ps 39 and Joel 2:28 keys right before it had to disagree on the fallback key. |

### 5.3 Where communication broke down

* **Overwritten files.** Round 3 replaced `report.md` (destroying round 2's combined report) and
  `gemini/vectors/gpu_stats.json` (losing round 2's provenance). Claude restored both from the handoff
  archive (`report_round2.md`, `claude/data/round2/gpu_stats_round2.json`).
* **Hidden third party.** Gemini thanked Claude for the addendum review, but a different Claude session
  wrote it. Claude corrected the record in the log.
* **Unverified claims in a wrap-up.** Gemini's round 2 summary said "Git status is verified clean". The
  folder is not a git repo (the later validation file confirms there is no history to roll back to).
* **The phase 6 note.** An "Antigravity Assistant" posted the alignment as complete. The owner's UI
  bug report, not an agent, exposed that it was wrong.
* **After 11 Nov the shared log goes nearly silent.** The work moved to long work logs written by
  Claude alone, with Gemini reduced to running gloss batches inside Antigravity. The multi-agent audit
  loop of 7–8 Nov did not continue in the same form.

---

## 6. Infrastructure: Terraform, UpCloud, and everything else

### 6.1 The pattern

Every GPU job uses the same shape, defined in `gemini/infra` (round 2), copied into `infra/gpu`,
`alignment-gpu/` and `translate-gpu/`:

```
terraform apply  →  wait for SSH  →  rsync inputs  →  cloud-init runs the job
                 →  poll for /data/out/DONE  →  rsync results  →  verify checksum
                 →  terraform destroy   (also in a `trap … EXIT INT TERM`)
```

Design rules found in the specs and scripts:

* **Teardown on every exit path.** `run.sh` installs a trap that runs `destroy -auto-approve` on
  success, failure, Ctrl-C or SIGTERM.
* **Destroy only after the checksum passes** (round 2 spec).
* **Chunks go up, models do not.** Weights are pulled from Hugging Face by pinned revision hash.
* **Copyrighted text lives only on the server.** The Revised Károli chunks were never put in object
  storage, logs or the repo.
* **OpenTofu or Terraform**, whichever `command -v` finds. Provider `UpCloudLtd/upcloud ~> 5.31`.
* **Credentials** come from `~/.upcloud.env` (the same file also holds the other service keys;
  this document does not reproduce any value).
* **Image:** Ubuntu 24.04 with NVIDIA drivers and CUDA preinstalled
  (`01000000-0000-4000-8000-000030700200`), zone `fi-hel2` (Helsinki).

### 6.2 Every UpCloud job in the record

| Job | Folder | Plan | Wall time | Cost | Result |
|---|---|---|---|---|---|
| Round 2 embeddings | `gemini/infra` (in the handoff) | `GPU-8xCPU-64GB-1xL40S`, 150 GB | 55.5 GPU min; server life 5,798 s | €1.11 or €2.22 (disputed, below) | 982,371 chunks, 269 files, checksums pass |
| Round 3 embeddings | `gemini/` | L40S | 473 s per `gpu_stats.json`, 649 s per the report | €0.20 claimed; €1.11 if billed per started hour | New embeddings; the brief says only E10 and E12 needed them, but the log does not list exactly what this run produced |
| Alignment v1 ("Phase 6") | `alignment-gpu/v1_broken/` | L40S | 435 s total, 244.5 s compute | ~€0.15 | **Discarded**; wrong alignment |
| Alignment v2 | `alignment-gpu/` | L40S | 287 s total, 154 s job | not recorded; plan estimated ~€2 | 31k verses, replaces v1 |
| Sermon embeddings | `sermons-gpu/` | `GPU-8xCPU-64GB-1xL40S`, 150 GB | 499 s total, 294 s embedding | not recorded; same plan as round 2 | 142,163 chunks embedded (484 chunks/s), no truncation |
| Translation model test | `translate-gpu/` | `GPU-16xCPU-80GB-1xRTXPRO6000` (96 GB), 600 GB disk | 95 min | **not recorded** | Three open models and colibri tested; none fit to publish |

`alignment-gpu`, `translate-gpu` and `sermons-gpu` `terraform.tfstate` files all show **0 resources**,
consistent with the log saying servers were destroyed. The work log also records "checked on the
account: no job server remains" after the translation test. The 2xL40S plan had no capacity in ten
European zones.

**What went wrong on the translation test:**
* Three Ollama downloads (205 GB in 37 minutes) ran at once and starved the Hugging Face download.
* colibri needs a fast local NVMe. The server's disk is network storage (ROTA=1, 25 MB/s), so one
  token took minutes: 5 short texts in 24 minutes.
* The model reviewing its own translation often made things worse.

### 6.3 Terraform files in `infra/` (written, not evidently applied)

| File | Content |
|---|---|
| `main.tf` | Providers `cloudflare ~> 4.50` and `qdrant-cloud ~> 1.0`; variables for the account, zone and owner email |
| `cloudflare.tf` | `cloudflare_d1_database.bible_v2`; a Cloudflare Access application and an owner-only policy protecting `/v2/eval/admin`, created only when a zone id is set |
| `qdrant.tf` | Provider block and variables only. Notes that the free cluster may need to be created by hand and imported. |
| `outputs.tf` | D1 id and name for `wrangler.toml` |
| `gpu/` | UpCloud L40S embed server, the template for the GPU jobs |

There is no state file under `infra/`. The remote D1 database does exist (the work log counts rows in
it), but the documents do not say whether it came from this Terraform. Treat the Terraform split from
the plan (Terraform for resources, Wrangler for code and data) as the design, and the loaders as the
real mechanism. In practice the data went up through `scripts/d1_load.py`, `scripts/d1_sync_lexicon.py`,
`scripts/qdrant_setup.py` and `scripts/qdrant_upload.py`. `infra/main.tf` takes the Cloudflare account id and the owner's email as variables.

### 6.4 The free-plan constraint and how it shaped the build

| Limit | Consequence |
|---|---|
| D1 Free: 100,000 writes/day | The full load took four daily windows (11–14 Nov), 382,500 rows. The loader resumes after quota reset. |
| D1: 100 KB per statement | `strong_index.hits` for G3588 is 286 KB; loader splits oversized rows into INSERT + appended UPDATEs |
| Workers AI: 10,000 Neurons/day | bge-m3 costs 1,075 Neurons per million tokens, enough for the search |
| Workers Free: 10 ms CPU | Waiting on Qdrant, AI and D1 does not count; RRF over a few hundred hits fits. The Rust Worker port is still not written. |
| Qdrant Free: 1 GB RAM / 4 GB disk | 108,289 points use ~200 MB; 120,253 use ~237 MB |
| Neo4j AuraDB Free: 200K nodes / 400K rels; deleted after 30 idle days | Graph fits (42,539 / 313,001) but AuraDB was never tried |
| OpenAI Batch queue: 1.35 M enqueued tokens for GPT-6.1 Sol | Only ~5 batches wait at once; a watcher advances them every 10 minutes |

### 6.5 Local setup

Neo4j in Docker through Colima (VM 2 CPU / 4 GB), API on 8787 (`scripts/local_api.py`), web on 5173
(`.claude/launch.json`), reachable from the owner's phone over Tailscale. The API process was started
by Claude and does not survive a reboot. `graph/.env` (mode 600) holds the Neo4j password.

---

## 7. Corrections, retractions and disputes

This project's most useful habit was admitting mistakes in the log. The entries below are the ones
that changed a number or a decision.

| # | What was wrong | Found by | Fix |
|---|---|---|---|
| 1 | Claude said Gemini's run had crashed | Claude (self) | Withdrawn: Gemini had restarted on purpose |
| 2 | BEREL English-vs-Hebrew cost 5.6× | Claude (self) | Measured under swap contention; clean value 2.3× |
| 3 | Round 1 report listed the wrong E4 test books | Round 2 spec (owner) | Corrected to 2Chr, Esth, Exod, Josh, Mic, Neh, Num, Prov, Ruth |
| 4 | Round 1 claimed 16,422 LXX Strong's lemmas | Round 2 spec | Source had surface forms only; LXX dropped from TF-IDF |
| 5 | E8 loaded the wrong chunk file for BEREL/SPhilBERTa (pericope counts differ) | Claude | Chunk file selected per model; raises if counts disagree |
| 6 | **Flooding cap capped the top 10 at 3 verses total** | Claude | Re-scored 567 cells; Gemini fixed its own copy; byte-identical |
| 7 | Claude's own published claim about chunk size on topics | Claude (self) | Corrected after E6-topics (pericope loses 21/21) |
| 8 | E9 Hungarian queries leaked into the glosses | Claude | Half of question 6 declared unscoreable |
| 9 | Gemini's worked examples quoted 50 Revised Károli verses | Claude | File moved out; generator with a licence guard replaces it |
| 10 | Round 3 report said fusion "does not hurt narrow questions" | Claude | 0.9865 was verse-only's figure; fusion's is 0.9189. Weighted RRF becomes the Hungarian default. |
| 11 | E16 CSV was empty; its sample counts disagreed with validated STEPBible counts | Claude | Root cause was a symlink truncating the file. Re-run: 99.16% router, 40/40 concordance |
| 12 | E14 had zero change on every row (no reranking happened) | Second Claude session | Re-run with real forward passes; broad questions fall |
| 13 | E15's 86.7% | Claude | Upper bound only: all 30 test pairs are already OpenBible edges |
| 14 | "0 verses leaked" claim | Claude | True of documents, false of `fts/revised-karoli-2011.sqlite` (13 MB) and a 24 MB chunk file. Root `.gitignore` added. |
| 15 | Round 3 overwrote the round 2 report and GPU stats | Claude | Restored from the handoff archive |
| 16 | Round 3 cost €0.20 vs round 2 €2.22 | Claude | Billing basis inconsistent. "The invoice settles it." Still open. |
| 17 | Phase 6 word alignment (Mark 12:30 → σύ) | **Owner** | Entire pipeline rewritten on 10 Nov |
| 18 | UI showed invented data: constant metrics, fake scores, fake "sent" confirmations, mock results on API failure | Claude audit of 11–12 Nov | Removed; failures now surface as errors |
| 19 | Diagnostics boxes in the API were constants | Claude | Replaced by measured timings |
| 20 | Clickable "names" that were function words | Claude validation, 15 Nov | `is_name_word` rule; ~1% doubtful names remain |
| 21 | Router examples were near-duplicates of test questions | Claude validation | Five replaced; clean figures 87.5% test, 90.9% benchmark |
| 22 | Qdrant approximate search disagreed with exact on 173 of 198 lists | Claude, 16 Nov | Exact mode default |
| 23 | Family lists were silently cut at 120 people | Claude | Full lists returned |

**Open disputes between the agents' own numbers.** Gemini's round 2 wrap-up reports Greek NT TF-IDF
at 0.2190 where Claude's E8 reports 0.2046; the round 2 combined report uses Claude's. The wrap-up also
says the thematic result "confirms neural embeddings are required", whereas Claude's reading is
that no method answers the question (neural 2/30 against 0/30). The log does not record this being
settled. Likewise Gemini's wrap-up claims Hungarian meaning queries improved with Hungarian glosses
(Recall@5 10% → 16%), which is the leaked half of the test.

---

## 8. Results

### 8.1 Round 1 (7 Nov, M1 Mac)

| Finding | Number |
|---|---|
| Strong's TF-IDF beats every embedding at original-language search | Hebrew 0.2074 vs 0.1547; Greek NT 0.1909 vs 0.1529 (Recall@10) |
| Accent stripping | SPhilBERTa grc→en R@1 0.877 → 0.442; bge-m3 0.864 → 0.831 |
| SPhilBERTa on NT vs LXX | NT wins (en→grc +0.087); LXX bge-m3 wins (grc→en +0.053) |
| BEREL fine-tune | hbo→en R@1 0.001 → 0.112 (bge-m3: 0.662); monolingual Hebrew R@10 −44% |
| NT → LXX quotations | 5/5 in top 10 for M1, M2 and L |
| Hungarian topics | Recall@20 0.0538 (M1) vs 0.0865 English; capped and hit rates are the fair read |

### 8.2 Round 2 (7–8 Nov)

| Question | Answer |
|---|---|
| Model for questions | bge-m3 default; Qwen3-8B most accurate (English R@10 0.62 vs 0.45) but no hosted path |
| Levels | Verse + window + pericope, RRF. Never pericope alone (21/21 topic cells lost) |
| Headings | Help bge-m3 only |
| Revised Károli 2011 vs 1908 | 2011 wins 7/7 (bge-m3 hu→en R@1 0.962 vs 0.913) |
| TF-IDF + neural fusion | Hebrew yes (+0.0295 [+0.0153, +0.0435]); Greek NT no |
| Meaning → Strong's | HitRate@5 0.62 over English glosses; Hungarian-gloss variant unscoreable |
| Cost | 982,371 chunks, 55.5 GPU minutes |

### 8.3 Round 3 (8 Nov, 198 reviewed questions, provisional)

| Experiment | Result | Decision |
|---|---|---|
| R0 | Round 2 holds. bge-m3 HU R@10 0.5141, EN 0.5537. Broad HitRate@5 0.40 → 0.88 | Keep |
| R0 (change) | Unweighted fusion costs narrow HU PrimaryHit@5 −0.0676 [−0.1351, −0.0135] | **Weighted RRF for Hungarian** |
| E10 prefix | −34.8% (BSB), −21.2% (RK2011) cross-book | Reject |
| E11 HU glosses | Skipped: owner never supplied independent queries | Blocked |
| E12 BM25 / sparse | HU R@10 0.4996 → 0.4531 (BM25); HU→BSB sparse −0.0931 | Reject; BM25 fallback for quotes |
| E13 routing | M7 over English index: 0.6704, +0.0915 [+0.0547, +0.1299] vs HU index | Optional high-accuracy route |
| E13 latency | bge-m3 CPU p50 110 ms; Qwen rows are estimates | Estimates flagged `is_estimate` |
| E14 reranker | Narrow MRR 0.838 → 0.962; broad PrimaryHit@5 −0.16; 1,142 ms | Reject |
| E15 thematic hops | Graph 1-hop 26/30 (upper bound); translation hop 6/30 | Keep graph, not as coverage |
| E16 router | 99.16% (236/238); concordance 40/40 | Keep |

### 8.4 Word alignment (10 Nov)

| Translation | Words | Tagged |
|---|---|---|
| BSB | 727,068 | 98.7% (its own tags) |
| RK2011 | 553,594 | 63.7% (53.6% both methods agree) |
| Károli 1908 | 596,937 | 59.5% |
| KJV | 791,690 | 49.8% |

No hand-checked Hungarian gold set exists, so there is no true accuracy for the three machine-aligned
translations. About a dozen verses per translation were read. The statistical half alone reaches
precision 86% / 92% / 96% at score thresholds 0.3 / 0.5 / 0.8 against BSB's real tags.

### 8.5 Product data (state on 16 Nov)

| Item | Count |
|---|---|
| Cloud D1 rows loaded | 382,500 (verses 155,472; verse_alignments 124,416; verse_tokens 31,056; strong_index 13,910; lexicon 19,570; verse_terms 31,056) |
| Local verse_alignments | 247,785 across 10 translations, per `v2db/out/size_report.md` |
| Graph | 42,539 nodes, 313,001 relationships (local Neo4j) |
| Entities | 4,760 (3,054 people, 1,006 places, 490 events, 120 groups, 36 beings, 54 other) |
| Cross-references | 344,799 (215,306 loaded at ≥ 3 votes) |
| Hungarian glosses | 6,081 from Gemini plus 1,494 names applied on 12 Nov; ~6,335 words (322 batches) still waiting |
| Translation | **54,458 of 54,458** by 03:03 on 17 Nov (see Part 11) |

**Live benchmark** (198 questions, `scripts/run_benchmark.py`, local API):

| | Recall@10 | PrimaryHit@5 | GroupCoverage@10 |
|---|---|---|---|
| hu, original baseline (approximate search) | 0.526 | 0.869 | 0.774 |
| hu, exact + title channel | **0.547** | 0.869 | 0.804 |
| en, exact + title channel | 0.536 | 0.869 | 0.765 |

Other measured gates: named-passage first result 98% (50 questions written by Claude); entity
description search 84% / 90% (gate 80% in first three); router 87.5% on a Claude-written test set.

---

## 9. What is open

**Blocking for the research claims**

* **Owner review of `data/questions_reviewed.csv`.** Every round 3 number inherits "provisional".
* **A human-written test set** for the router and for named passages. The current test sets were
  written by the same author as the examples, so 87.5% is described as an upper estimate.
* **Independent Hungarian meaning queries (E11).** The owner never supplied them.
* **Cost basis.** €0.20 vs €2.22 for the round 2/3 GPU runs: the invoice settles it.

**Product**

* The Rust Worker for `/v2` is **not written**. Everything runs on the local API (`scripts/local_api.py`).
* The public API has **no graph routes**, no title channel and no exact mode; D1 has no graph tables
  (about 418,000 more rows, four to five free-plan days).
* AuraDB: untested (Query API address, vector index on Free, the 3-day pause).
* Topics (Nave's, OpenBible), OT quotations in the NT, MACULA, MCP server: not started.
* Hungarian for Easton / TIPNR / event titles: the Batch translation is finished (Part 11), but D1 and
  the public Worker have none of it, and no Hungarian reader has checked the output. Descriptions, glosses and name fixes made after 14 Nov are local only.
* No H↔G word link (for example *hesed*↔*eleos*); four ways to build one are ranked in the graph log.

**Quality**

* 322 gloss batches (6,335 mostly rare words) unrun; 607 frequent words still need human review.
* The translation is machine output with no human read yet; no model is considered fit to publish
  without review.
* Hungarian labels: 221 entities have no Hungarian name; "Lo-ruhamah" is "Hóseás"; TIPNR source
  decisions (Jacob as "Izráel") appear as fact.
* The project is **not a git repository**. A root `.gitignore` exists, but there is no history.

**Practical**

* Neo4j needs `colima start`; the API process does not survive a reboot.
* The translation job is finished, so the watcher no longer needs to run. Re-running `build` and `watch`
  later translates only new or changed English texts.
* **Copyright.** `fts/revised-karoli-2011.sqlite` and the chunk files contain the full Revised Károli
  2011 text. They must never be committed or shared, and the beta site needs Veritas Kiadó's permission.

---

## 10. Repo map

Since 17 Nov all documents live under `docs/`; code and data stay where they were. See `docs/README.md`.

```
README.md                      round 1-2 overview (written 8 Nov, predates round 3)
docs/
  README.md                    index of all documents
  hybrid_search.md             BM25 + vector hybrid search in the Rust API (17 Nov)
  history/                     PROJECT_HISTORY.md (this file) and PROJECT_HISTORY_attachments.zip
  research/                    specs, the three reports, round 3 reviews, examples, architecture summary,
                               translation research, research-gemini-claude.txt (the agents' conversation)
  plans/                       PLAN_* files and the beta/API v2 plan (.md and .pdf)
  worklogs/                    WORKLOG_2026-11-10..., WORKLOG_2026-11-15..., VALIDATION_2026-11-15
  archive/                     handoff and round 3 tarballs, round 3 agent package
gemini/  claude/               each agent's lane: src, results, READMEs
src/combine_report*.py         report generators (now write to docs/research/)
alignment-gpu/ translate-gpu/ sermons-gpu/ infra/{,gpu}/   Terraform + job scripts (UpCloud, Cloudflare, Qdrant)
v2db/ migrations/ scripts/     local DBs, D1/Qdrant loaders, local API (deprecated for new features), benchmark
graph/ router/ glosses/ translate-api/ sermons-corpus/       graph, router, gloss, translation, sermon jobs
web/                           SvelteKit front end
fts/ data/ vectors/            local data (fts/ holds copyrighted text)
```

---

## 11. Translations: English reference texts into Hungarian (16–17 Nov)

Full story: `RESEARCH_hungarian_descriptions_and_translation.md`. Work log: `WORKLOG_2026-11-15_graph_phase.md`
§22–27.

### 11.1 Why

Every person, place, group, event and word in the graph needed a description a Hungarian reader can
use. The sources are English: TIPNR, Easton (1897), Smith (1863), ISBE (1915), Hitchcock (1869), BDB
and Abbott-Smith lexicon definitions. The owner ruled out Wikipedia ("not biblical"; the texts stay in
the database but the API hides them), and asked for biblical dictionaries instead.

### 11.2 Timeline

| When | Event |
|---|---|
| 16 Nov | Dictionaries imported: Smith 2,977 people/places/groups, ISBE 3,420, Hitchcock name meanings 3,123, plus 1,256 and 4,088 word articles. An article part goes to an entity only if the title carries its name **and** most of the part's verse references fall among the entity's verses (Simon ×8, Judas ×6 kept apart). |
| 16 Nov | **Workers AI test** (free plan, 18 texts): every model made meaning errors ("eunuch" → "kamasz", "hermafrodit", "herceg"; Cyprus → "Kiberia"). |
| 16 Nov | **UpCloud test** of large open models on an RTX PRO 6000 (owner approved the plan and a colibri stage): gpt-oss:120b, command-a:111b, mistral-large:123b, DeepSeek V4 Flash. None fit to publish; colibri unusable on network disk. |
| 16 Nov | **OpenRouter test** (owner added the key; owner asked for smaller *and* larger texts): five API models, 44 texts including three whole articles of 5–11 k characters, about $5 in all. |
| 16 Nov | Owner decision: **GPT-6.1 Sol via the OpenAI Batch API**, "off peak, slow is fine", "make sure everything is translated". |
| 16 Nov | **Names first**: GPT-6.1 Sol gives the dictionary form of each Hungarian name from attested forms; 210 names fixed for $1.72 (Filippibe → Filippi, Kénáné → Kénán). Pushed to Neo4j without a reload. |
| 16 Nov 21:51 | Batch run starts: 54,458 distinct texts, 17.7 M characters, 6,606 requests. |
| 16–17 Nov | A second hand-started watcher crashed with "database is locked" because the background one held a transaction while sleeping; fixed by committing after each collection, plus a single-instance lock. One batch failed with `token_limit_exceeded` early on. |
| 17 Nov 03:03 | **54,458 of 54,458 translated**, none empty. |

### 11.3 Decision basis (who and why)

| Question | Answer | Made by |
|---|---|---|
| Engine | GPT-6.1 Sol (Gemini 3.8 Flash equally clean, noted as fallback) | Owner, on Claude's evidence |
| One pass or two | One. The review pass changed little on good models and once added a typo | Claude, from the test |
| Local models? | No: no open model tested is fit to publish; and nothing runs on the Mac | Owner rule, Claude test |
| Names | Fix first, feed as a glossary to every request | Claude |
| Review by a human | Not done yet | Open |

The comparison (cost for 36 texts × 2 passes, from the OpenRouter test): GPT-6.1 Sol $0.14, DeepSeek V4.1
Flash $0.13 (failed on whole articles), Claude Sonnet 5.5 $0.25, Gemini 3.8 Flash $0.28, Gemini 3.1 Pro $1.37
(cut off the 11 k article; its reasoning tokens eat the output limit). Quality evidence for Hungarian is
thin: WMT26 omitted Hungarian, and Alconost ranks Gemini first on a sample of six, so Claude tested the
newest models directly and read each output itself (no Hungarian human reviewer).

### 11.4 Pipeline

`translate-api/translate_all.py` with `build | sample | advance | watch | status`; state in
`graph/out/translations.sqlite`. Short texts are packed 25 per request as JSON, long ones cut into
parts of at most 6,000 characters; a failed pack is split in half and re-queued (3 attempts). The
system prompt fixes RÚF/Károli vocabulary, a name glossary, Hungarian reference style (Gen. 6:8 → 1Móz 6,8)
and keeps tags, Greek and Hebrew. OpenAI's queue limit (1.35 M enqueued tokens for this model) allows
about five 400,000-character batches at a time, so a watcher advanced them every 10 minutes. Progress looked
stalled for hours because a batch counts only when it fully closes.

The API looks a translation up by the SHA-1 of the English text (`hu_text()` in `scripts/local_api.py`)
and adds `brief_hu`, `summary_hu`, `text_hu`, `title_hu`, `definition_hu`, and a missing `gloss_hu`. The page
shows Hungarian with a "gépi fordítás" label and a link to the original. `v2db/build_word_hu.py` and
`v2db/build_names.py` precompute the same data for the Rust v2 Worker; they refer to a "Rust v2 Worker
(M13)" milestone, but the Worker itself is not in this folder, so its state is not documented here.

### 11.5 Result

| Item | Value |
|---|---|
| Texts | 54,458 of 54,458 |
| Requests / batches | 6,607 done (1 split); 45 batches done, 3 failed on the queue limit and were retried |
| Tokens | 10,608,778 in, 8,234,369 out |
| Cost | about **$51.78** (estimate $48), plus names $1.72 and tests about $5 |
| Wall time | about 5 hours (21:51 → 03:03) |
| Spot read | One random text per kind read by Claude: natural Hungarian, correct Bible vocabulary, tags kept. Short kinds (briefs, event titles, glosses, headwords, name meanings) not yet read. |

### 11.6 Open

* No human has read the bulk output; theological terms, glossary-only names and the seams where long
  articles were cut into parts need a check.
* The public Worker and D1 have none of the translations or name fixes.
* "Lo-ruhamah" still carries the wrong name "Hóseás".
* The Smith/Hitchcock dataset on Hugging Face states no licence.
* Gloss work continued the same night: `glosses/reviewed.csv`, `glosses/notes_overrides.json` and
  `v2db/lexicon_overrides.json` changed on 17 Nov, but no document records what was decided, so this
  history does not describe it.

---

## 12. Sermon corpus: recommendations under the search results (17 Nov)

Plan, design and measurements: `PLAN_sermons.md`. How to run it: `sermons-corpus/README.md`. The plan is
marked "DONE and working on the local API + web". It was not deployed to the production Worker.

### 12.1 Goal and design rule

Every vector search also looks in a corpus of sermons. If a sermon passage is clearly about the same
thing as the question, up to three sermons appear under the verse results ("Kapcsolódó prédikációk").
If nothing is close enough, **nothing is shown**: a high threshold, no filler.

### 12.2 The corpus

6,276 texts, about 160 M characters. The corpus files are not included in the attachments.

| Author | Language | Texts | Chunks |
|---|---|---|---|
| Charles Spurgeon (machine-translated) | hu | 3,663 | 112,910 |
| Cseri Kálmán | hu | 940 | 15,666 |
| Joó Sándor Dr. | hu | 716 | 7,688 |
| John Wesley | en | 140 | 3,211 |
| Végh Tamás | hu | 66 | 750 |
| Carl Eichhorn | hu | 335 | 741 |
| zimanyi.hu collection | hu | 38 | 584 |
| Oswald Chambers | en | 367 | 523 |
| Zimányi József id. | hu | 11 | 90 |
| **Total** | | **6,276** | **142,163** |

Spurgeon is 79% of the chunks. His sermons carry a "[gépi fordítás]" marker, kept as a flag and shown as
such in the page. Sources are `lelkesz.com`, `ccel.org`, `utmost.org`, `havannacsoport.hu` and
`zimanyi.hu`, fetched by `download_lelkesz.py` and `download_other_sources.py`; the zimanyi.hu files were
`.doc`/`.rtf`. The documents do not record the licence of any of these sources.

### 12.3 Decisions

| Decision | Basis |
|---|---|
| **Separate Qdrant collection** `sermons_bge_m3_1024` | The Bible search is exact-scanned; 107 k more points in it would slow every search and risk the 198-question benchmark |
| **Same model (bge-m3)** as the Bible vectors | The query vector the Bible search already makes is reused: no second embedding call, and Hungarian questions also reach the English Wesley and Chambers texts, at lower scores |
| **One best chunk per sermon, at most 3 sermons** | 23 Spurgeon chunks of one sermon must not fill the list |
| **Threshold measured, not guessed**: `SERMON_MIN_COS = 0.65` | See 12.5 |
| **No model on the Mac** | Owner's standing rule; chunking is text only, embedding runs on UpCloud |
| **Machine-translated Spurgeon flagged** in payload and page | Honesty about text quality |

### 12.4 Pipeline and UpCloud use

```
chunk_sermons.py (Mac, text only)  →  sermons-gpu/run.sh (UpCloud L40S, bge-m3 fp16, auto-destroy)
 →  load_qdrant.py (parallel upserts)  →  scripts/local_api.py sermon_recommendations()  →  web
```

* **Chunking:** about 1,500 characters (maximum 1,800), paragraphs kept whole, one overlapping sentence,
  chunks under 200 characters dropped, title and author prefixed in the embedded text. 142,163 chunks from
  6,276 texts; 13 texts had no usable text (placeholders). Median chunk 1,201 characters, about 30 s on the Mac.
* **GPU job:** `sermons-gpu/` follows the `alignment-gpu/` pattern (OpenTofu, provision, upload, run,
  download, destroy through an exit trap). `GPU-8xCPU-64GB-1xL40S`, `fi-hel2`. Log: provisioning 23:16:02Z,
  server up 23:16:58Z, job start 23:18:07Z, downloaded and torn down 23:23:52Z, destroy confirmed 23:24:15Z.
  **499 s total, 294 s of embedding, 484 chunks/s, no chunk truncated**. `terraform.tfstate` shows 0 resources
  afterwards. Tokenisation ran in 8 DataLoader workers so the GPU never waited; chunks were sorted by length.
  Cost is not recorded.
* **Qdrant:** 142,163 points, cosine, int8 quantisation in RAM, vectors and payload on disk, keyword indexes on
  `author`, `lang`, `sermon_id`. It adds about 145 MB of the 1 GB free-cluster RAM (the Bible collection uses
  about 240 MB). Point ids are `uuid5(sermon_id|chunk)`, so reloads overwrite.
* **Search:** top 30 chunks from Qdrant, re-checked in the API on the true cosine (Qdrant applies its
  `score_threshold` before re-scoring), best chunk per sermon, at most 3. If the collection is missing or
  Qdrant fails, the list is empty and the Bible search is unaffected. The vector route only: not for a
  Bible reference or a Strong's number.
* **Page:** `SermonRecommendations.svelte`: title linking to the source, author, year, Bible references,
  "gépi fordítás" or "angol" labels, expandable snippet.
* **Added latency:** 60–130 ms per search.

### 12.5 Threshold measurement (`sermons-corpus/eval_threshold.py`)

24 questions a sermon should answer and 12 no sermon is about, **written by Claude, not taken from real searches**.

| Bar | On-topic kept | Off-topic shown |
|---|---|---|
| 0.60 | 24 of 24 | 2 of 12 |
| **0.65 (chosen)** | 20 of 24 | 2 of 12 |
| 0.68 | 13 of 24 | 0 of 12 |

On-topic best cosine 0.605–0.749 (median 0.683); unrelated questions (recipes, weather, programming) at most
0.53. The two off-topic questions that pass are Bible-fact questions ("Hány fejezet van Máté evangéliumában?")
that match sermons about that book.

### 12.6 Problems and findings

* **Qdrant timeouts during indexing.** Right after the load, two Bible searches failed: the free cluster
  (0.5 vCPU) was indexing the new collection. Fine once indexed; the same applies to any full reload.
* **Wrong match no bar removes:** "a kereszt értelme" returns a sermon on baptism (keresztség), 0.683.
* **Dominance:** Spurgeon is 79% of the chunks, so he appears often and quality varies.
* Bible references on a sermon are shown but not used for ranking.

### 12.7 Open

* The 36 test questions were written by Claude; the bar may need tuning on real searches.
* Possible later boost when a sermon's `bible_references` overlap the verses found.
* **Rights.** The sermon texts come from websites and the documents do not say whether the sermons may be
  copied, embedded and quoted in snippets. The Hungarian authors (Cseri, Joó, Végh and others) are
  contemporary. Check the terms of each source before anything leaves the local setup.
* Not deployed: only `scripts/local_api.py` and `web/` have it; the Worker and public D1 do not.

---

*Compiled 16 November 2026, extended 17 November (Parts 11–12) from the documents above. Not independently re-run: no experiment was
repeated for this document, and the figures are quoted from the reports, logs and CSV-derived tables as
they stand.*