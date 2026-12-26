#!/usr/bin/env python3
"""Qdrant collection setup script for Bible Vector Search.

Creates collections and payload schema indexes for:
  - `bible_bge_m3_1024` (1024 dimensions, Cosine)
  - `bible_qwen3_4096`   (4096 dimensions, Cosine)

Idempotent: safe to run multiple times without duplicating or overwriting data.
Uses standard Qdrant REST API (requires only `requests`).

Environment variables:
  QDRANT_URL     (e.g., https://xyz.cloud.qdrant.io:6333 or http://localhost:6333)
  QDRANT_API_KEY (optional for local, required for Qdrant Cloud)
"""
from __future__ import annotations

import os
import sys
import requests

QDRANT_URL = os.environ.get("QDRANT_URL", "http://localhost:6333").rstrip("/")
QDRANT_API_KEY = os.environ.get("QDRANT_API_KEY", "")

HEADERS = {"Content-Type": "application/json"}
if QDRANT_API_KEY:
    HEADERS["api-key"] = QDRANT_API_KEY


def check_connection():
    try:
        r = requests.get(f"{QDRANT_URL}/collections", headers=HEADERS, timeout=10)
        r.raise_for_status()
        print(f"Connected to Qdrant at {QDRANT_URL}")
        return r.json().get("result", {}).get("collections", [])
    except Exception as e:
        print(f"Error connecting to Qdrant at {QDRANT_URL}: {e}", file=sys.stderr)
        sys.exit(1)


def ensure_collection(name: str, dim: int):
    # Check if exists
    r = requests.get(f"{QDRANT_URL}/collections/{name}", headers=HEADERS, timeout=10)
    if r.status_code == 200:
        print(f"Collection '{name}' already exists.")
    else:
        print(f"Creating collection '{name}' (dim={dim}, distance=Cosine)...")
        body = {
            "vectors": {
                "size": dim,
                "distance": "Cosine",
            },
            "optimizers_config": {
                "default_segment_number": 2,
            },
            "quantization_config": {
                "scalar": {
                    "type": "int8",
                    "quantile": 0.99,
                    "always_ram": True,
                }
            }
        }
        resp = requests.put(f"{QDRANT_URL}/collections/{name}", headers=HEADERS, json=body, timeout=30)
        resp.raise_for_status()
        print(f"Collection '{name}' created successfully.")

    # Create payload schema indexes for fast filtering
    indexes = [
        ("translation", "keyword"),
        ("level", "keyword"),
        ("lang", "keyword"),
        ("verse_ids", "keyword"),
    ]
    for field_name, field_type in indexes:
        idx_url = f"{QDRANT_URL}/collections/{name}/index"
        body = {
            "field_name": field_name,
            "field_schema": field_type,
        }
        r_idx = requests.put(idx_url, headers=HEADERS, json=body, timeout=10)
        if r_idx.status_code in (200, 409):
            print(f"  - Payload index on '{field_name}' ({field_type}) ready.")
        else:
            print(f"  Warning: failed to create index on {field_name}: {r_idx.text}", file=sys.stderr)


def main():
    check_connection()
    # 1. bge-m3 (1024 dims)
    ensure_collection("bible_bge_m3_1024", 1024)
    # 2. qwen3-embedding-8b (4096 dims)
    ensure_collection("bible_qwen3_4096", 4096)
    print("\nQdrant setup completed successfully!")


if __name__ == "__main__":
    main()
