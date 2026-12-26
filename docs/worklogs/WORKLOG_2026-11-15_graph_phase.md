# Work log 2026-11-15 — graph phase (Neo4j, people & places, related passages, graph answers)

Earlier work (word alignment fix, lexicon, D1 load, UI redesign, Workers AI search) is in
`WORKLOG_2026-11-10_word_alignment_fix.md` §1–21. This log covers everything done on 2026-11-15.
Technical detail per step is also in `graph/README.md`; the plan is `PLAN_graph_phase.md`.

## 1. Research and plan

- Read the "Bible Vector + Graph Systems: Technical Comparison" doc (its summary, cost, graph,
  connections and "what to borrow" sections).
- Researched hosting: Neo4j AuraDB Free = 200,000 nodes / 400,000 relationships, 1 database,
  deleted after 30 days without activity, no automatic backups, HTTP Query API included;
  Professional $0.09/GB/hour (≈ $66/month for 1 GB). Memgraph Cloud is trial-only, FalkorDB's free
  limits are not published, Kuzu was archived on 2025-10-10. Neo4j Community in Docker is free.
- Researched open data: OpenBible cross-references (CC BY), Theographic (CC BY-SA), STEPBible TIPNR
  (CC BY), OpenBible geocoding (CC BY), OpenBible topics, Nave's, BradyStephenson/bible-data (CC BY),
  MACULA (CC BY, UBS parts with own terms), ETCBC BHSA (non-commercial → skipped).
- Wrote `PLAN_graph_phase.md`: relationship budget, graph model, steps 0–6, risks, sources.

## 2. Link tables (step 1) — `graph/build_graph_tables.py` → `graph/out/graph.sqlite`

Sources downloaded to `graph/src/` (OpenBible cross-references 2026-11-09, TIPNR, Theographic JSON).
Change against the plan: **TIPNR became the main source** for people and places (individuals,
family, tribe, coordinates, every verse per name form, CC BY); Theographic supplies the events.

| Table | Rows |
|---|---|
| `cross_refs` | 344,799 |
| `entities` | 4,760 (3,054 people, 1,006 places, 490 events, 120 groups, 36 beings, 54 other) |
| `entity_names` | 9,453 |
| `entity_links` | 7,972 (child_of 1,908 · sibling_of 2,640 · partner_of 144 · member_of 1,494 · took_part_in 953 · happened_at 522 · part_of 238 · founded_by 45 · descendant_of 28) |
| `verse_entities` | 50,963 |

Checks: 99.0 % of name references land on a verse that really contains the Strong's number;
Hungarian names for 2,247 people and 495 places (from the lexicon); coordinates for 962 places;
Theographic → TIPNR matching left 351 people unmatched or ambiguous (nothing guessed).
Fixes: references with a letter suffix ("Exo.7.10a") and psalm titles (verse 0) parsed; symmetric
links stored once; the word "Jew" (Ἰουδαῖος), which TIPNR files under Judah, marked as a *group*
mention (2,057) so "the Jews" verses do not name the patriarch.

## 3. Neo4j in Docker (step 2) — `graph/load_neo4j.py`

- Docker was not installed. Installed **Colima + docker CLI** with Homebrew (your choice); VM 2 CPU /
  4 GB / 20 GB. Container `bible-neo4j`, `neo4j:5-community` 5.26, ports on 127.0.0.1 only, volume
  `bible_neo4j_data`, APOC. Password generated into `graph/.env` (mode 600).
- After a reboot: `colima start` (the container restarts with it).
- The loader wipes and reloads in ~30 s through the HTTP Query API only (same call as AuraDB / a
  Worker). Result: **42,539 nodes (21 % of AuraDB Free), 313,001 relationships (78 %)**;
  cross-references cut at ≥ 3 votes (215,306).
- Graph: `Book`, `Verse`, `Section` (BSB headings + RK2011 title), `Lemma` (name words), `Entity`
  (`Person|Place|Event|Group|Being|Other`); `XREF`, `MENTIONS {via: name|group|event}`, `IN_SECTION`,
  `IN_BOOK`, `NAMED_BY`, family / tribe / event links. TIPNR's 13 inferred unnamed generations are
  marked `inferred: true`.
- Sample queries in `graph/sample_queries.cypher`.

## 4. API (`scripts/local_api.py`)

- Neo4j client over the HTTP Query API (settings from `graph/.env`); if Neo4j is down names are
  not marked and graph routes answer 503 — search and reading keep working.
- Words now carry `entity` (graph id) wherever the API returns words (search passages, context,
  words, reader). Name table: 30,639 (verse, Strong's) pairs, read once.
- New routes:
  - `GET /v2/related?osis=&exclude=&translation=&limit=` — cross-references, votes summed, verses on
    screen left out, with the translation's own heading.
  - `GET /v2/entities/{id}` — person/place/event with family, tribe, events, places, members,
    original names, verse count and 12 verses (clicked verse first).
  - `GET /v2/names?q=&translation=` — names in a query with their meanings **and** `answer`, an
    exact graph answer when the query asks for one (§6).
- Startup builds the name index and runs every graph query shape once (Neo4j compiles each shape
  on first use, 1–7 s); startup ≈ 6–7 s, answers then 0.03–0.3 s.

## 5. Web (`web/src`)

- **Clickable names**: same faint dotted underline as words, in teal; a click opens the person or
  place in the side panel (`EntityView.svelte`): kind, Hungarian/English name, original names
  (→ word study), short description (English), family, tribe, events with places and years, map
  link, verses. Every name in the panel opens that entity. Works in search results, related
  passages and the chapter reader.
- **Related passages** under each result: "Kapcsolódó: Róma 13:9 · Máté 7:12 · …" (top 5
  cross-references); a click opens the text under the line.
- **Name card** (`NameCard.svelte`) above the results: one line per meaning ("Jakab · 4 személy ezen
  a néven"); a click opens the panel.
- **Graph answer box** (`GraphAnswerView.svelte`, §6).
- **Example questions** on the start page: 40 in five groups (topics, people & places, family,
  references, Strong's words), Hungarian and English. Fixed an old bug: clicking an example only
  filled the box and did not search.

## 6. How a query is decided (today: fixed rules, no model)

Every search sends two requests at once; both answers are shown.

1. `POST /v2/search` → passages: a Strong's number → concordance; else a Bible reference →
   those verses; else vector search (verse/window/section, RRF).
2. `GET /v2/names` → names found from every form a name takes in the text (accent-free; ordinary
   words like "áron" only with a capital), then a fixed list of relation words:
   one name + relation word ("Dávid fiai", "Salamon anyja", "Jézus ősei", "Péter eseményei") →
   relation answer; two names ("Pál és Barnabás", "… kapcsolata") → verses naming both + family
   chain. Ambiguous names are resolved by the data (the pair named together most often; the
   commonest meaning that has such relatives).

Checked: "Dávid fiai" (20), "Ki volt Salamon anyja?" (Betsabé), "Mózes testvérei" (Áron, Mirjám),
"Ruth és Dávid kapcsolata" (Ruth → Óbéd → Isai → Dávid), "Pál és Barnabás" (17 verses), "Jakab és
János" (sons of Zebedee, 19 verses, brothers), "sons of Jacob" (12).

## 7. Servers on this Mac (changed today)

| Port | What | How it was started |
|---|---|---|
| 7474/7687 | Neo4j (Docker, Colima) | `colima start` |
| 8787 | local API, today's code | restarted by me (`nohup … scripts/local_api.py`, log `/tmp/claude-api8787.log`) |
| 5173 | web dev server, now pointing at 8787 | restarted by me; `.claude/launch.json` config `web` = `API_TARGET=http://127.0.0.1:8787 npm --prefix web run dev` |

Your old 5173 server (terminal tab) sent API calls to the **cloud** API, which has no graph — that
is why the phone showed no graph answers. It and the old 8787 API were stopped and restarted.
Test copies on 5174/8790 are stopped. The phone uses `http://<tailnet-ip>:5173` (Tailscale address).

## 8. Answers to two questions

**Are the graph's names connected to Bible verses?** Yes. `MENTIONS` links verses to people,
places and events (50,178 in Neo4j). The part used to mark words: 30,622 (verse, Strong's number)
pairs covering 4,162 entities in 14,425 verses. A name is clickable only where the word alignment
tagged that word with the name's Strong's number (e.g. "Isait" in Ruth 4:22 is not tagged).

**Are Old and New Testament words connected?** Not for ordinary vocabulary yet. What exists:
- names: 187 entities have both a Hebrew and a Greek Strong's number (Dávid H1732 ↔ G1138);
- the Greek lexicon (TBESG) cites 209 different Hebrew numbers inside definitions (loanwords such as
  amen, sabbath, and names);
- verse level: cross-references link OT and NT verses (e.g. Mark 12:30 → Deut 6:5).

There is no H ↔ G link such as H2617 *hesed* ↔ G1656 *eleos*. Ways to build it, best first:
1. **Shared renderings** — both testaments are aligned to the same BSB and RK2011 words; Hebrew and
   Greek words rendered the same way ("béke": H7965, G1515) become candidate pairs with a score.
   Uses data we have; counting only.
2. **OT quotations in the NT** — align the Greek words of a quoting NT verse to the Hebrew words of
   the quoted OT verse (statistically, as the word alignment was done; GPU/CPU job on UpCloud).
3. **The Septuagint** — the real bridge (which Greek word the LXX uses for a Hebrew word). Needs a
   tagged LXX with an open licence: STEPBible's planned TAGOT is the candidate; CATSS needs a
   licence check.
4. MACULA semantic domains (Louw–Nida for Greek, SDBH for Hebrew) — different systems, partial only.
Check against a hand list of ~30 known pairs (shalom–eirēnē, ruach–pneuma, torah–nomos,
berit–diathēkē, hesed–eleos, tsaddiq–dikaios, yeshuah–sōtēria, aman–pisteuō, ahav–agapaō …).

## 9. Known limits and open items

- Descriptions and event titles are English (TIPNR / Theographic), marked "(angol)".
- Some Hungarian name forms are inflected ("Simeának"), taken from alignment glosses.
- TIPNR's own decisions show as they are (Nahash as Jesse's wife and David's parent).
- "Izráel" offers only the patriarch (TIPNR files the nation under him).
- "Mi történt Bételben?" finds 1 event (Theographic links few events to Bethel).
- Only the first two names make a pair; a relation word applies to the first name; relation words
  outside the list (e.g. "tanítványai") give no graph answer.
- The vector search does not use the graph yet ("Ruth és Dávid kapcsolata" passages are about
  Jonathan and David); graph ranking is planned and gated on the eval page.
- Not done: topics (Nave's, OpenBible), OT quotations, MACULA, D1 upload of the graph tables,
  AuraDB, the Rust Worker port of the graph routes, MCP server. The cloud API has none of today's
  features.
- 13 `NAMED_BY` links point to Strong's numbers without a lexicon entry; 360 TIPNR references whose
  word is not in the verse are kept unchecked.

## 10. Files

New: `PLAN_graph_phase.md`, `graph/build_graph_tables.py`, `graph/load_neo4j.py`,
`graph/sample_queries.cypher`, `graph/README.md`, `graph/.env` (secret), `graph/src/*` (downloads),
`graph/out/graph.sqlite`, `web/src/lib/components/{EntityView,NameCard,GraphAnswerView}.svelte`,
this log, `PLAN_query_router.md`, `router/*`.
Changed: `scripts/local_api.py`, `web/src/lib/{api,types,stores,wordActions}.ts`,
`web/src/lib/components/{PassageResult,WordPanel,SearchBar}.svelte`, `web/src/routes/+page.svelte`,
`web/src/routes/read/[book]/[chapter]/+page.svelte`, `web/src/app.css`, `.claude/launch.json`.

## 11. Query router (later the same day)

- Asked for a ready decision model instead of a trained one. Built the example-comparison router:
  the query's bge-m3 vector (Workers AI) against 106 example questions in six types
  (`router/examples.json`); details and numbers in `PLAN_query_router.md`.
- Measured with `router/evaluate.py`: test set (72, written separately by Claude) router 87.5 % vs
  rules 68.1 %; benchmark passage questions (198) router 91.4 % vs rules 44.4 %.
- Found and fixed: the rules put a wrong graph box on 51 of 198 benchmark passage questions
  ("Our Father" → relation word "father"). `/v2/names` now shows the box only when the router agrees:
  2 / 198 wrong, 29 of 30 right boxes kept. Restarted the 8787 API with this.
- The earlier `PLAN_wasm_query_router.md` was replaced by `PLAN_query_router.md` (the WebAssembly
  option is kept there as §8).

## 12. Validation pass (evening) — full report in `VALIDATION_2026-11-15.md`

- Fixed: name marking (English function words and doubtful Hungarian links were clickable as names);
  the router evaluation's rules baseline (it read the router-gated answer); 5 router examples that
  were near-duplicates of benchmark/test questions (replaced). Stale counts in this log corrected.
- New: `scripts/run_benchmark.py`; live baseline hu Recall@10 0.526, PrimaryHit@5 0.869,
  GroupCoverage@10 0.774; en 0.534 / 0.869 / 0.765.
- Router after cleanup: test 87.5 %, benchmark 90.9 %; wrong graph boxes 49 → 2 of 198.

## 13. Vectorizer V0 — curated named-passage list (waiting for review)

- `graph/named_passages.txt`: 339 named passages, 448 ranges, 1,011 names (Hungarian + English),
  one line each: `id | Hungarian names | English names | ranges`. Written by Claude from
  well-known names; not yet reviewed.
- `graph/build_named_passages.py` checks every range against the text (both ends exist in RK2011
  and BSB, order, duplicate ids and names) and against section boundaries in RK2011 / RUF / EFO /
  BSB. Result: 0 errors; 35 ranges start or end inside a section in every translation (mostly
  intended short quotations such as the Lord's Prayer or the Shema).
- Outputs: `graph/out/named_passages.json` (for the embedding step) and
  `graph/named_passages_review.md` (review sheet with the first and last verse of each range).
- Nothing embedded, nothing loaded, search unchanged. V1 starts only after the review.

## 14. Vectorizer V1 — title vectors embedded (index A only)

- `graph/embed_items.py` embedded 10,946 titles on Workers AI (bge-m3): 1,011 curated names
  (one vector per Hungarian and English name of the 339 named passages) and 9,935 section headings
  of RK2011 / RUF / EFO / BSB as "<book>: <title>" (50 generic or empty headings left out).
  Resumable cache `graph/out/title_cache.npz`; outputs `graph/out/title_items.json` and
  `graph/out/title_vectors.npy` (unit length, 1024).
- The curated list was embedded before Aron's review, at his request ("Embed now"); a later edit of
  `named_passages.txt` only re-embeds the changed names.
- Sample check (`--test`, 16 questions): the right named passage is first for all 14 name questions
  ("Jézus hegyi beszéde" → Matt 5–7, "amikor megállt a nap" → Josh 10 at 0.76, "az irgalmas
  szamaritánus" 0.78, "Miatyánk" 0.92); the two non-title questions ("Mit mond a Biblia a
  szorongásról?", "Ki volt Dávid apja?") peak at 0.59 and 0.63. Several test questions are the
  list's own wording (score 1.00), so this is a smoke test, not the 40-question gate of the plan.
- Not done: vectors are on disk only — not in Qdrant, not used by the search. People/places/events
  (B, C) are not embedded.

## 15. Vectorizer V3 — title channel in the local API (UNFINISHED, not measured)

- `scripts/local_api.py`: title index read from `graph/out/title_*.{json,npy}` (in memory, not
  Qdrant); `title_hits()`; a fourth RRF channel (TITLE_WEIGHT 0.5, TITLE_MIN 0.70) that raises every
  verse of a matching title's range; `/v2/search` returns `named_passages` (curated, cos >= 0.75)
  and `debug.title_hits`. Env switches: TITLE_WEIGHT=0 turns it off.
- Tried on a test copy (port 8790, now stopped), 10 questions: `named_passages` is right
  ("Jézus hegyi beszéde" -> A Hegyi beszéd, Máté 5:1–7:29; Miatyánk; armor of God), non-title
  questions get no title hit. BUT the ranking boost is too weak: Máté 5:1–2 is still 4th (was 9th),
  Miatyánk 2nd. Also seen: "tíz parancsolat" (two words) gets no title hit; "szeretet" shows
  "Isten szeretet" as a named passage (0.81) - the show threshold is too low for one-word queries;
  the second named passage for "hegyi beszéd" (0.76, Olivet discourse) is wrong.
- NOT done: stronger boost for a clear named-passage match, the 198-question benchmark with the
  channel on, the 40 named-passage test questions, the page card for `named_passages`.
- The running API on 8787 was NOT restarted: it still runs the code without the title channel.
  The next restart will switch the channel on (set TITLE_WEIGHT=0 to keep it off).

## 16. Vectorizer V3–V4 finished for titles (2026-11-16) — supersedes the "unfinished" notes in §15

- Title channel final settings in `scripts/local_api.py`: TITLE_MIN 0.70, TITLE_WEIGHT 0.25 (a title
  hit counts like a section hit), TITLE_SHOW 0.85, TITLE_STRONG 4.0. A *clear* named-passage match
  = curated name with cosine >= 0.85, or cosine >= 0.70 and every word of the name is in the query
  and the query has at most 2 more words; if a near-exact name exists, word-cover matches do not
  count. A clear match comes first, is returned in `named_passages`, and (ranges up to 30 verses)
  has its verses marked. Curated names are also embedded in lower case (bge-m3 is case-sensitive:
  "hegyi beszéd" vs "Hegyi beszéd" was only 0.81). Index: 11,964 vectors (2,029 names, 9,935 headings).
- `graph/eval_named_passages.py` + `graph/named_passage_tests.json` (50 questions, 40 hu + 10 en,
  written by Claude): first result 42 % -> 98 %, in first 3: 60 % -> 98 %, offered by name 92 %.
  Only miss: "hol van a Miatyánk a Bibliában?" (a name wrapped in a question gets no title hit).
- 198-question benchmark with the channel on (`results/benchmark_live.json`, old run kept as
  `benchmark_live_before_titles.json`): hu Recall@10 0.526 -> 0.532, PrimaryHit@5 0.869 -> 0.869,
  GroupCoverage@10 0.774 -> 0.784; en 0.534 -> 0.540, 0.869 -> 0.879, 0.765 -> 0.765.
  7 questions better, 0 worse. (First tries were worse: weight 0.5 flooded the top 10 with whole
  psalms; the word-cover rule misfired on long questions - both fixed before this run.)
- Web: `NamedPassages.svelte` shows "A Hegyi beszéd · nevezetes szakasz · Máté 5:1–7:29" above the
  results, linking to the reader. API on 8787 restarted with the channel on.
- Still open: Aron's review of the list; human-written named-passage questions; titles are read
  from files in memory (not in Qdrant, not in the Worker); people/places/events vectors (B, C).

## 17. Titles in Qdrant, exact search, full family lists (2026-11-16)

- Checks. Qdrant free cluster: 1 GB RAM / 4 GB disk; the collection used ~200 MB resident with
  108,289 points and ~237 MB with 120,253 - plenty of room. AuraDB Free + vector index: Neo4j's
  pages neither confirm nor deny it (still unverified; needs a test on a real Free instance).
- `graph/load_titles_qdrant.py`: 11,964 title points upserted into `bible_bge_m3_1024` with
  level = "title" (payload: kind, title_id, label, text, lang, translation, ranges). Re-runnable,
  removes stale title points. The local API now reads titles from Qdrant (exact scan), with the
  local files as fallback (`TITLE_SOURCE=files` forces them).
- FINDING: adding the title points changed the EXISTING text search, although it filters by level:
  with the title channel off, only 86 of 198 benchmark top-10 lists stayed identical. Cause: the
  text levels were searched through Qdrant's approximate index (int8-quantized HNSW), which was
  rebuilt. Worse: that approximate search agreed with an exact scan on only 25 of 198 top-10 lists.
  Fix: `QDRANT_MODE` (default "exact") - every level is now scanned exactly; ~270 ms, no slower.
- Final benchmark (`results/benchmark_live.json`; exact + titles): hu Recall@10 0.547,
  PrimaryHit@5 0.869, GroupCoverage@10 0.804; en 0.536 / 0.869 / 0.765. Original baseline
  (approximate, no titles): hu 0.526 / 0.869 / 0.774; en 0.534 / 0.869 / 0.765. Titles on vs off
  (both exact): 7 questions better, 0 worse. Named-passage test unchanged: 98 % first result.
  Kept for comparison: benchmark_live_before_titles, _titles (files), _notitles_after_load,
  benchmark_notitles_exact, benchmark_notitles_ef256.
- Family lists were silently cut (descendants: 4 generations / 120 people; ancestors: 120).
  `/v2/names` now returns everyone (Abraham: 760 descendants, 55 generations); the page shows the
  first 4 generations with "N nemzedékből az első 4 · mutasd mind: N személy".
- Not done: the Worker has neither the title channel nor exact mode; B/C vectors; list review.

## 18. Vectors for people, places, groups and events (indexes B, C) — 2026-11-16

- `graph/embed_entities.py`: two vectors per Entity node in the local Neo4j (all 4,760 nodes; the
  490 events are part of that number): `embedding` = names + one-line description + family +
  summary + start of the TIPNR article (events: title, people, place, RK2011 text of the first
  verses); `embedding_brief` = the one-line description alone (events: the title). Vector indexes
  `entity_embedding`, `entity_embedding_brief`. Embedded on Workers AI, cached in
  `graph/out/entity_cache.npz`. `load_neo4j.py` wipes the vectors: re-run this script after it.
- Measured with `graph/eval_entities.py` on `graph/entity_tests.json` (50 questions that describe
  someone/something without the name, 42 hu + 8 en, written by Claude):
    full text, Neo4j vector index (top 5, approximate)   first 54 %, first three 68 %
    full text, exact scan                                 74 % / 88 %
    one-line description alone, exact                     80 % / 82 %
    mean of the two cosines, exact (USED)                 84 % / 90 %   (plan gate: 80 % in first 3)
  Query used: both indexes pre-select 200 candidates, the mean cosine ranks them exactly -
  identical to the full scan on the test set, 47 ms instead of 440 ms.
- API: `/v2/names` returns `suggestions` (at most 2; mean cosine >= SUGGEST_MIN 0.62; not the
  names already found in the query). End to end: a suggestion appears for 31 of the 50 questions,
  the first is right for 30; on the 198 ordinary passage questions 6 get a stray suggestion.
  Fixed on the way: the query vector was lost when the router decision came from its cache.
- Web: `NameCard.svelte` shows "talán: Malchus — High priest's servant ..." above the results
  (not in text mode, not for references, not under a graph answer).
- Weak points: descriptions are English, and some Hungarian labels are wrong ("Júda" for Judas
  Iscariot) - the suggestion for "aki elárulta Jézust" reads "Júda · The apostle who betrayed
  Jesus". 19 of 50 described questions get no suggestion (below 0.62). The passage results for
  such questions are unchanged and often poor ("aki elárulta Jézust" -> Jelenések 1 first).
  Not on AuraDB, not in the Worker.

## 19. Hungarian names per person; Júda / Júdás (2026-11-16)

- `graph/hungarian_names.py` (no model): `entities.name_hu` is now derived per ENTITY from the
  words aligned to its Strong's number in its own verses (RK2011, then RUF / EFO / UF), reduced to
  the dictionary form. Before, the name was one gloss per Strong's number, so all six bearers of
  G2455 were "Júda". Result: 4,049 of 4,270 non-event entities have a Hungarian name (before
  2,776); 1,273 newly named, 237 changed (Júdás, Mátyás, Éva, Matuzsálem, Róma, Babilón, Fáraó ...).
  Details and the forms used are in table `entity_names_hu`. Run after `build_graph_tables.py`.
- `graph/fix_name_glosses.py` (no model): 58 Hungarian name glosses of the lexicon corrected in
  both local databases - inflected forms ("Gátba" -> "Gát", "Rómát" -> "Róma", "Sémet" -> "Sém")
  and numbers that stand for two names (G2455 "Júdás; Júda", H2585 "Énók; Hanók"). Old values in
  `lexicon_name_gloss_old`. D1 (cloud) not updated.
- Graph reloaded, entity vectors re-loaded (55 texts re-embedded), API restarted. Checked:
  "Júdás" -> the apostles named Júdás, "Júda" -> Judah, "aki elárulta Jézust" -> talán: Júdás.
  Measures unchanged: entity questions 84 % / 90 %, named passages 98 %.
- Known leftovers: 221 entities without a Hungarian name; a few doubtful single forms
  ("Cíc-hágón", "Szent" for Way of Holiness); names of aliases (Jacob's entity is "Izráel").
  Descriptions and event titles are still English (see PLAN_descriptions.md).

## 20. Descriptions, step D1: Easton's Bible Dictionary (2026-11-16) — plan in PLAN_descriptions.md

- `graph/import_descriptions.py` -> table `descriptions` in graph.sqlite. Easton (1897, public
  domain; already on disk in the Theographic download): 2,444 of 4,270 people/places/groups, and
  1,862 words that are not names (734 Greek, 1,128 Hebrew) through an exact match of the word's
  English gloss with an Easton title. Existing TIPNR texts are recorded with their source and the
  note that STEPBible says they were written with an AI model. Events: nothing.
- API: `descriptions` on `/v2/entities/{id}` and `/v2/words/{strong}` (read from graph.sqlite).
  Web: `Descriptions.svelte` in the person/place panel and the word panel, each text under its
  source label. Checked in the page (Áron: Easton + TIPNR; G4102: "Faith").
- Researched and written into the plan, not done: Wikipedia / Wikidata (Hungarian summaries; needs
  a contact line in the User-Agent - Aron's decision), full BDB, STEPBible lexicons, OpenBible
  place ids. openscriptures/strongs has no stated licence. No open Hungarian Bible dictionary found.

## 21. Descriptions, steps D2-D6: key words, Wikipedia, BDB, events (2026-11-16)

Aron approved the Wikimedia contact line (site address) and the GitHub downloads; translation (D7) waits.

Downloaded (each in its own folder under `graph/src/`): `openbible_geo/ancient.jsonl`, `modern.jsonl`
(OpenBible geocoding, CC BY 4.0); `bdb/BrownDriverBriggs.xml`, `LexicalIndex.xml` (Open Scriptures);
`stepbible_lex/TBESG.txt`, `TBESH.txt` (STEPBible, CC BY 4.0). From Wikimedia, cached in
`graph/src/wikimedia/`: the Wikidata people list, sitelinks, Hungarian and English page openings.

| Step | Script | Result |
|---|---|---|
| D2 | `graph/key_words.txt` + `import_descriptions.py` | 124 rows tying Easton articles to Strong's numbers by hand; 1,951 words with an Easton article |
| D3 | `graph/import_wikipedia.py` | 536 places with a Wikidata id; 512 English, 155 Hungarian summaries |
| D4 | same | 1,225 people with a Wikidata id; 535 English, 155 Hungarian summaries |
| D5 | `graph/import_lexicons.py` | 440 Hebrew words get the BDB outline (only where clearly fuller) |
| D6 | `graph/import_event_passages.py` | all 490 events: Hungarian section headings + opening verses (RÚF) |

Run order after `build_graph_tables.py`: `import_descriptions.py`, `import_wikipedia.py` (needs
`embed_entities.py` output and the gemini venv for numpy), `import_lexicons.py`, `import_event_passages.py`.
`descriptions` has a new column `url`; table `entity_wikidata(entity_id, wikidata, how)` is new.

Findings that changed the plan:
- The Open Scriptures BDB is the outline edition, and TBESG / TBESH are the texts we already had. There
  is no fuller open Hebrew or Greek theological dictionary in these sources.
- OpenBible's `linked_data` carries the Wikidata id under the source key `s7cc8b2` (655 ancient places).
- Matching people by name plus one relative was not safe (Simon father of Judas got Simon Thassi).
  Added a description check (bge-m3 cosine against the English summary, Workers AI) and a hand file
  `graph/wikidata_overrides.txt`. Details and counts: PLAN_descriptions.md section 4a.

Page: `Descriptions.svelte` shows Wikipedia (hu / en) with a link to the full article and the licence,
BDB, and the event passage text; the summary in the reader's language sits under the name in the
person panel. API: `descriptions[].url`. Checked in the page with Pál (Hungarian summary shown).

Not done: Hungarian for Easton / TIPNR / event titles (D7); cloud D1 and Worker (D8); 3,012 of 4,060 people
and places have no Wikipedia text (most are names from lists with no article anywhere).

## 22. Wikipedia hidden; Workers AI translation test (2026-11-16)

- Aron: the Wikipedia texts are "not biblical". They stay in `graph.sqlite` and the cache but the API
  no longer returns them (`DESCRIPTION_HIDE`, default `wikipedia_hu,wikipedia_en`). Wanted instead:
  biblical dictionaries / lexicons.
- Translation engine test (decision 3, "try Workers AI"): 18 texts (10 one-liners, 6 event titles, 2
  Easton passages) into Hungarian, read by Claude. Every model that answered made meaning errors:
  mistral-small-3.1 (eunuch -> "kamasz", Fasting -> "Búcsúzás", Prov -> "Préd."), gpt-oss-120b
  (eunuch -> "hermafrodit", "Kereszti erények"), llama-4-scout (Cyprus -> "Kiberia", "Jeûni"),
  gemma-4-26b without reasoning (eunuch -> "herceg"; with reasoning it timed out),
  gemma-sea-lion-27b (fewest errors, but appends the name to every line and leaves book
  abbreviations English). Not on the Free plan: deepseek-v4.1-flash, glm-5.3-flash, inkling-2-small.
  eurollm-9b: "model does not have config". Nothing was translated into the database.

## 23. Smith's, ISBE and Hitchcock's (step D9) - 2026-11-16

Aron: "Yes, add both" (Smith's Bible Dictionary and the ISBE), in place of Wikipedia.

| Source | File | Licence note |
|---|---|---|
| Smith's Bible Dictionary (1863), Hitchcock's Bible Names (1869) | `graph/src/bibledict_hf/*.jsonl` from the Hugging Face dataset JWBickel/BibleDictionaries | texts public domain; the dataset card states no licence |
| ISBE (1915, ed. Orr) | `graph/src/isbe_sword/` - CrossWire SWORD module ISBE 2.2, decoded by the script (zLD format) | module says "DistributionLicense=Public Domain" |

`graph/import_dictionaries.py` (run after `import_descriptions.py`; no model, no network):
- An article is cut into parts (Smith: "+" items; ISBE: paragraphs with references in a numbered
  article). A part goes to the item that bears the title's name AND has most of the part's verse
  references among its own verses; ties and parts without such a verse are left out (Smith 350,
  ISBE 1,483 parts). A title that only begins with the name needs two shared verses.
- Words: articles not given to a person or place, by English gloss = title, plus `key_words.txt`.
- Hitchcock: the meaning of a name, attached by name (the same for every bearer).

| | People / places / groups | Words |
|---|---|---|
| Smith | 2,977 | 1,256 |
| ISBE | 3,420 | 4,088 |
| Hitchcock | 3,123 | - |

Checked: a random 45 person / place matches and 28 word matches read - none wrong; Simon (8 bearers),
Judas (6), Bethlehem (2), Zechariah each got their own part. Found and fixed on the way: ISBE
"SIMON (2)" lacks the number "(7)", so the father of Judas got the Cyrene paragraph; "Christian"
(a group word) was treated as a name of Jesus. Long articles are cut at 12,000 characters with a note.
Page: labels for the three sources in `Descriptions.svelte`; checked with Pal (Hitchcock, Easton,
Smith, ISBE shown; no Wikipedia). Still English; the public site has none of this.

## 24. Translation test with large open models on UpCloud (2026-11-16)

Aron: test larger open models on UpCloud with the test data; approved the RTX PRO 6000 plan and a
colibri stage (github.com/JustVugg/colibri, Apache 2.0: runs very large mixture-of-experts models
with the experts streamed from disk).

Job: `translate-gpu/` (`run.sh` provisions, runs, downloads to `translate-gpu/output/`, destroys;
`prepare_test.py` builds 36 test texts with the Hungarian names to use; `translate_test.py` runs on
the server). Server: GPU-16xCPU-80GB-1xRTXPRO6000 (96 GB), fi-hel2, 600 GB disk, 95 minutes, then
destroyed (checked on the account: no job server remains). 2xL40S had no capacity in ten European zones.
Each text: pass 1 translate, pass 2 the same model reviews its own translation.

| Model | How | 36 texts x 2 passes | Verdict (read by Claude) |
|---|---|---|---|
| gpt-oss:120b | Ollama | 380 s | prompt text leaked into 5 answers; "nagypapája", "vízmosólyukból", "Filippibében", men -> "férfiak"; the review pass often made it worse ("Nimsi nagypapája", centurion -> "ezredes", eunuch -> "kivágott férfi") |
| command-a:111b | Ollama | 373 s | apostle -> "tanítvány" throughout, adds English "(Note: ...)" lines, "MISSIONÁRIUSI", "borpresnek", "Régi Szövetség"; licence non-commercial |
| mistral-large:123b | Ollama | 360 s | best of the three, still errors: "Ruth" for "drunk; satisfied", "borospatak", drops "Egyptian", adds the name in front, mangled first sentence of the Barnabas article, Mercy -> "kegyelem"; licence research-only |
| DeepSeek V4 Flash 284B | colibri, CUDA build | 5 short texts in 24 min, then stopped by hand | about 4.6 min per two-word text; "Ruth = Rút" for "drunk; satisfied" |

All three Ollama models swapped "Cleopas (or Alphaeus)". No model is fit to publish without a human
reading every text. The review pass does not reliably help.

Colibri: built with CUDA for the Blackwell card and served the model, but the server's disk is
network storage (`lsblk` ROTA=1, 25 MB/s measured under load) and colibri needs a fast local NVMe:
nearly all the time per token was expert reads from disk (`expert_disk_s`). Not usable on this
UpCloud plan.

CPU use (Aron asked for all cores): 16 cores; load average 1.4 during downloads, 3.8 during the
Ollama runs (the GPU does the work, 83-100 % busy while a model answered), 8.5 during colibri.
The three Ollama downloads ran at once (205 GB in 37 min) and starved the Hugging Face download
until they finished - next time start the Hugging Face download first or alone.

Graph name leftovers seen in the test set: Filippibe, Antiókhiába, Kúsan-Risátaimot, Kénáné are
still inflected in `entities.name_hu`.

## 25. Which API model for Hungarian translation: evidence and prices (2026-11-16)

Quality evidence found (no Hungarian human evaluation of current models exists that I could find):
- WMT26 General MT (human evaluation, 23 pairs, Hungarian not among them): average rank Gemini 3.1 Pro
  4.8 (best off-the-shelf LLM), GPT 5.5 8.6, DeepSeek V4 Pro 17.5, Command A+ 26.0, Google Translate
  26.9, Mistral Medium 3.5 29.3, GPT OSS 120B 32.1. Claude was not run by the organisers.
- Alconost scoreboard (May 2026, AQI with linguist review): English->Hungarian Gemini 81.9 (n=6) first;
  all languages: Gemini 77.7, Claude 75.6, GPT 73.1, Mistral 71.9, DeepSeek 71.5.
- Our own test (section 24): GPT OSS 120B, Command A, Mistral Large, DeepSeek V4 Flash all made meaning errors.
- None of the newest models (GPT-6.1, Gemini 4, Gemini 3.8 Flash, Claude 5.5, DeepSeek V4.1 Flash) has a
  published Hungarian translation evaluation.

Official prices read 2026-11-16, USD per 1M tokens input / output (batch in brackets):
Gemini 3.1 Pro Preview 2 / 12 (1 / 6); Gemini 4 Argon 2 / 10, doubles 2026-12-01; Gemini 3.8 Flash
0.75 / 3.75 (0.375 / 1.875), doubles 2027-01-01; gpt-6.1-sol 2 / 10 (1 / 5); gpt-6.1-terra 1 / 5
(0.5 / 2.5); gpt-6-luna 0.10 / 0.50; Claude Opus 5.5 4 / 20, Sonnet 5.5 2 / 10, Haiku 5.5 0.10 / 0.50
(batch 50 % off); DeepSeek flash (V4.1) 0.15 / 0.60 off-peak, 0.30 / 1.20 peak; DeepSeek V4 Pro
0.66 / 1.98 off-peak; Mistral Large 0.5 / 1.5 (batch 50 % off).
Estimated size of the whole job (14.5 M English characters, batched requests): about 4.5 M input and
6 M output tokens (Hungarian needs more tokens per word); a review pass roughly doubles it.

## 26. API models tested through OpenRouter (2026-11-16)

Aron added an OpenRouter key (`OPENROUTER_API_KEY` in `~/.upcloud.env`). `translate-api/test_openrouter.py`
runs the same 36 texts, prompts and two passes as section 24; `translate-api/prepare_sizes.py` adds 8
texts at the extremes (Aron: "test with smaller and larger text too"): four 1-3 word glosses, one short
title, three whole articles of 5,070 / 5,123 / 11,014 characters. Results: `translate-api/output/`.
Spent about $5 in all (reruns included); Gemini 3.1 Pro alone about $3.2 because its reasoning tokens
are billed as output.

| Model | 28 short texts | 8 passages | Very short | Whole articles | Cost, 36 texts x 2 passes |
|---|---|---|---|---|---|
| openai/gpt-6.1-sol | clean; keeps a wrong glossary form literally ("Kénáné") | complete, fluent | fine | all complete | $0.14 |
| google/gemini-3.8-flash | clean | complete, fluent | fine | all complete | $0.28 |
| google/gemini-3.1-pro-preview | clean; fixed "Kénáné" to "Kénán" | complete only with max_tokens 16000 | fine | 11,014-char article cut off (reasoning used the output limit) | $1.37 |
| anthropic/claude-sonnet-5.5 | small liberties: adds "Pál" to a title, label leaked once, review pass typo "elárulő" | complete; restructures headings | "irgalom" for "kindness" | all complete | $0.25 |
| deepseek/deepseek-v4.1-flash | "nagypapája", "élettartama", prompt leaked twice | leaves Ephratah untranslated | "kegyelem táblája" for mercy seat (wrong) | failed: empty or cut answers on all three | $0.13 |

The review pass changed little on the good models (mostly "udvari főember" -> "eunuch") and
introduced a typo once: one pass is enough. First run had 429 errors at 6 parallel requests; the script
now uses 3, retries longer and redoes only failed items.
Measured cost per 1,000 source characters, one pass, on the whole articles: GPT-6.1 Sol $0.0054,
Gemini 3.8 Flash $0.0049, Sonnet 5.5 $0.0091, Gemini 3.1 Pro $0.024+. For all 14.5 M characters:
about $80, $70, $130, $350+ (batch pricing would halve the first three).

## 27. Translating everything with GPT-6.1 Sol, OpenAI Batch API (started 2026-11-16 21:51)

Aron: "yes, gpt 6.1 ... make sure everything is translated from graph, the different english lexicons,
wording"; "do it off peak time, slow time is fine". `OPENAI_API_KEY` is in `~/.upcloud.env`.

1. Names first (`translate-api/fix_names.py`, $1.72 for two runs, answers cached in
   `translate-api/output/name_answers.json`): GPT-6.1 Sol gives the dictionary form of each Hungarian
   name from the attested forms; accepted only if it begins like an attested form. 210 names fixed
   (Filippibe -> Filippi, Antiókhiába -> Antiókhia, Kénáné -> Kénán, Kúsan-Risátaimot -> Kúsan-Risátaim);
   table `name_fixes`. `graph/sync_names_neo4j.py` pushed 217 changed names into Neo4j without a reload.
   Known wrong and not fixed: Lo-ruhamah = "Hóseás" (the rule-based name was already wrong).
2. Pipeline `translate-api/translate_all.py` (build / sample / advance / watch / status), state in
   `graph/out/translations.sqlite`. 54,458 distinct texts, 17,680,183 characters, 6,606 requests:
   isbe 7.56 M, tipnr articles 3.20 M, lexicon def_en 2.42 M, smith 1.73 M, easton 1.73 M, summaries
   0.62 M, briefs 0.16 M, bdb 0.13 M, headwords, name meanings, 2,852 missing glosses, 490 event titles.
   Wikipedia texts are not translated (hidden). Short texts are packed 25 per request (JSON), long
   ones cut into parts of <= 6,000 characters. Estimated batch cost about $48.
3. `sample` (4 requests, full price) translated and parsed correctly.
4. Batches: the account's queue limit is 1,350,000 enqueued tokens for gpt-6.1-sol, so about five
   batches of 400,000 characters wait at a time; the watcher (`caffeinate -i python3
   translate-api/translate_all.py watch`, log `translate-api/output/watch.log`) collects finished
   batches every 10 minutes, re-queues failed requests (a failed pack is split) and submits the next.
   If the Mac restarts, start the same command again - nothing is lost.
5. API: `hu_text()` looks a translation up by the SHA-1 of the English; `add_hungarian()` adds
   `brief_hu`, `summary_hu`, `text_hu`, `title_hu` and event `name_hu` to every response;
   `definition_hu` and missing `gloss_hu` on the word route. Page: Hungarian shown when present, label
   "gépi fordítás", link "eredeti angol szöveg" to see the original. Checked with Áron after the sample.

## 28. Translation finished and validated (2026-11-17)

Run ended 06:54: 54,458 of 54,458 texts, 45 batches done (3 failed on the queue limit, retried), 10.61 M tokens in,
8.23 M out, about $51.78. Validation (`translate-api/validate.py`, `validate2.py`; flags in `translate-api/review/`):
no empty, identical or foreign-script texts; Hebrew/Greek kept (one Hebrew word had been turned into Greek
letters, fixed); 15 prompt-leak and 157 length flags were false positives (read); 3 "repetitions" are in the
English source. Fixed in `translations.sqlite` (backup `translations.before-validation.sqlite`): 11 TIPNR texts
with mixed reference styles restored to the source form, 162 event titles lowercased at the start now capitalised.
Left alone: 12 TIPNR texts with mixed reference styles (the repair rule did not apply), "ördög" for "demon" in
one event title. Number-count and name-left checks are too noisy to use (Hungarian book prefixes add digits).
Human review sample: `translate-api/review/review.html` (660 pairs, built by `make_review.py`).

## 29. Weak machine word links hidden (2026-11-17)

Aron asked why Máté 28:9 links καί to "váratlanul" ("and" is not "suddenly"). The Hungarian word links are
machine-made (`verse_alignments`, source "m", confidence per link); the page showed every one, though the
word-panel statistics already used only links at 0.8 or more. Read 14-24 random RK2011 links per band:
below 0.7 about 45 % wrong, 0.7-0.8 about 15 %, 0.8-0.9 about 10 %, above almost none. The BSB's own tags
(source "bsb") are not machine links. Now `ALIGN_MIN_CONF` (default 0.8, env) in `scripts/local_api.py`:
`link_ok()` hides a machine link below it in the verse words (word stays in the text, not clickable) and in
the word panel's "how each translation renders it". Hidden in RK2011: 55,961 of 352,517 links (15.9 %).
Checked: Máté 28:9 "váratlanul" is no longer clickable and the panel for καί there lists KNB and BSB only.
The links are not deleted; set `ALIGN_MIN_CONF=0` to see them all again. The cloud Worker has no such rule yet.
Not fixed: the underlying alignment errors (e.g. καί / "De" / "és" in that verse stay unlinked).

## 30. Old and New Testament words linked through the Septuagint (2026-11-17)

Source: Abbott-Smith's Greek lexicon (public domain, already `lexicon.def_en` for G words) opens many
entries with "[in LXX for אֵל, גִּבּוֹר, ...]". `v2db/build_word_links.py` matches each Hebrew word to a
Hebrew lexicon entry (exact with vowel points = sure; consonants only, or several entries with the same
lemma = commonest, `uncertain`).

* 1,988 Greek entries with an LXX list, 1,919 linked; 3,002 Hebrew words, 122 unmatched.
* 2,862 Greek–Hebrew pairs (1,109 uncertain), 3,382 words with links (both directions).
* Mirror: table `word_links(id, links JSON)` in `v2db/out/bible_v2_d1_mirror.sqlite`; pairs in
  `v2db/out/word_links.csv`. Mirror backup before the change in the session scratchpad.
* Graph: `graph/sync_word_links_neo4j.py` → `(:Lemma)-[:LXX_FOR {uncertain}]->(:Lemma)`, 2,862 links.
* Rust API (bible-api, branch v2-port-impl, not committed): migration `0007_word_links.sql`,
  `/v2/words/{strong}` returns `equivalents` (one more statement in the D1 batch), load set
  `scripts/v2_remote_load_sql.py --set m15`. Loaded into the LOCAL D1 only; remote D1 not loaded.
  `cargo test` 113 passed.
* Web: word popup section "Ószövetségi / Újszövetségi megfelelők", each word opens its own study
  (URL changes, back works); `?` marks uncertain pairs. Book chart uses Hungarian abbreviations
  (`web/src/lib/bookAbbr.ts`).
* Python API not changed (deprecated).

## 31. Hybrid search: keyword (BM25) leg next to bge-m3 (2026-11-17)

Problem: "Vette a kenyeret" returned the anointing (Mt 26:7, "kenet") and the Kenites. bge-m3 (Workers
AI) puts the short phrase closer to "kenet" (0.458) than to Mt 26:26 (0.355); the Last Supper verses
were not in the top 1,000 vector matches, so no reranker could help. Workers AI's only reranker
(bge-reranker-base) was tested on Hungarian: right on the literal phrase, wrong on questions
(feeding of the 5,000 above the Last Supper; anointing-oil recipe above the anointing) — not used.

Fix (Rust API, branch v2-port-impl, not committed):
* `verse_fts`: contentless FTS5 over rk2011 + bsb verse text, accents removed, rowid = verse id
  (migration 0008, `v2db/build_verse_fts.py` for the mirror, load set `--set m16` = INSERT…SELECT from
  `verses`, one book a statement). Local D1: 62,188 rows. Remote D1 not loaded.
* `src/v2/search/keyword.rs`: two lists, one D1 batch, run while the query is embedded:
  exact phrase (weight PHRASE_WEIGHT 2.0) and content words as prefixes, 4–7 letters (kenyeret →
  kenyer*), stop words dropped (weight KEYWORD_WEIGHT 0.5). Both added to the RRF sum as
  weight/(60+rank). Request `fusion.keyword_weight` / `phrase_weight` override; debug shows the hits.
* `scripts/run_benchmark.py`: `--fusion`, `--questions`, parallel; `scripts/make_quote_set.py`: 60
  verbatim fragments (30 hu, 30 en, fixed seed) → `results/quote_set.json`. Results `results/hybrid/`.

| keyword / phrase | Questions Recall@10 | PrimaryHit@5 | MRR | GroupCov@10 | Quotes Hit@5 |
|---|---|---|---|---|---|
| 0 / 0 (before) | 0.542 | 0.869 | 0.741 | 0.785 | 0.283 |
| **0.5 / 2 (default)** | **0.587** | **0.904** | **0.782** | **0.859** | **0.983** |
| 0.25 / 2 | 0.568 | 0.889 | 0.774 | 0.836 | 0.983 |
| 0.5 / 0 | 0.587 | 0.904 | 0.782 | 0.859 | 0.367 |
| 0 / 2 | 0.542 | 0.869 | 0.741 | 0.785 | 0.983 |
| 1 / 3 | 0.554 | 0.894 | 0.781 | 0.862 | 1.000 |

The phrase list never fires on the 198 questions (no verse quotes them), so it is free there; the word
list helps the questions too. Caveat: the quote set's expected verses come from the same FTS phrase
match, so its numbers favour this method.

## 2026-11-18 — Family tree, typos, other wordings (Rust API `graph_names.rs`, web `GraphAnswerView.svelte`)

- Problem (from the phone): "Jézus őse, családfa" / "Jezus testverei" showed only the name card, and the vector search failed once with Workers AI 8007.
- Family words added: őse, családfa(ja), családja, nagyszülei, nagyapja/-anyja, nemzetsége, elődei, ősatyja, unokái, tesói, apukája/anyukája, neje, gyerekeit …
- Mistyped family words: `rel_word_typo` (one typo up to 8 letters, two from 9; "apja"-length words exact; not for relation/events: "történet" ≠ "történt").
- Mistyped names: when a word is no name form, no ordinary word and no family word, the closest of the 3,908 `ENTITY_PREFIX` names (same limits; short words only capitalised). The other language's name forms are looked up first, so "Paul", "Isaac" in Hungarian mode give Pál, Izsák (before: Saul, and nothing).
- Router: a relation answer is held back only if the router is sure (margin ≥ 0.1) of topic/word_study/events; it misread accent-less queries as topic (margin 0.004). The route then reports "relation".
- Ancestors return `of` (the children inside the tree) and readable Hungarian names for described people ("father of Elizabeth" was stored as "Erzsébet" → "Erzsébet apja"; "wife of Heli" → "Éli felesége"; Unnamed → "Jákób apja"), flagged `described`.
- Web: ancestors drawn as a family tree (parents under each person, father first; single lines stay on one level, indent capped at 6; repeats marked "lásd fent").
- `embed()` tries Workers AI up to 3 times.
- Checked: 178 router samples in both languages give no wrong typo match; 3 unit tests pass. Not committed, not deployed.

## 2026-11-18 (later) — Family questions by stem, accents and meaning; missing Hungarian names

The user asked to replace the hand-made family word variants with general methods (stemmer, accents restored before embedding, meaning-based relation) and to measure them.

**Test set** `router/relation_tests.json`, written apart from the examples:
- 12 listed, 15 inflected and 22 other wordings, plus 21 negatives (a name with a non-family question).
- Every Hungarian query is run again without accents.
- `router/measure_relations.py` measures the running Rust API:
  - the relation shown and how it was found (`answer.by`);
  - for accent-less queries, how much of the accented query's top-10 search the plain one shares.

**Changes in the Rust API**
- `REL_WORDS` now holds dictionary forms plus possessives, with accents (about 100 words, was 190 inflected forms).
- A query word is matched in this order: exact → Hungarian Snowball stem (`rust-stemmers`) → typo → meaning.
- **Meaning:**
  - `router/relation_examples.json` holds 66 example questions in 10 relations plus 30 "none".
  - Names are written as X, and the query's name is masked as X too.
  - Both texts are embedded in one Workers AI call (`embed_many`).
  - The relation needs a margin of ≥ 0.05 over "none". The threshold comes from leave-one-out on the examples (the worst "none" example scores +0.045), not from the test set.
  - Data is generated by `router/gen_relations.py` into `src/v2/data/relations.rs` and `relation_vecs.bin`.
- **Accents:**
  - New `src/v2/accents.rs`. Accent-less words are replaced from D1 `hu_forms` (migration 0009, `v2db/build_hu_forms.py`).
  - The table has 129,181 folded forms from the six Hungarian Bibles; 97,885 are "sure" (one spelling holds ≥ 60% of uses).
  - Forms the Bibles lack are rebuilt as stem + case ending, using vowel harmony and the lengthening of a final -a/-e ("oseirol" → "őseiről", "ferjenek" → "férjének").
  - Used before embedding in `/v2/names` (in the same D1 batch as the name forms) and in `/v2/search` (one D1 read).
  - The answer carries `restored`.
- **Typo names:** a word of the Hungarian texts is never a typo name ("Szeresd" was matched to Szered).
- **Switches for measuring:** `x=noaccent,nostem,notypo,nomeaning` (GET param on /v2/names, body field on /v2/search; part of the search cache key).

**Results** (accented / accent-less / English; the before run used the old code):

| | listed | inflected | other wordings | negatives (no false box) |
|---|---|---|---|---|
| before | 10/10 · 10/10 · 2/2 | 2/15 · 2/15 | 7/14 · 7/14 · 0/8 | 16/16 · 16/16 · 5/5 |
| after | 10/10 · 10/10 · 2/2 | 15/15 · 15/15 | 11/15 · 11/15 · 6/7 | 16/16 · 16/16 · 4/5 |

Step by step on the final code, all 56 Hungarian queries (accented / plain) and 14 English:

| steps | accented | accent-less | English |
|---|---|---|---|
| word list + typo | 34 | 34 | 7 |
| + stemmer | 48 | 38 | 8 |
| + accents | 48 | 48 | 8 |
| + meaning | 52 | 52 | 12 |

- **Search, accent-less query:** shares 29% of the accented query's top 10 before, 96% after (51 of 56 lists identical).
- **Latency:** local search median 402 → 404 ms. Online it costs one D1 read for `/v2/search`; nothing extra for `/v2/names`.

**Still wrong:**
- "Ki nemzette Izsákot?", "Ki szülte Sámuelt?", "Kitől származik Jézus?": no answer.
- "Kinek a fia volt Salamon?": answers Salamon's sons; it is an inverse question.
- "Jesus' family tree": answers father.
- "Jesus and marriage": shows a spouse box (one false box).

**Missing Hungarian names** (the phone showed "Tribe of Judah", "Jerusalem wives", "Garmites", "Unnamed#3"):
- 221 non-event entities had no `name_hu`. They are filled by `translate-api/fill_missing_names.py`; answers are kept in `graph.sqlite` table `name_fills`.
- By rule (37):
  - "Tribe of X" → founder's name + " törzse".
  - A group named like a place with a similar Hungarian name ("Egypt" → "Egyiptom"; "Ammon" → "Rabbá" was rejected).
  - "Unnamed" → "X apja" / "X fia" from the family links, else "névtelen".
- By GPT-6.1 Sol (184, $0.09): the model saw the English name, the brief and up to two RÚF/RK verses.
- Fixed by hand in `name_fills`: Allon → Allón, Garmites → garmiak.
- Synced to Neo4j (`graph/sync_names_neo4j.py`, 221 nodes).
- `v2db/gen_rust_graph.py` now leaves filled names out of `ENTITY_PREFIX`: they include ordinary words ("király", "völgy").
- **Web:** `EntityView` hides the verse section when `verse_count` is 0 (no more "0 versben" on groups).

**Not done:**
- Nothing committed or deployed.
- The online D1 needs migration 0009 and `scripts/v2_remote_load_sql.py --set m17` (259 statements, 4.3 MB). Until then, online queries are not restored; the code logs the missing table and goes on.
- Run order after a graph rebuild: `hungarian_names.py` → `fix_names.py` → `fill_missing_names.py` → `sync_names_neo4j.py`.

## 2026-11-18 13:05 — Family tree after the name fill; known gaps written down

- **The screen:** the phone showed "Jezus csaladfa" with "Jákób apja · Jákób apja", seven "névtelen · névtelen apja" rows, then "Mattán fia · névtelen apja" and "Mattán · Mattán fia apja".
- **Cause:** the tree code is unchanged. The afternoon name fill stored names for the 13 "Unnamed#N" nodes, and `name_described` only names people without `name_hu`.
- **Underneath:** a data gap. TIPNR puts 9 unnamed generations between Jacob and Matthan at Mt 1:15, where the verse has none.
- **Written up in `docs/family_questions.md`:** how family questions and the tree work, what changed, and all known gaps (graph data, tree display, question understanding, online).
- **No fix made yet.**
- **Correction:** the 9 unnamed men are not an error.
  - TIPNR infers them from Luke 3's count: Zerubbabel to Joseph is 19 generations in Luke, 10 in Matthew.
  - The user wants to see what the Bible does not name, so they are kept.
- **Tree:** a run of unnamed ancestors is now one row, "9 névtelen nemzedék · Jákób ősei", with "A Biblia nem nevezi meg őket – " plus the source's reason (`summary_hu`). The next person reads "Mattán · Jákób őse".
- **Rust ancestors query:** returns `summary` for "Unnamed" people.
- **Checked** at phone size, dark mode.

## 2026-11-18 13:21 — Family tree layout: flat father line, mothers on the row

**The screen:** the tree stepped in at every king from Jójákin to David.

**Cause:**
- The level rose whenever a person had both parents in the data; Kings and Chronicles name the kings' mothers.
- The mothers were printed only after the whole father line.

**Now:**
- One row per person, with their mother on the same row. The father's line has no indent.
- A mother with known parents has a folded "▸ ősei (n)" branch, one step in.
- A branch that reaches the main line stops with "lásd a fő ágon", so the main line keeps David.
- The subject is the first row ("Jézus · anyja: Mária ▸ ősei (45)").

**Checked** at phone size, dark mode: no horizontal scroll. `docs/family_questions.md` updated.

## 2026-11-18 — Tree ends at David / Héber; uncertain parents

**"Only till David":** the page was loaded between two edits. In that version Luke's branch claimed David first, so the main line stopped with "lásd fent". That was already fixed.

**Real limit:** the ancestors query stopped at 60 generations (Héber). Raised to 100.
- Jézus → Ádám is 74 generations, 171 people, 0.2–0.4 s.
- The first request after a rebuild took 6.5 s.

**Uncertain parents:**
- TIPNR marks some parents with "?". The flag is on CHILD_OF as `uncertain`; the ancestors query now returns `of_uncertain`.
- The tree shows "Naamá? (bizonytalan)" and follows a sure parent where one exists.
- **Cases in Jesus' tree:**
  - Naamá as Shem's mother: a tradition. It brought Cain's line into the tree, and earlier made Adam appear at generation 72 via Cain.
  - Sealtiél / Pedájá: Mt 1:12 against 1 Chr 3:17–19.

**Checked** at phone size, dark mode. Documented in `docs/family_questions.md`.
