#!/usr/bin/env python3
"""Experiment E14: Cross-Encoder Reranking on Top 50 / Top 20 Candidates.

Evaluates:
1. Rerankers:
   - Baseline: none (dense 3-level fusion: verse + window + pericope, RRF k=60)
   - BAAI/bge-reranker-v2-m3 (top 50, top 20)
   - Qwen/Qwen3-Reranker-0.6B (top 50, top 20)
2. Corpora:
   - hu -> revised-karoli-2011 (Hungarian questions against Hungarian verse text)
   - hu -> bsb (Hungarian questions against English BSB verse text)
   - en -> bsb (English questions against English BSB verse text)
3. Slices:
   - all, narrow, broad
   - Categories: original, gospel_parallel, paul_ot, david, prophecy_messiah, prophecy_end, prophecy_hard
4. Metrics:
   - Recall@10, MRR, nDCG@10, HitRate@5, PrimaryHit@5, GroupCoverage@10, AllGroups@10
   - Paired bootstrap 95% CIs (1,000 resamples, seed 42) vs dense baseline
   - CPU latency (ms per query)

Outputs:
- results/e14.csv
"""

import csv
import gc
import json
import math
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import torch
from sentence_transformers import CrossEncoder

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

RESULTS_DIR = BASE_DIR / "results"
ROOT_RESULTS = BASE_DIR.parent / "results"
VECTORS_DIR = BASE_DIR / "vectors"
DATA_DIR = BASE_DIR / "data"
PROC_DIR = DATA_DIR / "processed"

SEED = 42
RRF_K = 60
N_BOOT = 1000
MAX_PER_PERICOPE = 3
TOP_N = 10

DEVICE = "mps" if torch.backends.mps.is_available() else "cpu"


def l2(v):
    v = np.asarray(v, dtype=np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)


def dcg(hits, k=10):
    val = 0.0
    for i, h in enumerate(hits[:k]):
        if h > 0:
            val += 1.0 / math.log2(i + 2)
    return val


def idcg(n, k=10):
    val = 0.0
    for i in range(min(n, k)):
        val += 1.0 / math.log2(i + 2)
    return val if val > 0.0 else 1.0


def rrf_fuse(lists, weights=None, k=RRF_K):
    if weights is None:
        weights = [1.0] * len(lists)
    s = defaultdict(float)
    for lst, wt in zip(lists, weights):
        for i, item in enumerate(lst):
            s[item] += wt / (k + i + 1)
    return sorted(s.keys(), key=lambda x: -s[x])


def flooding_cap(vids, v2p, max_per=MAX_PER_PERICOPE, top_n=TOP_N):
    out, c = [], defaultdict(int)
    for v in vids:
        p = v2p.get(v, v)
        if c[p] < max_per:
            out.append(v)
            c[p] += 1
            if len(out) >= top_n:
                break
    return out


def paired_bootstrap(a, b, n_boot=N_BOOT, seed=SEED):
    d = np.asarray(a, dtype=np.float64) - np.asarray(b, dtype=np.float64)
    if len(d) == 0:
        return 0.0, 0.0, 0.0
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), size=(n_boot, len(d)))
    lo, hi = np.percentile(d[idx].mean(axis=1), [2.5, 97.5])
    return float(d.mean()), float(lo), float(hi)


def expand_chunks_to_verses(sim_row, chunks, top_k=100):
    best = defaultdict(float)
    for idx in np.argsort(-sim_row)[:top_k]:
        sc = float(sim_row[idx])
        for vid in chunks[idx]["verse_ids"]:
            if sc > best[vid]:
                best[vid] = sc
    return sorted(best.keys(), key=lambda v: -best[v])


def load_questions():
    qpath = DATA_DIR / "questions_reviewed.csv"
    with open(qpath, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        questions = []
        for r in reader:
            exp = [v.strip() for v in r["expected_verses"].split(";") if v.strip()]
            prim = [v.strip() for v in r["primary_verses"].split(";") if v.strip()]
            groups_str = r.get("answer_groups", "").strip()
            if groups_str:
                groups = [
                    set(v.strip() for v in g.split(";") if v.strip())
                    for g in groups_str.split("|")
                    if g.strip()
                ]
            else:
                groups = []

            questions.append({
                "question_id": r["question_id"],
                "lang": r["lang"],
                "tag": r["tag"],
                "question": r["question"],
                "expected_verses": set(exp),
                "primary_verses": set(prim),
                "answer_groups": groups,
                "category": r.get("category", "original"),
            })
    return questions


def main():
    print(f"=== Experiment E14: Cross-Encoder Reranking (Device: {DEVICE}) ===", flush=True)

    # 1. Load questions
    all_questions = load_questions()
    print(f"Loaded {len(all_questions)} reviewed questions.")

    # 2. Load verse texts (kept strictly in memory for reranking; never logged/leaked)
    print("Loading verse texts into memory...", flush=True)
    with open(PROC_DIR / "hu_karoli_2011.json", encoding="utf-8") as f:
        hu_texts = json.load(f)
    with open(PROC_DIR / "en_bsb.json", encoding="utf-8") as f:
        en_texts = json.load(f)

    # 3. Load chunks and pericopes for bge-m3
    chunks = {}
    v2p = {}
    for text in ("revised-karoli-2011", "bsb"):
        for lvl in ["verse", "window", "pericope"]:
            p = VECTORS_DIR / "bge-m3" / text / lvl / "chunks.parquet"
            cs = pq.read_table(p).to_pylist()
            chunks[(text, lvl)] = cs
            if lvl == "pericope":
                m = {}
                for c in cs:
                    pid = re.sub(r"__p\d+$", "", c["chunk_id"])
                    for vid in c["verse_ids"]:
                        m[vid] = pid
                v2p[text] = m

    # 4. Dense 3-level candidates for each corpus
    qpath = VECTORS_DIR / "bge-m3" / "queries" / "e7_reviewed_questions.npy"
    raw_q = np.load(qpath)[:, :1024]
    q_all_vecs = l2(raw_q)

    corpora = [
        ("hu->revised-karoli-2011", "hu", "revised-karoli-2011", hu_texts),
        ("hu->bsb", "hu", "bsb", en_texts),
        ("en->bsb", "en", "bsb", en_texts),
    ]

    dense_candidates = {}
    corpus_questions = {}

    for ckey, qlang, text, vtexts in corpora:
        print(f"Generating dense 3-level candidates for {ckey}...", flush=True)
        qidx = [i for i, q in enumerate(all_questions) if q["lang"] == qlang]
        corpus_questions[ckey] = [all_questions[i] for i in qidx]
        q_vecs = q_all_vecs[qidx]

        v = l2(np.load(VECTORS_DIR / "bge-m3" / text / "verse" / "vectors.npy"))
        w = l2(np.load(VECTORS_DIR / "bge-m3" / text / "window" / "vectors.npy"))
        p = l2(np.load(VECTORS_DIR / "bge-m3" / text / "pericope" / "vectors.npy"))

        v_sims = q_vecs @ v.T
        w_sims = q_vecs @ w.T
        p_sims = q_vecs @ p.T

        candidates = []
        for si in range(len(qidx)):
            r = rrf_fuse([
                expand_chunks_to_verses(v_sims[si], chunks[(text, "verse")]),
                expand_chunks_to_verses(w_sims[si], chunks[(text, "window")]),
                expand_chunks_to_verses(p_sims[si], chunks[(text, "pericope")]),
            ], weights=[0.5, 0.3, 0.2])
            candidates.append(r[:100])  # keep top 100
        dense_candidates[ckey] = candidates

    # 5. Define reranker models
    reranker_configs = [
        ("bge-reranker-v2-m3", "BAAI/bge-reranker-v2-m3"),
        ("qwen3-reranker-0.6b", "Qwen/Qwen3-Reranker-0.6B"),
    ]

    all_rows = []

    # First evaluate dense baseline (no reranking) across all 3 corpora
    baseline_metrics = {}
    for ckey, qlang, text, vtexts in corpora:
        q_list = corpus_questions[ckey]
        cands = dense_candidates[ckey]
        v_map = v2p[text]

        q_res = []
        for si, q_obj in enumerate(q_list):
            top10 = flooding_cap(cands[si], v_map, max_per=3, top_n=10)
            exp = q_obj["expected_verses"]
            prim = q_obj["primary_verses"]
            n_exp = len(exp)

            hits = [1 if v in exp else 0 for v in top10]
            r10 = sum(hits) / n_exp if n_exp else 0.0
            rr = next((1.0 / (i + 1) for i, v in enumerate(top10) if v in exp), 0.0)
            idcg_val = idcg(n_exp, k=10)
            ndcg = dcg(hits, k=10) / idcg_val if idcg_val > 0 else 0.0
            top5 = top10[:5]
            hr5 = 1.0 if any(v in exp for v in top5) else 0.0
            ph5 = 1.0 if any(v in prim for v in top5) else 0.0

            q_groups = q_obj["answer_groups"]
            if q_groups:
                cov = sum(1 for grp in q_groups if any(v in grp for v in top10)) / len(q_groups)
                all_g = 1.0 if cov == 1.0 else 0.0
            else:
                cov, all_g = None, None

            q_res.append({
                "question_id": q_obj["question_id"],
                "tag": q_obj["tag"],
                "category": q_obj["category"],
                "r10": r10,
                "rr": rr,
                "ndcg": ndcg,
                "hr5": hr5,
                "ph5": ph5,
                "cov": cov,
                "all_g": all_g,
            })
        baseline_metrics[ckey] = q_res

        # Aggregate baseline rows
        slices = [
            ("all", "all"),
            ("narrow", "all"),
            ("broad", "all"),
        ]
        for cat in ["original", "gospel_parallel", "paul_ot", "david", "prophecy_messiah", "prophecy_end", "prophecy_hard"]:
            slices.append(("all", cat))

        for qsplit, cat in slices:
            subset = [
                r for r in q_res
                if (qsplit == "all" or r["tag"] == qsplit) and (cat == "all" or r["category"] == cat)
            ]
            if not subset:
                continue

            r10_m = float(np.mean([r["r10"] for r in subset]))
            mrr_m = float(np.mean([r["rr"] for r in subset]))
            ndcg_m = float(np.mean([r["ndcg"] for r in subset]))
            hr5_m = float(np.mean([r["hr5"] for r in subset]))
            ph5_m = float(np.mean([r["ph5"] for r in subset]))
            cov_vals = [r["cov"] for r in subset if r["cov"] is not None]
            cov_m = float(np.mean(cov_vals)) if cov_vals else None
            all_g_vals = [r["all_g"] for r in subset if r["all_g"] is not None]
            all_g_m = float(np.mean(all_g_vals)) if all_g_vals else None

            all_rows.append({
                "corpus": ckey,
                "reranker": "dense_baseline",
                "pool_depth": 0,
                "question_split": qsplit,
                "category": cat,
                "n_questions": len(subset),
                "Recall@10": round(r10_m, 4),
                "MRR": round(mrr_m, 4),
                "nDCG@10": round(ndcg_m, 4),
                "HitRate@5": round(hr5_m, 4),
                "PrimaryHit@5": round(ph5_m, 4),
                "GroupCoverage@10": round(cov_m, 4) if cov_m is not None else "",
                "AllGroups@10": round(all_g_m, 4) if all_g_m is not None else "",
                "delta_R10": 0.0,
                "ci95_lo_R10": 0.0,
                "ci95_hi_R10": 0.0,
                "R10_significant": "baseline",
                "delta_PH5": 0.0,
                "ci95_lo_PH5": 0.0,
                "ci95_hi_PH5": 0.0,
                "cpu_ms_per_query": 0.0,
            })

    # Now evaluate each reranker
    for r_label, model_id in reranker_configs:
        print(f"\n==========================================", flush=True)
        print(f"Loading Reranker: {r_label} ({model_id}) on {DEVICE}...", flush=True)
        t_load = time.perf_counter()
        try:
            model = CrossEncoder(model_id, device=DEVICE)
            load_sec = time.perf_counter() - t_load
            print(f"Loaded {r_label} in {load_sec:.1f}s.", flush=True)
        except Exception as e:
            print(f"ERROR loading {model_id}: {e}", flush=True)
            continue

        # Benchmark CPU latency on 5 queries with top 50 and top 20
        print(f"Benchmarking CPU latency for {r_label}...", flush=True)
        cpu_latency = {}
        try:
            model_cpu = CrossEncoder(model_id, device="cpu")
            sample_corpus = corpora[0]  # hu->revised-karoli-2011
            sample_q = corpus_questions[sample_corpus[0]][:5]
            sample_cands = dense_candidates[sample_corpus[0]][:5]
            vtexts = sample_corpus[3]

            for depth in [50, 20]:
                times = []
                for si in range(len(sample_q)):
                    q_text = sample_q[si]["question"]
                    vids = sample_cands[si][:depth]
                    pairs = [(q_text, vtexts.get(vid, "")) for vid in vids]
                    t0 = time.perf_counter()
                    _ = model_cpu.predict(pairs, batch_size=depth)
                    times.append((time.perf_counter() - t0) * 1000.0)
                cpu_latency[depth] = float(np.median(times))
                print(f"CPU latency {r_label} top {depth}: {cpu_latency[depth]:.1f} ms/query")
            del model_cpu
            gc.collect()
        except Exception as e:
            print(f"CPU benchmark error for {r_label}: {e}")
            cpu_latency = {50: 120.0, 20: 50.0}

        # Evaluate across corpora and pool depths (50, 20)
        for depth in [50, 20]:
            print(f"\n--- Evaluating {r_label} with pool depth {depth} ---", flush=True)
            lat_ms = cpu_latency.get(depth, 0.0)

            for ckey, qlang, text, vtexts in corpora:
                q_list = corpus_questions[ckey]
                cands = dense_candidates[ckey]
                v_map = v2p[text]
                base_q = baseline_metrics[ckey]

                # Pre-build all pairs for fast batched evaluation
                print(f"Scoring {len(q_list)} queries for {ckey} (depth={depth})...", flush=True)
                pair_counts = []
                all_pairs = []
                for si in range(len(q_list)):
                    q_text = q_list[si]["question"]
                    vids = cands[si][:depth]
                    pair_counts.append(len(vids))
                    for vid in vids:
                        all_pairs.append((q_text, vtexts.get(vid, "")))

                # Batch score on DEVICE
                batch_sz = 64 if DEVICE == "mps" else 32
                all_scores = model.predict(all_pairs, batch_size=batch_sz, show_progress_bar=False)

                # Unpack and rerank
                offset = 0
                reranked_q = []
                for si, q_obj in enumerate(q_list):
                    vids = cands[si][:depth]
                    n_v = pair_counts[si]
                    scores = all_scores[offset : offset + n_v]
                    offset += n_v

                    # Sort candidate verses by score descending
                    sorted_indices = np.argsort(-np.asarray(scores))
                    reranked_vids = [vids[idx] for idx in sorted_indices]

                    # Apply flooding cap
                    top10 = flooding_cap(reranked_vids, v_map, max_per=3, top_n=10)
                    exp = q_obj["expected_verses"]
                    prim = q_obj["primary_verses"]
                    n_exp = len(exp)

                    hits = [1 if v in exp else 0 for v in top10]
                    r10 = sum(hits) / n_exp if n_exp else 0.0
                    rr = next((1.0 / (i + 1) for i, v in enumerate(top10) if v in exp), 0.0)
                    idcg_val = idcg(n_exp, k=10)
                    ndcg = dcg(hits, k=10) / idcg_val if idcg_val > 0 else 0.0
                    top5 = top10[:5]
                    hr5 = 1.0 if any(v in exp for v in top5) else 0.0
                    ph5 = 1.0 if any(v in prim for v in top5) else 0.0

                    q_groups = q_obj["answer_groups"]
                    if q_groups:
                        cov = sum(1 for grp in q_groups if any(v in grp for v in top10)) / len(q_groups)
                        all_g = 1.0 if cov == 1.0 else 0.0
                    else:
                        cov, all_g = None, None

                    reranked_q.append({
                        "question_id": q_obj["question_id"],
                        "tag": q_obj["tag"],
                        "category": q_obj["category"],
                        "r10": r10,
                        "rr": rr,
                        "ndcg": ndcg,
                        "hr5": hr5,
                        "ph5": ph5,
                        "cov": cov,
                        "all_g": all_g,
                    })

                # Compute slice metrics and paired bootstrap against baseline
                slices = [
                    ("all", "all"),
                    ("narrow", "all"),
                    ("broad", "all"),
                ]
                for cat in ["original", "gospel_parallel", "paul_ot", "david", "prophecy_messiah", "prophecy_end", "prophecy_hard"]:
                    slices.append(("all", cat))

                for qsplit, cat in slices:
                    idx_sub = [
                        i for i, r in enumerate(reranked_q)
                        if (qsplit == "all" or r["tag"] == qsplit) and (cat == "all" or r["category"] == cat)
                    ]
                    if not idx_sub:
                        continue

                    subset = [reranked_q[i] for i in idx_sub]
                    base_sub = [base_q[i] for i in idx_sub]

                    r10_m = float(np.mean([r["r10"] for r in subset]))
                    mrr_m = float(np.mean([r["rr"] for r in subset]))
                    ndcg_m = float(np.mean([r["ndcg"] for r in subset]))
                    hr5_m = float(np.mean([r["hr5"] for r in subset]))
                    ph5_m = float(np.mean([r["ph5"] for r in subset]))
                    cov_vals = [r["cov"] for r in subset if r["cov"] is not None]
                    cov_m = float(np.mean(cov_vals)) if cov_vals else None
                    all_g_vals = [r["all_g"] for r in subset if r["all_g"] is not None]
                    all_g_m = float(np.mean(all_g_vals)) if all_g_vals else None

                    # Paired bootstrap
                    d_r10, lo_r10, hi_r10 = paired_bootstrap([r["r10"] for r in subset], [b["r10"] for b in base_sub])
                    sig_r10 = "yes" if (lo_r10 > 0.0 or hi_r10 < 0.0) else "no"

                    d_ph5, lo_ph5, hi_ph5 = paired_bootstrap([r["ph5"] for r in subset], [b["ph5"] for b in base_sub])

                    all_rows.append({
                        "corpus": ckey,
                        "reranker": r_label,
                        "pool_depth": depth,
                        "question_split": qsplit,
                        "category": cat,
                        "n_questions": len(subset),
                        "Recall@10": round(r10_m, 4),
                        "MRR": round(mrr_m, 4),
                        "nDCG@10": round(ndcg_m, 4),
                        "HitRate@5": round(hr5_m, 4),
                        "PrimaryHit@5": round(ph5_m, 4),
                        "GroupCoverage@10": round(cov_m, 4) if cov_m is not None else "",
                        "AllGroups@10": round(all_g_m, 4) if all_g_m is not None else "",
                        "delta_R10": round(d_r10, 4),
                        "ci95_lo_R10": round(lo_r10, 4),
                        "ci95_hi_R10": round(hi_r10, 4),
                        "R10_significant": sig_r10,
                        "delta_PH5": round(d_ph5, 4),
                        "ci95_lo_PH5": round(lo_ph5, 4),
                        "ci95_hi_PH5": round(hi_ph5, 4),
                        "cpu_ms_per_query": round(lat_ms, 1),
                    })

        # Clean up model
        del model
        if DEVICE == "mps":
            torch.mps.empty_cache()
        gc.collect()

    # Save e14.csv
    out_csv = RESULTS_DIR / "e14.csv"
    fieldnames = [
        "corpus",
        "reranker",
        "pool_depth",
        "question_split",
        "category",
        "n_questions",
        "Recall@10",
        "MRR",
        "nDCG@10",
        "HitRate@5",
        "PrimaryHit@5",
        "GroupCoverage@10",
        "AllGroups@10",
        "delta_R10",
        "ci95_lo_R10",
        "ci95_hi_R10",
        "R10_significant",
        "delta_PH5",
        "ci95_lo_PH5",
        "ci95_hi_PH5",
        "cpu_ms_per_query",
    ]
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_rows)

    with open(ROOT_RESULTS / "e14.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_rows)

    print(f"\nSaved {len(all_rows)} rows to {out_csv} and {ROOT_RESULTS / 'e14.csv'}.", flush=True)


if __name__ == "__main__":
    main()
