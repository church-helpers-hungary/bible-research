#!/usr/bin/env python3
"""E6/E7 re-scored with the flooding cap fixed, for every model.

Why this exists. evaluation/experiments/src/eval_e7.py derives a verse's pericope id with
`chunk_id.split("__p")[0]`, intending to strip a `__p1` split-part suffix. Every
pericope chunk_id also contains the segment `__pericope__`, so the split lands
there and every verse in a corpus collapses onto one id; the flooding cap then
admits 3 verses in total rather than 3 per pericope, and every Recall@10 and
nDCG@10 in e6.csv/e7.csv is computed over a 3-verse list. evaluation/cross-check/src/
e7_cap_check.py established the size of that for M1; this script re-scores the
whole grid.

Everything else is deliberately identical to eval_e7.py: the same vectors, the
same chunk files, the same 100 questions, verse expansion keeping the max chunk
score per verse, RRF k = 60, HitRate@5 measured on the top 5 chunks before
expansion, and 1,000-resample paired bootstraps at seed 42 against M1 verse-only
(re-scored with the fixed cap, so the deltas are internally consistent).

Two deviations, both reported rather than silently applied:

  * `all_three_weighted_rrf` is kept exactly as eval_e7.py has it — weights
    hardcoded [0.5, 0.25, 0.25] and evaluated on all questions — so the rows
    stay comparable with e7.csv. Its code comment claims the weights were
    "tuned on even questions", but nothing tunes them.
  * `all_three_weighted_tuned` is the variant the spec actually asks for: the
    weight grid is searched on a seed-42 half of the questions and scored on the
    held-out half, so the number is not read off its own tuning data. Its
    n_questions is therefore half the others'.

Writes evaluation/cross-check/results/e7_fixed.csv, e6_fixed.csv (the chunking-variant subset,
matching what evaluation/experiments/results/e6.csv contains), e7_fixed_per_question.csv (which
eval_e7.py's docstring promises and does not write) and e7_fixed_meta.json.
Nothing in evaluation/experiments/ is modified.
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

CLAUDE = Path(__file__).resolve().parent.parent
GEM = CLAUDE.parent / "experiments"
VECTORS = GEM / "vectors"
RESULTS = CLAUDE / "results"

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
CORPORA = [("hu_to_karoli_2011", "hu", "revised-karoli-2011"),
           ("hu_to_bsb", "hu", "bsb"),
           ("en_to_bsb", "en", "bsb")]
LEVELS = ["verse", "window", "pericope", "pericope-noheading"]
VARIANTS = ["verse_only", "window_only", "pericope_only", "pericope_noheading",
            "verse_window_rrf", "verse_pericope_rrf", "all_three_rrf",
            "all_three_weighted_rrf", "all_three_weighted_tuned"]
# the subset evaluation/experiments/results/e6.csv carries
E6_VARIANTS = ["verse_only", "window_only", "pericope_only",
               "pericope_noheading", "all_three_rrf"]

WEIGHT_GRID = [w for w in itertools.product([0.2, 0.3, 0.4, 0.5, 0.6],
                                            [0.1, 0.2, 0.3, 0.4],
                                            [0.1, 0.2, 0.3, 0.4])
               if abs(sum(w) - 1.0) < 1e-9]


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
    return {
        "r10": sum(hits) / len(exp),
        "mrr": next((1.0 / i for i, v in enumerate(top10, 1) if v in exp), 0.0),
        "ndcg": dcg(hits) / idcg(len(exp)),
    }


def main():
    t0 = time.time()
    RESULTS.mkdir(parents=True, exist_ok=True)

    bundle = json.load(open(GEM / "data" / "chunks" / "queries_bundle.json",
                            encoding="utf-8"))
    questions = bundle["e7_questions"]

    # chunk metadata is shared per (model slug, corpus, level)
    chunks = {}
    for _, slug, _ in MODELS:
        for _, _, text in CORPORA:
            for lvl in LEVELS:
                p = VECTORS / slug / text / lvl / "chunks.parquet"
                if p.exists() and (slug, text, lvl) not in chunks:
                    chunks[(slug, text, lvl)] = pq.read_table(p).to_pylist()

    # verse -> pericope, corrected. Strip only a trailing __p<N>.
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
    # (corpus, q_idx) -> metrics of M1 verse-only under the fixed cap
    baseline = {}

    def ranked_lists(mlabel, slug, dim, text, qidx):
        """-> (level -> [ranked verse ids per question], level -> [hr5])."""
        rv, hr = {}, {}
        for lvl in LEVELS:
            p = VECTORS / slug / text / lvl / "vectors.npy"
            if not p.exists():
                continue
            vecs = l2(np.load(p)[:, :dim])
            cs = chunks[(slug, text, lvl)]
            if vecs.shape[0] != len(cs):
                raise RuntimeError(f"{slug}/{text}/{lvl}: {vecs.shape[0]} vectors "
                                   f"vs {len(cs)} chunks")
            qv = l2(np.load(VECTORS / slug / "queries" / "e7_questions.npy")[:, :dim])
            sims = qv[qidx] @ vecs.T
            rv[lvl], hr[lvl] = [], []
            for si in range(len(qidx)):
                order = np.argsort(-sims[si])[:100]
                exp = set(questions[qidx[si]]["expected_verses"])
                hr[lvl].append(1.0 if any(set(cs[c]["verse_ids"]) & exp
                                          for c in order[:5]) else 0.0)
                best = defaultdict(float)
                for c in order:
                    s = float(sims[si, c])
                    for vid in cs[c]["verse_ids"]:
                        if s > best[vid]:
                            best[vid] = s
                rv[lvl].append(sorted(best.keys(), key=lambda v: -best[v]))
            del vecs, sims
        return rv, hr

    # ---- pass 1: the corrected baseline, M1 verse-only
    for ckey, lang, text in CORPORA:
        qidx = [i for i, q in enumerate(questions) if q["lang"] == lang]
        rv, hr = ranked_lists("M1", "bge-m3", 1024, text, qidx)
        pmap = v2p[("bge-m3", text)]
        for si, qi in enumerate(qidx):
            exp = set(questions[qi]["expected_verses"])
            top10 = flooding_cap(rv["verse"][si], pmap)
            m = score(top10, exp)
            m["hr5"] = hr["verse"][si]
            baseline[(ckey, qi)] = m
    print(f"corrected M1 verse-only baseline ready ({time.time() - t0:.0f}s)",
          flush=True)

    # ---- pass 2: the full grid
    for mlabel, slug, dim in MODELS:
        for ckey, lang, text in CORPORA:
            qidx = [i for i, q in enumerate(questions) if q["lang"] == lang]
            rv, hr = ranked_lists(mlabel, slug, dim, text, qidx)
            pmap = v2p[(slug, text)]

            # tuned weights: grid-search Recall@10 on a seed-42 half
            rng = np.random.default_rng(SEED)
            perm = rng.permutation(len(qidx))
            tune_i = sorted(perm[: len(qidx) // 2].tolist())
            held_i = sorted(perm[len(qidx) // 2:].tolist())
            best_w, best_s = None, -1.0
            for wt in WEIGHT_GRID:
                tot = 0.0
                for si in tune_i:
                    exp = set(questions[qidx[si]]["expected_verses"])
                    f = rrf_fuse([rv["verse"][si], rv["window"][si],
                                  rv["pericope"][si]], weights=list(wt))
                    tot += score(flooding_cap(f, pmap), exp)["r10"]
                if tot / len(tune_i) > best_s:
                    best_s, best_w = tot / len(tune_i), list(wt)

            for var in VARIANTS:
                if var == "pericope_noheading" and "pericope-noheading" not in rv:
                    continue
                eval_si = held_i if var == "all_three_weighted_tuned" else \
                    list(range(len(qidx)))
                got = {}
                for si in eval_si:
                    exp = set(questions[qidx[si]]["expected_verses"])
                    if var == "verse_only":
                        fused, h = rv["verse"][si], hr["verse"][si]
                    elif var == "window_only":
                        fused, h = rv["window"][si], hr["window"][si]
                    elif var == "pericope_only":
                        fused, h = rv["pericope"][si], hr["pericope"][si]
                    elif var == "pericope_noheading":
                        fused, h = (rv["pericope-noheading"][si],
                                    hr["pericope-noheading"][si])
                    elif var == "verse_window_rrf":
                        fused = rrf_fuse([rv["verse"][si], rv["window"][si]])
                        h = max(hr["verse"][si], hr["window"][si])
                    elif var == "verse_pericope_rrf":
                        fused = rrf_fuse([rv["verse"][si], rv["pericope"][si]])
                        h = max(hr["verse"][si], hr["pericope"][si])
                    else:
                        wt = (None if var == "all_three_rrf" else
                              [0.5, 0.25, 0.25] if var == "all_three_weighted_rrf"
                              else best_w)
                        fused = rrf_fuse([rv["verse"][si], rv["window"][si],
                                          rv["pericope"][si]], weights=wt)
                        h = max(hr["verse"][si], hr["window"][si],
                                hr["pericope"][si])
                    top10 = flooding_cap(fused, pmap)
                    m = score(top10, exp)
                    m["hr5"] = h
                    got[si] = (m, top10)
                    if mlabel == "M1":
                        qq = questions[qidx[si]]
                        per_q.append({
                            "corpus": ckey, "model": mlabel, "variant": var,
                            "question_id": qq["id"], "tag": qq["type"],
                            "expected": ";".join(qq["expected_verses"]),
                            "top10": ";".join(top10),
                            "Recall@10": round(m["r10"], 4),
                            "MRR": round(m["mrr"], 4),
                            "nDCG@10": round(m["ndcg"], 4),
                            "HitRate@5": m["hr5"],
                        })

                for split in ("all", "narrow", "broad"):
                    sel = [si for si in eval_si
                           if split == "all"
                           or questions[qidx[si]]["type"] == split]
                    if not sel:
                        continue
                    r10 = [got[si][0]["r10"] for si in sel]
                    hr5 = [got[si][0]["hr5"] for si in sel]
                    b_r10 = [baseline[(ckey, qidx[si])]["r10"] for si in sel]
                    b_hr5 = [baseline[(ckey, qidx[si])]["hr5"] for si in sel]
                    d_r, lo_r, hi_r = paired_bootstrap(r10, b_r10)
                    d_h, lo_h, hi_h = paired_bootstrap(hr5, b_hr5)
                    lvl_for_count = {"verse_only": "verse",
                                     "window_only": "window",
                                     "pericope_only": "pericope",
                                     "pericope_noheading": "pericope-noheading"}
                    if var in lvl_for_count:
                        vc = len(chunks[(slug, text, lvl_for_count[var])])
                    elif var == "verse_window_rrf":
                        vc = (len(chunks[(slug, text, "verse")])
                              + len(chunks[(slug, text, "window")]))
                    elif var == "verse_pericope_rrf":
                        vc = (len(chunks[(slug, text, "verse")])
                              + len(chunks[(slug, text, "pericope")]))
                    else:
                        vc = sum(len(chunks[(slug, text, l)])
                                 for l in ("verse", "window", "pericope"))
                    rows.append({
                        "corpus": ckey, "model": mlabel, "dim": dim,
                        "variant": var, "question_split": split,
                        "n_questions": len(sel), "vector_count": vc,
                        "Recall@10": round(float(np.mean(r10)), 4),
                        "MRR": round(float(np.mean(
                            [got[si][0]["mrr"] for si in sel])), 4),
                        "nDCG@10": round(float(np.mean(
                            [got[si][0]["ndcg"] for si in sel])), 4),
                        "HitRate@5": round(float(np.mean(hr5)), 4),
                        "delta_R10_vs_M1_verse": round(d_r, 4),
                        "ci95_lo_R10": round(lo_r, 4),
                        "ci95_hi_R10": round(hi_r, 4),
                        "R10_significant": "yes" if (lo_r > 0 or hi_r < 0) else "no",
                        "delta_HR5_vs_M1_verse": round(d_h, 4),
                        "ci95_lo_HR5": round(lo_h, 4),
                        "ci95_hi_HR5": round(hi_h, 4),
                        "HR5_significant": "yes" if (lo_h > 0 or hi_h < 0) else "no",
                        "tuned_weights": ("/".join(f"{x:g}" for x in best_w)
                                          if var == "all_three_weighted_tuned"
                                          else ""),
                    })
            print(f"  {mlabel:12s} {ckey:20s} done "
                  f"(tuned weights {best_w}, {time.time() - t0:.0f}s)", flush=True)

    cols = list(rows[0].keys())
    with open(RESULTS / "e7_fixed.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=cols)
        wr.writeheader()
        wr.writerows(rows)
    with open(RESULTS / "e6_fixed.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=cols)
        wr.writeheader()
        wr.writerows([r for r in rows if r["variant"] in E6_VARIANTS])
    with open(RESULTS / "e7_fixed_per_question.csv", "w", newline="",
              encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(per_q[0].keys()))
        wr.writeheader()
        wr.writerows(per_q)
    meta = {
        "seed": SEED, "n_boot": N_BOOT, "rrf_k": RRF_K,
        "max_per_pericope": MAX_PER_PERICOPE, "top_n": TOP_N,
        "models": [m[0] for m in MODELS], "variants": VARIANTS,
        "baseline": "M1 verse_only, re-scored with the fixed flooding cap",
        "fix": "pericope id = re.sub(r'__p\\\\d+$', '', chunk_id); eval_e7.py "
               "uses chunk_id.split('__p')[0], which truncates at '__pericope__'",
        "weight_grid_size": len(WEIGHT_GRID),
        "rows": len(rows), "elapsed_sec": round(time.time() - t0, 1),
    }
    with open(RESULTS / "e7_fixed_meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    print(f"\n{len(rows)} rows in {meta['elapsed_sec']}s -> "
          f"evaluation/cross-check/results/e7_fixed.csv, e6_fixed.csv, "
          f"e7_fixed_per_question.csv")


if __name__ == "__main__":
    main()
