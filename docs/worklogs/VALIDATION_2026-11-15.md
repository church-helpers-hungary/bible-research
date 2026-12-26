# Validation of the graph work and the plans (2026-11-15, evening)

What was checked, what was wrong and fixed, and what remains unverified. Checks were run against the
local setup (Neo4j in Docker, API on 8787, web on 5173).

## 1. Checked and holds

| Check | Result |
|---|---|
| Services | Neo4j, API (8787) and web (5173) running; Neo4j ports bound to 127.0.0.1; `graph/.env` mode 600 |
| Neo4j = SQLite | 42,539 nodes, 313,001 relationships; every count matches `graph/out/graph.sqlite` (cross-references ≥ 3 votes 215,306; mentions 50,178; family/event links 7,972) |
| Neo4j unreachable (test copy with a dead address) | search and reader answer 200 with no name marks; `/v2/names`, `/v2/related`, `/v2/entities` answer 503 |
| Bad and hostile input | unknown entity 404; missing `osis` 400; Cypher text in `q` / `osis` / entity id has no effect (queries use parameters); node count unchanged afterwards |
| Search quality (198 questions, live API, `scripts/run_benchmark.py`) | hu: Recall@10 0.526, PrimaryHit@5 0.869, GroupCoverage@10 0.774 · en: 0.534 / 0.869 / 0.765 · 0 failed, 135 s |
| Router numbers reproduce | test set 87.5 %, rules 68.1 % |
| Web | production build passes; no type errors in today's new components |

The benchmark compares with the older stored-vector figures (Recall@10 0.521, PrimaryHit@5 0.838,
GroupCoverage@10 0.818): recall and primary hits are not worse; group coverage is lower, but the older
run used a different setup (no cross-language channel), and no earlier *live* run exists to compare
with. Today's numbers are the live baseline from now on.

## 2. Wrong, now fixed

1. **Clickable names that were not names.** Measured on every name link:
   - English (BSB): 41 % were function words — the BSB tags whole phrases, so in "of Gibeon" the word
     "of" opened Gibeon. 
   - Hungarian (RK2011): about 10 % were doubtful (lower-case words, low-confidence links: "felé" →
     Debír, "Azután" → Amnón).
   Fix (`is_name_word`): English = capitalised and not a function word; Hungarian = starts like the
   entity's name, or capitalised with alignment confidence ≥ 0.8. After the fix a 40-word hand sample of
   the remaining non-obvious Hungarian links had 2 wrong ("Innen" → Abdón, "Ezután" → Mózes), i.e.
   roughly 1 % of all name links. The same rule now feeds the name index used for queries.
2. **Router evaluation baseline.** After the API started hiding boxes, the script measured the rules
   through the hidden answer. It now reads the rules' own answer (68.1 % again).
3. **Leakage in the router examples.** Five examples were near-duplicates of benchmark or test
   questions (I had seen benchmark questions before writing them). Replaced. Clean figures: test 87.5 %,
   benchmark 90.9 % (was 91.4 %); wrong graph boxes on benchmark questions 49 → 2 of 198, 29 of 30 right
   boxes kept.
4. **Stale numbers in the documents** (entity names 9,453; Theographic people matched 2,716, 351 not;
   event links 953 / 522) corrected in `graph/README.md` and the work log.
5. **Plans said "measured on the eval page"**, but the eval page's batch runner was removed in the
   redesign. Added `scripts/run_benchmark.py` and pointed the plans at it.

## 3. Still unverified or weak

- **Router accuracy on real users' questions.** The 72 test questions were written by the same author
  as the examples. 87.5 % is an upper estimate until a human-written set exists.
- **Hungarian labels.** 3,070 name links belong to entities with no Hungarian name (Babylon, Pharaoh,
  Assyria …); some labels are wrong forms ("Júda" for Judas Iscariot, "Simeának"). Descriptions and
  event titles are English.
- **Source decisions shown as fact** (TIPNR): Jacob appears as "Izráel"; Horeb as "Sínai"; Nahash as
  David's parent; 13 inferred unnamed ancestors.
- **Not looked at one by one:** 360 TIPNR references whose word is not in the verse; 351 unmatched
  Theographic people (their event links are dropped); 13 name words without a lexicon entry.
- **AuraDB:** nothing was tried on AuraDB. Unverified there: the Query API address and login, vector
  indexes on Free, the 3-day pause.
- **Workers AI outage path of the router** is handled in code but was not exercised.
- **Type checking is not set up** in the web project (no tsconfig); a temporary check found 12 older
  type mismatches in the eval page and fusion weights, none in today's files.
- **Speed:** every search now makes a second embedding call for the router (+≈ 0.2 s on the names
  request); sharing the search's vector is planned, not done.

## 4. Operational state

- The API (8787) runs as a background process started by me (log `/tmp/claude-api8787.log`); the web
  server (5173) runs through the app's preview. Both stop on reboot, and the web server may stop when
  the app closes. To start by hand: `colima start`, then
  `gemini/.venv/bin/python3 scripts/local_api.py`, then
  `API_TARGET=http://127.0.0.1:8787 npm --prefix web run dev`.
- Nothing from today is in the cloud: the public API has no graph routes, D1 has no graph tables.
- The project is not a git repository, so there is no history to roll back to; `web/ui_backup_2026-11-13`
  predates today's changes.

## 5. The plans

| Plan | Verdict |
|---|---|
| `PLAN_graph_phase.md` | Direction holds; steps 1–2 done locally, 3–4 partly. Was out of date (TIPNR as main source, sizes, eval gate) — a status block was added at the top. D1 rows would be ≈ 418,000 (four to five days of free writes). |
| `PLAN_query_router.md` | First version is live and measured. Its numbers were corrected (§2.3). The gate that matters is still the human-written test set. |
| `PLAN_vectorizer.md` | Diagnosis confirmed again (Máté 5:1–2 is rank 1 at section level, 9th after fusion). Sound, with open points added to the plan: AuraDB vector index support, Qdrant headroom (108,289 vectors today), thresholds to be measured, the curated list needs your review. |

Suggested order: (1) human-written test questions; (2) vectorizer V0–V4 (named passages first — it
fixes a visible search failure); (3) Hungarian labels for entities and events; (4) topics; (5) D1 +
Worker port + AuraDB; (6) MCP server.
