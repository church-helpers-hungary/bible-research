#!/usr/bin/env python3
"""Experiment E12 Evaluation: Lexical Hybrid (Dense + BM25 + Sparse bge-m3).

Evaluates:
- Dense baseline (bge-m3 3-level RRF: verse + window + pericope)
- Dense + BM25 (FTS5 raw + Snowball stemmed) via RRF k=60
- Dense + Sparse (bge-m3 lexical weights CSR) via RRF k=60
- Dense + BM25 + Sparse (all together) via RRF k=60

Corpora:
- hu_to_karoli_2011 (Hungarian questions -> Revised Karoli 2011)
- hu_to_bsb (Hungarian questions -> BSB)
- en_to_bsb (English questions -> BSB)

Metrics:
- Recall@10
- HitRate@5
- PrimaryHit@5
- GroupCoverage@10
- Paired bootstrap 95% CIs against Dense alone
- Identification of questions rescued vs pushed out by BM25

Outputs:
- results/e12.csv
- results/e12_rescued_pushed.csv
"""

import csv
import json
import re
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import scipy.sparse as sp
import snowballstemmer

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

RESULTS_DIR = BASE_DIR / "results"
VECTORS_DIR = BASE_DIR / "vectors"
DATA_DIR = BASE_DIR / "data"
FTS_DIR = BASE_DIR / "fts"

SEED = 42
RRF_K = 60
N_BOOT = 1000
MAX_PER_PERICOPE = 3
TOP_N = 10

STEMMERS = {
    "hu": snowballstemmer.stemmer("hungarian"),
    "en": snowballstemmer.stemmer("english"),
}


def l2(v):
    v = np.asarray(v, dtype=np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)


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


def clean_fts_query(q_text, lang):
    tokens = re.findall(r"\b\w+\b", q_text)
    # Stopwords
    stop = {"a", "az", "hogy", "és", "is", "nem", "de", "mint", "the", "and", "or", "in", "of", "to", "a", "is", "that"}
    filtered = [t for t in tokens if t.lower() not in stop and len(t) > 1]
    if not filtered:
        filtered = tokens
    raw_query = " OR ".join(f'"{t}"' for t in filtered)
    stemmer = STEMMERS[lang]
    stemmed_tokens = stemmer.stemWords([t.lower() for t in filtered])
    stemmed_query = " OR ".join(f'"{t}"' for t in stemmed_tokens)
    return raw_query, stemmed_query


def query_bm25(db_conn, raw_query, stemmed_query, limit=100):
    cur = db_conn.cursor()
    # Match against both raw_text and stemmed_text using BM25 ranking
    # FTS5 bm25(verses_fts, weight_raw, weight_stemmed)
    sql = """
        SELECT verse_id, bm25(verses_fts, 1.0, 1.0) as rank
        FROM verses_fts
        WHERE raw_text MATCH ? OR stemmed_text MATCH ?
        ORDER BY rank
        LIMIT ?
    """
    try:
        cur.execute(sql, (raw_query, stemmed_query, limit))
        rows = cur.fetchall()
        return [r[0] for r in rows]
    except Exception:
        # Fallback if syntax error in query
        return []


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    print("=== Experiment E12 Evaluation: Lexical Hybrid ===", flush=True)

    questions = load_questions()
    print(f"Loaded {len(questions)} reviewed questions.", flush=True)

    # Load chunks and pericopes
    chunks = {}
    v2p = {}
    for text in ("revised-karoli-2011", "bsb"):
        for lvl in ["verse", "window", "pericope"]:
            p = VECTORS_DIR / "bge-m3" / text / lvl / "chunks.parquet"
            if p.exists():
                cs = pq.read_table(p).to_pylist()
                chunks[(text, lvl)] = cs
                if lvl == "pericope":
                    m = {}
                    for c in cs:
                        pid = re.sub(r"__p\d+$", "", c["chunk_id"])
                        for vid in c["verse_ids"]:
                            m[vid] = pid
                    v2p[text] = m

    # Query dense vectors
    q_dense = l2(np.load(VECTORS_DIR / "bge-m3" / "queries" / "e7_reviewed_questions.npy")[:, :1024])

    # Load sparse matrices and vocabs
    sparse_data = {}
    for text in ("revised-karoli-2011", "bsb"):
        s_dir = VECTORS_DIR / "M1-sparse" / text / "verse"
        if (s_dir / "matrix.npz").exists():
            sparse_data[text] = {
                "matrix": sp.load_npz(s_dir / "matrix.npz"),
                "vocab": json.load(open(s_dir / "vocab.json", encoding="utf-8")),
            }
            # verse_id map from verse chunks
            p_chunks = chunks[(text, "verse")]
            sparse_data[text]["verse_ids"] = [c["verse_ids"][0] for c in p_chunks]

    # Query sparse weights
    q_sparse_path = VECTORS_DIR / "M1-sparse" / "queries" / "questions_reviewed_sparse.json"
    with open(q_sparse_path, encoding="utf-8") as f:
        q_sparse_weights = json.load(f)

    # FTS connections
    fts_conns = {
        "revised-karoli-2011": sqlite3.connect(str(FTS_DIR / "revised-karoli-2011.sqlite")),
        "bsb": sqlite3.connect(str(FTS_DIR / "bsb.sqlite")),
    }

    corpora = [
        ("hu_to_karoli_2011", "hu", "revised-karoli-2011"),
        ("hu_to_bsb", "hu", "bsb"),
        ("en_to_bsb", "en", "bsb"),
    ]

    variants = ["dense_alone", "dense_plus_bm25", "dense_plus_sparse", "dense_plus_both"]

    all_rows = []
    rescued_pushed = []

    for ckey, qlang, text in corpora:
        print(f"\n--- Evaluating Corpus: {ckey} ({qlang} -> {text}) ---", flush=True)
        qidx = [i for i, q in enumerate(questions) if q["lang"] == qlang]
        exp = [questions[i]["expected_verses"] for i in qidx]
        prim = [questions[i]["primary_verses"] for i in qidx]
        groups = [questions[i]["answer_groups"] for i in qidx]
        q_corp_dense = q_dense[qidx]
        v_map = v2p[text]
        fts_conn = fts_conns[text]

        # 1. Precompute 3-level dense fusion
        v_vecs = l2(np.load(VECTORS_DIR / "bge-m3" / text / "verse" / "vectors.npy")[:, :1024])
        w_vecs = l2(np.load(VECTORS_DIR / "bge-m3" / text / "window" / "vectors.npy")[:, :1024])
        p_vecs = l2(np.load(VECTORS_DIR / "bge-m3" / text / "pericope" / "vectors.npy")[:, :1024])

        v_sims = q_corp_dense @ v_vecs.T
        w_sims = q_corp_dense @ w_vecs.T
        p_sims = q_corp_dense @ p_vecs.T

        v_ranked = [expand_chunks_to_verses(v_sims[si], chunks[(text, "verse")]) for si in range(len(qidx))]
        w_ranked = [expand_chunks_to_verses(w_sims[si], chunks[(text, "window")]) for si in range(len(qidx))]
        p_ranked = [expand_chunks_to_verses(p_sims[si], chunks[(text, "pericope")]) for si in range(len(qidx))]

        dense_fused = [
            rrf_fuse([v_ranked[si], w_ranked[si], p_ranked[si]], weights=[0.5, 0.3, 0.2])
            for si in range(len(qidx))
        ]

        # 2. Precompute BM25 rankings
        bm25_ranked = []
        for si in range(len(qidx)):
            qi = qidx[si]
            raw_q, stem_q = clean_fts_query(questions[qi]["question"], qlang)
            hits = query_bm25(fts_conn, raw_q, stem_q, limit=100)
            bm25_ranked.append(hits)

        # 3. Precompute Sparse bge-m3 rankings
        sparse_ranked = []
        s_matrix = sparse_data[text]["matrix"]
        s_vocab = sparse_data[text]["vocab"]
        s_vids = sparse_data[text]["verse_ids"]

        for si in range(len(qidx)):
            qi = qidx[si]
            q_w = q_sparse_weights[qi]
            # Build sparse query vector
            q_cols = []
            q_vals = []
            for tok, wt in q_w.items():
                if tok in s_vocab:
                    q_cols.append(s_vocab[tok])
                    q_vals.append(float(wt))

            if q_cols:
                q_csr = sp.csr_matrix(
                    (q_vals, ([0] * len(q_cols), q_cols)),
                    shape=(1, s_matrix.shape[1]),
                    dtype=np.float32,
                )
                sims = (q_csr @ s_matrix.T).toarray().flatten()
                top_idx = np.argsort(-sims)[:100]
                hits = [s_vids[i] for i in top_idx if sims[i] > 0]
            else:
                hits = []
            sparse_ranked.append(hits)

        # Precompute lists for all variants
        var_rankings = {
            "dense_alone": dense_fused,
            "dense_plus_bm25": [rrf_fuse([dense_fused[si], bm25_ranked[si]]) for si in range(len(qidx))],
            "dense_plus_sparse": [rrf_fuse([dense_fused[si], sparse_ranked[si]]) for si in range(len(qidx))],
            "dense_plus_both": [rrf_fuse([dense_fused[si], bm25_ranked[si], sparse_ranked[si]]) for si in range(len(qidx))],
        }

        # Track rescued vs pushed questions for dense_plus_bm25 vs dense_alone
        for si in range(len(qidx)):
            qi = qidx[si]
            q_obj = questions[qi]

            top10_dense = flooding_cap(dense_fused[si], v_map)
            top10_bm25 = flooding_cap(var_rankings["dense_plus_bm25"][si], v_map)

            hits_dense = sum(1 for v in top10_dense if v in exp[si])
            hits_bm25 = sum(1 for v in top10_bm25 if v in exp[si])

            r10_dense = hits_dense / len(exp[si]) if exp[si] else 0.0
            r10_bm25 = hits_bm25 / len(exp[si]) if exp[si] else 0.0

            if r10_bm25 > r10_dense:
                rescued_pushed.append({
                    "corpus": ckey,
                    "question_id": q_obj["question_id"],
                    "question": q_obj["question"],
                    "action": "rescued",
                    "r10_before": round(r10_dense, 4),
                    "r10_after": round(r10_bm25, 4),
                    "delta": round(r10_bm25 - r10_dense, 4),
                })
            elif r10_bm25 < r10_dense:
                rescued_pushed.append({
                    "corpus": ckey,
                    "question_id": q_obj["question_id"],
                    "question": q_obj["question"],
                    "action": "pushed_out",
                    "r10_before": round(r10_dense, 4),
                    "r10_after": round(r10_bm25, 4),
                    "delta": round(r10_bm25 - r10_dense, 4),
                })

        baseline_metrics = {}

        for var in variants:
            rankings = var_rankings[var]
            q_metrics = []

            for si in range(len(qidx)):
                qi = qidx[si]
                q_obj = questions[qi]
                top10 = flooding_cap(rankings[si], v_map)
                top5 = top10[:5]

                hits = [1 if v in exp[si] else 0 for v in top10]
                n_exp = len(exp[si])
                r10 = sum(hits) / n_exp if n_exp else 0.0
                rr = next((1.0 / (i + 1) for i, v in enumerate(top10) if v in exp[si]), 0.0)
                hr5 = 1.0 if any(v in exp[si] for v in top5) else 0.0
                ph5 = 1.0 if any(v in prim[si] for v in top5) else 0.0

                q_groups = groups[si]
                if q_groups:
                    covered = sum(1 for grp in q_groups if any(v in grp for v in top10))
                    grp_cov = covered / len(q_groups)
                else:
                    grp_cov = None

                q_metrics.append({
                    "question_id": q_obj["question_id"],
                    "tag": q_obj["tag"],
                    "category": q_obj["category"],
                    "r10": r10,
                    "mrr": rr,
                    "hr5": hr5,
                    "ph5": ph5,
                    "grp_cov": grp_cov,
                })

            # Evaluate slices
            slices = [
                ("all", "all", lambda q: True),
                ("narrow", "all", lambda q: q["tag"] == "narrow"),
                ("broad", "all", lambda q: q["tag"] == "broad"),
            ]
            cats = sorted(set(q["category"] for q in questions if q["lang"] == qlang))
            for c in cats:
                slices.append(("all", c, lambda q, cat=c: q["category"] == cat))

            for q_split, cat_split, pred in slices:
                sub_m = [m for m in q_metrics if pred(m)]
                if not sub_m:
                    continue

                slice_key = (ckey, q_split, cat_split)
                cur_r10 = [m["r10"] for m in sub_m]
                cur_hr5 = [m["hr5"] for m in sub_m]
                cur_ph5 = [m["ph5"] for m in sub_m]
                grp_cov_vals = [m["grp_cov"] for m in sub_m if m["grp_cov"] is not None]

                if var == "dense_alone":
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

                row = {
                    "corpus": ckey,
                    "variant": var,
                    "question_split": q_split,
                    "category": cat_split,
                    "n_questions": len(sub_m),
                    "Recall@10": round(float(np.mean(cur_r10)), 4),
                    "MRR": round(float(np.mean([m["mrr"] for m in sub_m])), 4),
                    "HitRate@5": round(float(np.mean(cur_hr5)), 4),
                    "PrimaryHit@5": round(float(np.mean(cur_ph5)), 4),
                    "GroupCoverage@10": round(float(np.mean(grp_cov_vals)), 4) if grp_cov_vals else "",
                    "delta_R10_vs_dense": round(dR10, 4),
                    "ci95_lo_R10": round(ci_lo_R10, 4),
                    "ci95_hi_R10": round(ci_hi_R10, 4),
                    "R10_significant": sig_R10,
                    "delta_HR5_vs_dense": round(dHR5, 4),
                    "ci95_lo_HR5": round(ci_lo_HR5, 4),
                    "ci95_hi_HR5": round(ci_hi_HR5, 4),
                    "HR5_significant": sig_HR5,
                    "delta_PH5_vs_dense": round(dPH5, 4),
                    "ci95_lo_PH5": round(ci_lo_PH5, 4),
                    "ci95_hi_PH5": round(ci_hi_PH5, 4),
                    "PH5_significant": sig_PH5,
                }
                all_rows.append(row)

    # Save e12.csv
    out_csv = RESULTS_DIR / "e12.csv"
    fieldnames = [
        "corpus",
        "variant",
        "question_split",
        "category",
        "n_questions",
        "Recall@10",
        "MRR",
        "HitRate@5",
        "PrimaryHit@5",
        "GroupCoverage@10",
        "delta_R10_vs_dense",
        "ci95_lo_R10",
        "ci95_hi_R10",
        "R10_significant",
        "delta_HR5_vs_dense",
        "ci95_lo_HR5",
        "ci95_hi_HR5",
        "HR5_significant",
        "delta_PH5_vs_dense",
        "ci95_lo_PH5",
        "ci95_hi_PH5",
        "PH5_significant",
    ]
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_rows)
    print(f"\nSaved {len(all_rows)} rows to {out_csv}.", flush=True)

    # Save rescued / pushed out questions
    rp_csv = RESULTS_DIR / "e12_rescued_pushed.csv"
    with open(rp_csv, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["corpus", "question_id", "question", "action", "r10_before", "r10_after", "delta"])
        writer.writeheader()
        writer.writerows(rescued_pushed)
    print(f"Saved {len(rescued_pushed)} rescued/pushed questions to {rp_csv}.", flush=True)


if __name__ == "__main__":
    main()
