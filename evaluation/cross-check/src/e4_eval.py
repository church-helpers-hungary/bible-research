"""E4 shared evaluation: E1-style hbo->en / en->hbo retrieval.

Queries are drawn ONLY from held-out test books (stratified, seed 42).
The retrieval corpus is every paired verse, as in E1, so numbers are
comparable in difficulty to the E1 tables.
"""
import json, random
import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = 42
N_QUERIES = 1000


def book_of(osis):
    return osis.rsplit(".", 2)[0]


def load_pairs():
    return json.load(open(ROOT / "data" / "e4_pairs.json", encoding="utf-8"))


def sample_queries(test_rows, n=N_QUERIES, seed=SEED):
    """Stratified by book, proportional, deterministic."""
    by_book = {}
    for r in test_rows:
        by_book.setdefault(book_of(r["osis"]), []).append(r)
    rng = random.Random(seed)
    books = sorted(by_book)
    total = len(test_rows)
    picked = []
    for b in books:
        rows = sorted(by_book[b], key=lambda r: r["osis"])
        k = max(1, round(n * len(rows) / total))
        k = min(k, len(rows))
        picked.extend(rng.sample(rows, k))
    picked.sort(key=lambda r: r["osis"])
    if len(picked) > n:
        picked = rng.sample(picked, n)
        picked.sort(key=lambda r: r["osis"])
    return picked


def retrieval_metrics(q_vecs, q_keys, c_vecs, c_keys, ks=(1, 5, 10)):
    """Cosine (vectors are L2-normalized) brute force; returns Recall@k and MRR."""
    key_to_idx = {k: i for i, k in enumerate(c_keys)}
    gold = np.array([key_to_idx[k] for k in q_keys])
    sims = q_vecs @ c_vecs.T
    maxk = max(ks)
    topk = np.argpartition(-sims, maxk, axis=1)[:, :maxk]
    rows = np.arange(len(q_vecs))[:, None]
    order = np.argsort(-sims[rows, topk], axis=1)
    ranked = topk[rows, order]
    hit_pos = np.full(len(q_vecs), -1)
    match = ranked == gold[:, None]
    any_hit = match.any(axis=1)
    hit_pos[any_hit] = match.argmax(axis=1)[any_hit]
    out = {f"recall@{k}": float(((hit_pos >= 0) & (hit_pos < k)).mean()) for k in ks}
    rr = np.where(hit_pos >= 0, 1.0 / (hit_pos + 1), 0.0)
    out["mrr"] = float(rr.mean())
    out["n_queries"] = int(len(q_vecs))
    out["n_corpus"] = int(len(c_vecs))
    return out


def l2(v):
    v = np.asarray(v, dtype=np.float32)
    n = np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)
    return v / n
