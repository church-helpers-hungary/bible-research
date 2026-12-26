# Plan: query router — deciding what kind of question a search is

Status: **first version built and measured** (2026-11-15). Replaces the earlier plan for a trained
WebAssembly model (`PLAN_wasm_query_router.md`, kept below as §8 for reference).

## 1. Idea: compare with example questions, using the vector we already have

Every vector search already embeds the query with bge-m3 on Workers AI. The router compares that
vector with example questions for each question type (`router/examples.json`) and picks the type
whose 3 closest examples are most similar on average. No training, no new model, no download, and
nothing runs on this Mac (the vectors come from Workers AI). This is the "semantic router" pattern.

What stays rules, because it must be exact: references, Strong's numbers, finding the names in the
query (the name index), and which person a name means (the graph).

Question types:

| Type | Example | What the page does |
|---|---|---|
| topic | "Mi a szeretet lényege?", "Hol idézi Pál …?" | passages only |
| name_lookup | "Ki volt Zákeus?", "Bétel" | name card + passages |
| relation | "Dávid fiai", "Ki volt Sámuel anyja?" | graph box + passages |
| pair | "Pál és Barnabás", "Lót és Ábrahám rokonsága" | graph box + passages |
| events | "Mi történt Kánában?" | graph box + passages |
| word_study | "Mit jelent a pisztisz?" | (not used yet; planned: open the word panel) |

Examples: 106 (topic 22, name_lookup 19, relation 20, pair 15, events 15, word_study 15), Hungarian and
English.

## 2. Measured (`router/evaluate.py`, results in `router/out/results.json`)

Test data: 72 test questions written separately from the examples (12 per type) **written by Claude,
not by real users**, plus the 198 benchmark questions (`eval_questions`), which are all passage
questions even though many name people ("Hol hivatkozik Pál Illésre …").

| | Test set (72) | Benchmark (198, all "topic") |
|---|---|---|
| Today's rules | 68.1 % | 44.4 % |
| Router, query as typed | **87.5 %** | **90.9 %** |
| Router, names replaced by "X" | 88.9 % | 68.2 % |

- Keeping the names in the text works better: "Pál" in a passage question pulls it towards topic.
- Falling back to the rules when the router is unsure did not help at any threshold.
- Router mistakes on the test set: 9 of 72, e.g. "Nazareth" → pair, "Dávid nagyapja" → pair (margin
  0.001), "Hol járt Mózes?" → name_lookup, "Mit tanít Jakab a cselekedetekről?" → name_lookup.

**The finding that matters most:** today's rules put a graph box (family / pair) on **49 of the 198**
benchmark passage questions — "Our Father in heaven" matches the relation word "father", "Messiás
Betlehemben" makes a pair of Messiah and Bethlehem. Showing the box only when the router agrees:

| Policy | Wrong box on benchmark | Right box on test (of 30 the rules find) | Box where none was wanted (test) |
|---|---|---|---|
| Rules only (until today) | 49 / 198 | 30 | 2 / 36 |
| **Rules and router agree (now live)** | **2 / 198** | **29** | **0 / 36** |

## 3. What is live now (local API)

`GET /v2/names` computes the graph answer with the rules, then asks the router; the box is returned
only when the router's type matches the answer's type. The response also has `route` (type, score,
margin, all scores) and `answer_held_back`. If Workers AI is unreachable the rules decide alone, as
before. Example vectors are cached in `router/out/embeddings.json`; a new example is embedded once on
start. Cost: one bge-m3 call per query that has a graph answer (≈ 0.2 s, a fraction of a Neuron).

### Mode switch in the page (added the same day)

Under the search box: "felismerve: családi kapcsolat" (what the router recognised; score and margin in
the detailed view) and a three-way switch **automatikus · szöveg · gráf**:

- *automatikus* — the router decides: graph box only when it agrees; no name card for passage
  questions ("Hol idézi Pál …").
- *szöveg* — passages only: no graph box, no name card.
- *gráf* — whatever the graph found, even when the router disagrees (`graph_answer` in `/v2/names`).

Switching does not search again (both answers are already loaded). The choice lasts for the session
(not stored). For a reference or Strong's number the switch is hidden and no graph extras are shown
("John 3:16": "John" is not looked up as a person). `/v2/names` now always runs the router and returns
`route`, `answer` (auto), `graph_answer` (rules, regardless) and `answer_held_back`.

### Validation notes (2026-11-15 evening)

- Four topic examples and one relation example were near-duplicates (cosine ≥ 0.85–0.88) of benchmark
  or test questions — I had looked at benchmark questions before writing the examples. They were
  replaced; the figures in this file are after the replacement (before: 91.4 % benchmark, 51 wrong boxes
  under the older name index).
- The test set is still written by the same author as the examples: treat 87.5 % as an upper estimate.
- Gates elsewhere that say "measured on the eval page" mean `scripts/run_benchmark.py`.

## 4. Next steps

1. **A human-written test set (the gate for everything else).** About 100 questions typed by you and a
   few church members, "how would you ask this?", labelled by type. The 72 test questions above were
   written by the same author as the examples, so the 87.5 % is likely optimistic.
2. **Use the search's own vector.** `/v2/search` and `/v2/names` each embed the query today; share one
   embedding (a small cache keyed by the query, or route inside `/v2/search`) to save the 0.2 s.
3. **Let the type drive the page:** topic → no name card under passage questions; name_lookup → open the
   person; word_study → open the word panel; relation without graph data ("tanítványai") → say so.
4. **More relation types** the router already recognises but the graph cannot answer: disciples /
   apostles (group membership), "nagyapja" (ancestors, generation 2), journeys.
5. **Port to the Rust Worker** (`bible-api/PLAN_v2_port.md`): 106 × 1024 floats (≈ 430 KB, or 110 KB
   as int8) compiled in or stored in KV; the comparison is ~110k multiply-adds, well under 1 ms CPU.
6. Re-run `router/evaluate.py` after every change to the examples; never add benchmark or test
   questions to the examples (that would only measure memory).

## 5. Risks

- Examples steer everything: a careless example moves many decisions. Changes go through the
  evaluation script.
- Hungarian phrasing variety: the human-written test set will show what the examples miss.
- The router decides the *type* only; which Jakab is meant remains the graph's job.

## 6. Files

`router/examples.json`, `router/test_queries.json`, `router/evaluate.py`, `router/out/embeddings.json`
(cache, 566 vectors), `router/out/results.json`; router code in `scripts/local_api.py`
(`route_query`, `answer_intent`, `/v2/names`).

## 7. If decisions are ever needed while typing (in the browser)

Only then is a model in the browser needed. Ready multilingual models (MiniLM, E5, NLI classifiers)
are on the order of 100 MB — too heavy for a phone. The trained-WebAssembly option (§8) would be the
way, reusing these examples and test sets.

## 8. Earlier option: trained WebAssembly classifier (not chosen)

A Rust crate with exact parsers, an FST name dictionary and a small learned classifier (hashed
character/word n-grams, logistic regression, ≈ 250 KB), compiled to WebAssembly for the browser and
linked into the Rust Worker; trained on UpCloud from ~9,000 generated questions; about 12–13 working
days. Not chosen because the example-comparison router needs no training, already reaches 87–91 %
on the first measurement, and runs where the embedding is already made.
