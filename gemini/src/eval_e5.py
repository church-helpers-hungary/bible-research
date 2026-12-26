#!/usr/bin/env python3
"""
Experiment E5 Evaluation:
Evaluates Revised Károli 2011 vs Károli 1908 baseline for M1 (bge-m3), M4 (multilingual-e5-large),
M5 (Qwen3-Embedding-0.6B), and M6 (Qwen3-Embedding-4B at 2560d, 1536d, 1024d):
1. E1 cross-lingual verse retrieval (hu <-> en, 1,000-verse stratified sample, seed=42):
   - hu -> en (Recall@1, Recall@5, Recall@10, MRR)
   - en -> hu (Recall@1, Recall@5, Recall@10, MRR)
2. E2 topic retrieval (50 Nave's topics in Hungarian):
   - hu_topic -> hu_verses (Recall@20, CappedR@20, HitRate@20, MeanHits@20)
   - hu_topic -> en_verses (Recall@20, CappedR@20, HitRate@20, MeanHits@20)
Outputs results/e5.csv and prints formatted comparison tables.
"""

import csv
import json
import os
import sys
from pathlib import Path

import numpy as np

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))
sys.path.insert(0, str(BASE_DIR / "data"))

from eval_e2 import TOPICS_50
from load import load_naves_topics

RESULTS_DIR = BASE_DIR / "results"
VECTORS_DIR = BASE_DIR / "vectors"
CHUNKS_DIR = BASE_DIR / "data" / "chunks"


def l2_norm(v: np.ndarray) -> np.ndarray:
    v = v.astype(np.float32)
    norms = np.linalg.norm(v, axis=1, keepdims=True)
    norms = np.maximum(norms, 1e-12)
    return v / norms


def eval_e1_retrieval(query_vecs: np.ndarray, corpus_vecs: np.ndarray, target_indices: np.ndarray) -> dict:
    sims = query_vecs.astype(np.float32) @ corpus_vecs.astype(np.float32).T
    target_scores = sims[np.arange(len(target_indices)), target_indices]
    greater_counts = np.sum(sims > target_scores[:, None], axis=1)
    ranks = greater_counts + 1

    r1 = float(np.mean(ranks <= 1))
    r5 = float(np.mean(ranks <= 5))
    r10 = float(np.mean(ranks <= 10))
    mrr = float(np.mean(1.0 / ranks))
    return {"recall_at_1": round(r1, 4), "recall_at_5": round(r5, 4), "recall_at_10": round(r10, 4), "mrr": round(mrr, 4)}


def eval_e2_topics(query_vecs: np.ndarray, corpus_vecs: np.ndarray, corpus_vids: list[str], topic_targets: list[set[str]], k: int = 20) -> dict:
    c_set = set(corpus_vids)
    c_idx_map = {vid: i for i, vid in enumerate(corpus_vids)}
    sims = query_vecs.astype(np.float32) @ corpus_vecs.astype(np.float32).T

    recalls, capped_recalls, hits = [], [], []
    for i, target_set in enumerate(topic_targets):
        valid = target_set & c_set
        if not valid:
            continue
        row_sims = sims[i]
        top_k_indices = np.argsort(-row_sims)[:k]
        top_vids = {corpus_vids[idx] for idx in top_k_indices}
        n_hits = len(top_vids & valid)
        recalls.append(n_hits / len(valid))
        capped_recalls.append(n_hits / min(len(valid), k))
        hits.append(1.0 if n_hits > 0 else 0.0)

    return {
        "recall_at_20": round(float(np.mean(recalls)), 4),
        "recall_at_20_capped": round(float(np.mean(capped_recalls)), 4),
        "hit_rate_at_20": round(float(np.mean(hits)), 4),
        "mean_hits_at_20": round(float(np.mean([r * len(topic_targets[i] & c_set) for i, r in enumerate(recalls)])), 2),
    }


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    with open(CHUNKS_DIR / "queries_bundle.json", encoding="utf-8") as f:
        q_bundle = json.load(f)

    naves = load_naves_topics()
    topic_targets = [set(naves[t[0]]) for t in TOPICS_50]

    sampled_2011_osis = q_bundle["e5_sampled_2011_osis"]
    sampled_1908_osis = q_bundle["e5_sampled_1908_osis"]

    with open(CHUNKS_DIR / "revised-karoli-2011__xlmr.json", encoding="utf-8") as f:
        k2011_chunks = json.load(f)["verse"]
    with open(CHUNKS_DIR / "bsb__xlmr.json", encoding="utf-8") as f:
        bsb_chunks = json.load(f)["verse"]

    k2011_vids = [c["verse_ids"][0] for c in k2011_chunks]
    bsb_vids = [c["verse_ids"][0] for c in bsb_chunks]
    k2011_map = {vid: i for i, vid in enumerate(k2011_vids)}
    bsb_map = {vid: i for i, vid in enumerate(bsb_vids)}

    k1908_vids = q_bundle["e5_1908_all_osis"]
    k1908_map = {vid: i for i, vid in enumerate(k1908_vids)}

    target_idx_bsb_from_2011 = np.array([bsb_map[vid] for vid in sampled_2011_osis])
    target_idx_2011_from_bsb = np.array([k2011_map[vid] for vid in sampled_2011_osis])
    target_idx_bsb_from_1908 = np.array([bsb_map[vid] for vid in sampled_1908_osis])
    target_idx_1908_from_bsb = np.array([k1908_map[vid] for vid in sampled_1908_osis])

    model_eval_configs = [
        ("M1", "bge-m3", 1024),
        ("M4", "multilingual-e5-large", 1024),
        ("M5", "qwen3-embedding-0.6b", 1024),
        ("M6 (2560d)", "qwen3-embedding-4b", 2560),
        ("M6 (1536d)", "qwen3-embedding-4b", 1536),
        ("M6 (1024d)", "qwen3-embedding-4b", 1024),
    ]
    if (VECTORS_DIR / "qwen3-embedding-8b").exists():
        model_eval_configs.append(("M7", "qwen3-embedding-8b", 4096))

    rows = []
    print("\n=== Experiment E5: Revised Károli 2011 vs Károli 1908 Baseline ===")

    for m_label, m_slug, dim in model_eval_configs:
        m_dir = VECTORS_DIR / m_slug
        q_dir = m_dir / "queries"

        # Load raw vectors and truncate/renormalise if needed
        v_2011 = np.load(m_dir / "revised-karoli-2011" / "verse" / "vectors.npy")[:, :dim]
        v_2011 = l2_norm(v_2011)

        v_bsb = np.load(m_dir / "bsb" / "verse" / "vectors.npy")[:, :dim]
        v_bsb = l2_norm(v_bsb)

        v_1908 = np.load(q_dir / "karoli_1908_verse_passage.npy")[:, :dim]
        v_1908 = l2_norm(v_1908)

        # Queries
        q_hu_2011 = np.load(q_dir / "e5_sampled_2011_hu_query.npy")[:, :dim]
        q_hu_2011 = l2_norm(q_hu_2011)

        q_en_2011 = np.load(q_dir / "e5_sampled_2011_en_query.npy")[:, :dim]
        q_en_2011 = l2_norm(q_en_2011)

        q_hu_1908 = np.load(q_dir / "e5_sampled_1908_hu_query.npy")[:, :dim]
        q_hu_1908 = l2_norm(q_hu_1908)

        q_en_1908 = np.load(q_dir / "e5_sampled_1908_en_query.npy")[:, :dim]
        q_en_1908 = l2_norm(q_en_1908)

        q_topics_hu = np.load(q_dir / "e2_topics_hu.npy")[:, :dim]
        q_topics_hu = l2_norm(q_topics_hu)

        # 1. E1 hu -> en
        res_e1_hu_en_2011 = eval_e1_retrieval(q_hu_2011, v_bsb, target_idx_bsb_from_2011)
        res_e1_hu_en_1908 = eval_e1_retrieval(q_hu_1908, v_bsb, target_idx_bsb_from_1908)

        # 2. E1 en -> hu
        res_e1_en_hu_2011 = eval_e1_retrieval(q_en_2011, v_2011, target_idx_2011_from_bsb)
        res_e1_en_hu_1908 = eval_e1_retrieval(q_en_1908, v_1908, target_idx_1908_from_bsb)

        # 3. E2 hu_topic -> hu_verses
        res_e2_hu_hu_2011 = eval_e2_topics(q_topics_hu, v_2011, k2011_vids, topic_targets)
        res_e2_hu_hu_1908 = eval_e2_topics(q_topics_hu, v_1908, k1908_vids, topic_targets)

        # 4. E2 hu_topic -> en_verses
        res_e2_hu_en = eval_e2_topics(q_topics_hu, v_bsb, bsb_vids, topic_targets)

        for text_ver, e1_hu_en, e1_en_hu, e2_hu_hu in [
            ("Revised Károli 2011", res_e1_hu_en_2011, res_e1_en_hu_2011, res_e2_hu_hu_2011),
            ("Károli 1908 (baseline)", res_e1_hu_en_1908, res_e1_en_hu_1908, res_e2_hu_hu_1908),
        ]:
            row = {
                "model": m_label,
                "dim": dim,
                "hungarian_text": text_ver,
                "e1_hu_to_en_r1": e1_hu_en["recall_at_1"],
                "e1_hu_to_en_r5": e1_hu_en["recall_at_5"],
                "e1_hu_to_en_r10": e1_hu_en["recall_at_10"],
                "e1_hu_to_en_mrr": e1_hu_en["mrr"],
                "e1_en_to_hu_r1": e1_en_hu["recall_at_1"],
                "e1_en_to_hu_r5": e1_en_hu["recall_at_5"],
                "e1_en_to_hu_r10": e1_en_hu["recall_at_10"],
                "e1_en_to_hu_mrr": e1_en_hu["mrr"],
                "e2_hu_to_hu_r20": e2_hu_hu["recall_at_20"],
                "e2_hu_to_hu_capped_r20": e2_hu_hu["recall_at_20_capped"],
                "e2_hu_to_hu_hitrate20": e2_hu_hu["hit_rate_at_20"],
                "e2_hu_to_en_r20": res_e2_hu_en["recall_at_20"],
                "e2_hu_to_en_capped_r20": res_e2_hu_en["recall_at_20_capped"],
                "e2_hu_to_en_hitrate20": res_e2_hu_en["hit_rate_at_20"],
            }
            rows.append(row)
            print(
                f"  [{m_label:14s} | {text_ver:24s}] "
                f"E1 hu->en R@1={e1_hu_en['recall_at_1']:.4f} MRR={e1_hu_en['mrr']:.4f} | "
                f"E1 en->hu R@1={e1_en_hu['recall_at_1']:.4f} MRR={e1_en_hu['mrr']:.4f} | "
                f"E2 hu->hu CappedR@20={e2_hu_hu['recall_at_20_capped']:.4f}"
            )

    out_csv = RESULTS_DIR / "e5.csv"
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"\nSaved E5 results to {out_csv}")


if __name__ == "__main__":
    main()
