#!/usr/bin/env python3
"""How much does the flooding-cap bug in evaluation/experiments/src/eval_e7.py change E7?

The bug: eval_e7.py derives a verse's pericope id with
`chunk_id.split("__p")[0]`, intending to strip a `__p1` split-part suffix. Every
pericope chunk_id also contains the segment `__pericope__`, so the split happens
there instead and every verse in the corpus maps to one id (the corpus slug).
`apply_flooding_cap(..., max_per_pericope=3, top_n=10)` then admits 3 verses in
total rather than 3 per pericope, so every E6/E7 Recall@10 and nDCG@10 is
computed over a 3-verse list. HitRate@5 is measured on chunks before the cap and
is unaffected; MRR is affected only when the first hit sits below rank 3.

This script recomputes E7 for M1 (bge-m3) over all three corpora and all eight
variants, both ways, and reports the deltas. It changes nothing in evaluation/experiments/.
Writes evaluation/cross-check/results/e7_cap_check.csv.
"""

import csv
import json
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

CLAUDE = Path(__file__).resolve().parent.parent
GEM = CLAUDE.parent / "experiments"
VEC = GEM / "vectors" / "bge-m3"
OUT = CLAUDE / "results" / "e7_cap_check.csv"

DIM = 1024
RRF_K = 60
LEVELS = ["verse", "window", "pericope", "pericope-noheading"]
VARIANTS = ["verse_only", "window_only", "pericope_only", "pericope_noheading",
            "verse_window_rrf", "verse_pericope_rrf", "all_three_rrf"]
CORPORA = [("hu_to_karoli_2011", "hu", "revised-karoli-2011"),
           ("hu_to_bsb", "hu", "bsb"),
           ("en_to_bsb", "en", "bsb")]


def l2(v):
    v = np.asarray(v, dtype=np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)


def dcg(hits, k=10):
    return sum(1.0 / np.log2(i + 2) for i in range(min(k, len(hits))) if hits[i])


def idcg(n, k=10):
    n = min(k, n)
    return sum(1.0 / np.log2(i + 2) for i in range(n)) if n > 0 else 1.0


def cap(vids, v2p, max_per=3, top_n=10):
    out, c = [], defaultdict(int)
    for v in vids:
        p = v2p.get(v, v)
        if c[p] < max_per:
            out.append(v)
            c[p] += 1
            if len(out) >= top_n:
                break
    return out


def rrf(lists, k=RRF_K):
    s = defaultdict(float)
    for lst in lists:
        for i, it in enumerate(lst):
            s[it] += 1.0 / (k + i + 1)
    return sorted(s.keys(), key=lambda x: -s[x])


def boot(a, b, n=1000, seed=42):
    d = a - b
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), size=(n, len(d)))
    lo, hi = np.percentile(d[idx].mean(axis=1), [2.5, 97.5])
    return float(d.mean()), float(lo), float(hi)


def main():
    bundle = json.load(open(GEM / "data" / "chunks" / "queries_bundle.json",
                            encoding="utf-8"))
    questions = bundle["e7_questions"]
    qv = l2(np.load(VEC / "queries" / "e7_questions.npy")[:, :DIM])

    rows = []
    for ckey, lang, slug in CORPORA:
        qidx = [i for i, q in enumerate(questions) if q["lang"] == lang]
        chunks, vecs = {}, {}
        for lvl in LEVELS:
            p = VEC / slug / lvl
            if not (p / "vectors.npy").exists():
                continue
            chunks[lvl] = pq.read_table(p / "chunks.parquet").to_pylist()
            vecs[lvl] = l2(np.load(p / "vectors.npy")[:, :DIM])

        # two verse -> pericope maps: as shipped, and corrected
        v2p_bug, v2p_fix = {}, {}
        for c in chunks["pericope"]:
            for vid in c["verse_ids"]:
                v2p_bug[vid] = c["chunk_id"].split("__p")[0]
                v2p_fix[vid] = re.sub(r"__p\d+$", "", c["chunk_id"])

        ranked = {lvl: [] for lvl in chunks}
        for lvl in chunks:
            sims = qv[qidx] @ vecs[lvl].T
            for si in range(len(qidx)):
                best = defaultdict(float)
                for ci in np.argsort(-sims[si])[:100]:
                    s = float(sims[si, ci])
                    for vid in chunks[lvl][ci]["verse_ids"]:
                        if s > best[vid]:
                            best[vid] = s
                ranked[lvl].append(sorted(best.keys(), key=lambda v: -best[v]))

        for var in VARIANTS:
            if var == "pericope_noheading" and "pericope-noheading" not in ranked:
                continue
            acc = {"bug": defaultdict(list), "fix": defaultdict(list)}
            for si, qi in enumerate(qidx):
                exp = set(questions[qi]["expected_verses"])
                if var == "verse_only":
                    base = ranked["verse"][si]
                elif var == "window_only":
                    base = ranked["window"][si]
                elif var == "pericope_only":
                    base = ranked["pericope"][si]
                elif var == "pericope_noheading":
                    base = ranked["pericope-noheading"][si]
                elif var == "verse_window_rrf":
                    base = rrf([ranked["verse"][si], ranked["window"][si]])
                elif var == "verse_pericope_rrf":
                    base = rrf([ranked["verse"][si], ranked["pericope"][si]])
                else:
                    base = rrf([ranked["verse"][si], ranked["window"][si],
                                ranked["pericope"][si]])
                for tag, v2p in (("bug", v2p_bug), ("fix", v2p_fix)):
                    c = cap(base, v2p)
                    hits = [1 if v in exp else 0 for v in c]
                    acc[tag]["r10"].append(sum(hits) / len(exp))
                    acc[tag]["ndcg"].append(dcg(hits) / idcg(len(exp)))
                    acc[tag]["mrr"].append(
                        next((1.0 / i for i, v in enumerate(c, 1) if v in exp), 0.0))
                    acc[tag]["n"].append(len(c))

            r = {"corpus": ckey, "variant": var,
                 "mean_returned_as_shipped": round(float(np.mean(acc["bug"]["n"])), 2),
                 "mean_returned_corrected": round(float(np.mean(acc["fix"]["n"])), 2)}
            for m in ("r10", "ndcg", "mrr"):
                a = np.array(acc["fix"][m])
                b = np.array(acc["bug"][m])
                d, lo, hi = boot(a, b)
                r[f"{m}_as_shipped"] = round(float(b.mean()), 4)
                r[f"{m}_corrected"] = round(float(a.mean()), 4)
                r[f"{m}_delta"] = round(d, 4)
                r[f"{m}_ci95_lo"] = round(lo, 4)
                r[f"{m}_ci95_hi"] = round(hi, 4)
                r[f"{m}_significant"] = "yes" if (lo > 0 or hi < 0) else "no"
            rows.append(r)
            print(f"{ckey:20s} {var:20s} R@10 {r['r10_as_shipped']:.4f} -> "
                  f"{r['r10_corrected']:.4f} ({r['r10_delta']:+.4f} "
                  f"[{r['r10_ci95_lo']:+.4f},{r['r10_ci95_hi']:+.4f}] "
                  f"{r['r10_significant']})  verses {r['mean_returned_as_shipped']} -> "
                  f"{r['mean_returned_corrected']}", flush=True)

    with open(OUT, "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wr.writeheader()
        wr.writerows(rows)

    # does the ordering of variants change?
    print("\nvariant ranking by Recall@10, per corpus:")
    for ckey, _, _ in CORPORA:
        sub = [r for r in rows if r["corpus"] == ckey]
        a = [r["variant"] for r in sorted(sub, key=lambda r: -r["r10_as_shipped"])]
        b = [r["variant"] for r in sorted(sub, key=lambda r: -r["r10_corrected"])]
        print(f"  {ckey}\n    as shipped: {' > '.join(a)}\n    corrected : {' > '.join(b)}"
              f"\n    same order: {a == b}")
    print(f"\n-> {OUT}")


if __name__ == "__main__":
    main()
