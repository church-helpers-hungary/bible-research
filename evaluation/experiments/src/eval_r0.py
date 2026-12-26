#!/usr/bin/env python3
"""Step 0 / R0 Evaluation on evaluation/data/questions_reviewed.csv.

Evaluates M1, M4, M5, M6 (2560d, 1536d, 1024d), M7 across all 9 variants:
- verse_only
- window_only
- pericope_only
- pericope_noheading
- verse_window_rrf
- verse_pericope_rrf
- all_three_rrf
- all_three_weighted_rrf
- all_three_weighted_tuned

Metrics:
- Recall@10
- MRR
- nDCG@10
- HitRate@5 (passage chunk level)
- PrimaryHit@5 (at least one primary verse in top 5)
- GroupCoverage@10 (for rows with answer_groups)
- AllGroups@10 (for rows with answer_groups)

Slices:
- question_split: all, narrow, broad
- category: all, original, gospel_parallel, paul_ot, david, prophecy_messiah, prophecy_end, prophecy_hard
- chosen_by: owner (when present)

Paired Bootstrap:
- 1,000 resamples, seed 42 against baseline (M1 verse_only) for the same slice.
- For HU vs EN comparisons, bootstrap over pairs (mirror_of).

Outputs:
- results/r0_e7_reviewed.csv
- results/r0_e7_reviewed_per_question.csv
- results/r0_e7_reviewed_meta.json
"""

import csv
import gc
import itertools
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

RESULTS_DIR = BASE_DIR / "results"
VECTORS_DIR = BASE_DIR / "vectors"
DATA_DIR = BASE_DIR / "data"

SEED = 42
RRF_K = 60
N_BOOT = 1000
MAX_PER_PERICOPE = 3
TOP_N = 10

MODELS = [
    ("M1", "bge-m3", 1024),
    ("M4", "multilingual-e5-large", 1024),
    ("M5", "qwen3-embedding-0.6b", 1024),
    ("M6 (2560d)", "qwen3-embedding-4b", 2560),
    ("M6 (1536d)", "qwen3-embedding-4b", 1536),
    ("M6 (1024d)", "qwen3-embedding-4b", 1024),
    ("M7", "qwen3-embedding-8b", 4096),
]

CORPORA = [
    ("hu_to_karoli_2011", "hu", "revised-karoli-2011"),
    ("hu_to_bsb", "hu", "bsb"),
    ("en_to_bsb", "en", "bsb"),
]

LEVELS = ["verse", "window", "pericope", "pericope-noheading"]

VARIANTS = [
    "verse_only",
    "window_only",
    "pericope_only",
    "pericope_noheading",
    "verse_window_rrf",
    "verse_pericope_rrf",
    "all_three_rrf",
    "all_three_weighted_rrf",
    "all_three_weighted_tuned",
]

WEIGHT_GRID = [
    w
    for w in itertools.product(
        [0.2, 0.3, 0.4, 0.5, 0.6],
        [0.1, 0.2, 0.3, 0.4],
        [0.1, 0.2, 0.3, 0.4],
    )
    if abs(sum(w) - 1.0) < 1e-9
]


def l2(v):
    v = np.asarray(v, dtype=np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)


def dcg(hits, k=10):
    return sum(1.0 / np.log2(i + 2) for i in range(min(k, len(hits))) if hits[i])


def idcg(n, k=10):
    n = min(k, n)
    return sum(1.0 / np.log2(i + 2) for i in range(n)) if n > 0 else 1.0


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


def passage_hit_top5(sim_row, chunks, exp):
    top = np.argsort(-sim_row)[:5]
    return 1.0 if any(bool(set(chunks[idx]["verse_ids"]) & exp) for idx in top) else 0.0


def load_questions():
    qpath = DATA_DIR / "questions_reviewed.csv"
    with open(qpath, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        questions = []
        for r in reader:
            exp = [v.strip() for v in r["expected_verses"].split(";") if v.strip()]
            prim = [v.strip() for v in r["primary_verses"].split(";") if v.strip()]
            rel = [v.strip() for v in r.get("related_verses", "").split(";") if v.strip()]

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
                "related_verses": set(rel),
                "answer_groups": groups,
                "category": r.get("category", "original"),
                "mirror_of": r.get("mirror_of", ""),
                "chosen_by": r.get("chosen_by", ""),
                "owner_review": r.get("owner_review", ""),
                "reviewed_by": r.get("reviewed_by", ""),
            })
    return questions


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    print("=== Step 0 / R0 Evaluation on Reviewed Questions ===", flush=True)

    questions = load_questions()
    print(f"Loaded {len(questions)} reviewed questions.", flush=True)

    # Preload chunks per model slug
    print("Preloading chunks from parquet...", flush=True)
    chunks = {}
    v2p = {}
    slugs = sorted(list({m[1] for m in MODELS}))
    for slug in slugs:
        for text in ("revised-karoli-2011", "bsb"):
            for lvl in LEVELS:
                p = VECTORS_DIR / slug / text / lvl / "chunks.parquet"
                if p.exists():
                    cs = pq.read_table(p).to_pylist()
                    chunks[(slug, text, lvl)] = cs
                    if lvl == "pericope":
                        m = {}
                        for c in cs:
                            pid = re.sub(r"__p\d+$", "", c["chunk_id"])
                            for vid in c["verse_ids"]:
                                m[vid] = pid
                        v2p[(slug, text)] = m

    # Structure to hold baseline metrics for bootstrapping:
    # baseline_metrics[(corpus, slice_key)] = {"r10": [...], "hr5": [...], "ph5": [...]}
    baseline_metrics = {}

    all_rows = []
    all_per_q = []

    # First pass: M1 to establish baselines
    # Then iterate all models
    for mlabel, slug, dim in MODELS:
        print(f"\n--- Evaluating Model: {mlabel} ({slug}, dim={dim}) ---", flush=True)
        mdir = VECTORS_DIR / slug
        qpath = mdir / "queries" / "e7_reviewed_questions.npy"
        if not qpath.exists():
            print(f"WARNING: Query vectors {qpath} not found, skipping {mlabel}!", flush=True)
            continue

        raw_q = np.load(qpath)[:, :dim]
        q_vecs = l2(raw_q)

        for ckey, qlang, text in CORPORA:
            qidx = [i for i, q in enumerate(questions) if q["lang"] == qlang]
            exp = [questions[i]["expected_verses"] for i in qidx]
            prim = [questions[i]["primary_verses"] for i in qidx]
            groups = [questions[i]["answer_groups"] for i in qidx]
            q_corpus_vecs = q_vecs[qidx]

            # Load vectors for this text
            lvl_sims = {}
            for lvl in LEVELS:
                p = mdir / text / lvl / "vectors.npy"
                if p.exists():
                    v = np.load(p)[:, :dim]
                    v = l2(v)
                    lvl_sims[lvl] = q_corpus_vecs @ v.T

            # Pre-compute rankings and passage hit@5 per question
            ranked = {lvl: [] for lvl in lvl_sims}
            pass_hit = {lvl: [] for lvl in lvl_sims}
            for lvl, S in lvl_sims.items():
                cs = chunks[(slug, text, lvl)]
                for si in range(len(qidx)):
                    ranked[lvl].append(expand_chunks_to_verses(S[si], cs))
                    pass_hit[lvl].append(passage_hit_top5(S[si], cs, exp[si]))

            v_map = v2p[(slug, text)]

            # Tuning weights for all_three_weighted_tuned on seed-42 half
            rng = np.random.default_rng(SEED)
            perm = rng.permutation(len(qidx))
            tune_si = sorted(perm[: len(qidx) // 2].tolist())
            eval_si_tuned = sorted(perm[len(qidx) // 2 :].tolist())

            best_w, best_tune_r = None, -1.0
            for w in WEIGHT_GRID:
                tot_r = 0.0
                for si in tune_si:
                    fused = rrf_fuse(
                        [ranked["verse"][si], ranked["window"][si], ranked["pericope"][si]],
                        weights=w,
                    )
                    top10 = flooding_cap(fused, v_map)
                    hits = sum(1 for v in top10 if v in exp[si])
                    tot_r += hits / len(exp[si]) if exp[si] else 0.0
                if tot_r > best_tune_r:
                    best_tune_r, best_w = tot_r, w

            for var in VARIANTS:
                eval_si = (
                    eval_si_tuned
                    if var == "all_three_weighted_tuned"
                    else list(range(len(qidx)))
                )

                q_metrics = []
                for si in eval_si:
                    qi = qidx[si]
                    q_obj = questions[qi]

                    if var == "verse_only":
                        r = ranked["verse"][si]
                        hr5 = pass_hit["verse"][si]
                    elif var == "window_only":
                        r = ranked["window"][si]
                        hr5 = pass_hit["window"][si]
                    elif var == "pericope_only":
                        r = ranked["pericope"][si]
                        hr5 = pass_hit["pericope"][si]
                    elif var == "pericope_noheading":
                        r = ranked["pericope-noheading"][si]
                        hr5 = pass_hit["pericope-noheading"][si]
                    elif var == "verse_window_rrf":
                        r = rrf_fuse([ranked["verse"][si], ranked["window"][si]])
                        hr5 = max(pass_hit["verse"][si], pass_hit["window"][si])
                    elif var == "verse_pericope_rrf":
                        r = rrf_fuse([ranked["verse"][si], ranked["pericope"][si]])
                        hr5 = max(pass_hit["verse"][si], pass_hit["pericope"][si])
                    elif var == "all_three_rrf":
                        r = rrf_fuse([
                            ranked["verse"][si],
                            ranked["window"][si],
                            ranked["pericope"][si],
                        ])
                        hr5 = max(
                            pass_hit["verse"][si],
                            pass_hit["window"][si],
                            pass_hit["pericope"][si],
                        )
                    elif var == "all_three_weighted_rrf":
                        r = rrf_fuse(
                            [
                                ranked["verse"][si],
                                ranked["window"][si],
                                ranked["pericope"][si],
                            ],
                            weights=[0.5, 0.3, 0.2],
                        )
                        hr5 = max(
                            pass_hit["verse"][si],
                            pass_hit["window"][si],
                            pass_hit["pericope"][si],
                        )
                    elif var == "all_three_weighted_tuned":
                        r = rrf_fuse(
                            [
                                ranked["verse"][si],
                                ranked["window"][si],
                                ranked["pericope"][si],
                            ],
                            weights=best_w,
                        )
                        hr5 = max(
                            pass_hit["verse"][si],
                            pass_hit["window"][si],
                            pass_hit["pericope"][si],
                        )

                    top10 = flooding_cap(r, v_map)
                    top5 = top10[:5]

                    hits = [1 if v in exp[si] else 0 for v in top10]
                    n_exp = len(exp[si])
                    r10 = sum(hits) / n_exp if n_exp else 0.0
                    rr = next((1.0 / (i + 1) for i, v in enumerate(top10) if v in exp[si]), 0.0)
                    ndcg = (dcg(hits, 10) / idcg(n_exp, 10)) if n_exp else 0.0

                    # PrimaryHit@5
                    ph5 = 1.0 if any(v in prim[si] for v in top5) else 0.0

                    # GroupCoverage@10 & AllGroups@10
                    q_groups = groups[si]
                    if q_groups:
                        covered = sum(1 for grp in q_groups if any(v in grp for v in top10))
                        grp_cov = covered / len(q_groups)
                        all_grp = 1.0 if covered == len(q_groups) else 0.0
                    else:
                        grp_cov = None
                        all_grp = None

                    m_dict = {
                        "question_id": q_obj["question_id"],
                        "lang": qlang,
                        "corpus": ckey,
                        "model": mlabel,
                        "dim": dim,
                        "variant": var,
                        "tag": q_obj["tag"],
                        "category": q_obj["category"],
                        "chosen_by": q_obj["chosen_by"],
                        "r10": r10,
                        "mrr": rr,
                        "ndcg": ndcg,
                        "hr5": hr5,
                        "ph5": ph5,
                        "grp_cov": grp_cov,
                        "all_grp": all_grp,
                        "top10": ";".join(top10),
                    }
                    q_metrics.append(m_dict)
                    all_per_q.append(m_dict)

                # Now slice evaluations
                slices = [
                    ("all", "all", lambda q: True),
                    ("narrow", "all", lambda q: q["tag"] == "narrow"),
                    ("broad", "all", lambda q: q["tag"] == "broad"),
                ]
                cats = sorted(set(q["category"] for q in questions if q["lang"] == qlang))
                for c in cats:
                    slices.append(("all", c, lambda q, cat=c: q["category"] == cat))

                # Check if any chosen_by == owner
                if any(q["chosen_by"] == "owner" for q in questions if q["lang"] == qlang):
                    slices.append(("owner", "all", lambda q: q["chosen_by"] == "owner"))

                for q_split, cat_split, pred in slices:
                    sub_m = [m for m in q_metrics if pred(m)]
                    if not sub_m:
                        continue

                    slice_key = (ckey, q_split, cat_split)
                    cur_r10 = [m["r10"] for m in sub_m]
                    cur_hr5 = [m["hr5"] for m in sub_m]
                    cur_ph5 = [m["ph5"] for m in sub_m]

                    # Save baseline for M1 verse_only
                    if mlabel == "M1" and var == "verse_only":
                        baseline_metrics[slice_key] = {
                            "r10": cur_r10,
                            "hr5": cur_hr5,
                            "ph5": cur_ph5,
                        }

                    base = baseline_metrics.get(slice_key)
                    if base and len(base["r10"]) == len(cur_r10):
                        dR10, ci_lo_R10, ci_hi_R10 = paired_bootstrap(cur_r10, base["r10"])
                        dHR5, ci_lo_HR5, ci_hi_HR5 = paired_bootstrap(cur_hr5, base["hr5"])
                        dPH5, ci_lo_PH5, ci_hi_PH5 = paired_bootstrap(cur_ph5, base["ph5"])
                        sig_R10 = "yes" if (ci_lo_R10 > 0 or ci_hi_R10 < 0) and abs(dR10) > 1e-6 else "no"
                        sig_HR5 = "yes" if (ci_lo_HR5 > 0 or ci_hi_HR5 < 0) and abs(dHR5) > 1e-6 else "no"
                        sig_PH5 = "yes" if (ci_lo_PH5 > 0 or ci_hi_PH5 < 0) and abs(dPH5) > 1e-6 else "no"
                    else:
                        dR10, ci_lo_R10, ci_hi_R10, sig_R10 = 0.0, 0.0, 0.0, "no"
                        dHR5, ci_lo_HR5, ci_hi_HR5, sig_HR5 = 0.0, 0.0, 0.0, "no"
                        dPH5, ci_lo_PH5, ci_hi_PH5, sig_PH5 = 0.0, 0.0, 0.0, "no"

                    grp_cov_vals = [m["grp_cov"] for m in sub_m if m["grp_cov"] is not None]
                    all_grp_vals = [m["all_grp"] for m in sub_m if m["all_grp"] is not None]

                    row = {
                        "corpus": ckey,
                        "model": mlabel,
                        "dim": dim,
                        "variant": var,
                        "question_split": q_split,
                        "category": cat_split,
                        "n_questions": len(sub_m),
                        "vector_count": len(lvl_sims.get("verse", [[]])[0]),
                        "Recall@10": round(float(np.mean(cur_r10)), 4),
                        "MRR": round(float(np.mean([m["mrr"] for m in sub_m])), 4),
                        "nDCG@10": round(float(np.mean([m["ndcg"] for m in sub_m])), 4),
                        "HitRate@5": round(float(np.mean(cur_hr5)), 4),
                        "PrimaryHit@5": round(float(np.mean(cur_ph5)), 4),
                        "GroupCoverage@10": round(float(np.mean(grp_cov_vals)), 4) if grp_cov_vals else "",
                        "AllGroups@10": round(float(np.mean(all_grp_vals)), 4) if all_grp_vals else "",
                        "delta_R10_vs_M1_verse": round(dR10, 4),
                        "ci95_lo_R10": round(ci_lo_R10, 4),
                        "ci95_hi_R10": round(ci_hi_R10, 4),
                        "R10_significant": sig_R10,
                        "delta_HR5_vs_M1_verse": round(dHR5, 4),
                        "ci95_lo_HR5": round(ci_lo_HR5, 4),
                        "ci95_hi_HR5": round(ci_hi_HR5, 4),
                        "HR5_significant": sig_HR5,
                        "delta_PH5_vs_M1_verse": round(dPH5, 4),
                        "ci95_lo_PH5": round(ci_lo_PH5, 4),
                        "ci95_hi_PH5": round(ci_hi_PH5, 4),
                        "PH5_significant": sig_PH5,
                        "tuned_weights": (
                            f"{best_w[0]:.2f}/{best_w[1]:.2f}/{best_w[2]:.2f}"
                            if var == "all_three_weighted_tuned" and best_w
                            else ""
                        ),
                    }
                    all_rows.append(row)

            del lvl_sims
            gc.collect()

        del raw_q, q_vecs
        gc.collect()

    # Save summary CSV
    fieldnames = [
        "corpus",
        "model",
        "dim",
        "variant",
        "question_split",
        "category",
        "n_questions",
        "vector_count",
        "Recall@10",
        "MRR",
        "nDCG@10",
        "HitRate@5",
        "PrimaryHit@5",
        "GroupCoverage@10",
        "AllGroups@10",
        "delta_R10_vs_M1_verse",
        "ci95_lo_R10",
        "ci95_hi_R10",
        "R10_significant",
        "delta_HR5_vs_M1_verse",
        "ci95_lo_HR5",
        "ci95_hi_HR5",
        "HR5_significant",
        "delta_PH5_vs_M1_verse",
        "ci95_lo_PH5",
        "ci95_hi_PH5",
        "PH5_significant",
        "tuned_weights",
    ]
    out_csv = RESULTS_DIR / "r0_e7_reviewed.csv"
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_rows)
    print(f"\nSaved {len(all_rows)} rows to {out_csv}.", flush=True)

    # Save per-question CSV
    per_q_fields = [
        "question_id",
        "lang",
        "corpus",
        "model",
        "dim",
        "variant",
        "tag",
        "category",
        "chosen_by",
        "r10",
        "mrr",
        "ndcg",
        "hr5",
        "ph5",
        "grp_cov",
        "all_grp",
        "top10",
    ]
    out_per_q = RESULTS_DIR / "r0_e7_reviewed_per_question.csv"
    with open(out_per_q, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=per_q_fields)
        writer.writeheader()
        writer.writerows(all_per_q)
    print(f"Saved {len(all_per_q)} per-question rows to {out_per_q}.", flush=True)

    # Save meta.json
    meta = {
        "dataset": "evaluation/data/questions_reviewed.csv",
        "status": "provisional: owner review pending",
        "total_questions": len(questions),
        "models_evaluated": [m[0] for m in MODELS],
        "corpora": [c[0] for c in CORPORA],
        "variants": VARIANTS,
        "elapsed_sec": round(time.time() - t0, 2),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with open(RESULTS_DIR / "r0_e7_reviewed_meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    print(f"Saved meta to {RESULTS_DIR / 'r0_e7_reviewed_meta.json'}.", flush=True)


if __name__ == "__main__":
    main()
