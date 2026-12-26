#!/usr/bin/env python3
"""
Experiment E8 Evaluation: Original-Language Similarity by Level and Fused.

1. Benchmark: OpenBible Cross-References (votes >= 5, 1,000 queries, seed 42) for:
   - Hebrew OT (wlc)
   - Greek NT (sblgnt)
   - Greek NT + LXX (sblgnt + lxx-swete)
2. Extra set: 30 hand-picked thematic parallels with zero shared Strong's numbers (questions/thematic_parallels.csv).
3. 5 NT -> LXX quotation check pairs against Swete Septuagint.

Variants tested:
- L (Strong's TF-IDF) at verse, window, pericope
- M2 (SPhilBerta) at verse, window, pericope (Greek)
- M3 (BEREL_3.0) at verse, window, pericope (Hebrew)
- M1 (bge-m3) at verse, window, pericope
- Fused RRF:
  * L + M2 (verse level) & (all 3 levels fused)
  * L + M3 (verse level) & (all 3 levels fused)
  * L + M1 (verse level) & (all 3 levels fused)

Outputs results/e8.csv, results/e8_thematic.csv, and results/e8_lxx_quotations.csv.
"""

import csv
import json
import os
import random
import sys
from collections import defaultdict
from pathlib import Path
import pyarrow.parquet as pq
from scipy import sparse

import numpy as np

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))
sys.path.insert(0, str(BASE_DIR / "data"))

from eval_e3 import LXX_CHECK_PAIRS
from load import load_cross_references, osis_sort_key

RESULTS_DIR = BASE_DIR / "results"
VECTORS_DIR = BASE_DIR / "vectors"
CHUNKS_DIR = BASE_DIR / "data" / "chunks"
QUEST_DIR = BASE_DIR / "questions"


def l2_norm(v: np.ndarray) -> np.ndarray:
    v = v.astype(np.float32)
    norms = np.linalg.norm(v, axis=1, keepdims=True)
    norms = np.maximum(norms, 1e-12)
    return v / norms


def rrf_fuse(ranked_lists: list[list[str]], weights: list[float] = None, k: int = 60) -> list[str]:
    if weights is None:
        weights = [1.0] * len(ranked_lists)
    rrf_scores = defaultdict(float)
    for r_list, w in zip(ranked_lists, weights):
        for rank_idx, item in enumerate(r_list):
            rrf_scores[item] += w / (k + rank_idx + 1)
    return sorted(rrf_scores.keys(), key=lambda x: -rrf_scores[x])


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    xrefs_raw = load_cross_references(min_votes=5)

    # 1. Load model chunk metadata and verse indices from parquet
    model_chunks = {}
    vid_to_chunk_idx = {}
    for m_slug in ["tfidf-strongs", "bge-m3", "sphilberta", "berel-3.0"]:
        for text_slug in ["wlc", "sblgnt", "lxx-swete"]:
            for lvl in ["verse", "window", "pericope"]:
                pq_path = VECTORS_DIR / m_slug / text_slug / lvl / "chunks.parquet"
                if pq_path.exists():
                    chunks = pq.read_table(pq_path).to_pylist()
                    model_chunks[(m_slug, text_slug, lvl)] = chunks
                    v2c = defaultdict(list)
                    for c_idx, c in enumerate(chunks):
                        for vid in c["verse_ids"]:
                            v2c[vid].append(c_idx)
                    vid_to_chunk_idx[(m_slug, text_slug, lvl)] = v2c

    # Filter cross references to available verses in OT (wlc) and NT (sblgnt)
    wlc_vids = {c["verse_ids"][0] for c in model_chunks[("bge-m3", "wlc", "verse")]}
    sbl_vids = {c["verse_ids"][0] for c in model_chunks[("bge-m3", "sblgnt", "verse")]}
    lxx_vids = {c["verse_ids"][0] for c in model_chunks[("bge-m3", "lxx-swete", "verse")]}

    # Sample 1000 cross-reference queries for Hebrew OT and Greek NT (seed=42)
    rng = random.Random(42)
    valid_ot_q = sorted([v for v in xrefs_raw if v in wlc_vids and any(t in wlc_vids for t in xrefs_raw[v])], key=osis_sort_key)
    valid_nt_q = sorted([v for v in xrefs_raw if v in sbl_vids and any(t in sbl_vids for t in xrefs_raw[v])], key=osis_sort_key)
    rng.shuffle(valid_ot_q)
    rng.shuffle(valid_nt_q)
    sample_ot_q = sorted(valid_ot_q[:1000], key=osis_sort_key)
    sample_nt_q = sorted(valid_nt_q[:1000], key=osis_sort_key)

    # Greek NT+LXX query sample (seed 42)
    rng_nt_all = random.Random(42)
    valid_nt_all_q = sorted([v for v in xrefs_raw if v in sbl_vids and any(t in (sbl_vids | lxx_vids) for t in xrefs_raw[v])], key=osis_sort_key)
    rng_nt_all.shuffle(valid_nt_all_q)
    sample_nt_all_q = sorted(valid_nt_all_q[:1000], key=osis_sort_key)

    # Pre-load TF-IDF indices
    tfidf_indices = {}
    for text_slug in ["wlc", "sblgnt"]:
        tfidf_indices[text_slug] = {}
        for lvl in ["verse", "window", "pericope"]:
            mat_path = VECTORS_DIR / "tfidf-strongs" / text_slug / lvl / "matrix.npz"
            if mat_path.exists():
                tfidf_indices[text_slug][lvl] = sparse.load_npz(mat_path).tocsr().astype(np.float32)

    # Pre-load neural vectors
    dense_indices = {}
    for m_slug in ["bge-m3", "sphilberta", "berel-3.0"]:
        dense_indices[m_slug] = {}
        for text_slug in ["wlc", "sblgnt", "lxx-swete"]:
            dense_indices[m_slug][text_slug] = {}
            for lvl in ["verse", "window", "pericope"]:
                p = VECTORS_DIR / m_slug / text_slug / lvl / "vectors.npy"
                if p.exists():
                    dense_indices[m_slug][text_slug][lvl] = np.load(p).astype(np.float32)

    # Helper function to rank verses from an index given query verses
    def search_index(text_slug: str, lvl: str, model_type: str, q_vids: list[str]) -> list[list[str]]:
        m_slug = "tfidf-strongs" if model_type == "L" else model_type
        chunks = model_chunks[(m_slug, text_slug, lvl)]
        v2c = vid_to_chunk_idx[(m_slug, text_slug, lvl)]
        ranked_per_q = []
        if model_type == "L":
            mat = tfidf_indices[text_slug][lvl]
            for qv in q_vids:
                c_indices = v2c.get(qv, [])
                if not c_indices:
                    ranked_per_q.append([])
                    continue
                # If verse spans multiple chunks (e.g. windows), average chunk vectors
                if len(c_indices) == 1:
                    q_vec = mat[c_indices[0]]
                    sims = np.asarray(mat.dot(q_vec.T).toarray()).flatten()
                else:
                    q_vec = np.asarray(mat[c_indices].mean(axis=0)).ravel()
                    sims = np.asarray(mat.dot(q_vec)).flatten()

                # Expand chunks to verses, keeping max score per verse, excluding query verse itself
                v_scores = defaultdict(float)
                top_c = np.argsort(-sims)[:100]
                for ci in top_c:
                    sc = float(sims[ci])
                    for vid in chunks[ci]["verse_ids"]:
                        if vid != qv and sc > v_scores[vid]:
                            v_scores[vid] = sc
                ranked_per_q.append(sorted(v_scores.keys(), key=lambda v: -v_scores[v]))
        else:
            mat = dense_indices[model_type][text_slug][lvl]
            for qv in q_vids:
                c_indices = v2c.get(qv, [])
                if not c_indices:
                    ranked_per_q.append([])
                    continue
                q_vec = mat[c_indices[0]] if len(c_indices) == 1 else mat[c_indices].mean(axis=0)
                norm = np.linalg.norm(q_vec)
                if norm > 1e-12:
                    q_vec = q_vec / norm
                sims = mat @ q_vec

                v_scores = defaultdict(float)
                top_c = np.argsort(-sims)[:100]
                for ci in top_c:
                    sc = float(sims[ci])
                    for vid in chunks[ci]["verse_ids"]:
                        if vid != qv and sc > v_scores[vid]:
                            v_scores[vid] = sc
                ranked_per_q.append(sorted(v_scores.keys(), key=lambda v: -v_scores[v]))
        return ranked_per_q

    # Helper function for Greek combined search (sblgnt + lxx-swete)
    def search_greek_combined(lvl: str, model_type: str, q_vids: list[str]) -> list[list[str]]:
        chunks_nt = model_chunks[(model_type, "sblgnt", lvl)]
        chunks_lxx = model_chunks[(model_type, "lxx-swete", lvl)]
        chunks_all = chunks_nt + chunks_lxx

        v2c_nt = vid_to_chunk_idx[(model_type, "sblgnt", lvl)]
        mat_nt = dense_indices[model_type]["sblgnt"][lvl]
        mat_lxx = dense_indices[model_type]["lxx-swete"][lvl]
        mat_comb = np.vstack([mat_nt, mat_lxx])

        ranked_per_q = []
        for qv in q_vids:
            c_indices = v2c_nt.get(qv, [])
            if not c_indices:
                ranked_per_q.append([])
                continue
            q_vec = mat_nt[c_indices[0]] if len(c_indices) == 1 else mat_nt[c_indices].mean(axis=0)
            norm = np.linalg.norm(q_vec)
            if norm > 1e-12:
                q_vec = q_vec / norm
            sims = mat_comb @ q_vec

            v_scores = defaultdict(float)
            top_c = np.argsort(-sims)[:100]
            for ci in top_c:
                sc = float(sims[ci])
                for vid in chunks_all[ci]["verse_ids"]:
                    if vid != qv and sc > v_scores[vid]:
                        v_scores[vid] = sc
            ranked_per_q.append(sorted(v_scores.keys(), key=lambda v: -v_scores[v]))
        return ranked_per_q

    # Evaluate benchmark metrics
    def paired_bootstrap_ci(scores_a: np.ndarray, scores_base: np.ndarray, n_boot: int = 1000, seed: int = 42):
        diffs = scores_a - scores_base
        n = len(diffs)
        rng = np.random.default_rng(seed)
        idx = rng.integers(0, n, size=(n_boot, n))
        boot_means = diffs[idx].mean(axis=1)
        lo, hi = np.percentile(boot_means, [2.5, 97.5])
        return float(diffs.mean()), float(lo), float(hi)

    def score_retrieval(ranked_per_q: list[list[str]], targets_per_q: list[set[str]], k: int = 10) -> dict:
        recalls, capped_recalls, hits = [], [], []
        for ranked, target_set in zip(ranked_per_q, targets_per_q):
            if not target_set:
                recalls.append(0.0)
                capped_recalls.append(0.0)
                hits.append(0.0)
                continue
            top_k = set(ranked[:k])
            n_hits = len(top_k & target_set)
            recalls.append(n_hits / len(target_set))
            capped_recalls.append(n_hits / min(len(target_set), k))
            hits.append(1.0 if n_hits > 0 else 0.0)
        return {
            "Recall@10": round(float(np.mean(recalls)), 4),
            "CappedRecall@10": round(float(np.mean(capped_recalls)), 4),
            "HitRate@10": round(float(np.mean(hits)), 4),
            "_recalls": np.array(recalls),
        }

    # 1. Main E8 Benchmark (OpenBible Cross-References)
    print("\n1. Running E8 Cross-Reference Benchmark (1,000 queries OT & NT)...")
    e8_rows = []

    # OT Hebrew configs
    ot_targets = [xrefs_raw[qv] & wlc_vids for qv in sample_ot_q]
    models_ot = [("L (Strong's TF-IDF)", "L"), ("M3 (BEREL 3.0)", "berel-3.0"), ("M1 (bge-m3)", "bge-m3")]

    ot_rows_temp = []
    ot_rankings = {}
    for m_label, m_type in models_ot:
        ot_rankings[m_type] = {}
        for lvl in ["verse", "window", "pericope"]:
            m_slug = "tfidf-strongs" if m_type == "L" else m_type
            v_cnt = len(model_chunks[(m_slug, "wlc", lvl)])
            ot_rankings[m_type][lvl] = search_index("wlc", lvl, m_type, sample_ot_q)
            res = score_retrieval(ot_rankings[m_type][lvl], ot_targets)
            ot_rows_temp.append({"corpus": "Hebrew OT (WLC)", "model": m_label, "level": lvl, "fused": "no", "vector_count": v_cnt, **res})

    fused_ot_verse = [rrf_fuse([ot_rankings["L"]["verse"][i], ot_rankings["berel-3.0"]["verse"][i]], k=60) for i in range(len(sample_ot_q))]
    res_f_v = score_retrieval(fused_ot_verse, ot_targets)
    ot_rows_temp.append({"corpus": "Hebrew OT (WLC)", "model": "L + M3 (BEREL 3.0)", "level": "verse", "fused": "RRF verse", "vector_count": "", **res_f_v})

    fused_ot_all3 = [
        rrf_fuse([
            ot_rankings["L"]["verse"][i], ot_rankings["L"]["window"][i], ot_rankings["L"]["pericope"][i],
            ot_rankings["berel-3.0"]["verse"][i], ot_rankings["berel-3.0"]["window"][i], ot_rankings["berel-3.0"]["pericope"][i],
        ], k=60)
        for i in range(len(sample_ot_q))
    ]
    res_f_all = score_retrieval(fused_ot_all3, ot_targets)
    ot_rows_temp.append({"corpus": "Hebrew OT (WLC)", "model": "L + M3 (BEREL 3.0)", "level": "all_three", "fused": "RRF all 3 levels", "vector_count": "", **res_f_all})

    # Bootstrap OT against M1 verse
    ot_base_recalls = [r for r in ot_rows_temp if r["model"] == "M1 (bge-m3)" and r["level"] == "verse"][0]["_recalls"]
    for r in ot_rows_temp:
        d, lo, hi = paired_bootstrap_ci(r["_recalls"], ot_base_recalls)
        sig = "yes" if (lo > 0 and hi > 0) or (lo < 0 and hi < 0) else "no"
        r["delta_R10_vs_M1_verse"] = round(d, 4)
        r["ci95_lo"] = round(lo, 4)
        r["ci95_hi"] = round(hi, 4)
        r["significant"] = sig
        del r["_recalls"]
        e8_rows.append(r)
        print(f"  [OT | {r['model']:25s} | {r['level']:8s}] Recall@10={r['Recall@10']:.4f}, HitRate@10={r['HitRate@10']:.4f}, delta={d:+.4f} [{lo:+.4f}, {hi:+.4f}]")

    # NT Greek configs
    nt_targets = [xrefs_raw[qv] & sbl_vids for qv in sample_nt_q]
    models_nt = [("L (Strong's TF-IDF)", "L"), ("M2 (SPhilBERTa)", "sphilberta"), ("M1 (bge-m3)", "bge-m3")]

    nt_rows_temp = []
    nt_rankings = {}
    for m_label, m_type in models_nt:
        nt_rankings[m_type] = {}
        for lvl in ["verse", "window", "pericope"]:
            m_slug = "tfidf-strongs" if m_type == "L" else m_type
            v_cnt = len(model_chunks[(m_slug, "sblgnt", lvl)])
            nt_rankings[m_type][lvl] = search_index("sblgnt", lvl, m_type, sample_nt_q)
            res = score_retrieval(nt_rankings[m_type][lvl], nt_targets)
            nt_rows_temp.append({"corpus": "Greek NT (SBLGNT)", "model": m_label, "level": lvl, "fused": "no", "vector_count": v_cnt, **res})

    fused_nt_verse = [rrf_fuse([nt_rankings["L"]["verse"][i], nt_rankings["sphilberta"]["verse"][i]], k=60) for i in range(len(sample_nt_q))]
    res_nt_f_v = score_retrieval(fused_nt_verse, nt_targets)
    nt_rows_temp.append({"corpus": "Greek NT (SBLGNT)", "model": "L + M2 (SPhilBERTa)", "level": "verse", "fused": "RRF verse", "vector_count": "", **res_nt_f_v})

    fused_nt_all3 = [
        rrf_fuse([
            nt_rankings["L"]["verse"][i], nt_rankings["L"]["window"][i], nt_rankings["L"]["pericope"][i],
            nt_rankings["sphilberta"]["verse"][i], nt_rankings["sphilberta"]["window"][i], nt_rankings["sphilberta"]["pericope"][i],
        ], k=60)
        for i in range(len(sample_nt_q))
    ]
    res_nt_f_all = score_retrieval(fused_nt_all3, nt_targets)
    nt_rows_temp.append({"corpus": "Greek NT (SBLGNT)", "model": "L + M2 (SPhilBERTa)", "level": "all_three", "fused": "RRF all 3 levels", "vector_count": "", **res_nt_f_all})

    # Bootstrap NT against M1 verse
    nt_base_recalls = [r for r in nt_rows_temp if r["model"] == "M1 (bge-m3)" and r["level"] == "verse"][0]["_recalls"]
    for r in nt_rows_temp:
        d, lo, hi = paired_bootstrap_ci(r["_recalls"], nt_base_recalls)
        sig = "yes" if (lo > 0 and hi > 0) or (lo < 0 and hi < 0) else "no"
        r["delta_R10_vs_M1_verse"] = round(d, 4)
        r["ci95_lo"] = round(lo, 4)
        r["ci95_hi"] = round(hi, 4)
        r["significant"] = sig
        del r["_recalls"]
        e8_rows.append(r)
        print(f"  [NT | {r['model']:25s} | {r['level']:8s}] Recall@10={r['Recall@10']:.4f}, HitRate@10={r['HitRate@10']:.4f}, delta={d:+.4f} [{lo:+.4f}, {hi:+.4f}]")

    # Greek NT + LXX configs
    nt_all_targets = [xrefs_raw[qv] & (sbl_vids | lxx_vids) for qv in sample_nt_all_q]
    models_nt_all = [("M2 (SPhilBERTa)", "sphilberta"), ("M1 (bge-m3)", "bge-m3")]
    nt_all_rows_temp = []
    for m_label, m_type in models_nt_all:
        for lvl in ["verse", "window", "pericope"]:
            v_cnt = len(model_chunks[(m_type, "sblgnt", lvl)]) + len(model_chunks[(m_type, "lxx-swete", lvl)])
            ranking = search_greek_combined(lvl, m_type, sample_nt_all_q)
            res = score_retrieval(ranking, nt_all_targets)
            nt_all_rows_temp.append({"corpus": "Greek NT+LXX (SBLGNT+Swete)", "model": m_label, "level": lvl, "fused": "no", "vector_count": v_cnt, **res})

    nt_all_base_recalls = [r for r in nt_all_rows_temp if r["model"] == "M1 (bge-m3)" and r["level"] == "verse"][0]["_recalls"]
    for r in nt_all_rows_temp:
        d, lo, hi = paired_bootstrap_ci(r["_recalls"], nt_all_base_recalls)
        sig = "yes" if (lo > 0 and hi > 0) or (lo < 0 and hi < 0) else "no"
        r["delta_R10_vs_M1_verse"] = round(d, 4)
        r["ci95_lo"] = round(lo, 4)
        r["ci95_hi"] = round(hi, 4)
        r["significant"] = sig
        del r["_recalls"]
        e8_rows.append(r)
        print(f"  [NT+LXX | {r['model']:25s} | {r['level']:8s}] Recall@10={r['Recall@10']:.4f}, HitRate@10={r['HitRate@10']:.4f}, delta={d:+.4f} [{lo:+.4f}, {hi:+.4f}]")

    with open(RESULTS_DIR / "e8.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(e8_rows[0].keys()))
        w.writeheader()
        w.writerows(e8_rows)

    # 2. Evaluate 30 Hand-Picked Thematic Parallels (Zero-Strong's)
    print("\n2. Running E8 Thematic Parallels (30 hand-picked pairs with 0 shared Strong's)...")
    with open(QUEST_DIR / "thematic_parallels.csv", encoding="utf-8") as f:
        thematic_tests = list(csv.DictReader(f))

    thematic_rows = []
    for test in thematic_tests:
        pid = test["parallel_id"]
        lang = test["lang"]
        qv = test["query_verse"]
        exp_targets = set(test["target_verses"].split(";"))
        text_slug = "wlc" if lang == "hbo" else "sblgnt"
        neural_model = "berel-3.0" if lang == "hbo" else "sphilberta"

        # Search L, neural, M1, and fused
        r_l = search_index(text_slug, "verse", "L", [qv])[0]
        r_neural = search_index(text_slug, "verse", neural_model, [qv])[0]
        r_m1 = search_index(text_slug, "verse", "bge-m3", [qv])[0]
        r_fused = rrf_fuse([r_l, r_neural], k=60)

        hit_l = 1.0 if any(v in exp_targets for v in r_l[:10]) else 0.0
        hit_neural = 1.0 if any(v in exp_targets for v in r_neural[:10]) else 0.0
        hit_m1 = 1.0 if any(v in exp_targets for v in r_m1[:10]) else 0.0
        hit_fused = 1.0 if any(v in exp_targets for v in r_fused[:10]) else 0.0

        thematic_rows.append({
            "parallel_id": pid,
            "lang": lang,
            "query_verse": qv,
            "targets": test["target_verses"],
            "theme": test["theme"],
            "L_hit10": int(hit_l),
            "neural_hit10": int(hit_neural),
            "m1_hit10": int(hit_m1),
            "fused_hit10": int(hit_fused),
            "L_top5": ";".join(r_l[:5]),
            "neural_top5": ";".join(r_neural[:5]),
            "fused_top5": ";".join(r_fused[:5]),
        })

    with open(RESULTS_DIR / "e8_thematic.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(thematic_rows[0].keys()))
        w.writeheader()
        w.writerows(thematic_rows)

    l_rate = np.mean([r["L_hit10"] for r in thematic_rows])
    n_rate = np.mean([r["neural_hit10"] for r in thematic_rows])
    f_rate = np.mean([r["fused_hit10"] for r in thematic_rows])
    print(f"  Thematic Parallels (Zero-Strong's) HitRate@10: L={l_rate:.4f}, Neural={n_rate:.4f}, Fused={f_rate:.4f}")

    # 3. 5 NT -> LXX Quotation Pairs Check
    print("\n3. Running 5 NT -> LXX Quotation Checks against Swete Septuagint...")
    lxx_rows = []
    lxx_v_all = model_chunks[("bge-m3", "lxx-swete", "verse")]
    lxx_vids_list = [c["verse_ids"][0] for c in lxx_v_all]
    lxx_v_sphil = dense_indices["sphilberta"]["lxx-swete"]["verse"]
    lxx_v_m1 = dense_indices["bge-m3"]["lxx-swete"]["verse"]

    for pair in LXX_CHECK_PAIRS:
        label = pair["label"]
        nt_verses = pair["nt_osis"]
        lxx_exp = set(pair["lxx_targets"])

        # Encode or lookup NT verse in SBLGNT
        sbl_sphil = dense_indices["sphilberta"]["sblgnt"]["verse"]
        sbl_m1 = dense_indices["bge-m3"]["sblgnt"]["verse"]
        sbl_v_all = [c["verse_ids"][0] for c in model_chunks[("bge-m3", "sblgnt", "verse")]]
        sbl_v_map = {vid: i for i, vid in enumerate(sbl_v_all)}

        nt_indices = [sbl_v_map[v] for v in nt_verses if v in sbl_v_map]
        q_sphil = l2_norm(sbl_sphil[nt_indices].mean(axis=0, keepdims=True))[0]
        q_m1 = l2_norm(sbl_m1[nt_indices].mean(axis=0, keepdims=True))[0]

        sims_sphil = lxx_v_sphil @ q_sphil
        sims_m1 = lxx_v_m1 @ q_m1

        top_sphil = [lxx_vids_list[idx] for idx in np.argsort(-sims_sphil)[:10]]
        top_m1 = [lxx_vids_list[idx] for idx in np.argsort(-sims_m1)[:10]]

        # Rank of target
        rk_sphil, rk_m1 = None, None
        for rk, v in enumerate([lxx_vids_list[idx] for idx in np.argsort(-sims_sphil)], 1):
            if v in lxx_exp:
                rk_sphil = rk
                break
        for rk, v in enumerate([lxx_vids_list[idx] for idx in np.argsort(-sims_m1)], 1):
            if v in lxx_exp:
                rk_m1 = rk
                break

        lxx_rows.append({
            "label": label,
            "nt_verse": ";".join(nt_verses),
            "expected_lxx": ";".join(pair["lxx_targets"]),
            "notes": pair["notes"],
            "rank_sphilberta": rk_sphil,
            "rank_bge_m3": rk_m1,
            "sphilberta_top3": ";".join(top_sphil[:3]),
            "bge_m3_top3": ";".join(top_m1[:3]),
        })
        print(f"  {label:45s} | SPhilBerta rank={rk_sphil:3d} | BGE-M3 rank={rk_m1:3d}")

    with open(RESULTS_DIR / "e8_lxx_quotations.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(lxx_rows[0].keys()))
        w.writeheader()
        w.writerows(lxx_rows)

    print("Saved results/e8.csv, results/e8_thematic.csv, and results/e8_lxx_quotations.csv.")


if __name__ == "__main__":
    main()
