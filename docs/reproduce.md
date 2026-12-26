# Reproduce it

You can rebuild the open part of the data. The copyrighted translations are not included, so results on RK2011 cannot be repeated without your own licensed copy.

**Needs:** Python 3.11, [uv](https://docs.astral.sh/uv/), Docker, OpenTofu or Terraform, and accounts at UpCloud (GPU), Cloudflare (D1, Workers AI) and Qdrant. Keys go in `~/.upcloud.env` as `export NAME=value` lines; the scripts read them from there.
**The GPU scripts rent a server and cost money.** They destroy it when they end; check your account anyway.

## Order

| # | Step | Command |
|---|---|---|
| 1 | Download the texts | `python evaluation/experiments/data/download_and_preprocess.py` |
| 2 | Chunk | `python evaluation/experiments/data/build_chunks.py` |
| 3 | Embed on a GPU | `evaluation/experiments/infra/run.sh` |
| 4 | Evaluate | `python evaluation/experiments/src/eval_e7.py`, `python evaluation/cross-check/src/eval_e8.py`, … |
| 5 | Build the database | `python pipeline/v2db/build_local_db.py` |
| 6 | Align words on a GPU | `python pipeline/alignment-gpu/prepare_input.py`, `pipeline/alignment-gpu/run.sh`, `python pipeline/v2db/apply_alignments.py --patch` |
| 7 | Build the graph | `python pipeline/graph/build_graph_tables.py`, then the order in [step 7](method/07-knowledge-graph.md#building-it) |
| 8 | Load Neo4j | `docker compose -f pipeline/graph/docker-compose.yml up -d neo4j`, `python pipeline/graph/load_neo4j.py` |
| 9 | Load Qdrant | `python pipeline/scripts/qdrant_setup.py`, `python pipeline/scripts/qdrant_upload.py`, `python pipeline/graph/load_titles_qdrant.py` |
| 10 | Keyword index | `python pipeline/v2db/build_verse_fts.py` |
| 11 | Run the API | see [bible-api](https://github.com/church-helpers-hungary/bible-api/blob/main/docs/DEPLOYMENT.md) |
| 12 | Benchmark | `python pipeline/scripts/run_benchmark.py --api http://127.0.0.1:8790` |

The source files for the graph go in `pipeline/graph/src/`; the header of each `pipeline/graph/*.py` script names the files it reads.

This order was written from the scripts and work logs. The whole chain has not been run from an empty checkout.

## Apps

```bash
cd web && npm ci && npm run dev
```

The dev server forwards `/v2` to the live API. Set `API_TARGET` to use a local one.

```bash
cd apple && xcodegen generate && open BibleSearch.xcodeproj
```

The app needs iOS 26 or macOS 26 and talks to the live API (`APIBase` in `apple/project.yml`).

## Pipelines

| Workflow | Runs on | Result |
|---|---|---|
| [`checks.yml`](../.github/workflows/checks.yml) | every push and pull request | Python and shell syntax, Terraform validation, document links, protected-file guard |
| [`web.yml`](../.github/workflows/web.yml) | changes in `web/` | built site as an artifact |
| [`apple.yml`](../.github/workflows/apple.yml) | changes in `apple/` | iPhone simulator app and Mac app as artifacts |
| [`testflight.yml`](../.github/workflows/testflight.yml) | `v*` tags, or by hand | signed iPhone and iPad app on TestFlight ([setup](testflight.md)) |
| [bible-api `ci.yml`](https://github.com/church-helpers-hungary/bible-api/blob/main/.github/workflows/ci.yml) | every push and pull request there | Rust tests, lint, WebAssembly bundle |

The builds from `apple.yml` are unsigned. TestFlight needs the one-time [setup](testflight.md). A notarised Mac download is not set up.
