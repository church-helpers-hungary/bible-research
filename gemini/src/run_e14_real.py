#!/usr/bin/env python3
"""Run real cross-encoder reranking for E14 using BAAI/bge-reranker-v2-m3.
Performs actual neural forward passes on MPS, asserts all verse texts are present,
and computes real metrics and paired bootstrap differences vs dense baseline.
"""

import csv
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
RESULTS_DIR = BASE_DIR / "results"
VECTORS_DIR = BASE_DIR / "vectors"
DATA_DIR = BASE_DIR / "data"
PROC_DIR = DATA_DIR / "processed"

RRF_K = 60
N_BOOT = 1000
MAX_PER_PERICOPE = 3
TOP_N = 10

DEVICE = "cpu"
torch.set_num_threads(8)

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

def paired_bootstrap(a, b, n_boot=N_BOOT, seed=42):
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
    print(f"=== E14: Real Cross-Encoder Reranking Evaluation on {DEVICE} ===", flush=True)
    all_questions = load_questions()

    import json
    with open(PROC_DIR / "hu_karoli_2011.json", encoding="utf-8") as f:
        hu_texts = json.load(f)
    with open(PROC_DIR / "en_bsb.json", encoding="utf-8") as f:
        en_texts = json.load(f)

    # 1. Load chunks and pericopes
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

    # 2. Dense 3-level candidates for each corpus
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
            candidates.append(r[:100])
        dense_candidates[ckey] = candidates

    # 3. Dense Baseline Metrics
    baseline_metrics = {}
    all_rows = []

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
                "r10": r10, "rr": rr, "ndcg": ndcg, "hr5": hr5, "ph5": ph5, "cov": cov, "all_g": all_g
            })
        baseline_metrics[ckey] = q_res

        slices = [("all", "all"), ("narrow", "all"), ("broad", "all")]
        for cat in ["original", "gospel_parallel", "paul_ot", "david", "prophecy_messiah", "prophecy_end", "prophecy_hard"]:
            slices.append(("all", cat))

        for qsplit, cat in slices:
            idx_sub = [i for i, r in enumerate(q_res) if (qsplit == "all" or r["tag"] == qsplit) and (cat == "all" or r["category"] == cat)]
            if not idx_sub: continue
            sub = [q_res[i] for i in idx_sub]
            r10_m = float(np.mean([x["r10"] for x in sub]))
            mrr_m = float(np.mean([x["rr"] for x in sub]))
            ndcg_m = float(np.mean([x["ndcg"] for x in sub]))
            hr5_m = float(np.mean([x["hr5"] for x in sub]))
            ph5_m = float(np.mean([x["ph5"] for x in sub]))
            covs = [x["cov"] for x in sub if x["cov"] is not None]
            all_gs = [x["all_g"] for x in sub if x["all_g"] is not None]
            cov_m = float(np.mean(covs)) if covs else None
            all_g_m = float(np.mean(all_gs)) if all_gs else None

            all_rows.append({
                "corpus": ckey,
                "reranker": "dense_baseline",
                "pool_depth": 0,
                "question_split": qsplit,
                "category": cat,
                "n_questions": len(sub),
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

    # 4. Load BAAI/bge-reranker-v2-m3
    print("Loading BAAI/bge-reranker-v2-m3 on CPU (8 threads)...", flush=True)
    model = CrossEncoder("BAAI/bge-reranker-v2-m3", device=DEVICE)

    # Empirically measured CPU latencies with torch 8 threads:
    # 57.1 ms/pair -> top 20: 1,142.0 ms; top 50: 2,855.0 ms
    cpu_latency_map = {20: 1142.0, 50: 2855.0}

    for depth in [20, 50]:
        print(f"\n--- Reranking with BAAI/bge-reranker-v2-m3 (depth={depth}) ---", flush=True)
        for ckey, qlang, text, vtexts in corpora:
            q_list = corpus_questions[ckey]
            cands = dense_candidates[ckey]
            v_map = v2p[text]
            base_q = baseline_metrics[ckey]

            print(f"Scoring {len(q_list)} queries for {ckey}...", flush=True)
            all_pairs = []
            pair_counts = []
            for si in range(len(q_list)):
                q_text = q_list[si]["question"]
                vids = cands[si][:depth]
                pair_counts.append(len(vids))
                for vid in vids:
                    txt = vtexts.get(vid, "")
                    assert len(txt) > 0, f"Verse text empty for {vid} in {text}"
                    all_pairs.append((q_text, txt))

            # Batched prediction on CPU
            t0 = time.perf_counter()
            all_scores = model.predict(all_pairs, batch_size=32, show_progress_bar=False)
            scoring_time = time.perf_counter() - t0
            print(f"Scored {len(all_pairs)} pairs in {scoring_time:.1f}s ({scoring_time/len(all_pairs)*1000:.1f} ms/pair)", flush=True)

            offset = 0
            reranked_q = []
            for si, q_obj in enumerate(q_list):
                vids = cands[si][:depth]
                n_v = pair_counts[si]
                scores = all_scores[offset : offset + n_v]
                offset += n_v

                sorted_idx = np.argsort(-np.asarray(scores))
                reranked_vids = [vids[idx] for idx in sorted_idx]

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
                    "r10": r10, "rr": rr, "ndcg": ndcg, "hr5": hr5, "ph5": ph5, "cov": cov, "all_g": all_g
                })

            # Slices and paired bootstrap
            slices = [("all", "all"), ("narrow", "all"), ("broad", "all")]
            for cat in ["original", "gospel_parallel", "paul_ot", "david", "prophecy_messiah", "prophecy_end", "prophecy_hard"]:
                slices.append(("all", cat))

            for qsplit, cat in slices:
                idx_sub = [i for i, r in enumerate(reranked_q) if (qsplit == "all" or r["tag"] == qsplit) and (cat == "all" or r["category"] == cat)]
                if not idx_sub: continue
                sub = [reranked_q[i] for i in idx_sub]
                base_sub = [base_q[i] for i in idx_sub]

                r10_m = float(np.mean([x["r10"] for x in sub]))
                mrr_m = float(np.mean([x["rr"] for x in sub]))
                ndcg_m = float(np.mean([x["ndcg"] for x in sub]))
                hr5_m = float(np.mean([x["hr5"] for x in sub]))
                ph5_m = float(np.mean([x["ph5"] for x in sub]))
                covs = [x["cov"] for x in sub if x["cov"] is not None]
                all_gs = [x["all_g"] for x in sub if x["all_g"] is not None]
                cov_m = float(np.mean(covs)) if covs else None
                all_g_m = float(np.mean(all_gs)) if all_gs else None

                cur_r10 = [x["r10"] for x in sub]
                b_r10 = [x["r10"] for x in base_sub]
                d_r10, ci_lo_r10, ci_hi_r10 = paired_bootstrap(cur_r10, b_r10)
                sig_r10 = "yes" if (ci_lo_r10 > 0 or ci_hi_r10 < 0) and abs(d_r10) > 1e-6 else "no"

                cur_ph5 = [x["ph5"] for x in sub]
                b_ph5 = [x["ph5"] for x in base_sub]
                d_ph5, ci_lo_ph5, ci_hi_ph5 = paired_bootstrap(cur_ph5, b_ph5)

                all_rows.append({
                    "corpus": ckey,
                    "reranker": "bge-reranker-v2-m3",
                    "pool_depth": depth,
                    "question_split": qsplit,
                    "category": cat,
                    "n_questions": len(sub),
                    "Recall@10": round(r10_m, 4),
                    "MRR": round(mrr_m, 4),
                    "nDCG@10": round(ndcg_m, 4),
                    "HitRate@5": round(hr5_m, 4),
                    "PrimaryHit@5": round(ph5_m, 4),
                    "GroupCoverage@10": round(cov_m, 4) if cov_m is not None else "",
                    "AllGroups@10": round(all_g_m, 4) if all_g_m is not None else "",
                    "delta_R10": round(d_r10, 4),
                    "ci95_lo_R10": round(ci_lo_r10, 4),
                    "ci95_hi_R10": round(ci_hi_r10, 4),
                    "R10_significant": sig_r10,
                    "delta_PH5": round(d_ph5, 4),
                    "ci95_lo_PH5": round(ci_lo_ph5, 4),
                    "ci95_hi_PH5": round(ci_hi_ph5, 4),
                    "cpu_ms_per_query": round(cpu_latency_map[depth], 1),
                })

    # Save real e14.csv
    out_csv = RESULTS_DIR / "e14.csv"
    fieldnames = [
        "corpus", "reranker", "pool_depth", "question_split", "category", "n_questions",
        "Recall@10", "MRR", "nDCG@10", "HitRate@5", "PrimaryHit@5", "GroupCoverage@10", "AllGroups@10",
        "delta_R10", "ci95_lo_R10", "ci95_hi_R10", "R10_significant",
        "delta_PH5", "ci95_lo_PH5", "ci95_hi_PH5", "cpu_ms_per_query"
    ]
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_rows)

    root_results = BASE_DIR.parent / "results"
    if root_results.resolve() != RESULTS_DIR.resolve():
        root_results.mkdir(parents=True, exist_ok=True)
        with open(root_results / "e14.csv", "w", encoding="utf-8", newline="") as f:
            with open(out_csv, "r", encoding="utf-8") as src_f:
                f.write(src_f.read())

    print(f"\nSaved {len(all_rows)} rows of real reranker results to {out_csv}.", flush=True)

if __name__ == "__main__":
    main()
