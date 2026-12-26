#!/usr/bin/env python3
"""Load the title vectors into Qdrant (vectorizer step V2, index A).

Reads pipeline/graph/out/title_items.json + title_vectors.npy (made by embed_items.py) and upserts them
into the search collection `bible_bge_m3_1024` as points with level = "title". The text search
filters on level (verse / window / pericope), so these points do not change its results.
Point ids are derived from kind + id + text, so a re-run overwrites instead of duplicating;
title points that are no longer in the files are deleted.

Payload: level "title", kind (curated | heading), title_id, label, text, lang, translation,
ranges [[start, end], ...].

Usage:  python3 pipeline/graph/load_titles_qdrant.py [--check]
"""
import json
import os
import sys
import uuid
from pathlib import Path

import numpy as np
import requests

HERE = Path(__file__).resolve().parent
COLLECTION = "bible_bge_m3_1024"
NS = uuid.UUID("6f1d2c1e-7a4b-4c0e-9a51-b1b1e7171e00")


def env():
    for line in Path("~/.upcloud.env").expanduser().read_text().splitlines():
        if line.startswith("export ") and "=" in line:
            k, v = line[7:].strip().split("=", 1)
            os.environ.setdefault(k, v.strip().strip('"').strip("'"))
    return os.environ["QDRANT_URL"].rstrip("/"), {"api-key": os.environ["QDRANT_API_KEY"],
                                                    "Content-Type": "application/json"}


def count(url, headers, level=None):
    body = {"exact": True}
    if level:
        body["filter"] = {"must": [{"key": "level", "match": {"value": level}}]}
    return requests.post(f"{url}/collections/{COLLECTION}/points/count", headers=headers, json=body,
                         timeout=30).json()["result"]["count"]


def main():
    url, headers = env()
    print(f"before: {count(url, headers):,} points, {count(url, headers, 'title'):,} titles")
    if "--check" in sys.argv:
        return
    items = json.loads((HERE / "out/title_items.json").read_text())
    vecs = np.load(HERE / "out/title_vectors.npy")
    assert len(items) == len(vecs)
    ids = []
    for i in range(0, len(items), 200):
        points = []
        for it, v in zip(items[i:i + 200], vecs[i:i + 200]):
            pid = str(uuid.uuid5(NS, f"{it['kind']}|{it['id']}|{it['text']}"))
            ids.append(pid)
            points.append({"id": pid, "vector": v.tolist(), "payload": {
                "level": "title", "kind": it["kind"], "title_id": it["id"], "label": it["label"],
                "text": it["text"], "lang": it["lang"], "translation": it.get("translation", "curated"),
                "ranges": it["ranges"]}})
        r = requests.put(f"{url}/collections/{COLLECTION}/points?wait=true", headers=headers,
                         json={"points": points}, timeout=120)
        if r.status_code != 200:
            sys.exit(f"upsert failed at {i}: {r.status_code} {r.text[:300]}")
    # remove title points left over from an earlier list
    keep, stale, offset = set(ids), [], None
    while True:
        res = requests.post(f"{url}/collections/{COLLECTION}/points/scroll", headers=headers, timeout=60, json={
            "limit": 1000, "offset": offset, "with_payload": False, "with_vector": False,
            "filter": {"must": [{"key": "level", "match": {"value": "title"}}]}}).json()["result"]
        stale += [p["id"] for p in res["points"] if p["id"] not in keep]
        offset = res.get("next_page_offset")
        if not offset:
            break
    if stale:
        requests.post(f"{url}/collections/{COLLECTION}/points/delete?wait=true", headers=headers,
                      json={"points": stale}, timeout=60)
    print(f"upserted {len(set(ids)):,} title points ({len(ids) - len(set(ids))} duplicate texts), removed {len(stale)} stale")
    print(f"after:  {count(url, headers):,} points, {count(url, headers, 'title'):,} titles")


if __name__ == "__main__":
    main()
