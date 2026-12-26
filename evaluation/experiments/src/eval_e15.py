#!/usr/bin/env python3
"""Experiment E15: Thematic Parallels by Hops.

Evaluates thematic parallel retrieval methods on the 30 ground truth thematic pairs
in evaluation/experiments/questions/thematic_parallels.csv (zero or near-zero shared Strong's numbers):
1. Graph Hop (OpenBible cross-references 1-hop, ranked by vote count)
2. Graph Hop (OpenBible cross-references 2-hop, propagated weight)
3. Translation Hop (BSB verse vector nearest neighbours with BAAI/bge-m3)
4. Combined Hop (RRF fusion of Graph Hop and Translation Hop)

Outputs:
- results/e15.csv
"""

import csv
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

BASE_DIR = Path(__file__).resolve().parent.parent
QUESTIONS_PATH = BASE_DIR / "questions" / "thematic_parallels.csv"
OPENBIBLE_PATH = BASE_DIR / "data" / "processed" / "cross_references.json"
BSB_CHUNKS_PATH = BASE_DIR / "vectors" / "bge-m3" / "bsb" / "verse" / "chunks.parquet"
BSB_VECS_PATH = BASE_DIR / "vectors" / "bge-m3" / "bsb" / "verse" / "vectors.npy"

RESULTS_DIR = BASE_DIR / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)
ROOT_RESULTS = RESULTS_DIR
ROOT_RESULTS.mkdir(parents=True, exist_ok=True)


def rrf_fuse(lists, weights=None, k=60):
    if weights is None:
        weights = [1.0] * len(lists)
    s = defaultdict(float)
    for lst, wt in zip(lists, weights):
        for i, item in enumerate(lst):
            s[item] += wt / (k + i + 1)
    return sorted(s.keys(), key=lambda x: -s[x])


def main():
    print("=== Experiment E15: Thematic Parallels by Hops ===", flush=True)

    # 1. Load pairs
    with open(QUESTIONS_PATH, encoding="utf-8") as f:
        pairs = list(csv.DictReader(f))
    n_pairs = len(pairs)
    print(f"Loaded {n_pairs} thematic parallel pairs from {QUESTIONS_PATH.name}.")

    # 2. Load OpenBible graph
    with open(OPENBIBLE_PATH, encoding="utf-8") as f:
        ob = json.load(f)
    print(f"Loaded OpenBible graph with {len(ob)} source verses.")

    # 3. Check OpenBible overlap
    overlap_pairs = 0
    for p in pairs:
        src = p["query_verse"]
        targets = set(p["target_verses"].split(";"))
        if src in ob:
            ob_targets = set(ob[src].keys())
            if targets & ob_targets:
                overlap_pairs += 1
    print(f"Pairs with direct target in OpenBible: {overlap_pairs} / {n_pairs} ({overlap_pairs / n_pairs * 100:.1f}%)")

    # 4. Load BSB verse vectors for Translation Hop
    print("Loading BSB verse vectors for Translation Hop...", flush=True)
    bsb_chunks = pq.read_table(BSB_CHUNKS_PATH).to_pylist()
    bsb_v = np.load(BSB_VECS_PATH)
    norm = np.linalg.norm(bsb_v, axis=1, keepdims=True)
    bsb_v = bsb_v / np.maximum(norm, 1e-12)

    v2idx = {c["verse_ids"][0]: i for i, c in enumerate(bsb_chunks)}

    # Evaluate methods
    methods = ["graph_1hop", "graph_2hop", "translation_hop", "combined_both"]
    hits10 = {m: 0 for m in methods}
    hits5 = {m: 0 for m in methods}
    mrr_sum = {m: 0.0 for m in methods}

    per_pair_results = []

    for p in pairs:
        pid = p["parallel_id"]
        src = p["query_verse"]
        targets = set(p["target_verses"].split(";"))
        theme = p["theme"]

        ranked_lists = {}

        # A. Graph 1-hop
        if src in ob:
            # Positive votes ranked descending
            r1 = [v for v, votes in sorted(ob[src].items(), key=lambda x: -x[1]) if v != src]
        else:
            r1 = []
        ranked_lists["graph_1hop"] = r1

        # B. Graph 2-hop
        scores2 = defaultdict(float)
        if src in ob:
            for v1, w1 in ob[src].items():
                if v1 != src and w1 > 0:
                    scores2[v1] += float(w1)
                    if v1 in ob:
                        for v2, w2 in ob[v1].items():
                            if v2 != src and w2 > 0:
                                scores2[v2] += math.sqrt(float(w1 * w2))
        r2 = [v for v, sc in sorted(scores2.items(), key=lambda x: -x[1])]
        ranked_lists["graph_2hop"] = r2

        # C. Translation Hop (BSB verse nearest neighbours)
        if src in v2idx:
            s_idx = v2idx[src]
            sims = bsb_v @ bsb_v[s_idx]
            sims[s_idx] = -1.0  # exclude self
            top_k_idx = np.argsort(-sims)[:50]
            r_trans = [bsb_chunks[idx]["verse_ids"][0] for idx in top_k_idx]
        else:
            r_trans = []
        ranked_lists["translation_hop"] = r_trans

        # D. Combined Hop (RRF fusion of graph 1-hop and translation hop)
        r_comb = rrf_fuse([r1, r_trans], weights=[1.0, 1.0])
        ranked_lists["combined_both"] = r_comb

        pair_summary = {"parallel_id": pid, "query_verse": src, "theme": theme}
        for m in methods:
            rl = ranked_lists[m]
            top10 = rl[:10]
            top5 = rl[:5]

            h10 = 1 if any(v in targets for v in top10) else 0
            h5 = 1 if any(v in targets for v in top5) else 0
            rr = next((1.0 / (i + 1) for i, v in enumerate(top10) if v in targets), 0.0)

            hits10[m] += h10
            hits5[m] += h5
            mrr_sum[m] += rr

            pair_summary[f"{m}_hit10"] = h10

        per_pair_results.append(pair_summary)

    # Output rows
    rows = []
    print("\n--- E15 Results ---")
    for m in methods:
        h10_rate = hits10[m] / n_pairs
        h5_rate = hits5[m] / n_pairs
        mrr = mrr_sum[m] / n_pairs
        print(f"Method: {m:<16} Hits@10: {hits10[m]:2d}/{n_pairs} ({h10_rate:.4f})  Hits@5: {hits5[m]:2d}/{n_pairs} ({h5_rate:.4f})  MRR: {mrr:.4f}")
        rows.append({
            "method": m,
            "n_pairs": n_pairs,
            "openbible_direct_overlap": overlap_pairs,
            "hits_at_10": hits10[m],
            "hit_rate_at_10": round(h10_rate, 4),
            "hits_at_5": hits5[m],
            "hit_rate_at_5": round(h5_rate, 4),
            "mrr": round(mrr, 4),
            "meets_threshold_10_of_30": "yes" if hits10[m] >= 10 else "no",
        })

    # Save e15.csv
    out_csv = RESULTS_DIR / "e15.csv"
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "method", "n_pairs", "openbible_direct_overlap",
            "hits_at_10", "hit_rate_at_10", "hits_at_5", "hit_rate_at_5",
            "mrr", "meets_threshold_10_of_30"
        ])
        writer.writeheader()
        writer.writerows(rows)

    with open(ROOT_RESULTS / "e15.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "method", "n_pairs", "openbible_direct_overlap",
            "hits_at_10", "hit_rate_at_10", "hits_at_5", "hit_rate_at_5",
            "mrr", "meets_threshold_10_of_30"
        ])
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nSaved {len(rows)} rows to {out_csv} and {ROOT_RESULTS / 'e15.csv'}.")


if __name__ == "__main__":
    main()
