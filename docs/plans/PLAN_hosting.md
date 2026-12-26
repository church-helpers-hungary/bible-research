# Plan: long-term hosting for the graph and vector search (cheap)

Date: 2026-11-17. The measurements below were run today on the local Docker Neo4j (`bible-neo4j`)
and the Qdrant Cloud free cluster. All query vectors came from the cache, so no model ran on this Mac.
Benchmark script: `bench_neo4j_vec.py` (in the session scratchpad; it can be copied into `graph/` if wanted).

## 1. How the graph's vector search performs today

The test set is the 50 "described, not named" questions in `graph/entity_tests.json`, plus the 198 benchmark
questions for latency. There are 4,760 entities with two 1024-dimension vectors each.

| Method | First hit right | Right answer in first 3 | p50 | p95 |
|---|---|---|---|---|
| **API query** (two HNSW indexes at k=200, then exact re-rank) | **84 %** | **90 %** | **46 ms** | 69 ms |
| Exact scan in Cypher (`MATCH … vector.similarity`) | 84 % | 90 % | 463 ms | 788 ms |
| HNSW top-5 alone, full vector | 50 % | 60 % | 8 ms | 12 ms |
| HNSW at k=200, top 5 kept, full vector | 76 % | 88 % | 10 ms | 15 ms |
| numpy in the API process (same two-vector score) | 84 % | 90 % | **1.8 ms** | 2.2 ms |

- On all 50 test questions the API query returns the same top 5 as the exact scan, so the pre-selection loses nothing.
- **Neo4j's HNSW index is lossy at small k.** Compared with an exact scan of the full vector, its recall@10 is 0.825 at k=10,
  0.958 at k=50 and 0.965 at k=200. Any new vector query must ask for a large k and re-rank the results, never `k=5`.
- **The vectors do not need a vector database.** Both sets together are 38 MB as float32, or about 10 MB as int8.
  A brute-force scan in plain numpy is 25× faster than the current query and gives identical results.
- Neo4j's footprint: 1.0 GB RAM (1 GB heap and 512 MB page cache are configured), a 280 MB store and **1.6 GB of
  transaction logs** left over from the repeated reloads. Set `db.tx_log.rotation.retention_policy=2 files`
  before moving the database anywhere.

Qdrant Cloud free cluster (eu-west-1, 1 CPU, ~1.2 GB RAM, 4 GB disk) for comparison:

| Collection | Points | Exact p50 | HNSW p50 |
|---|---|---|---|
| `bible_bge_m3_1024` (verse level) | 120,253 | 267 ms | 246 ms |
| `sermons_bge_m3_1024` | 142,163 | 603 ms | 253 ms |

A plain "list collections" call alone takes about 258 ms from here, so most of the time is network round trip,
not search. The one exception is the exact scan over the sermons, which adds about 350 ms of compute on the one-CPU
free cluster. Resident memory is 416 MB. The cluster now holds 262k points, more than the 120k checked in WORKLOG §17.

## 2. What has to be hosted

| Part | Size | Today |
|---|---|---|
| Neo4j graph | 42.5k nodes, 313k relationships, 280 MB | local Docker only |
| Entity vectors (B, C) | 9,520 × 1024 | inside Neo4j (local) |
| Bible text + title vectors | 120k × 1024 | Qdrant Cloud free |
| Sermon vectors | 142k × 1024 | Qdrant Cloud free |
| Text, lexicon, translations | SQLite / D1 | D1 partly loaded; `graph.sqlite` and `translations.sqlite` are local |
| API | `scripts/local_api.py` (local); Worker (cloud, older) | |

## 3. Options

| Option | Monthly cost | Strengths | Weaknesses |
|---|---|---|---|
| **A. All free tiers:** AuraDB Free + Qdrant Free + Worker, with a keep-alive cron | €0 | nothing to run | Qdrant Free suspends after **1 week** idle and deletes 3 weeks later, with no recovery; 262k points in ~1.2 GB RAM is close to the limit; AuraDB Free is at 78 % of its relationship cap, its vector-index support is still untested, and it deletes after 30 days idle; two vendors with two failure modes |
| **B. One small VPS (recommended):** Neo4j Community + Qdrant OSS in Docker, reached through a Cloudflare Tunnel | ~€6–15 | no caps or idle deletion; same Docker setup as local; graph and vectors on one host (round trip in µs, not 250 ms); exact search is affordable | you patch it; backups are your job (but every store can be rebuilt from SQLite plus the vector caches) |
| C. B, minus Qdrant for the entities: entity vectors as numpy/int8 in the API process | same as B | removes Neo4j's vector indexes and lossy HNSW; 1.8 ms | an API code change (small) |
| D. Paid managed (AuraDB Professional + Qdrant paid) | ~$66 + ~$25 and up | managed | 10× the cost for this size |

### Recommended: B, then C

- **Server:** a 4 GB / 2 vCPU VPS in an EU region. Candidates:
  - UpCloud `STARTER-2xCPU-4GB` in de-fra1, the account and zone already in use. About €12 a month according to a
    third-party listing; the API does not return prices, so check upcloud.com/pricing.
  - Hetzner CAX21/CX33, roughly €5–8 a month. Prices rose on 2026-04-01, and some reports say the cheap plans were
    not orderable in Sept–Oct 2026. Check before choosing.

  A 2 GB server is too tight: Neo4j needs about 1.5 GB and Qdrant about 0.5 GB for 262k int8 vectors held in RAM.
- **Layout:** `docker compose` with `neo4j:5-community` (heap 1 GB, page cache 512 MB, short tx-log retention) and
  `qdrant/qdrant` (int8 quantization with `always_ram`, original vectors on disk). No public ports. A
  `cloudflared` tunnel (free) exposes both only to the Worker, behind Cloudflare Access service tokens.
- **Backups (≈ free):** a nightly `neo4j-admin database dump` plus Qdrant snapshots, uploaded to Cloudflare R2
  (10 GB free; the total is about 1.5 GB). The rebuild scripts (`load_neo4j.py`, `embed_entities.py` from its
  cache, `load_titles_qdrant.py`, the sermon loader) stay the real source of truth.
- **Search changes that make hosting cheaper:**
  1. Keep the current two-index, k=200, re-rank query. Never switch to plain HNSW top-5.
  2. Better (option C): load `entity_vectors.npy` and `entity_brief_vectors.npy` into the API at startup and score
     them in numpy. Neo4j then only answers graph questions, and its vector indexes can be dropped.
  3. With Qdrant on the same host, the exact-mode decision from WORKLOG §17 costs nothing extra for Bible text;
     sermons can stay on HNSW or move to exact.
- **Keep Qdrant Free alive until the move:** a daily search call from a scheduled job, because a week without use
  suspends the cluster.

## 4. Steps

| # | Work | Done when |
|---|---|---|
| H1 | Price check (UpCloud vs Hetzner) and your choice; you create the server or approve it | server exists |
| H2 | `infra/vps/docker-compose.yml` + cloud-init, tunnel, Access token; tx-log retention set | Neo4j and Qdrant reachable only through the tunnel |
| H3 | Load: `load_neo4j.py` + entity vectors; Qdrant snapshot restore from the cloud cluster (or re-upload from the caches) | counts match local; this benchmark gives the same numbers |
| H4 | Nightly dump to R2 and a restore test | a restore onto a fresh server works |
| H5 | Point the Worker / API at the VPS; run `scripts/run_benchmark.py` and `graph/eval_entities.py` | gates unchanged (hu R@10 0.547, entity questions 84 % / 90 %) |
| H6 | (optional) Entity vectors in process (option C) | Neo4j vector indexes dropped |
| H7 | Retire the Qdrant Free cluster only after H5 has run for a week | |

## 5. Not verified

- Current UpCloud Starter and Hetzner prices, and whether Hetzner's cheap plans can be ordered.
- Vector-index support on AuraDB Free (only matters if option A is chosen).
- Latency from the Cloudflare Worker to the VPS through the tunnel. It should be far below the 250 ms seen to
  Qdrant Cloud in Ireland, but it has not been measured.
