#!/usr/bin/env python3
"""Experiment E6 & E7 Evaluation (Re-scored with flooding cap fixed).

Scoring rules:
- Pericope ID derived with re.sub(r"__p\\d+$", "", chunk_id) to properly group
  split pericope chunks without truncating at '__pericope__'.
- Flooding cap: max 3 verses from the same pericope in the top 10.
- Verse ranking: expands chunk hits to verse IDs with chunk score, keeps max score per verse.
- HitRate@5: measured on chunks before expansion (top 5 chunks contain an expected verse).
- Baseline: M1 verse-only scored under the exact same verse expansion and fixed cap.
- 95% paired-bootstrap intervals (1,000 resamples, seed=42) against baseline.
- Includes 'all_three_weighted_tuned' (grid-searched on seed-42 half, evaluated on held-out half).
- Saves results/e7.csv, results/e6.csv, results/e7_per_question.csv, and results/e7_meta.json.
"""

import csv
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
sys.path.insert(0, str(BASE_DIR / "data"))

RESULTS_DIR = BASE_DIR / "results"
VECTORS_DIR = BASE_DIR / "vectors"
CHUNKS_DIR = BASE_DIR / "data" / "chunks"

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
E6_VARIANTS = [
    "verse_only",
    "window_only",
    "pericope_only",
    "pericope_noheading",
    "all_three_rrf",
]

WEIGHT_GRID = [
    w for w in itertools.product(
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
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), size=(n_boot, len(d)))
    lo, hi = np.percentile(d[idx].mean(axis=1), [2.5, 97.5])
    return float(d.mean()), float(lo), float(hi)


def score(top10, exp):
    hits = [1 if v in exp else 0 for v in top10]
    n_exp = len(exp)
    r10 = sum(hits) / n_exp if n_exp else 0.0
    rr = next((1.0 / (i + 1) for i, v in enumerate(top10) if v in exp), 0.0)
    ndcg = (dcg(hits, 10) / idcg(n_exp, 10)) if n_exp else 0.0
    return {"r10": r10, "mrr": rr, "ndcg": ndcg}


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


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    with open(CHUNKS_DIR / "queries_bundle.json", encoding="utf-8") as f:
        questions = json.load(f)["e7_questions"]

    # Preload chunks
    print("Preloading chunks from parquet...", flush=True)
    chunks = {}
    for _, slug, _ in sorted(list({(m[0], m[1], 0) for m in MODELS})):
        for text in ("revised-karoli-2011", "bsb"):
            for lvl in LEVELS:
                p = VECTORS_DIR / slug / text / lvl / "chunks.parquet"
                if p.exists():
                    chunks[(slug, text, lvl)] = pq.read_table(p).to_pylist()

    # Preload vectors and queries
    print("Preloading vectors and queries...", flush=True)
    vecs, qvecs = {}, {}
    for mlabel, slug, dim in MODELS:
        mdir = VECTORS_DIR / slug
        q = np.load(mdir / "queries" / "e7_questions.npy")[:, :dim]
        qvecs[(mlabel, dim)] = l2(q)
        for text in ("revised-karoli-2011", "bsb"):
            for lvl in LEVELS:
                p = mdir / text / lvl / "vectors.npy"
                if p.exists():
                    v = np.load(p)[:, :dim]
                    vecs[(mlabel, dim, text, lvl)] = l2(v)

    # Build vid -> pericope map using regex-cleaned pid
    v2p = {}
    for (slug, text, lvl), cs in chunks.items():
        if lvl != "pericope":
            continue
        m = {}
        for c in cs:
            pid = re.sub(r"__p\d+$", "", c["chunk_id"])
            for vid in c["verse_ids"]:
                m[vid] = pid
        v2p[(slug, text)] = m

    rows, per_q = [], []
    baseline = {}

    print("Running E6/E7 evaluations across models and corpora...", flush=True)

    for mlabel, slug, dim in MODELS:
        for ckey, qlang, text in CORPORA:
            qidx = [i for i, q in enumerate(questions) if q["lang"] == qlang]
            exp = [set(questions[i]["expected_verses"]) for i in qidx]
            q_v = qvecs[(mlabel, dim)][qidx]

            lvl_sims = {}
            for lvl in LEVELS:
                key = (mlabel, dim, text, lvl)
                if key in vecs:
                    lvl_sims[lvl] = q_v @ vecs[key].T

            # Pre-compute rankings and passage hit@5 per question
            ranked = {lvl: [] for lvl in lvl_sims}
            pass_hit = {lvl: [] for lvl in lvl_sims}
            for lvl, S in lvl_sims.items():
                cs = chunks[(slug, text, lvl)]
                for si in range(len(qidx)):
                    ranked[lvl].append(expand_chunks_to_verses(S[si], cs))
                    pass_hit[lvl].append(passage_hit_top5(S[si], cs, exp[si]))

            # Tune weights on seed-42 half of this corpus
            v_map = v2p[(slug, text)]
            rng = np.random.default_rng(SEED)
            perm = rng.permutation(len(qidx))
            tune_si = sorted(perm[: len(qidx) // 2].tolist())
            eval_si_tuned = sorted(perm[len(qidx) // 2:].tolist())

            best_w, best_tune_r = None, -1.0
            for w in WEIGHT_GRID:
                tot_r = 0.0
                for si in tune_si:
                    fused = rrf_fuse([ranked["verse"][si], ranked["window"][si], ranked["pericope"][si]], weights=w)
                    top10 = flooding_cap(fused, v_map)
                    hits = sum(1 for v in top10 if v in exp[si])
                    tot_r += hits / len(exp[si]) if exp[si] else 0.0
                if tot_r > best_tune_r:
                    best_tune_r, best_w = tot_r, w

            for var in VARIANTS:
                eval_si = eval_si_tuned if var == "all_three_weighted_tuned" else list(range(len(qidx)))
                got = {}
                for si in eval_si:
                    qi = qidx[si]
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
                        r = rrf_fuse([ranked["verse"][si], ranked["window"][si], ranked["pericope"][si]])
                        hr5 = max(pass_hit["verse"][si], pass_hit["window"][si], pass_hit["pericope"][si])
                    elif var == "all_three_weighted_rrf":
                        r = rrf_fuse([ranked["verse"][si], ranked["window"][si], ranked["pericope"][si]], weights=[0.5, 0.25, 0.25])
                        hr5 = max(pass_hit["verse"][si], pass_hit["window"][si], pass_hit["pericope"][si])
                    elif var == "all_three_weighted_tuned":
                        r = rrf_fuse([ranked["verse"][si], ranked["window"][si], ranked["pericope"][si]], weights=best_w)
                        hr5 = max(pass_hit["verse"][si], pass_hit["window"][si], pass_hit["pericope"][si])
                    else:
                        raise ValueError(var)

                    top10 = flooding_cap(r, v_map)
                    m = score(top10, exp[si])
                    m["hr5"] = hr5
                    got[si] = (m, top10)

                    if mlabel == "M1" and var == "verse_only":
                        baseline[(ckey, qi)] = m

                    if mlabel == "M1":
                        qq = questions[qi]
                        per_q.append({
                            "corpus": ckey,
                            "model": mlabel,
                            "variant": var,
                            "question_id": qq["id"],
                            "tag": qq["type"],
                            "expected": ";".join(qq["expected_verses"]),
                            "top10": ";".join(top10),
                            "Recall@10": round(m["r10"], 4),
                            "MRR": round(m["mrr"], 4),
                            "nDCG@10": round(m["ndcg"], 4),
                            "HitRate@5": m["hr5"],
                        })

                for split in ("all", "narrow", "broad"):
                    sel = [si for si in eval_si if split == "all" or questions[qidx[si]]["type"] == split]
                    if not sel:
                        continue
                    r10 = [got[si][0]["r10"] for si in sel]
                    hr5 = [got[si][0]["hr5"] for si in sel]
                    b_r10 = [baseline[(ckey, qidx[si])]["r10"] for si in sel]
                    b_hr5 = [baseline[(ckey, qidx[si])]["hr5"] for si in sel]
                    d_r, lo_r, hi_r = paired_bootstrap(r10, b_r10)
                    d_h, lo_h, hi_h = paired_bootstrap(hr5, b_hr5)
                    lvl_for_count = {
                        "verse_only": "verse",
                        "window_only": "window",
                        "pericope_only": "pericope",
                        "pericope_noheading": "pericope-noheading",
                    }
                    if var in lvl_for_count:
                        vc = len(chunks[(slug, text, lvl_for_count[var])])
                    elif var == "verse_window_rrf":
                        vc = len(chunks[(slug, text, "verse")]) + len(chunks[(slug, text, "window")])
                    elif var == "verse_pericope_rrf":
                        vc = len(chunks[(slug, text, "verse")]) + len(chunks[(slug, text, "pericope")])
                    else:
                        vc = sum(len(chunks[(slug, text, l)]) for l in ("verse", "window", "pericope"))

                    rows.append({
                        "corpus": ckey,
                        "model": mlabel,
                        "dim": dim,
                        "variant": var,
                        "question_split": split,
                        "n_questions": len(sel),
                        "vector_count": vc,
                        "Recall@10": round(float(np.mean(r10)), 4),
                        "MRR": round(float(np.mean([got[si][0]["mrr"] for si in sel])), 4),
                        "nDCG@10": round(float(np.mean([got[si][0]["ndcg"] for si in sel])), 4),
                        "HitRate@5": round(float(np.mean(hr5)), 4),
                        "delta_R10_vs_M1_verse": round(d_r, 4),
                        "ci95_lo_R10": round(lo_r, 4),
                        "ci95_hi_R10": round(hi_r, 4),
                        "R10_significant": "yes" if (lo_r > 0 or hi_r < 0) else "no",
                        "delta_HR5_vs_M1_verse": round(d_h, 4),
                        "ci95_lo_HR5": round(lo_h, 4),
                        "ci95_hi_HR5": round(hi_h, 4),
                        "HR5_significant": "yes" if (lo_h > 0 or hi_h < 0) else "no",
                        "tuned_weights": ("/".join(f"{x:g}" for x in best_w) if var == "all_three_weighted_tuned" else ""),
                    })
            print(f"  {mlabel:12s} {ckey:20s} done (tuned weights {best_w}, {time.time() - t0:.0f}s)", flush=True)

    cols = list(rows[0].keys())
    with open(RESULTS_DIR / "e7.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=cols)
        wr.writeheader()
        wr.writerows(rows)

    with open(RESULTS_DIR / "e6.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=cols)
        wr.writeheader()
        wr.writerows([r for r in rows if r["variant"] in E6_VARIANTS])

    with open(RESULTS_DIR / "e7_per_question.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(per_q[0].keys()))
        wr.writeheader()
        wr.writerows(per_q)

    meta = {
        "seed": SEED,
        "n_boot": N_BOOT,
        "rrf_k": RRF_K,
        "max_per_pericope": MAX_PER_PERICOPE,
        "top_n": TOP_N,
        "models": [m[0] for m in MODELS],
        "variants": VARIANTS,
        "baseline": "M1 verse_only, scored under fixed flooding cap",
        "fix": "pericope id = re.sub(r'__p\\d+$', '', chunk_id); eval_e7.py used split('__p')[0] which broke on '__pericope__'",
        "weight_grid_size": len(WEIGHT_GRID),
        "rows": len(rows),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    with open(RESULTS_DIR / "e7_meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    print(f"\nCompleted {len(rows)} rows in {meta['elapsed_sec']}s -> results/e7.csv, results/e6.csv, results/e7_per_question.csv")


if __name__ == "__main__":
    main()
