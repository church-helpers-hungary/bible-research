# Plan: graph phase (Neo4j + new Bible data sources)

> **Status 2026-11-15 (evening).** Steps 1–2 are done locally (Docker, not AuraDB); step 3–4 partly
> (related passages, people/places panel, name card, graph answers, router). Differences from this plan:
> TIPNR, not Theographic, is the main source for people and places; `Lemma` nodes hold name words only;
> the graph has 42,539 nodes / 313,001 relationships; rows for D1 would be about 418,000, not 500,000;
> "measured on the eval page" now means `scripts/run_benchmark.py` (live baseline hu Recall@10 0.526,
> PrimaryHit@5 0.869). Not started: topics, OT quotations, MACULA, D1 upload, AuraDB, Worker port, MCP.
> Current state: `WORKLOG_2026-11-15_graph_phase.md`, `VALIDATION_2026-11-15.md`.

Date: 2026-11-15. Input: the "Bible Vector + Graph Systems: Technical Comparison" doc
and web research done today. Items marked **(check)** were not confirmed and are
settled in step 0.

## 1. What the graph adds

Today the tool finds passages (vectors + keywords) and explains words (alignment +
lexicon). It cannot follow links. The graph adds four things:

| Capability | Example | Source |
|---|---|---|
| Related passages | Under Mk 12:30 show Deut 6:5, with the reason "cross-reference, 1,200 votes" | OpenBible cross-references |
| People, places, events | "Who is this Jakab?" — the right one of several, with family, places, all verses | Theographic, STEPBible TIPNR |
| Topics | Browse "szorongás → aggodalom", topic verses as an answer and as an evaluation set | Nave's, OpenBible topic votes |
| Paths | "How are Ruth and David related?", "Which events happened in Bethel?" | Theographic family and place links |

For search itself: a vector hit that is also linked by a cross-reference or a shared
topic is ranked higher, and its neighbours are offered as "see also". This is the
"vectors find candidates, curated links explain them" pattern from the comparison doc.

## 2. Hosting: Neo4j AuraDB Free, with a budget

| Option | Cost | Limit | Verdict |
|---|---|---|---|
| **Neo4j AuraDB Free** | $0 | 200,000 nodes, 400,000 relationships, 1 database, no SLA | **Start here** |
| Neo4j AuraDB Professional | $0.09 per GB per hour, 1 GB minimum (about $66 a month) | none that matter | Only if the free tier is outgrown |
| Neo4j Community in Docker on a small server | server price only (not priced today) | none | Fallback; same Cypher, same loader |
| FalkorDB Cloud free | $0 | limits not published | Not Neo4j; skip |
| Memgraph Cloud | trial only | — | Skip |
| Kuzu (embedded) | — | repository archived 2025-10-10 | Skip |

The comparison doc lists the free tier as 50K nodes / 175K relationships. Neo4j's
current limits page says 200K / 400K, so the graph fits if we budget relationships.

Free-tier rules to design around:

- A free database with no activity for 30 days is deleted. Neo4j's landing page also
  says it pauses after 3 days idle **(check)**. A daily scheduled query keeps it awake.
- No automatic backups. So the graph is never the only copy: every node and link is
  first a row in SQLite/D1, and Neo4j is rebuilt from those rows by one script.
- The HTTP Query API is included on Free, so the Cloudflare Worker can run Cypher with
  a plain HTTPS call. Exact endpoint path and auth **(check)**.
- Vector and full-text indexes on Free are not stated **(check)**. We do not need them:
  vectors stay in Qdrant, keywords in D1.

### Relationship budget (400,000 limit)

| Link | Full size | In Neo4j |
|---|---|---|
| Cross-references (verse → verse) | about 340,000 | top ~200,000 by votes |
| Verse mentions person/place/event | about 53,000 | all |
| Family, birthplace, event participation | about 15,000 (estimate) | all |
| Topic → verse | size unknown **(check)** | capped at ~80,000 |
| OT quotation in NT | a few hundred to ~2,000 | all |
| Verse → pericope | 31,000 | all |
| Verse → Strong's word | several hundred thousand | **none — stays in D1** (`strong_index` already answers it) |
| **Total** | | about 380,000 |

Nodes are no problem: verses 31,102 + lexicon 19,570 + people 3,067 + places 1,298 +
events 450 + topics + pericopes is well under 100,000.

The full, uncut link tables live in D1, so a query that needs the long tail
(all 340,000 cross-references) is still served from there.

## 3. Sources

| Source | What it gives | Size | Licence | Use |
|---|---|---|---|---|
| OpenBible cross-references | Ranked verse-to-verse links | ~340,000 | CC BY 4.0 | Phase 1 |
| Theographic | People, places, events, groups, family links, verse links; ships Cypher files | 3,067 people, 1,298 places, 450 events, 23 groups | CC BY-SA 4.0 (share-alike) | Phase 1 |
| STEPBible TIPNR | Every named person/place separated by individual, keyed to the extended Strong's numbers we already use | not stated | CC BY 4.0 | Phase 1 — the join key between our lexicon and Theographic |
| OpenBible geocoding | Coordinates, confidence, Wikidata/Pleiades links for every place | not stated | CC BY 4.0 (images vary) | Phase 2 (maps) |
| OpenBible topic votes | Topic → verse with votes, updated weekly | not stated | CC BY | Phase 2 |
| Nave's Topical Bible | Topic hierarchy with verses (also inside BradyStephenson/bible-data as CSV) | not stated | public domain text; CSV is CC BY 4.0 | Phase 2; also evaluation ground truth |
| BradyStephenson/bible-data | Persons, names and titles with Strong's, relationships, 613 commandments | not stated | CC BY 4.0 | Phase 2, to cross-check Theographic |
| OT quotations in NT | Direct quotation pairs | not stated | **(check)** — the known repo URL returned 404 | Phase 2 |
| MACULA Greek / Hebrew | Who "he" refers to, who does what to whom, semantic domains, word senses | every word | top level CC BY 4.0; the UBS word-sense parts have their own terms **(check)** | Phase 4 |
| ETCBC BHSA / parallels | Hebrew syntax, parallel passages | — | BHSA is non-commercial | Skip unless confirmed |

Two things we already hold help here: the Hungarian name forms for 1,494 proper names
(lexicon source `name`) become Hungarian labels on person and place nodes for free,
and `verse_map` already handles verse-number differences between translations.

Attribution: the site needs a sources page. Theographic's share-alike applies to data
derived from it, so derived tables are published under the same licence.

## 4. Graph model

Nodes: `Verse`, `Pericope`, `Book`, `Lemma` (Strong's entry), `Person`, `Place`,
`Event`, `Group`, `Topic`.

Links, each carrying `source` and, where it exists, a weight:

- `(Verse)-[:XREF {votes}]->(Verse)`
- `(Verse)-[:MENTIONS]->(Person|Place|Event|Group)`
- `(Person)-[:CHILD_OF|PARTNER_OF|SIBLING_OF]->(Person)`, `(Person)-[:BORN_IN|DIED_IN]->(Place)`
- `(Person)-[:TOOK_PART_IN]->(Event)-[:HAPPENED_AT]->(Place)`
- `(Person|Place)-[:NAMED_BY]->(Lemma)`
- `(Topic)-[:COVERS {votes}]->(Verse)`, `(Topic)-[:BROADER]->(Topic)`
- `(Verse)-[:QUOTES]->(Verse)`, `(Verse)-[:IN]->(Pericope)`

Verse nodes carry only the OSIS id and book/chapter/verse numbers. Text stays in D1.

## 5. Steps

**Step 0 — checks and decisions (half a day).** Read the licence files marked (check);
you create the Aura Free instance (account creation is yours) and put the URI and
password in the environment; confirm the Query API call from a Worker; count the topic
links.

**Step 1 — link tables in SQLite/D1.** New folder `graph/`. One import script per
source writes `entities`, `entity_names`, `entity_links`, `verse_entities`,
`cross_refs`, `topics`, `topic_verses` into the local databases. TIPNR joins people to
our Strong's numbers; Theographic ids are matched to TIPNR by name plus first verse,
and unmatched rows are reported, not guessed. D1 gets the tables through the existing
loader (about 500,000 rows: five days under the 100,000-writes-a-day limit, or one
day on the paid plan).

**Step 2 — Neo4j load.** `graph/load_neo4j.py` reads the SQLite tables, applies the
budget from section 2, creates constraints, loads in batches, and prints node and
relationship counts against the limits. Rebuild from scratch takes minutes.
A daily scheduled query keeps the instance alive.

**Step 3 — API.** New routes in `scripts/local_api.py`, then the Worker:
`/v2/verses/{osis}/related`, `/v2/entities/{id}`, `/v2/entities/search`,
`/v2/topics/{id}`, `/v2/path?from=&to=`. Search gains an optional graph boost.
It ships only if the existing benchmark does not get worse (today: Recall@10 0.521,
PrimaryHit@5 0.838, GroupCoverage@10 0.818) — measured on the eval page.

**Step 4 — web.** "Related passages" under a result, person/place names clickable
like words (same side panel: who, family, where, other verses), topic pages.

**Step 5 — MCP server.** Thin wrapper over the API: `search`, `get_passage`,
`word_study`, `get_cross_references`, `get_entity`, `find_connection`,
`entities_in_passage`, `get_topic`. Every answer names its source and licence.
Full plan and status: `bible-api` branch `m18-mcp`, `PLAN_mcp.md` (M18: `POST /v2/mcp` in the v2
Worker; `find_connection` folded into `lookup_names`, `get_topic` waits for topics).

**Step 6 — later.** MACULA referents and roles ("he" → Jesus; who acts on whom),
semantic domains for word-sense search, maps from the geocoding data, and a
hand-reviewed concept graph of our own.

## 6. Risks

- The free instance is deleted after 30 idle days: covered by the daily query and the
  rebuild script.
- Cross-references cut to ~200,000 in Neo4j: the tail is served from D1.
- Matching Theographic to TIPNR will leave some people unmatched; the count is
  reported after step 1.
- Hungarian labels exist for names only; event and topic titles are English until
  translated (a small Gemini batch, same route as the glosses).
- Limits and prices change; figures are from Neo4j's pages on 2026-11-15.

## Sources

- https://neo4j.com/docs/aura/quotas-and-limits/
- https://neo4j.com/pricing/
- https://neo4j.com/cloud/platform/aura-graph-database/faq/
- https://neo4j.com/docs/query-api/current/
- https://www.falkordb.com/plans/ · https://memgraph.com/pricing · https://github.com/kuzudb/kuzu
- https://github.com/robertrouse/theographic-bible-metadata
- https://www.openbible.info/labs/cross-references/ · https://www.openbible.info/topics/
- https://github.com/openbibleinfo/Bible-Geocoding-Data
- https://github.com/STEPBible/STEPBible-Data
- https://github.com/Clear-Bible/macula-greek · https://github.com/Clear-Bible/macula-hebrew
- https://github.com/BradyStephenson/bible-data
- https://github.com/ETCBC/bhsa · https://github.com/ETCBC/parallels
