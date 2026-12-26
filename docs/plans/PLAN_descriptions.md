# Plan: descriptions for every graph item and for Old / New Testament words

Date: 2026-11-16. Goal: every person, place, group, event and every Hebrew / Greek word shows a
description a reader can trust, with its source named, in Hungarian where an open source has it.
Facts about outside sources were read from their own pages today; anything not confirmed is marked.

## 1. What existed before today

| Thing | Description | Source | Problem |
|---|---|---|---|
| People, places, groups (4,270) | one line + summary + article for 4,237 | STEPBible TIPNR, CC BY 4.0 | English; STEPBible's README says these descriptions were "created by Claude 3 AI" - not a printed reference work |
| Events (490) | title only | Theographic | English, no description |
| Words (19,570 Strong's numbers) | short dictionary entry for all | Abbott-Smith (Greek), abridged BDB (Hebrew) | English; lexical, not theological; Hebrew entries are a few words |

## 2. Done today (step D1) - Easton's Bible Dictionary

Easton's Bible Dictionary (M. G. Easton, 1897, public domain) was already on disk inside the
Theographic download (6,519 entries, parsed by Theographic from the CCEL edition).
`graph/import_descriptions.py` -> table `descriptions` in `graph/out/graph.sqlite`
(target_kind, target_id, source, lang, title, text, note). No model, no network.

| Target | With an Easton entry | Of |
|---|---|---|
| People, places, groups | 2,444 | 4,270 |
| Greek words that are not names | 734 | - |
| Hebrew words that are not names | 1,128 | - |
| Events | 0 | 490 |

Words get the Easton article whose title equals the word's English gloss ("Faith" -> G4102 πίστις,
"Covenant" -> H1285 בְּרִית). 743 of the 2,470 non-name Easton entries are used this way.
The API returns `descriptions` on `/v2/entities/{id}` and `/v2/words/{strong}`; the side panels show
each text under its source ("Easton bibliai szótára (1897, angol)" / "Leírás (angol, gépi)").

Known limits: matching by English gloss is exact, so key words whose gloss is phrased differently
get nothing (G1343 δικαιοσύνη, H2617 חֶסֶד); and it attaches everyday articles too ("Food", "Wall").
Easton is English and 19th-century Protestant in outlook.

## 3. Sources for the next steps

| # | Source | Gives | Licence | How to get it | Status |
|---|---|---|---|---|---|
| A | Wikipedia summaries, Hungarian and English | A short, current, **Hungarian** description of well-known people and places | CC BY-SA 4.0 | REST API `https://hu.wikipedia.org/api/rest_v1/page/summary/<title>`, no key. Confirmed working: "Iskarióti Júdás" returns a Hungarian extract and the Wikidata id Q81018 | needs a decision, see section 5 |
| B | Wikidata | The link from an item to its Hungarian Wikipedia page; short descriptions | CC0 | `wbgetentities` API, no key (confirmed) | with A |
| C | OpenBible geocoding data | Wikidata / Wikipedia ids for places (`ancient.jsonl`, field `linked_data`) | CC BY 4.0 | GitHub file | not downloaded |
| D | Theographic `geo/bible-places.geojson` | Wikidata links for places (per its bibliography; field name not checked) | CC BY-SA 4.0 | GitHub file | not downloaded |
| E | Brown-Driver-Briggs, full | Full Hebrew dictionary entries (today's are abridged) | text public domain, files CC BY 4.0 (Open Scriptures) | `BrownDriverBriggs.xml` + `LexicalIndex.xml` on GitHub | not downloaded |
| F | STEPBible TBESH / TBESG / TFLSJ | Brief Hebrew and Greek definitions, full LSJ for Greek | CC BY 4.0 | tab-separated files on GitHub | not downloaded; column names not stated in the README |
| G | Strong's dictionaries (openscriptures/strongs) | Derivation and short definition per number | **licence not stated in the repository** | - | not used unless the licence is confirmed |

Not open, so not used: TDNT / NIDNTT (the standard theological word dictionaries) are in copyright.
No open Hungarian Bible dictionary was found today; Hungarian Wikipedia is the only open Hungarian
source identified.

## 4. Steps

| # | Work | State |
|---|---|---|
| D1 | Easton for people, places and words; sources labelled in the page | **done** |
| D2 | Key theological words by hand list (`graph/key_words.txt`, 124 rows: Easton article -> Strong's numbers) | **done**: 1,951 words have an Easton article (before 1,862); חֶסֶד, δικαιοσύνη, ᾅδης now covered. Peace, joy, soul, iniquity have no Easton article |
| D3 | Places -> Wikidata ids (OpenBible geocoding link) -> Wikipedia summaries | **done, hidden** (Aron 2026-11-16: Wikipedia is not a biblical source; `DESCRIPTION_HIDE` in the API): 536 places have a Wikidata id; 512 English and 155 Hungarian summaries |
| D4 | People -> Wikidata -> Wikipedia summaries | **done**: 1,225 people have a Wikidata id; 535 English and 155 Hungarian summaries. Matching rules and checks in section 4a |
| D5 | Fuller Hebrew entries | **done, smaller than planned**: the Open Scriptures BDB file is the outline edition, not the full printed articles. Added only where it says clearly more than what we had: 440 words. STEPBible TBESG / TBESH are the same Abbott-Smith and BDB-outline texts we already use - nothing new. Full LSJ (classical Greek) not downloaded |
| D6 | Events: Hungarian section headings + opening verses of the passage (RÚF) | **done**: 490 of 490 |
| D9 | Smith's Bible Dictionary (1863), ISBE (1915), Hitchcock's Bible Names (1869) - asked for by Aron instead of Wikipedia | **done** (`graph/import_dictionaries.py`): Smith for 2,977 people / places / groups and 1,256 words; ISBE for 3,420 and 4,088; Hitchcock name meanings for 3,123. An article part goes to the bearer of the name whose verses it cites - never by name alone |
| D7 | Hungarian for the English texts (Easton, TIPNR, event titles) | **blocked**: Workers AI free-plan models all made meaning errors on an 18-text sample (work log section 22); needs a paid plan or a Gemini / Claude key. Large open models on an UpCloud GPU (gpt-oss 120B, Command A 111B, Mistral Large 123B, DeepSeek V4 Flash through colibri) were tested on 2026-11-16 and also made meaning errors (work log section 24) |
| D8 | Descriptions into D1 (cloud) and the Worker; sources page on the site | not started |

## 4a. How people were matched to Wikidata (D4)

Wikidata list: 2,137 items (class "human biblical figure", or a human described in Easton or in the
Nicephorus Bible Encyclopedia), with labels, relatives and page titles (one SPARQL query, saved in
`graph/src/wikimedia/wikidata_bible_people.json`). A name must agree, plus one of:

| Evidence | People |
|---|---|
| two or more relatives agree | 577 |
| one relative agrees and the descriptions agree (cosine >= 0.68, clear lead over namesakes) | 111 |
| one relative agrees, the item has no English page to compare (no text is shown for these) | 388 |
| no relative known; descriptions agree (cosine >= 0.75, lead >= 0.05 over namesakes) | 144 |
| set by hand (`graph/wikidata_overrides.txt`) | 5 |

"Descriptions agree" = bge-m3 cosine of our entity text and the English Wikipedia summary (742 texts
embedded on Workers AI). Calibration: for pairs with 3+ agreeing relatives the cosine is >= 0.71 in
95 % of cases; for same-name pairs without any relative the median is 0.65.
Checked by eye, side by side with our description: every description-based match with cosine below
0.80, and every one below 0.84 where the Wikidata label differs from our name (about 100); the other
description-only matches were read as a list of names. Wrong ones found and fixed by rule or by
hand: Simon father of Judas / Simon Thassi, Pharaoh / Pharaoh's daughter, Heber / page about Jael,
Jude brother of Jesus / Jude the Apostle. The 577 matches by two or more relatives were sampled (about 40), not all read.
Of the 100 people with the most verses, 95 have a Wikipedia summary and 64 a Hungarian one.

## 5. Decisions (2026-11-16: 1 and 2 approved, 3 open)

1. **Wikipedia contact line.** Wikimedia requires every script to send a User-Agent with contact
   information (a URL or e-mail). Which may be sent - e.g. the site address
   beta.nyiregyhazimetodista.hu - or none (then no Wikipedia step)?
2. **Downloads.** Sources C, D, E, F are files on GitHub (a few MB to tens of MB). OK to download?
3. **Translation engine for D7.** No Gemini or Claude key is configured here; Workers AI text models
   are possible but untested for Hungarian and may exceed the free daily allowance.

## 6. Risks

- **Wrong person.** Many people share a name (six bearers of Ἰούδας). Wikipedia text is attached only
  through a Wikidata id confirmed by more than the name; unmatched people keep Easton / TIPNR.
- **Share-alike.** Wikipedia text and the Theographic compilation are CC BY-SA: text shown or
  re-published must carry attribution and the same licence. Every description row keeps its source.
- **Theology differs by tradition.** Easton (1897) and Wikipedia are not neutral in the same way; the
  page names the source beside each text instead of presenting one merged description.
