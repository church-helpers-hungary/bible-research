#!/usr/bin/env python3
"""Experiment E10 Evaluation: Book prefix at verse level.

Evaluates:
- Plain verse (none)
- verse-refprefix ('Book C:V — text')
- verse-bookprefix ('Book — text')

Across:
1. Reviewed questions:
   - Verse level alone
   - Inside 3-level RRF fusion (verse + window + pericope)
   - Slices: all, narrow, broad, categories (gospel_parallel, paul_ot, david, etc.)
   - Questions mentioning a book name vs metadata filter on book
2. Cross-book OpenBible parallel pairs (votes >= 5 across different books):
   - Measure rank shift and HitRate@10 of parallel verse in other book

Saves results to results/e10.csv.
"""

import csv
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

BOOK_PATTERNS = [
    r"\b(Genesis|Mózes|Exodus|Kivonulás|Leviticus|Léviták|Numbers|Számok|Deuteronomy|Másodtörvény)\b",
    r"\b(Joshua|Józsué|Judges|Bírák|Ruth|Rút|Samuel|Sámuel|Kings|Királyok|Chronicles|Krónikák)\b",
    r"\b(Ezra|Ezsdrás|Nehemiah|Nehémiás|Esther|Eszter|Job|Jób|Psalm|Psalms|Zsoltár|Zsoltárok)\b",
    r"\b(Proverbs|Példabeszédek|Ecclesiastes|Prédikátor|Song of Solomon|Énekek éneke|Isaiah|Ézsaiás)\b",
    r"\b(Jeremiah|Jeremiás|Lamentations|Siralmak|Ezekiel|Ezékiel|Daniel|Dániel|Hosea|Hóseás)\b",
    r"\b(Joel|Jóel|Amos|Ámósz|Obadiah|Abdiás|Jonah|Jónás|Micah|Mikeás|Nahum|Náhum|Habakkuk|Habakuk)\b",
    r"\b(Zephaniah|Zofóniás|Haggai|Aggeus|Zechariah|Zakariás|Malachi|Malakiás)\b",
    r"\b(Matthew|Máté|Mark|Márk|Luke|Lukács|John|János|Acts|Apostolok|Romans|Róma|Corinthians|Korinthus)\b",
    r"\b(Galatians|Galata|Ephesians|Efézus|Philippians|Filippi|Colossians|Kolossé|Thessalonians|Thesszalonika)\b",
    r"\b(Timothy|Timóteus|Titus|Titusz|Philemon|Filemon|Hebrews|Zsidók|James|Jakab|Peter|Péter|Jude|Júdás|Revelation|Jelenések)\b",
]
BOOK_RE = re.compile("|".join(BOOK_PATTERNS), re.IGNORECASE)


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


def flooding_cap(vids, v2p, max_per=MAX_PER_PERICOPE, top_n=10):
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
            questions.append({
                "question_id": r["question_id"],
                "lang": r["lang"],
                "tag": r["tag"],
                "question": r["question"],
                "expected_verses": set(exp),
                "primary_verses": set(prim),
                "category": r.get("category", "original"),
                "has_book_mention": bool(BOOK_RE.search(r["question"])),
            })
    return questions


def run_cross_book_test():
    """Evaluate parallel rank on OpenBible pairs across different books."""
    x_file = BASE_DIR / "gemini" / "data" / "processed" / "cross_references.json"
    if not x_file.exists():
        x_file = DATA_DIR / "processed" / "cross_references.json"
    if not x_file.exists():
        return {}

    with open(x_file, encoding="utf-8") as f:
        xrefs = json.load(f)

    # Filter to pairs across different books with votes >= 5
    cross_pairs = []
    for src, targets in xrefs.items():
        src_book = src.split(".")[0]
        for tgt, votes in targets.items():
            tgt_book = tgt.split(".")[0]
            if src_book != tgt_book and votes >= 5:
                cross_pairs.append((src, tgt, votes))

    print(f"Total cross-book OpenBible pairs (votes >= 5): {len(cross_pairs)}", flush=True)
    # Take a reproducible sample of 1000 pairs if large
    rng = np.random.default_rng(SEED)
    if len(cross_pairs) > 1000:
        idx = rng.choice(len(cross_pairs), size=1000, replace=False)
        cross_pairs = [cross_pairs[i] for i in idx]

    res = {}
    for text in ["bsb", "revised-karoli-2011"]:
        # Chunks and vectors for none, refprefix, bookprefix
        v_dir = VECTORS_DIR / "bge-m3" / text
        p_chunks = pq.read_table(v_dir / "verse" / "chunks.parquet").to_pylist()
        vid_to_idx = {c["verse_ids"][0]: i for i, c in enumerate(p_chunks) if c["verse_ids"]}

        valid_pairs = [(s, t, v) for s, t, v in cross_pairs if s in vid_to_idx and t in vid_to_idx]
        if not valid_pairs:
            continue

        print(f"Testing {len(valid_pairs)} valid cross-book pairs for {text}...", flush=True)

        for prefix_type, subdir in [("none", "verse"), ("refprefix", "verse-refprefix"), ("bookprefix", "verse-bookprefix")]:
            v_path = v_dir / subdir / "vectors.npy"
            if not v_path.exists():
                continue
            V = l2(np.load(v_path))
            src_indices = [vid_to_idx[s] for s, _, _ in valid_pairs]
            tgt_indices = [vid_to_idx[t] for _, t, _ in valid_pairs]

            src_vecs = V[src_indices]  # (N, D)
            # Dot product for each pair against full V
            hits10 = 0
            mrr_sum = 0.0
            ranks = []
            for i, s_idx in enumerate(src_indices):
                sims = src_vecs[i] @ V.T
                # Rank of target
                tgt_idx = tgt_indices[i]
                sims[s_idx] = -1e9  # exclude self
                order = np.argsort(-sims)[:100]
                rank = np.where(order == tgt_idx)[0]
                if len(rank) > 0:
                    r = int(rank[0]) + 1
                    ranks.append(r)
                    mrr_sum += 1.0 / r
                    if r <= 10:
                        hits10 += 1
                else:
                    ranks.append(101)

            res[(text, prefix_type)] = {
                "n_pairs": len(valid_pairs),
                "HitRate@10": round(hits10 / len(valid_pairs), 4),
                "MRR": round(mrr_sum / len(valid_pairs), 4),
                "mean_rank": round(float(np.mean(ranks)), 2),
            }
            print(f"  {text} {prefix_type}: HR@10={res[(text, prefix_type)]['HitRate@10']}, MRR={res[(text, prefix_type)]['MRR']}, mean_rank={res[(text, prefix_type)]['mean_rank']}", flush=True)

    return res


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    print("=== Experiment E10 Evaluation ===", flush=True)

    questions = load_questions()
    print(f"Loaded {len(questions)} reviewed questions.", flush=True)

    # Chunks and pericopes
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

    # Query vectors
    qpath = VECTORS_DIR / "bge-m3" / "queries" / "e7_reviewed_questions.npy"
    if not qpath.exists():
        print(f"ERROR: {qpath} not found!")
        return
    q_vecs = l2(np.load(qpath)[:, :1024])

    corpora = [
        ("hu_to_karoli_2011", "hu", "revised-karoli-2011"),
        ("hu_to_bsb", "hu", "bsb"),
        ("en_to_bsb", "en", "bsb"),
    ]

    prefix_variants = [
        ("none", "verse"),
        ("verse-refprefix", "verse-refprefix"),
        ("verse-bookprefix", "verse-bookprefix"),
    ]

    results_rows = []
    baseline_metrics = {}

    for ckey, qlang, text in corpora:
        qidx = [i for i, q in enumerate(questions) if q["lang"] == qlang]
        exp = [questions[i]["expected_verses"] for i in qidx]
        prim = [questions[i]["primary_verses"] for i in qidx]
        q_corp_vecs = q_vecs[qidx]
        v_map = v2p[text]

        # Load window and pericope vectors for fusion
        win_sims = q_corp_vecs @ l2(np.load(VECTORS_DIR / "bge-m3" / text / "window" / "vectors.npy")[:, :1024]).T
        peri_sims = q_corp_vecs @ l2(np.load(VECTORS_DIR / "bge-m3" / text / "pericope" / "vectors.npy")[:, :1024]).T

        win_ranked = [expand_chunks_to_verses(win_sims[si], chunks[(text, "window")]) for si in range(len(qidx))]
        peri_ranked = [expand_chunks_to_verses(peri_sims[si], chunks[(text, "pericope")]) for si in range(len(qidx))]

        for p_label, p_dir in prefix_variants:
            vpath = VECTORS_DIR / "bge-m3" / text / p_dir / "vectors.npy"
            if not vpath.exists():
                print(f"WARNING: {vpath} does not exist, skipping {p_label}.")
                continue

            v_vecs = l2(np.load(vpath)[:, :1024])
            v_sims = q_corp_vecs @ v_vecs.T

            # Precompute verse rankings
            v_ranked = [expand_chunks_to_verses(v_sims[si], chunks[(text, "verse")]) for si in range(len(qidx))]

            for mode in ["verse_only", "fused_all_three"]:
                q_metrics = []
                for si in range(len(qidx)):
                    qi = qidx[si]
                    q_obj = questions[qi]

                    if mode == "verse_only":
                        r = v_ranked[si]
                    else:
                        r = rrf_fuse([v_ranked[si], win_ranked[si], peri_ranked[si]])

                    top10 = flooding_cap(r, v_map)
                    top5 = top10[:5]

                    hits = [1 if v in exp[si] else 0 for v in top10]
                    n_exp = len(exp[si])
                    r10 = sum(hits) / n_exp if n_exp else 0.0
                    rr = next((1.0 / (i + 1) for i, v in enumerate(top10) if v in exp[si]), 0.0)
                    ph5 = 1.0 if any(v in prim[si] for v in top5) else 0.0

                    q_metrics.append({
                        "question_id": q_obj["question_id"],
                        "tag": q_obj["tag"],
                        "category": q_obj["category"],
                        "has_book_mention": q_obj["has_book_mention"],
                        "r10": r10,
                        "mrr": rr,
                        "ph5": ph5,
                    })

                # Evaluate slices
                slices = [
                    ("all", "all", lambda q: True),
                    ("narrow", "all", lambda q: q["tag"] == "narrow"),
                    ("broad", "all", lambda q: q["tag"] == "broad"),
                    ("book_mention", "all", lambda q: q["has_book_mention"]),
                    ("no_book_mention", "all", lambda q: not q["has_book_mention"]),
                ]
                cats = sorted(set(q["category"] for q in questions if q["lang"] == qlang))
                for c in cats:
                    slices.append(("all", c, lambda q, cat=c: q["category"] == cat))

                for q_split, cat_split, pred in slices:
                    sub_m = [m for m in q_metrics if pred(m)]
                    if not sub_m:
                        continue

                    slice_key = (ckey, mode, q_split, cat_split)
                    cur_r10 = [m["r10"] for m in sub_m]
                    cur_ph5 = [m["ph5"] for m in sub_m]

                    if p_label == "none":
                        baseline_metrics[slice_key] = {
                            "r10": cur_r10,
                            "ph5": cur_ph5,
                        }

                    base = baseline_metrics.get(slice_key)
                    if base and len(base["r10"]) == len(cur_r10):
                        dR10, ci_lo_R10, ci_hi_R10 = paired_bootstrap(cur_r10, base["r10"])
                        dPH5, ci_lo_PH5, ci_hi_PH5 = paired_bootstrap(cur_ph5, base["ph5"])
                        sig_R10 = "yes" if (ci_lo_R10 > 0 or ci_hi_R10 < 0) and abs(dR10) > 1e-6 else "no"
                        sig_PH5 = "yes" if (ci_lo_PH5 > 0 or ci_hi_PH5 < 0) and abs(dPH5) > 1e-6 else "no"
                    else:
                        dR10, ci_lo_R10, ci_hi_R10, sig_R10 = 0.0, 0.0, 0.0, "no"
                        dPH5, ci_lo_PH5, ci_hi_PH5, sig_PH5 = 0.0, 0.0, 0.0, "no"

                    row = {
                        "corpus": ckey,
                        "prefix_variant": p_label,
                        "mode": mode,
                        "question_split": q_split,
                        "category": cat_split,
                        "n_questions": len(sub_m),
                        "Recall@10": round(float(np.mean(cur_r10)), 4),
                        "MRR": round(float(np.mean([m["mrr"] for m in sub_m])), 4),
                        "PrimaryHit@5": round(float(np.mean(cur_ph5)), 4),
                        "delta_R10_vs_none": round(dR10, 4),
                        "ci95_lo_R10": round(ci_lo_R10, 4),
                        "ci95_hi_R10": round(ci_hi_R10, 4),
                        "R10_significant": sig_R10,
                        "delta_PH5_vs_none": round(dPH5, 4),
                        "ci95_lo_PH5": round(ci_lo_PH5, 4),
                        "ci95_hi_PH5": round(ci_hi_PH5, 4),
                        "PH5_significant": sig_PH5,
                    }
                    results_rows.append(row)

    # Run cross-book parallel evaluation
    print("\n--- Running Cross-Book OpenBible Parallels Test ---", flush=True)
    cross_res = run_cross_book_test()
    for (text, p_type), m in cross_res.items():
        results_rows.append({
            "corpus": f"cross_book_{text}",
            "prefix_variant": p_type,
            "mode": "cross_book_openbible",
            "question_split": "openbible_pairs",
            "category": "cross_book_parallels",
            "n_questions": m["n_pairs"],
            "Recall@10": m["HitRate@10"],
            "MRR": m["MRR"],
            "PrimaryHit@5": m["HitRate@10"],
            "delta_R10_vs_none": 0.0,
            "ci95_lo_R10": 0.0,
            "ci95_hi_R10": 0.0,
            "R10_significant": "no",
            "delta_PH5_vs_none": 0.0,
            "ci95_lo_PH5": 0.0,
            "ci95_hi_PH5": 0.0,
            "PH5_significant": "no",
        })

    # Save to results/e10.csv
    out_csv = RESULTS_DIR / "e10.csv"
    fieldnames = [
        "corpus",
        "prefix_variant",
        "mode",
        "question_split",
        "category",
        "n_questions",
        "Recall@10",
        "MRR",
        "PrimaryHit@5",
        "delta_R10_vs_none",
        "ci95_lo_R10",
        "ci95_hi_R10",
        "R10_significant",
        "delta_PH5_vs_none",
        "ci95_lo_PH5",
        "ci95_hi_PH5",
        "PH5_significant",
    ]
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results_rows)
    print(f"Saved {len(results_rows)} rows to {out_csv}.", flush=True)


if __name__ == "__main__":
    main()
