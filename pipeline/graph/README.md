# Graph phase — work log

Plan: [../PLAN_graph_phase.md](../../docs/plans/PLAN_graph_phase.md)

## Step 1 — link tables built locally (2026-11-15)

Rebuild: `python3 pipeline/graph/build_graph_tables.py` → `pipeline/graph/out/graph.sqlite` (42 MB, about 20 s).
Nothing is in D1 or Neo4j yet, and the API does not read these tables yet.

### Downloaded into `pipeline/graph/src/`

| Source | File | Licence |
|---|---|---|
| OpenBible cross-references (dated 2026-11-09) | `openbible_xrefs/cross_references.txt` | CC BY 4.0 |
| STEPBible TIPNR proper names | `tipnr/TIPNR.txt` | CC BY 4.0; STEPBible asks that the file itself is not re-posted, so only derived tables are published |
| Theographic JSON (people, places, events, verses …) | `theographic/*.json` | CC BY-SA 4.0 (licence file read) |

### What changed against the plan

- **TIPNR is the main source for people and places, not Theographic.** It already holds each
  individual, family links, tribe, coordinates, a short description and every verse per name
  form, and it is CC BY (no share-alike). Theographic now supplies only the events.
- Our lexicon and tokens use plain Strong's numbers (`G2385`), not the individualised ones
  (`G2385G`). The individual is therefore decided by TIPNR's verse list: verse + plain number
  → person. The individualised number is kept in `entity_names.strong_full`.

### Tables and counts

| Table | Rows | Content |
|---|---|---|
| `cross_refs` | 344,799 | verse → verse (or verse range) with votes; every verse is one of ours |
| `entities` | 4,760 | 3,054 people, 1,006 places, 120 groups, 490 events, 36 beings, 54 other |
| `entity_names` | 9,453 | name forms with Strong's number and Hebrew/Greek form |
| `entity_links` | 7,972 | child_of 1,908 · sibling_of 2,640 · partner_of 144 · member_of 1,494 · descendant_of 28 · founded_by 45 · took_part_in 953 · happened_at 522 · part_of 238 |
| `verse_entities` | 50,963 | entity named in verse |
| `graph_report` | — | all counts below, stored with the data |

Checks:

- Name references: 34,955 land on a verse of ours; in 34,595 of them (99.0%) the verse really
  contains that Strong's number. 360 do not (left in, not investigated). 24 are Septuagint-only
  and 2 are not verses of ours (left out).
- Hungarian names (from the lexicon's RK2011 name forms): 2,247 of 3,054 people, 495 of 1,006
  places. Events and groups have English titles only.
- Coordinates: 962 of 1,006 places.
- Theographic → TIPNR matching (same name and at least one shared verse): people 2,716 matched,
  24 ambiguous, 327 none; places 1,175 matched, 5 ambiguous, 116 none. Because of that,
  38 event participants and 3 event locations were dropped. Nothing was guessed.
- Spot checks: four separate people called James/Jakab; Ruth 4:17 → Dávid, Isai, Naomi, Óbéd;
  path Ruth > Obed > Jesse > David; David has 9 partners and 21 children; Mark 12:30 → Deut 6:5
  (75 votes); two different Bethels with different coordinates.

### Relationship budget for Neo4j (limit 400,000)

Cross-references by votes: ≥3 → 215,306 · ≥5 → 118,057 · ≥10 → 45,492. With the cut at
votes ≥ 3: 215,306 + 50,963 + 7,972 + 31,000 (verse → pericope) ≈ 305,000, which leaves
about 95,000 for topics.

## Step 2 — Neo4j running locally in Docker (2026-11-15)

Docker runtime: Colima + docker CLI (installed with Homebrew; VM 2 CPU / 4 GB / 20 GB).
Container `bible-neo4j`, image `neo4j:5-community` (5.26), ports bound to 127.0.0.1 only,
data in the Docker volume `bible_neo4j_data`, heap 1 GB, page cache 512 MB, APOC plugin.
The password is in `pipeline/graph/.env` (mode 600, generated); keep that file out of any upload.

After a reboot Colima does not start by itself:

    colima start            # the container restarts with it (restart policy unless-stopped)

Browser UI: http://localhost:7474 (user neo4j, password from pipeline/graph/.env).

Load: `python3 pipeline/graph/load_neo4j.py` wipes and reloads everything in about 30 s, then prints
counts against the AuraDB Free limits. It uses only the HTTP Query API
(`POST /db/neo4j/query/v2`), so the same script will load AuraDB later by changing
`NEO4J_URL` / `NEO4J_PASSWORD`. `--min-votes N` changes the cross-reference cut,
`--check` only prints counts.

| Nodes | | Relationships | |
|---|---|---|---|
| Verse | 31,185 | XREF (votes ≥ 3) | 215,306 |
| Entity (Person 3,054 · Place 1,006 · Event 490 · Group 120 · Other 54 · Being 36) | 4,760 | MENTIONS | 50,178 |
| Lemma (name words only) | 3,442 | IN_SECTION | 31,185 |
| Section (BSB headings, with the RK2011 title where one starts at the same verse) | 3,086 | NAMED_BY | 5,274 |
| Book | 66 | IN_BOOK | 3,086 |
| | | family, tribe, event links | 7,972 |
| **Total** | **42,539** (21% of Free) | **Total** | **313,001** (78% of Free) |

Fixes made after the first queries:

- TIPNR lists the word "Jew" (Ἰουδαῖος and its Hebrew forms) among Judah's name forms, so every
  "the Jews" verse counted as naming Judah (Paul seemed to appear with Judah in 27 verses).
  Those 2,057 references are now `MENTIONS {via:'group'}`; names are `via:'name'`, event verses
  `via:'event'`. Person queries should filter on `via:'name'`.
- TIPNR inserts unnamed generations it infers from the genealogies (9 between Matthan and Jacob
  in Mt 1:15, counted from Luke 3). They are kept and marked `inferred: true` (13 people).
- A family path needs a long search: Ruth → Jesus is 44 steps, so `*..60`.

Query times on this Mac: 100–700 ms for the sample queries in `pipeline/graph/sample_queries.cypher`
(related passages, who is named in a verse, family path, people named together, cross-references
sharing a person, a person's events and places).

Not checked: 13 `NAMED_BY` links have no lexicon entry; the local container has no backup
(it does not need one — the load script rebuilds it from SQLite).

### Not done

- Topics (Nave's, OpenBible topic votes), OT quotations in the NT, MACULA.
- Loading the tables into D1; AuraDB; API routes; web.
- The 360 references whose word was not found in the verse, and the 351 unmatched or ambiguous
  Theographic people, have not been looked at one by one.

## Step 3/4 (first slice) — names and related passages in the API and the web (2026-11-15)

API (`pipeline/scripts/local_api.py`, Neo4j through the HTTP Query API, settings from `pipeline/graph/.env`):

- Every word that names a person, place, group or event now carries `entity` (the graph id) in
  `/v2/search` passages, `/v2/verses/{osis}/context`, `/v2/verses/{osis}/words` and `/v2/read/...`.
  The name table (30,639 verse + Strong's pairs, `MENTIONS {via:'name'}` only) is read from Neo4j
  once; while Neo4j is down names are simply not marked (retried once a minute).
- `GET /v2/related?osis=A,B&exclude=…&translation=&limit=5` — cross-references of the given verses,
  votes summed per target, verses already on screen left out, each with its verses (words
  clickable) and the translation's own section heading.
- `GET /v2/entities/{url-encoded id}?translation=&osis=` — the entity with parents, spouses,
  siblings, children, tribe, founders, events (with places and years), events at a place,
  participants, group members, its original-language names, verse count and 12 verses (the
  clicked verse first).
- Both answer 503 when Neo4j is unreachable; search and reading are unaffected.
- Speed: 20–30 ms per call once warm (the first call after a restart is 0.7–1.2 s).

Web:

- Names have the same faint dotted underline as words, in teal. A click opens the person or
  place in the word panel (`EntityView.svelte`): kind, Hungarian and English name, original
  names (click → word study), short description (English), family / tribe / events, map link
  for places, verses. Every name in the panel opens that entity. Clicking the same name again
  closes the panel. Works in search results, related passages and the chapter reader.
- Under each search result: `Kapcsolódó: Róma 13:9 · Máté 7:12 · …` (top 5 cross-references of the
  verses the search found; for a looked-up reference, of all its verses). A click opens the text
  under the line, with a link to the chapter. Votes show only in the detailed view.

Checked in the browser (phone and desktop width): Ruth 4:13–17 → Dávid → family, events, 964
verses → Isai; "Mi a legnagyobb parancsolat?" → Mt 22:34–40 related Róma 13:9, Máté 7:12, Márk
12:28–33, Máté 5:19–20, 1János 4:19–21; no console errors.

Known limits:

- Descriptions and event titles are English (TIPNR/Theographic); marked "(angol)".
- Some Hungarian name forms in the lexicon are inflected (e.g. "Simeának") — they come from the
  RK2011 alignment glosses.
- TIPNR's own decisions show as they are, e.g. Nahash as Jesse's wife and David's parent
  (2 Sam 17:25).
- A name the word alignment did not tag (e.g. "Isait" in Ruth 4:22) is not clickable.
- The eval page's `VerseCard` does not mark names yet.
- The cloud API (api.nyiregyhazimetodista.hu) has neither route; with it the related line simply
  does not appear.

To try it: the API must be the new code (restart `pipeline/scripts/local_api.py`), and the web dev server
must point at it: `API_TARGET=http://127.0.0.1:8787 npm run dev` (launch config `web-local-api`
uses a test copy on port 8790).

## Name search card (2026-11-15)

- `GET /v2/names?q=&translation=` — the names in a query and whom/what each can mean, commonest
  first. The index is every form a name takes in that translation's text, counted per entity from
  the word alignment ("Dávid", "Dávidnak", "Pállal", "Bételben"), compared accent-free, so "David"
  finds Dávid. A form that is more often an ordinary word counts only with a capital letter (or
  when it is still mostly a name). Fallback: a capitalised word that starts with a Hungarian
  entity name of at least 4 letters. Stray one-off links (an alignment slip) are dropped.
  The divine name (ÚR / LORD) is never offered. 10 ms per call; the RK2011 index is built at API
  start (3.4 s), the BSB one on first use (1.9 s).
- Web: `NameCard.svelte` above the results, requested next to the search (a graph outage only
  hides it). One meaning → one line (name, short description, verse count); several → "Jakab ·
  4 személy ezen a néven" and one line each. A click opens the person/place in the side panel.
- Checked: "Jakab és Bétel" (4 Jakabs + Bétel), "Pál és Barnabás", "Mi történt Bételben?",
  "Pállal", "David", "James and John" (English); questions without names give no card. Browser:
  card, click → the right Jakab (father of Judas, Luke 6:16), no console errors.
- Limits: two-word names ("Keresztelő János") are matched on the single word; "Izráel" offers
  only the patriarch, because the source files the nation under him; the card does not yet
  filter the results to the chosen person's verses.

## Combined and relation questions (2026-11-15)

`/v2/names` now also returns `answer` when the query asks something the graph answers exactly
(function `graph_answer` in `pipeline/scripts/local_api.py`; relation words are listed form by form, accent-free,
Hungarian and English, so "fiatal" is not "fia"):

| Query | Answer |
|---|---|
| "Dávid fiai", "sons of Jacob" | the sons (20 / the 12 tribes' fathers); also lányai, gyermekei |
| "Ki volt Salamon anyja?", apja, szülei | Betsabé |
| "Dávid feleségei", férje, házastársa | 9 wives |
| "Mózes testvérei" | Áron, Mirjám |
| "Jézus ősei", "Ábrahám leszármazottai" | by generation (ancestors up to 60 generations, descendants 4), capped at 120 |
| "Mi történt Bételben?", "Péter eseményei" | events with year and place |
| "Pál és Barnabás", "Jesus and Peter" | verses naming both (17 / 41), and the family chain when both are people |
| "Ruth és Dávid kapcsolata" | Ruth → Óbéd (fia) → Isai (fia) → Dávid (fia) |

- For a name several people share, the meaning is chosen by the data: in a pair, the two meanings
  named together most often ("Jakab és János" → the sons of Zebedee, 19 verses, brothers); in a
  relation, the commonest meaning that has such relatives.
- Without a relation word, two people get their shared verses plus the family chain only if it is
  under 30 steps (a 40-step link between unrelated people is noise); "kapcsolata" always asks for it.
- Speed: 0.03–0.3 s. Neo4j compiles each query shape on first use (1–7 s), so the API runs every
  shape once at start; startup now takes about 7 s.
- Web: `GraphAnswerView.svelte`, a light box above the results; names open the side panel,
  references open the chapter. Under an answer only the ambiguous names are listed.
- Checked in the browser: "Dávid fiai", "Ruth és Dávid kapcsolata", "Pál és Barnabás" (17 verses),
  "Jézus ősei"; no console errors.
- Limits: only the first two names make a pair; the relation is attached to the first name;
  "Mi történt Bételben?" finds 1 event because Theographic links few events to Bethel; event
  titles are English; the ancestor list follows both Matthew's and Luke's lines and includes
  TIPNR's unnamed and inferred links (shown as "névtelen").

## Validation pass (2026-11-15, evening) — see `VALIDATION_2026-11-15.md`

- Counts above corrected to the current build (after the "group mention" change the Theographic
  matching uses name mentions only: people 2,716 matched / 351 not).
- **Name marking rule** (`is_name_word` in `pipeline/scripts/local_api.py`): before, 41 % of English and
  about 10 % of Hungarian "name" links were not names (BSB tags whole phrases: "of Gibeon"; some wrong
  Hungarian links). Now: English = capitalised and not a function word; other languages = starts like
  the entity's name, or capitalised with alignment confidence ≥ 0.8. The same rule feeds the name index.
- `pipeline/scripts/run_benchmark.py` — the 198 questions through the live API (the eval page no longer has a
  batch runner).
