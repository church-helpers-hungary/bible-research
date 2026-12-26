# Sermon search and recommendations

Every vector search in the Bible search also looks in a corpus of sermons. When a sermon passage is
clearly about the same thing as the question, up to three sermons are shown under the verse results
("Kapcsolódó prédikációk"). When nothing is close enough, nothing is shown.

Built 2026-11-17. Design decisions and measurements: [`PLAN_sermons.md`](../../docs/plans/PLAN_sermons.md).

## What is in the corpus

| File | Author | Language | Texts | Chunks |
|---|---|---|---|---|
| `lelkesz_com/spurgeon_charles.json` | Charles Spurgeon (machine-translated) | hu | 3,663 | 112,910 |
| `lelkesz_com/cseri_kalman.json` | Cseri Kálmán | hu | 940 | 15,666 |
| `lelkesz_com/joo_sandor_dr.json` | Joó Sándor Dr. | hu | 716 | 7,688 |
| `ccel_org/john_wesley_sermons.json` | John Wesley | en | 140 | 3,211 |
| `lelkesz_com/vegh_tamas.json` | Végh Tamás | hu | 66 | 750 |
| `havannacsoport_hu/carl_eichhorn_isten_muhelyeben.json` | Carl Eichhorn | hu | 335 | 741 |
| `zimanyi_hu/zimanyi_hu_writings.json` | zimanyi.hu collection | hu | 38 | 584 |
| `utmost_org/oswald_chambers_utmost.json` | Oswald Chambers | en | 367 | 523 |
| `lelkesz_com/zimanyi_jozsef_id.json` | Zimányi József id. | hu | 11 | 90 |
| **Total** | | | **6,276** | **142,163** |

13 texts produced no chunk (their text is only a placeholder such as "[Béthel ifi tábor Telkibánya]").

## How it works

```
pipeline/sermons-corpus/*/*.json
   │  chunk_sermons.py            (this Mac: text only)
   ▼
out/chunks.jsonl.gz  +  out/embed_in.jsonl.gz
   │  pipeline/sermons-gpu/run.sh          (UpCloud L40S: bge-m3, then the server is destroyed)
   ▼
pipeline/sermons-gpu/output/vectors.npy   (142,163 × 1024, float16, unit length)
   │  load_qdrant.py              (parallel upserts)
   ▼
Qdrant collection  sermons_bge_m3_1024
   │  pipeline/scripts/local_api.py        sermon_recommendations()
   ▼
/v2/search  →  "sermon_recommendations"  →  web: SermonRecommendations.svelte
```

### 1. Chunking — `chunk_sermons.py`
- Target 1,500 characters, hard maximum 1,800. Paragraphs are kept whole; text without paragraph
  breaks is split at sentence ends; a sentence longer than the maximum is cut at a space.
- The last sentence of a chunk (if 300 characters or less) is repeated at the start of the next one.
- Chunks under 200 characters are dropped; a short tail is glued to the previous chunk.
- The embedded text is `"<title> - <author>\n<chunk>"`; the stored text is the chunk alone.
- `[gépi fordítás]` is removed from the text and kept as the flag `machine_translated`.
- Only the `text` field is used (not `html`, `beginning_prayer`, `benediction`).
- Runs in parallel with `multiprocessing.Pool`; about 30 s on this Mac.

### 2. Embedding — `pipeline/sermons-gpu/`
- `run.sh` provisions one UpCloud `GPU-8xCPU-64GB-1xL40S` in `fi-hel2` with OpenTofu, uploads the input,
  waits for the job, downloads `output/`, and always destroys the server (exit trap).
- `embed_sermons.py`: `BAAI/bge-m3`, fp16, CLS token, L2-normalised — the same vector Cloudflare
  Workers AI gives for the query. Chunks are sorted by length; 8 DataLoader worker processes tokenise
  while the GPU works. Batch 128, maximum 768 tokens.
- Measured run: 142,163 chunks in 294 s (484 chunks/s), no chunk truncated; 499 s in total from
  provisioning to the destroyed server.
- No model runs on this Mac.

### 3. Loading — `load_qdrant.py`
- Collection `sermons_bge_m3_1024`: cosine, vectors on disk, int8 quantisation in RAM, payload on disk,
  keyword indexes on `author`, `lang`, `sermon_id`.
- 6 threads, 256 points per request. Point id = `uuid5(sermon_id|chunk)`, so a re-run overwrites.
- Payload: `sermon_id, author, title, date, url, lang, source, series, bible_references,
  machine_translated, chunk, chunks_in_sermon, text`.
- It is a separate collection, so the Bible collection (`bible_bge_m3_1024`) and its benchmark do not change.

### 4. Search — `pipeline/scripts/local_api.py`
- `sermon_recommendations(q_vec)` runs on the vector route only (not for a Bible reference or a
  Strong's number). It reuses the query vector of the Bible search; there is no second embedding call.
- Qdrant returns the 30 closest chunks (int8 index, re-scored with the full vectors). The API keeps
  those with cosine ≥ `SERMON_MIN_COS`, takes the best chunk of each sermon, and returns at most
  `SERMON_MAX` sermons.
- Qdrant applies its own `score_threshold` before re-scoring, so the bar is checked again in the API
  on the true cosine.
- If the sermon collection is missing or Qdrant fails, the list is empty and the Bible search is unaffected.
- Added time per search: 60–130 ms.

Response field in `/v2/search` (the values below only show the shape; they are not a real result):

```json
"sermon_recommendations": [{
  "sermon_id": "lelkesz_51207013", "author": "Cseri Kálmán", "title": "MEGBOCSÁTÁS",
  "date": "2007-11-01", "url": "https://lelkesz.com/predikacio/…", "lang": "hu", "series": null,
  "bible_references": ["Ef 4,32"], "machine_translated": false,
  "snippet": "…the matching chunk…", "chunk": 4, "chunks_in_sermon": 14,
  "score": 0.703, "matching_chunks": 4
}]
```

`debug.sermon_time_ms` and `debug.sermon_min_cos` report the timing and the bar in use.

### 5. Web — `web/src/lib/components/SermonRecommendations.svelte`
Shown under the passages on the search page: title (link to the source), author, year, Bible
references, "gépi fordítás" for machine-translated texts, "angol" for English ones, and a snippet
that expands on click.

## Settings

| Environment variable | Default | Meaning |
|---|---|---|
| `SERMON_MIN_COS` | `0.65` | Lowest cosine a chunk needs. `0` turns recommendations off. |
| `SERMON_MAX` | `3` | Most sermons shown. |

Keys (`QDRANT_URL`, `QDRANT_API_KEY`, `CLOUDFLARE_API_TOKEN`, UpCloud login) are read from `~/.upcloud.env`.

## The threshold

`eval_threshold.py` embeds 24 questions a sermon should answer and 12 that no sermon is about, and
prints the best cosine for each. Result on 2026-11-17:

| Bar | On-topic kept | Off-topic shown |
|---|---|---|
| 0.60 | 24 of 24 | 2 of 12 |
| **0.65** | 20 of 24 | 2 of 12 |
| 0.68 | 13 of 24 | 0 of 12 |

- On-topic best cosine: 0.605–0.749, median 0.683.
- Unrelated questions (recipes, weather, programming): at most 0.53.
- The two off-topic questions that pass 0.65 are Bible-fact questions ("Hány fejezet van Máté
  evangéliumában?", "Mikor írták a Jelenések könyvét?") that match sermons about that book.
- The questions were written by Claude, not taken from real searches.

## Run it again (new or changed sermons)

```bash
python3 -I pipeline/sermons-corpus/chunk_sermons.py
```

```bash
pipeline/sermons-gpu/run.sh
```

```bash
python3 pipeline/sermons-corpus/load_qdrant.py --recreate
```

```bash
python3 pipeline/sermons-corpus/eval_threshold.py
```

Then restart the API (`python3 pipeline/scripts/local_api.py`).

- `--recreate` drops the collection first; use it when sermons were removed or chunking changed,
  because old points are not deleted otherwise. `--check` prints the point count.
- A new source needs a JSON list with at least `id`, `author`, `title`, `language`, `text`
  (optional: `date`, `source_url`, `bible_references`, `series`) in a sub-folder of `pipeline/sermons-corpus/`.

## Known limits

- Similar words can mislead: "a kereszt értelme" matches a sermon on baptism (keresztség) at 0.683.
- Spurgeon is 79 % of the chunks and is machine-translated, so he appears often and the text quality varies.
- Right after a full load Qdrant indexes the collection for a few minutes; on the free cluster
  (0.5 vCPU) Bible searches can time out during that time.
- English sermons (Wesley, Chambers) are found from Hungarian questions too, but with lower scores.
- Only the local API and the local web page have this; the production Worker is unchanged.
- A sermon's `bible_references` are shown but not used for ranking.
