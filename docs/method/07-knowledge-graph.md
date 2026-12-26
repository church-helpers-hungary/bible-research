# 7. Knowledge graph and graph search

Vectors find passages that sound alike. They cannot tell which James is meant, or how Ruth is related to David. The graph can.

## The graph

```mermaid
flowchart LR
  V1((Verse)) -- "XREF {votes}" --> V2((Verse))
  V1 -- "MENTIONS {via}" --> P((Person))
  V1 -- MENTIONS --> L((Place))
  P -- CHILD_OF --> P2((Person))
  P -- PARTNER_OF / SIBLING_OF --> P3((Person))
  P -- MEMBER_OF --> G((Group))
  P -- TOOK_PART_IN --> E((Event))
  E -- HAPPENED_AT --> L
  P -- NAMED_BY --> W((Lemma))
  W -- LXX_FOR --> W2((Lemma))
  V1 -- IN_SECTION --> S((Section)) -- IN_BOOK --> B((Book))
```

| Nodes | | Relationships | |
|---|---|---|---|
| Verse | 31,185 | XREF, 3 votes or more | 215,306 |
| People, places, events, groups … | 4,760 | MENTIONS | 50,178 |
| Lemma (words that are names) | 3,442 | IN_SECTION | 31,185 |
| Section | 3,086 | family, tribe and event links | 7,972 |
| Book | 66 | NAMED_BY, IN_BOOK | 8,360 |
| **Total** | **42,539** | **Total** | **313,001** |

(First load, 15 November 2026. Later steps added 2,862 LXX_FOR links and small fixes.)

## Building it

1. [`build_graph_tables.py`](../../pipeline/graph/build_graph_tables.py) reads TIPNR, Theographic and OpenBible into SQLite. **TIPNR decides who is who**: it lists the verses of each individual, so verse + Strong's
   number gives the person. Anything that cannot be matched is reported and left out, not guessed.
2. Hungarian names are made per person, not per word ([`hungarian_names.py`](../../pipeline/graph/hungarian_names.py)), so Judas Iscariot is not called Júda. Then come `fix_names.py` and `fill_missing_names.py`
   in `pipeline/translate-api/`, then [`fix_compound_names.py`](../../pipeline/graph/fix_compound_names.py).
3. The `import_*.py` scripts add dictionary articles.
4. [`load_neo4j.py`](../../pipeline/graph/load_neo4j.py) wipes and reloads Neo4j in about 30 seconds. SQLite stays the master copy.
5. [`embed_entities.py`](../../pipeline/graph/embed_entities.py) adds the vectors. Run it after every reload.

Try the [sample queries](../../pipeline/graph/sample_queries.cypher) in Neo4j Browser.

## Answering a question from the graph

```mermaid
flowchart TD
  Q["Jezus testverei"] --> N[find names<br/>any inflected form, typo, other language]
  N --> A[restore accents<br/>Jézus testvérei]
  A --> R{which relation?}
  R --> R1[exact family word]
  R1 -- no --> R2[same Hungarian stem]
  R2 -- no --> R3[typo of a family word]
  R3 -- no --> R4[closest example by meaning]
  R1 & R2 & R3 & R4 --> C[Cypher query]
  C --> RT{does the router agree?}
  RT -- yes --> BOX[answer box]
  RT -- no --> HB[held back, passages only]
```

**The router** decides what kind of question it is: topic, name, relation, pair, events or word study. It compares the query's vector with 106 example questions and averages the three closest. It needs no
training and no extra model.

| | Rules only | Rules and router agree |
|---|---|---|
| Wrong graph box on 198 passage questions | 49 | **2** |
| Right box kept, of 30 | 30 | 29 |

Family questions: 52 of 56 Hungarian and 12 of 14 English test queries are understood, with 1 false box in 37 negatives ([`measure_relations.py`](../../pipeline/router/measure_relations.py)).

Queries always use parameters, so text typed by a user never becomes Cypher.

## Honest gaps

- Links outside the Bible (Josephus) are marked "nem bibliai". Links the source doubts are marked uncertain.
- TIPNR merges Jacob with the nation Israel, so his event list is wrong.
- "Kinek a fia volt Salamon?" is read the wrong way round and lists Solomon's sons.
- More in [family_questions.md](../family_questions.md#known-gaps).

Next: [hybrid search](08-hybrid-search.md)
