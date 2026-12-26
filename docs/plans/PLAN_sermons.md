# Plan: sermon search and recommendations

Status 2026-11-17: DONE and working on the local API + web (see Results at the end). Source: `sermons-corpus/` (9 JSON files, 6,276 texts,
160 M characters). Spurgeon alone is 79 % (his sermons are marked "[gépi fordítás]" = machine translation).

## Goal
Every Bible search also looks in the sermon corpus. If a sermon passage is **clearly about the same
thing** as the question, it is shown as a recommendation under the verse results. If nothing is close
enough, nothing is shown (a high threshold - no filler).

## Design

| Step | What | Where it runs |
|---|---|---|
| 1. Chunk | `sermons-corpus/chunk_sermons.py`: ~1,500-character chunks on paragraph/sentence boundaries, 200 characters overlap, title + author prefix in the embedded text, chunks < 200 chars dropped, `[gépi fordítás]` marker stripped but kept as a flag. One process per file group (multiprocessing). Output `sermons-corpus/out/chunks.jsonl.gz` (142,163 chunks). | this Mac (text only, no model) |
| 2. Embed | `sermons-gpu/` (same pattern as `alignment-gpu/`: OpenTofu, provision, run, download, auto-destroy). bge-m3 fp16 on one L40S; chunks sorted by length, large batches, tokenisation in 8 DataLoader workers so the GPU never waits. Writes `vectors.npy` (fp16, unit length) in chunk order. | UpCloud GPU |
| 3. Load | `sermons-corpus/load_qdrant.py`: new collection `sermons_bge_m3_1024` (int8 quantisation in RAM, vectors on disk, payload index on author), upserts in parallel threads. Separate collection, so the Bible collection and its benchmark do not change. | Qdrant Cloud free cluster (about +145 MB RAM of 1 GB; Bible uses ~240 MB) |
| 4. Search | `scripts/local_api.py`: the query vector the Bible search already makes is reused (no extra embedding). Search in the sermon collection (int8 index, re-scored with the full vectors), keep hits with cosine >= `SERMON_MIN_COS`, best chunk per sermon, at most 3 sermons. Returned as `sermon_recommendations` in `/v2/search`. | local API |
| 5. Threshold | Measured, not guessed: run ~20 on-topic and ~10 off-topic questions, choose the cut that keeps the first and drops the second. | after step 3 |
| 6. UI | `web/`: a "Prédikációk" block under the results (author, title, date, Bible reference, snippet, link to the source). | web |

## Choices and why
- **Separate collection**, not the Bible one: the Bible search is exact-scanned (see WORKLOG §17); 107 k more
  points in it would slow every search and risk the benchmark.
- **Cosine, one best chunk per sermon**: 23 Spurgeon chunks of one sermon must not fill the list.
- **Same model (bge-m3)** as the Bible vectors, so the same query vector works for both. Hungarian questions
  also reach the English Wesley and Chambers texts (cross-language, lower scores, so they need to clear the same bar).
- **Machine-translated Spurgeon** is flagged in the payload and shown as such in the UI.
- Nothing runs on this Mac except text chunking and HTTP calls.

## Results (2026-11-17)
- Chunks: 142,163 from 6,276 texts (Spurgeon 112,910); 13 texts had no usable text. Median 1,201 chars.
- GPU job: one L40S, 499 s from provisioning to destroyed server; `sermons-gpu/output/stats.json` has the rate.
- Qdrant: `sermons_bge_m3_1024` holds 142,163 points, status green. While it was indexing right after the
  load, two Bible searches failed (Qdrant timeouts on the 0.5-vCPU free cluster); fine once indexed.
- Threshold (`sermons-corpus/eval_threshold.py`, 24 on-topic + 12 off-topic questions written by Claude):
  best cosine on-topic 0.605-0.749 (median 0.683); unrelated questions <= 0.53; two Bible-fact questions
  reached 0.655 / 0.664 (sermons about that book). Chosen `SERMON_MIN_COS = 0.65`: 20 of 24 on-topic kept,
  no unrelated question shown. 0.60 keeps all 24; 0.68 keeps 13.
- Qdrant applies `score_threshold` before re-scoring, so the bar is applied again in the API on the true cosine.
- Known wrong match no bar removes: "a kereszt értelme" -> a sermon on baptism (keresztség), 0.683.
- Sermon search adds 60-130 ms to a search.
- Not deployed: only `scripts/local_api.py` and `web/` (the Worker / production API is unchanged).

## Not done / open
- The test questions were written by Claude, not by a user; the bar may need tuning on real searches.
- Whether a sermon should be preferred when its `bible_references` overlap the verses found (a possible boost later).
