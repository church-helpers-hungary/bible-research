#!/usr/bin/env python3
"""
Experiment E1: Cross-lingual translation retrieval.

Samples 1,000 paired verses per language pair (stratified by book, seed=42).
For each sampled verse, queries language A against the full corpus of language B.
Computes Recall@1, Recall@5, Recall@10, and MRR (Mean Reciprocal Rank).
Saves results to results/e1.csv.
"""

import csv
from pathlib import Path
import numpy as np

from embed import get_or_load_embeddings
from load import BASE_DIR, sample_stratified_paired_verses

RESULTS_DIR = BASE_DIR / "results"


def evaluate_retrieval(
    pair_label: str,
    model_id: str,
    query_keys: list[str],
    query_vecs: np.ndarray,
    corpus_keys: list[str],
    corpus_vecs: np.ndarray,
    sampled_osis: list[str],
) -> dict:
    q_idx_map = {k: i for i, k in enumerate(query_keys)}
    c_idx_map = {k: i for i, k in enumerate(corpus_keys)}

    q_indices = [q_idx_map[k] for k in sampled_osis]
    target_c_indices = np.array([c_idx_map[k] for k in sampled_osis], dtype=np.int64)

    Q = query_vecs[q_indices]  # (N, D)
    # Cosine similarity via dot product on L2-normalized vectors: (N, M)
    sims = Q @ corpus_vecs.T

    # Rank of true target for each query (1-indexed)
    target_scores = sims[np.arange(len(sampled_osis)), target_c_indices]
    # Count how many corpus verses have strictly higher score than target
    # (tie-breaking conservatively by >= minus 1 if exact self, or argsort)
    greater_counts = np.sum(sims > target_scores[:, None], axis=1)
    ranks = greater_counts + 1  # 1-indexed rank

    r1 = float(np.mean(ranks <= 1))
    r5 = float(np.mean(ranks <= 5))
    r10 = float(np.mean(ranks <= 10))
    mrr = float(np.mean(1.0 / ranks))

    return {
        "pair": pair_label,
        "model": model_id,
        "n_queries": len(sampled_osis),
        "corpus_size": len(corpus_keys),
        "recall_at_1": round(r1, 4),
        "recall_at_5": round(r5, 4),
        "recall_at_10": round(r10, 4),
        "mrr": round(mrr, 4),
    }


def load_model_pair_vecs(model_id: str, lang_a: str, lang_b: str):
    if model_id == "M4":
        keys_a, vecs_a = get_or_load_embeddings("M4_query", lang_a)
        keys_b, vecs_b = get_or_load_embeddings("M4_passage", lang_b)
    else:
        keys_a, vecs_a = get_or_load_embeddings(model_id, lang_a)
        keys_b, vecs_b = get_or_load_embeddings(model_id, lang_b)
    return keys_a, vecs_a, keys_b, vecs_b


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    # Core E1 pairs and models per specification + optional unaccented Greek check
    experiments = [
        ("hu->en", "hu", "en", ["M1", "M4"]),
        ("en->hu", "en", "hu", ["M1", "M4"]),
        ("grc(NT)->en", "grc_nt", "en", ["M1", "M2", "M4"]),
        ("en->grc(NT)", "en", "grc_nt", ["M1", "M2", "M4"]),
        ("grc(LXX)->en(Brenton)", "grc_lxx", "en_brenton", ["M1", "M2", "M4"]),
        ("en(Brenton)->grc(LXX)", "en_brenton", "grc_lxx", ["M1", "M2"]),
        ("hbo->en", "hbo", "en", ["M1", "M4"]),
        ("en->hbo", "en", "hbo", ["M1", "M4"]),
        # Optional accent-stripped Greek comparison
        ("grc(NT-unacc)->en", "grc_nt_unacc", "en", ["M1", "M2", "M4"]),
        ("en->grc(NT-unacc)", "en", "grc_nt_unacc", ["M1", "M2", "M4"]),
    ]

    rows = []
    for pair_label, lang_a, lang_b, models in experiments:
        keys_a, _ = get_or_load_embeddings("M1", lang_a)
        keys_b, _ = get_or_load_embeddings("M1", lang_b)
        sampled = sample_stratified_paired_verses(keys_a, keys_b, n_samples=1000, seed=42)
        for model_id in models:
            ka, va, kb, vb = load_model_pair_vecs(model_id, lang_a, lang_b)
            res = evaluate_retrieval(pair_label, model_id, ka, va, kb, vb, sampled)
            rows.append(res)
            print(
                f"{pair_label:28s} | {model_id:4s} | "
                f"R@1={res['recall_at_1']:.4f} R@5={res['recall_at_5']:.4f} "
                f"R@10={res['recall_at_10']:.4f} MRR={res['mrr']:.4f}"
            )

    out_csv = RESULTS_DIR / "e1.csv"
    fieldnames = ["pair", "model", "n_queries", "corpus_size", "recall_at_1", "recall_at_5", "recall_at_10", "mrr"]
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nSaved E1 results to {out_csv}")


if __name__ == "__main__":
    main()
