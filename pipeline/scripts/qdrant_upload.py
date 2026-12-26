#!/usr/bin/env python3
"""Upload Bible vector embeddings and metadata to Qdrant.

Reads `vectors.npy` and `chunks.parquet` from `evaluation/experiments/vectors/` and uploads points
in batches with payload to Qdrant REST API.

Point ID is deterministic: uuid5(NAMESPACE_DNS, chunk_id), making uploads idempotent.

Usage:
  python pipeline/scripts/qdrant_upload.py [--models bge-m3,qwen3] [--texts rk2011,bsb] [--batch-size 250]

Environment variables:
  QDRANT_URL     (e.g., https://xyz.cloud.qdrant.io:6333)
  QDRANT_API_KEY (API key for Qdrant Cloud)
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
VECTORS_DIR = ROOT.parent / "evaluation" / "experiments" / "vectors"

QDRANT_URL = os.environ.get("QDRANT_URL", "http://localhost:6333").rstrip("/")
QDRANT_API_KEY = os.environ.get("QDRANT_API_KEY", "")

HEADERS = {"Content-Type": "application/json"}
if QDRANT_API_KEY:
    HEADERS["api-key"] = QDRANT_API_KEY


def upload_batch(collection: str, points: list[dict], max_retries: int = 5):
    url = f"{QDRANT_URL}/collections/{collection}/points?wait=true"
    for attempt in range(1, max_retries + 1):
        try:
            r = requests.put(url, headers=HEADERS, json={"points": points}, timeout=60)
            if r.status_code == 200:
                return
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(2 * attempt)
                continue
            r.raise_for_status()
        except requests.RequestException as e:
            if attempt == max_retries:
                raise
            time.sleep(2 * attempt)


def upload_dataset(collection: str, text_slug: str, level: str, model_slug: str, batch_size: int = 250):
    dataset_dir = VECTORS_DIR / model_slug / text_slug / level
    vec_path = dataset_dir / "vectors.npy"
    chunk_path = dataset_dir / "chunks.parquet"

    if not vec_path.exists() or not chunk_path.exists():
        print(f"Skipping {model_slug}/{text_slug}/{level} (files not found)")
        return

    print(f"\nProcessing {model_slug} | {text_slug} | {level} ...")
    vecs = np.load(vec_path, mmap_mode="r")
    df = pd.read_parquet(chunk_path)

    total = len(df)
    if len(vecs) != total:
        print(f"Error: length mismatch ({len(vecs)} vectors vs {total} chunks)", file=sys.stderr)
        return

    print(f"Uploading {total:,} points in batches of {batch_size}...")
    batch = []
    uploaded = 0
    t0 = time.time()

    for i in range(total):
        row = df.iloc[i]
        chunk_id = str(row["chunk_id"])
        pt_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, chunk_id))
        
        verse_ids = list(row["verse_ids"]) if isinstance(row["verse_ids"], (list, np.ndarray)) else [str(row["verse_ids"])]
        
        payload = {
            "chunk_id": chunk_id,
            "level": str(row["level"]),
            "translation": str(row["translation"]),
            "lang": str(row["lang"]),
            "verse_ids": verse_ids,
            "heading": str(row["heading"]) if pd.notna(row.get("heading")) else None,
            "token_count": int(row["token_count"]) if pd.notna(row.get("token_count")) else None,
            "is_split_part": bool(row["is_split_part"]) if pd.notna(row.get("is_split_part")) else False,
        }

        # Vector as standard float list
        vector = vecs[i].astype(float).tolist()

        batch.append({"id": pt_id, "vector": vector, "payload": payload})

        if len(batch) >= batch_size:
            upload_batch(collection, batch)
            uploaded += len(batch)
            elapsed = time.time() - t0
            print(f"  [{uploaded:,}/{total:,}] ({uploaded/elapsed:.1f} pts/sec)", end="\r")
            batch = []

    if batch:
        upload_batch(collection, batch)
        uploaded += len(batch)
        print(f"  [{uploaded:,}/{total:,}] Done.")

    elapsed = time.time() - t0
    print(f"Finished {text_slug}/{level}: {uploaded:,} points in {elapsed:.1f}s.")


def main():
    parser = argparse.ArgumentParser(description="Upload Bible vectors to Qdrant")
    parser.add_argument("--batch-size", type=int, default=250, help="Batch size for point uploads")
    parser.add_argument("--models", type=str, default="bge-m3", help="Comma-separated model names: bge-m3, qwen3")
    parser.add_argument("--texts", type=str, default="rk2011,bsb", help="Comma-separated texts: rk2011, bsb, sblgnt, wlc")
    args = parser.parse_args()

    # Check connection
    try:
        r = requests.get(f"{QDRANT_URL}/collections", headers=HEADERS, timeout=10)
        r.raise_for_status()
        print(f"Connected to Qdrant at {QDRANT_URL}")
    except Exception as e:
        print(f"Cannot reach Qdrant at {QDRANT_URL}: {e}", file=sys.stderr)
        sys.exit(1)

    text_map = {
        "rk2011": "revised-karoli-2011",
        "bsb": "bsb",
        "sblgnt": "sblgnt",
        "wlc": "wlc",
    }
    levels = ["verse", "window", "pericope"]

    models_to_run = [m.strip() for m in args.models.split(",")]
    texts_to_run = [text_map.get(t.strip(), t.strip()) for t in args.texts.split(",")]

    # Upload bge-m3 (1024 dims)
    if "bge-m3" in models_to_run:
        for t in texts_to_run:
            for lvl in levels:
                upload_dataset("bible_bge_m3_1024", t, lvl, "bge-m3", args.batch_size)

    # Upload qwen3-8b (4096 dims)
    if "qwen3" in models_to_run:
        for t in texts_to_run:
            for lvl in levels:
                upload_dataset("bible_qwen3_4096", t, lvl, "qwen3-embedding-8b", args.batch_size)

    print("\nAll requested vectors uploaded successfully!")


if __name__ == "__main__":
    main()
