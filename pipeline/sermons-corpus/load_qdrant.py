#!/usr/bin/env python3
"""Load the sermon chunk vectors into Qdrant collection `sermons_bge_m3_1024` (parallel upserts).

Needs pipeline/sermons-corpus/out/chunks.jsonl.gz (chunk_sermons.py) and pipeline/sermons-gpu/output/vectors.npy (GPU job).
Collection: cosine, vectors on disk, int8 quantisation kept in RAM (~145 MB for 142 k chunks), payload on
disk, keyword index on author/lang/sermon_id. Point id = uuid5(sermon_id|chunk), so a re-run overwrites.

Usage:  python3 pipeline/sermons-corpus/load_qdrant.py [--recreate] [--check]
"""
import gzip
import json
import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import requests

HERE = Path(__file__).resolve().parent
COLLECTION = "sermons_bge_m3_1024"
NS = uuid.UUID("5e7a1c3a-0b0e-4f6e-9a55-5e12a0e5e500")
BATCH, WORKERS = 256, 6


def env():
    for line in Path("~/.upcloud.env").expanduser().read_text().splitlines():
        if line.startswith("export ") and "=" in line:
            k, v = line[7:].strip().split("=", 1)
            os.environ.setdefault(k, v.strip().strip('"').strip("'"))
    return os.environ["QDRANT_URL"].rstrip("/"), {"api-key": os.environ["QDRANT_API_KEY"], "Content-Type": "application/json"}


def main():
    url, h = env()
    s = requests.Session()
    info = s.get(f"{url}/collections/{COLLECTION}", headers=h, timeout=30)
    exists = info.status_code == 200
    if "--check" in sys.argv:
        print(info.json()["result"]["points_count"] if exists else "no collection")
        return
    if exists and "--recreate" in sys.argv:
        s.delete(f"{url}/collections/{COLLECTION}", headers=h, timeout=60).raise_for_status()
        exists = False
    if not exists:
        r = s.put(f"{url}/collections/{COLLECTION}", headers=h, timeout=60, json={
            "vectors": {"size": 1024, "distance": "Cosine", "on_disk": True},
            "on_disk_payload": True,
            "quantization_config": {"scalar": {"type": "int8", "quantile": 0.99, "always_ram": True}}})
        r.raise_for_status()
        for field in ("author", "lang", "sermon_id"):
            s.put(f"{url}/collections/{COLLECTION}/index", headers=h, timeout=60,
                  json={"field_name": field, "field_schema": "keyword"}).raise_for_status()

    vecs = np.load(HERE.parent / "sermons-gpu/output/vectors.npy")
    rows = [json.loads(l) for l in gzip.open(HERE / "out/chunks.jsonl.gz", "rt")]
    assert len(rows) == len(vecs), (len(rows), len(vecs))
    print(f"{len(rows):,} points -> {COLLECTION}", flush=True)

    def send(start):
        pts = []
        for r, v in zip(rows[start:start + BATCH], vecs[start:start + BATCH]):
            payload = {k: r[k] for k in ("sermon_id", "author", "title", "date", "url", "lang", "source", "series",
                                         "bible_references", "machine_translated", "chunk", "chunks_in_sermon", "text")}
            pts.append({"id": str(uuid.uuid5(NS, f"{r['sermon_id']}|{r['chunk']}")),
                        "vector": v.astype(np.float32).tolist(), "payload": payload})
        for attempt in range(4):
            resp = requests.put(f"{url}/collections/{COLLECTION}/points?wait=true", headers=h, json={"points": pts}, timeout=180)
            if resp.status_code == 200:
                return len(pts)
        sys.exit(f"upsert failed at {start}: {resp.status_code} {resp.text[:300]}")

    done = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        for n in pool.map(send, range(0, len(rows), BATCH)):
            done += n
            if done % (BATCH * 40) < BATCH:
                print(f"  {done:,}", flush=True)
    cnt = s.post(f"{url}/collections/{COLLECTION}/points/count", headers=h, json={"exact": True}, timeout=60).json()["result"]["count"]
    print(f"collection now has {cnt:,} points")


if __name__ == "__main__":
    main()
