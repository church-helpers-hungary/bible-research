# Plan: vectors for named passages, people, places, events and topics

Status 2026-11-16: titles (index A) are live in the LOCAL search: V0 drafted (awaiting review), V1, V3, V4 done; gates passed (named passages 98 % in top 3 on 50 Claude-written questions; 198-question benchmark not worse - see WORKLOG §16). V2 done 2026-11-16: 11,964 title points are in Qdrant (level = "title"), searched exactly; all text levels now use exact search too (WORKLOG §17). AuraDB Free vector-index support is still unverified. B and C done locally 2026-11-16 (two vectors per graph item, suggestions in `/v2/names`; 84 % first / 90 % first-three on 50 Claude-written questions - WORKLOG §18). Not started: topics (D). All embedding runs on Cloudflare Workers AI
(bge-m3, the model the search already uses), never on this Mac.

## 1. Why: what the search cannot find today

Only the Bible text has vectors (verse, ±1 window, section — Qdrant `bible_bge_m3_1024`). Anything
people search **by its name** rather than by its words is weak:

**Example — "Jézus hegyi beszéde" (the Sermon on the Mount):**

| Level | Best hit | Why |
|---|---|---|
| section vectors | **Máté 5:1–2, rank 1** — the RK2011 heading "A Hegyi beszéd. Bevezetés" is part of the section text | correct |
| verse vectors | Mikeás 6:1, Ezékiel 6:3 "Izráel hegyei, halljátok … beszédét" | the words *hegy* + *beszéd*, not the meaning |
| fused result | Ezékiel 6 first, Máté 5:1–2 only **9th** | fusion weights verse 0.5 / window 0.25 / section 0.25 |

Three causes:
1. **No title channel.** The name of a passage lives only in headings, and a heading is a small part
   of a long section's text; the verse level, weighted highest, knows nothing about titles.
2. **The unit is wrong.** The Sermon on the Mount is Matthew 5–7, but our sections are the
   translation's small headings (RK2011: "Bevezetés" 5:1–2, "Kik a boldogok?" 5:3–12, …). There is no
   record that these belong to one named whole.
3. **No index for names of things:** people without their name ("aki elárulta Jézust"), events
   ("amikor megállt a nap"), topics ("szorongás").

## 2. What gets vectors

| Index | Items | Text embedded | Answers |
|---|---|---|---|
| **A. Named passages** | ~250 curated + all headings (RK2011 1,686 · RUF 2,653 · EFO 2,560 · BSB 3,086) | title (+ alternative names) only | "Jézus hegyi beszéde" → Máté 5–7; "a tékozló fiú" → Lk 15:11–32; "Miatyánk" → Mt 6:9–13 |
| **B. People, places, groups** | 4,760 | Hungarian + English name, short description, TIPNR article, tribe, parents/children names | "aki elárulta Jézust" → Júdás; "a vámszedő, aki fára mászott" → Zákeus |
| **C. Events** | 490 | title, people, place, year, RK2011 text of its first verses (≤ 600 chars) | "amikor megállt a nap" → Joshua at Gibeon; "vízen járás" |
| **D. Topics** (after import) | Nave's ~5,000 + OpenBible topics | topic name in Hungarian and English (+ subtopics) | "szorongás", "megbocsátás" → topic with its verses |

**Named passages (A) need a curated list**, because no open dataset gives Hungarian names with whole
ranges. About 250 entries, each `{id, names_hu[], names_en[], ranges[]}`:
Hegyi beszéd (Mt 5–7), Boldogmondások (Mt 5:3–12; Lk 6:20–23), Miatyánk (Mt 6:9–13; Lk 11:2–4),
Tízparancsolat (2Móz 20:1–17; 5Móz 5:6–21), Szeretethimnusz (1Kor 13), Tékozló fiú, Irgalmas
samaritánus, Nagy missziói parancs (Mt 28:18–20), Teremtés (1Móz 1–2), Bábel tornya, Jó pásztor
(Jn 10; Zsolt 23), Isten fegyverzete (Ef 6:10–20), Lélek gyümölcse (Gal 5:22–23), Pünkösd (ApCsel 2),
the parables, the miracles, the major psalms and prophecies …
Source of the list: written by Claude from the headings and well-known names, ranges checked
against the text; **reviewed by you** before use (a wrong range is worse than none).
Headings are added automatically: every heading is a small named passage with its own range.

## 3. How it is searched

- One extra Workers AI call is **not** needed: the query vector the search already makes is reused
  (shared by search, router and these indexes).
- **A** becomes a fourth channel of the existing fusion: title hits are fused with verse / window /
  section ranks (RRF). A title hit above a high similarity (to be measured, e.g. ≥ 0.75) is shown as the
  **first result, as a whole named passage** ("A Hegyi beszéd · Máté 5–7"), with its parts below.
- **B and C** are used when the router says *person/place* or *events* and the name index found no
  name; the matches appear in the name card ("Talán: Júdás Iskarióti — az áruló"), then the graph
  answers as today. For *topic* questions a very close event match (e.g. ≥ 0.8) is offered as one
  line ("Kapcsolódó esemény: …").
- **D** adds a topic line above the passages ("Téma: Megbocsátás · 64 vers"), opening the topic.

## 4. Where the vectors live

| Index | Store | Why |
|---|---|---|
| A (titles) | Qdrant, same collection with `level = "title"` (or a new collection `bible_titles`) | fused with the other levels in one place; payload carries ranges |
| B, C (graph items) | Neo4j vector index on `Entity.embedding` (checked: Community 5.26 supports it) | the hit is a graph node — family, events and verses are one hop away; works the same on AuraDB |
| D (topics) | Neo4j, on the `Topic` nodes | same reason |

Size: ~15,000 vectors × 1024 floats ≈ 60 MB; in AuraDB Free (1 GB) the node/relationship budget is
unchanged (vectors are properties).

## 5. Cost

| | Texts | Tokens (est.) | Workers AI Neurons |
|---|---|---|---|
| A: titles + curated | ~10,300 | ~0.15 M | ~160 |
| B: people, places | 4,760 | ~1.2 M | ~1,300 |
| C: events | 490 | ~0.2 M | ~220 |
| D: topics | ~6,000 | ~0.1 M | ~110 |

Total ≈ 1,800 Neurons, inside one day's free 10,000. Re-embedding after a change costs the same.

## 6. Measuring (before anything is switched on)

New benchmark rows (run with `scripts/run_benchmark.py`; the eval page has no batch runner any more),
written by you (or by Claude and reviewed by you):
- 40 **named-passage** questions ("Jézus hegyi beszéde", "a tékozló fiú", "Miatyánk", "Tízparancsolat")
  with the expected ranges;
- 40 **who/what without a name** ("aki elárulta Jézust", "az első vértanú", "amikor megállt a nap");
- 30 **topic** questions.

Gates:
- named passages: expected passage in the top 3 for ≥ 90 % (today: "hegyi beszéd" is 9th);
- people/events without a name: the right one among the first 3 card lines for ≥ 80 %;
- the existing 198 benchmark questions must not get worse. Live baseline 2026-11-15 (hu): Recall@10 0.526,
  PrimaryHit@5 0.869, GroupCoverage@10 0.774 (`results/benchmark_live.json`).

## 7. Steps

| # | Work | Done when | Effort |
|---|---|---|---|
| V0 | Curated named-passage list (Hungarian + English names, ranges); you review it. **Drafted 2026-11-15: 339 passages, 448 ranges, checked against the text — `graph/named_passages_review.md`; waiting for review** | list approved | 1 d + review |
| V1 | `graph/embed_items.py`: builds the texts for A–C, embeds on Workers AI (batched, resumable, cached), writes vectors | vectors for A–C on disk | 0.5 d — **A done 2026-11-15: 10,946 title vectors on disk; B–C not yet** |
| V2 | Load: A into Qdrant (`level="title"`), B–C into Neo4j with a vector index; the loaders rebuild them | counts checked | 0.5 d |
| V3 | API: shared query vector; title channel in the fusion; whole named passage as first result; B/C lookup in `/v2/names` | works on the local API | 1 d |
| V4 | Eval rows (§6), measurement, threshold choice; switch on only if the gates pass | report | 1 d |
| V5 | Topics: import Nave's / OpenBible topics, Hungarian titles (a Gemini batch, as for the glosses), embed, topic line in the page | topic line | 2 d |

About 4 working days for A–C, 2 more for topics.

## 8. Not verified yet (found in the validation pass)

- Whether **AuraDB Free** allows vector indexes (local Neo4j Community 5.26 does — checked).
- Qdrant Cloud free-cluster headroom: the collection holds 108,289 vectors today; ~10,300 more is
  about +10 %, not checked against the cluster's memory limit.
- Section vectors are stored as split parts (16,171 parts), so how much of each part's text is the
  heading is not known; the title channel does not depend on it.
- The token and Neuron figures in §5 are estimates.

## 9. Risks

- **Title noise:** 10,000 headings include generic ones ("Bevezetés", "Köszöntés"). Mitigation: a heading
  is embedded together with its book ("Máté: A Hegyi beszéd"), and generic titles (appearing in more than
  5 books) are left out.
- **English descriptions** for people and events: bge-m3 matches Hungarian queries to English text, but
  less well; the Hungarian name and a Hungarian verse are added to each text.
- **Curated ranges can be disputed** (where does the Sermon on the Mount end?): the list says where it comes
  from; the review in V0 is the safeguard.
