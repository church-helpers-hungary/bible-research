# Bible research

[![Checks](https://github.com/church-helpers-hungary/bible-research/actions/workflows/checks.yml/badge.svg)](https://github.com/church-helpers-hungary/bible-research/actions/workflows/checks.yml)
[![Web](https://github.com/church-helpers-hungary/bible-research/actions/workflows/web.yml/badge.svg)](https://github.com/church-helpers-hungary/bible-research/actions/workflows/web.yml)
[![Apple](https://github.com/church-helpers-hungary/bible-research/actions/workflows/apple.yml/badge.svg)](https://github.com/church-helpers-hungary/bible-research/actions/workflows/apple.yml)

How we built a Bible search for Hungarian and English readers that understands questions, knows who is related to whom, and leads from any word to the Greek or Hebrew behind it. This repository holds the experiments, the data pipeline, the web app and the iPhone and Mac app.

**Try it:** [web app](https://beta.nyiregyhazimetodista.hu) · [API](https://github.com/church-helpers-hungary/bible-api)

<img src="docs/images/1-question.png" width="230" alt="Searching for a topic"> <img src="docs/images/3-graph.png" width="230" alt="How Ruth is related to David"> <img src="docs/images/5-word.png" width="230" alt="Study of the word agape">

## How it works

```mermaid
flowchart LR
  T[Bible texts] --> C[chunks:<br/>verse, window, section] --> E[bge-m3 vectors] --> Q[(Qdrant)]
  T --> A[word alignment] --> D[(D1 / SQLite)]
  L[lexicons,<br/>dictionaries] --> H[Hungarian translation] --> D
  X[people, places, events,<br/>cross-references] --> N[(Neo4j)]
  Q & D & N --> API[Rust API] --> W[web] & I[iPhone / Mac] & M[AI clients, MCP]
```

| Step | Read |
|---|---|
| 1. Where the data comes from | [Data sources](docs/method/01-data-sources.md) |
| 2. Cutting the text | [Chunking](docs/method/02-chunking.md) |
| 3. Turning it into vectors | [Vectorizing](docs/method/03-vectorizing.md) |
| 4. Measuring what works | [Evaluation](docs/method/04-evaluation.md) |
| 5. Linking words to Greek and Hebrew | [Word mapping](docs/method/05-word-mapping.md) |
| 6. Making the lexicons Hungarian | [Lexicon and translation](docs/method/06-lexicon-and-translation.md) |
| 7. People, places and graph search | [Knowledge graph](docs/method/07-knowledge-graph.md) |
| 8. Meaning and keywords together | [Hybrid search](docs/method/08-hybrid-search.md) |
| 9. Running it on free plans | [Serving](docs/method/09-serving.md) |

Then: [features and user journeys](docs/features-and-journeys.md) · [reproduce it](docs/reproduce.md) · [all documents](docs/README.md)

## Main findings

- **Fuse three chunk sizes.** Broad questions with a hit in the first five went from 40 % to 88 %.
- **Add keywords, gently.** Recall@10 rose from 0.542 to 0.587, and exact quotes in the first five from 28 % to 98 %.
- **For similar verses in Greek or Hebrew, count words.** Strong's TF-IDF beat every embedding model.
- **Never strip Greek accents.** It halved one model's accuracy.
- **Relations need a graph.** Embeddings found at most 3 of 30 parallels that share no words.

These figures are provisional: a person has not yet signed off the question set. [Limits](docs/method/04-evaluation.md#read-these-numbers-with-care).

## Folders

| Folder | Content |
|---|---|
| `gemini/`, `claude/`, `src/` | evaluation code and results, named after the AI agent that did the work |
| `alignment-gpu/`, `sermons-gpu/`, `translate-gpu/`, `infra/` | GPU jobs and cloud resources |
| `v2db/`, `migrations/`, `scripts/` | database building, loaders, benchmark, the old Python API |
| `graph/`, `router/` | knowledge graph and question router |
| `glosses/`, `translate-api/` | Hungarian meanings and translations |
| `sermons-corpus/` | sermon pipeline, without the sermons |
| `web/`, `apple/` | the apps |

## What is not here

Copyrighted Bible translations, sermon texts, vectors and databases are left out. The test questions quote a few short phrases. See [data sources](docs/method/01-data-sources.md).

## Licence

Code: [MIT](LICENSE). Data keeps its source's licence, listed in [data sources](docs/method/01-data-sources.md); anything derived from Theographic is CC BY-SA 4.0. `web/src/lib/vendor/` has its own licence file.
