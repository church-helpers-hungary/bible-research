#!/usr/bin/env python3
"""Embed the 198 reviewed questions for M1 (bge-m3), M4 (multilingual-e5-large), and M5 (qwen3-0.6b)."""

import json
from pathlib import Path
import numpy as np
import torch
from sentence_transformers import SentenceTransformer

BASE_DIR = Path(__file__).resolve().parent.parent
CHUNKS_DIR = BASE_DIR / "data" / "chunks"
VECTORS_DIR = BASE_DIR / "vectors"

device = "mps" if torch.backends.mps.is_available() else "cpu"
print(f"Using device: {device}")

with open(CHUNKS_DIR / "queries_reviewed_bundle.json", encoding="utf-8") as f:
    data = json.load(f)
questions = data["questions_reviewed"]
texts = [q["question"] for q in questions]
print(f"Loaded {len(texts)} questions.")

def l2(v):
    v = np.asarray(v, dtype=np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)

# 1. M1: bge-m3
print("--- Embedding M1 (bge-m3) ---")
m1_dir = VECTORS_DIR / "bge-m3" / "queries"
m1_dir.mkdir(parents=True, exist_ok=True)
m1_model = SentenceTransformer("BAAI/bge-m3", device=device)
m1_vecs = m1_model.encode(texts, batch_size=64, device=device, show_progress_bar=False, normalize_embeddings=True)
m1_vecs = l2(m1_vecs)
np.save(m1_dir / "e7_reviewed_questions.npy", m1_vecs.astype(np.float16))
print(f"Saved M1 query vectors: {m1_vecs.shape}")
del m1_model
if torch.backends.mps.is_available():
    torch.mps.empty_cache()

# 2. M4: multilingual-e5-large (with query: prefix)
print("--- Embedding M4 (multilingual-e5-large) ---")
m4_dir = VECTORS_DIR / "multilingual-e5-large" / "queries"
m4_dir.mkdir(parents=True, exist_ok=True)
m4_model = SentenceTransformer("intfloat/multilingual-e5-large", device=device)
e5_texts = [f"query: {t}" for t in texts]
m4_vecs = m4_model.encode(e5_texts, batch_size=64, device=device, show_progress_bar=False, normalize_embeddings=True)
m4_vecs = l2(m4_vecs)
np.save(m4_dir / "e7_reviewed_questions.npy", m4_vecs.astype(np.float16))
print(f"Saved M4 query vectors: {m4_vecs.shape}")
del m4_model
if torch.backends.mps.is_available():
    torch.mps.empty_cache()

# 3. M5: qwen3-embedding-0.6b
print("--- Embedding M5 (qwen3-embedding-0.6b) ---")
m5_dir = VECTORS_DIR / "qwen3-embedding-0.6b" / "queries"
m5_dir.mkdir(parents=True, exist_ok=True)
m5_model = SentenceTransformer("Qwen/Qwen3-Embedding-0.6B", device=device)
qwen_prefix = "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:"
qwen_texts = [f"{qwen_prefix}{t}" for t in texts]
m5_vecs = m5_model.encode(qwen_texts, batch_size=64, device=device, show_progress_bar=False, normalize_embeddings=True)
m5_vecs = l2(m5_vecs)
np.save(m5_dir / "e7_reviewed_questions.npy", m5_vecs.astype(np.float16))
print(f"Saved M5 query vectors: {m5_vecs.shape}")
del m5_model
if torch.backends.mps.is_available():
    torch.mps.empty_cache()

print("All query sets for M1, M4, M5 embedded successfully!")
