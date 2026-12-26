# Pipeline

Builds the data behind the search. Run order: [reproduce it](../docs/reproduce.md).

| Folder | Builds | Explained in |
|---|---|---|
| `v2db/` | the verse and word database, and the tables compiled into the Rust API | [serving](../docs/method/09-serving.md) |
| `alignment-gpu/` | links from Hungarian and KJV words to Greek and Hebrew | [word mapping](../docs/method/05-word-mapping.md) |
| [`glosses/`](glosses/) | short Hungarian word meanings | [lexicon](../docs/method/06-lexicon-and-translation.md) |
| `translate-api/` | the Hungarian translation of the dictionaries | [lexicon](../docs/method/06-lexicon-and-translation.md) |
| `translate-gpu/` | the test of open translation models, not used in the end | [lexicon](../docs/method/06-lexicon-and-translation.md) |
| [`graph/`](graph/) | people, places, events and cross-references in Neo4j | [knowledge graph](../docs/method/07-knowledge-graph.md) |
| `router/` | the examples that decide what kind of question was asked | [knowledge graph](../docs/method/07-knowledge-graph.md) |
| [`sermons-corpus/`](sermons-corpus/), `sermons-gpu/` | sermon passages and their vectors | [serving](../docs/method/09-serving.md) |
| `scripts/` | loaders for D1 and Qdrant, the benchmark, and the old Python API the generators still use | [serving](../docs/method/09-serving.md) |

The folders expect to sit next to each other. The Berean interlinear tables go in `pipeline/data/align_in/`.
