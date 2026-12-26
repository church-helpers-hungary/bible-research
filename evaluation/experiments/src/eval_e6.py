#!/usr/bin/env python3
"""Experiment E6: Chunking variants scored on E2's 50 Nave's topics.

Evaluates 9 chunking/fusion variants across 7 models x 3 corpora:
  - hu_topics_to_karoli_2011 (Hungarian topics -> Revised Karoli 2011)
  - hu_topics_to_bsb (Hungarian topics -> BSB)
  - en_topics_to_bsb (English topics -> BSB)

Headline metric: CappedRecall@20 = hits / min(len(expected), 20)
HitRate@5 on top 5 chunks before verse expansion
Flooding cap: max 3 verses per pericope (fixed regex ID)
1,000-resample paired bootstrap against M1 verse-only on the same topics.

Writes:
  results/e6_topics.csv
  results/e6_topics_per_topic.csv
  results/e6_topics_meta.json
"""

import ast
import csv
import itertools
import json
import re
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

BASE_DIR = Path(__file__).resolve().parent.parent
VECTORS_DIR = BASE_DIR / "vectors"
RESULTS_DIR = BASE_DIR / "results"

SEED = 42
RRF_K = 60
N_BOOT = 1000
MAX_PER_PERICOPE = 3
TOP_N = 20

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
    ("hu_topics_to_karoli_2011", "hu", "revised-karoli-2011"),
    ("hu_topics_to_bsb", "hu", "bsb"),
    ("en_topics_to_bsb", "en", "bsb"),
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


def dcg(hits, k):
    return sum(1.0 / np.log2(i + 2) for i in range(min(k, len(hits))) if hits[i])


def idcg(n, k):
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


def score(top20, exp):
    h20 = [1 if v in exp else 0 for v in top20]
    h10 = h20[:10]
    return {
        "c20": sum(h20) / min(len(exp), 20),
        "c10": sum(h10) / min(len(exp), 10),
        "mrr": next((1.0 / i for i, v in enumerate(top20, 1) if v in exp), 0.0),
        "ndcg20": dcg(h20, 20) / idcg(len(exp), 20),
    }


def main():
    t0 = time.time()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    bundle = json.load(open(BASE_DIR / "data" / "chunks" / "queries_bundle.json", encoding="utf-8"))
    naves = json.load(open(BASE_DIR / "data" / "processed" / "naves_topics.json", encoding="utf-8"))

    topics_en = bundle["e2_topics_en"]
    topics_hu = bundle["e2_topics_hu"]
    expected = []
    for t in topics_en:
        v = naves[t.upper()]
        expected.append(set(ast.literal_eval(v) if isinstance(v, str) else v))
    sizes = [len(e) for e in expected]
    print(f"{len(topics_en)} topics, expected verses per topic: min {min(sizes)} median {int(np.median(sizes))} max {max(sizes)}", flush=True)

    chunks = {}
    for _, slug, _ in MODELS:
        for _, _, text in CORPORA:
            for lvl in LEVELS:
                p = VECTORS_DIR / slug / text / lvl / "chunks.parquet"
                if p.exists() and (slug, text, lvl) not in chunks:
                    chunks[(slug, text, lvl)] = pq.read_table(p).to_pylist()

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

    def ranked_lists(slug, dim, text, lang):
        qv = l2(np.load(VECTORS_DIR / slug / "queries" / f"e2_topics_{lang}.npy")[:, :dim])
        rv, hr = {}, {}
        for lvl in LEVELS:
            p = VECTORS_DIR / slug / text / lvl / "vectors.npy"
            if not p.exists():
                continue
            vecs = l2(np.load(p)[:, :dim])
            cs = chunks[(slug, text, lvl)]
            if vecs.shape[0] != len(cs):
                raise RuntimeError(f"{slug}/{text}/{lvl}: {vecs.shape[0]} vectors vs {len(cs)} chunks")
            sims = qv @ vecs.T
            rv[lvl], hr[lvl] = [], []
            for ti in range(len(topics_en)):
                order = np.argsort(-sims[ti])[:200]
                hr[lvl].append(1.0 if any(set(cs[c]["verse_ids"]) & expected[ti] for c in order[:5]) else 0.0)
                best = defaultdict(float)
                for c in order:
                    s = float(sims[ti, c])
                    for vid in cs[c]["verse_ids"]:
                        if s > best[vid]:
                            best[vid] = s
                rv[lvl].append(sorted(best.keys(), key=lambda v: -best[v]))
            del vecs, sims
        return rv, hr

    rows, per_topic, baseline = [], [], {}

    # Baseline: M1 verse-only
    for ckey, lang, text in CORPORA:
        rv, hr = ranked_lists("bge-m3", 1024, text, lang)
        pmap = v2p[("bge-m3", text)]
        for ti in range(len(topics_en)):
            m = score(flooding_cap(rv["verse"][ti], pmap), expected[ti])
            m["hr5"] = hr["verse"][ti]
            baseline[(ckey, ti)] = m
    print(f"baseline ready ({time.time() - t0:.0f}s)", flush=True)

    for mlabel, slug, dim in MODELS:
        for ckey, lang, text in CORPORA:
            rv, hr = ranked_lists(slug, dim, text, lang)
            pmap = v2p[(slug, text)]

            rng = np.random.default_rng(SEED)
            perm = rng.permutation(len(topics_en))
            tune_i = sorted(perm[: len(topics_en) // 2].tolist())
            held_i = sorted(perm[len(topics_en) // 2 :].tolist())
            best_w, best_s = None, -1.0
            for wt in WEIGHT_GRID:
                tot = sum(
                    score(flooding_cap(rrf_fuse([rv["verse"][ti], rv["window"][ti], rv["pericope"][ti]], weights=list(wt)), pmap), expected[ti])["c20"]
                    for ti in tune_i
                )
                if tot / len(tune_i) > best_s:
                    best_s, best_w = tot / len(tune_i), list(wt)

            for var in VARIANTS:
                if var == "pericope_noheading" and "pericope-noheading" not in rv:
                    continue
                sel = held_i if var == "all_three_weighted_tuned" else list(range(len(topics_en)))
                got = {}
                for ti in sel:
                    if var == "verse_only":
                        fused, h = rv["verse"][ti], hr["verse"][ti]
                    elif var == "window_only":
                        fused, h = rv["window"][ti], hr["window"][ti]
                    elif var == "pericope_only":
                        fused, h = rv["pericope"][ti], hr["pericope"][ti]
                    elif var == "pericope_noheading":
                        fused, h = (rv["pericope-noheading"][ti], hr["pericope-noheading"][ti])
                    elif var == "verse_window_rrf":
                        fused = rrf_fuse([rv["verse"][ti], rv["window"][ti]])
                        h = max(hr["verse"][ti], hr["window"][ti])
                    elif var == "verse_pericope_rrf":
                        fused = rrf_fuse([rv["verse"][ti], rv["pericope"][ti]])
                        h = max(hr["verse"][ti], hr["pericope"][ti])
                    else:
                        wt = None if var == "all_three_rrf" else ([0.5, 0.25, 0.25] if var == "all_three_weighted_rrf" else best_w)
                        fused = rrf_fuse([rv["verse"][ti], rv["window"][ti], rv["pericope"][ti]], weights=wt)
                        h = max(hr["verse"][ti], hr["window"][ti], hr["pericope"][ti])
                    top20 = flooding_cap(fused, pmap)
                    m = score(top20, expected[ti])
                    m["hr5"] = h
                    got[ti] = m
                    if mlabel == "M1":
                        per_topic.append({
                            "corpus": ckey,
                            "model": mlabel,
                            "variant": var,
                            "topic_en": topics_en[ti],
                            "topic_hu": topics_hu[ti],
                            "n_expected": len(expected[ti]),
                            "CappedRecall@20": round(m["c20"], 4),
                            "HitRate@5": m["hr5"],
                            "MRR": round(m["mrr"], 4),
                            "top20": ";".join(top20),
                        })

                c20 = [got[ti]["c20"] for ti in sel]
                hr5 = [got[ti]["hr5"] for ti in sel]
                b20 = [baseline[(ckey, ti)]["c20"] for ti in sel]
                bh5 = [baseline[(ckey, ti)]["hr5"] for ti in sel]
                d20, lo20, hi20 = paired_bootstrap(c20, b20)
                dh5, loh5, hih5 = paired_bootstrap(hr5, bh5)
                lvl_count = {
                    "verse_only": "verse",
                    "window_only": "window",
                    "pericope_only": "pericope",
                    "pericope_noheading": "pericope-noheading",
                }
                if var in lvl_count:
                    vc = len(chunks[(slug, text, lvl_count[var])])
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
                    "n_topics": len(sel),
                    "vector_count": vc,
                    "CappedRecall@20": round(float(np.mean(c20)), 4),
                    "CappedRecall@10": round(float(np.mean([got[ti]["c10"] for ti in sel])), 4),
                    "HitRate@5": round(float(np.mean(hr5)), 4),
                    "MRR": round(float(np.mean([got[ti]["mrr"] for ti in sel])), 4),
                    "nDCG@20": round(float(np.mean([got[ti]["ndcg20"] for ti in sel])), 4),
                    "delta_C20_vs_M1_verse": round(d20, 4),
                    "ci95_lo_C20": round(lo20, 4),
                    "ci95_hi_C20": round(hi20, 4),
                    "C20_significant": "yes" if (lo20 > 0 or hi20 < 0) else "no",
                    "delta_HR5_vs_M1_verse": round(dh5, 4),
                    "ci95_lo_HR5": round(loh5, 4),
                    "ci95_hi_HR5": round(hih5, 4),
                    "HR5_significant": "yes" if (loh5 > 0 or hih5 < 0) else "no",
                    "tuned_weights": ("/".join(f"{x:g}" for x in best_w) if var == "all_three_weighted_tuned" else ""),
                })
            print(f"  {mlabel:12s} {ckey:26s} done ({time.time() - t0:.0f}s)", flush=True)

    with open(RESULTS_DIR / "e6_topics.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wr.writeheader()
        wr.writerows(rows)

    with open(RESULTS_DIR / "e6_topics_per_topic.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(per_topic[0].keys()))
        wr.writeheader()
        wr.writerows(per_topic)

    meta = {
        "seed": SEED,
        "n_boot": N_BOOT,
        "rrf_k": RRF_K,
        "top_n": TOP_N,
        "max_per_pericope": MAX_PER_PERICOPE,
        "n_topics": len(topics_en),
        "expected_per_topic": {"min": min(sizes), "max": max(sizes), "median": int(np.median(sizes))},
        "primary_metric": "CappedRecall@20 = hits / min(len(expected), 20)",
        "baseline": "M1 verse_only on the same topics",
        "models": [m[0] for m in MODELS],
        "variants": VARIANTS,
        "rows": len(rows),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    with open(RESULTS_DIR / "e6_topics_meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    print(f"\n{len(rows)} rows in {meta['elapsed_sec']}s -> results/e6_topics.csv")


if __name__ == "__main__":
    main()
