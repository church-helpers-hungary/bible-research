# 9. Serving

The API is one Rust Worker on Cloudflare. Its code and documentation are in [bible-api](https://github.com/church-helpers-hungary/bible-api).

| Data | Lives in | Why |
|---|---|---|
| Verses, words, lexicon, keyword index | Cloudflare D1 (SQLite) | close to the Worker |
| Bible and sermon vectors | Qdrant Cloud | exact search with filters |
| People, places, events, cross-references | Neo4j | paths and relations |
| Query embedding | Workers AI | the same bge-m3 as the index |
| Headings, router examples, name prefixes | compiled into the Worker | no lookup needed |

## Fitting the free plans

- D1 allows 100,000 writes a day, so [`d1_load.py`](../../pipeline/scripts/d1_load.py) loads in resumable daily batches.
- A verse id is an integer (`translation × 10⁸ + book × 10⁶ + chapter × 1000 + verse`). The same data takes 273 MB instead of 507 MB, and a translation or chapter is one id range.
- The Worker gets 10 ms of CPU per request. Waiting for D1, Qdrant or Workers AI does not count.

## From Python to Rust

[`pipeline/scripts/local_api.py`](../../pipeline/scripts/local_api.py) was the prototype and is now deprecated. The Rust port was checked against it with golden files: the `pipeline/v2db/gen_*.py` scripts run the Python functions and save their output, and `cargo test` compares.
They also generate the Rust tables.

## Sermons

Up to three sermons are recommended, only when a passage has a cosine of at least 0.65 with the question. At that bar, 20 of 24 on-topic test questions keep a recommendation and no unrelated question gets one. How the corpus is cut and loaded: [pipeline/sermons-corpus/README.md](../../pipeline/sermons-corpus/README.md).
The sermon texts belong to their authors and are not in this repository.

Next: [features and journeys](../features-and-journeys.md)
