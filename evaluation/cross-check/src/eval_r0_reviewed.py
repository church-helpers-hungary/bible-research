#!/usr/bin/env python3
"""Round 3 Step 0 / R0: the chunking variants re-scored on the reviewed question set.

AGENT_BRIEF_ROUND3.md §3.3 asks for E6/E7 re-run on evaluation/data/questions_reviewed.csv
(198 rows, up from round 2's 100) with the reviewed answer key and three metrics
round 2 did not have:

  Recall@10        against `expected_verses`, as round 2 scored it
  PrimaryHit@5     at least one `primary_verses` entry in the top 5
                   -- the headline metric for narrow questions
  GroupCoverage@10 groups with >= 1 verse in the top 10 / number of groups
  AllGroups@10     1 if every group is hit, else 0
                   -- both only for rows carrying `answer_groups`

The point of the exercise: round 2's conclusions rest on an unreviewed answer
key that treated every expected verse as equally correct. The reviewed set
splits the verses that *answer* a question from the ones merely on topic, and
adds 98 questions in six new categories (gospel parallels, Paul quoting the OT,
messianic and end-time prophecy). If "fuse the levels, never pericope alone"
survives that, it is a much stronger claim than round 2 could make.

MODEL COVERAGE IS PARTIAL, and deliberately so. The 98 new questions have no
embeddings in the round 2 vector set, so queries must be embedded locally, and
only M1 (`BAAI/bge-m3`) and M4 (`intfloat/multilingual-e5-large`) are in the
local Hugging Face cache -- M6 and M7 are Qwen3 models that were pulled on the
GPU server and are impractical here. M1 is the recommended production model, so
round 3's question 1 is answered for the model that matters; M6/M7 need the GPU
run. The corpus indexes themselves are reused unchanged.

Everything else follows evaluation/cross-check/src/eval_e7_fixed.py exactly: verse expansion
keeping the max chunk score per verse, RRF k = 60, the flooding cap at 3 verses
per pericope with the id derived correctly, and 1,000-resample paired bootstraps
at seed 42 against M1 verse-only on this same question set.

Writes evaluation/cross-check/results/r0_reviewed.csv (one row per model x corpus x variant x
slice), r0_reviewed_per_question.csv and r0_reviewed_meta.json.
"""

import csv
import itertools
import json
import re
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

CLAUDE = Path(__file__).resolve().parent.parent
ROOT = CLAUDE.parent
GEM = ROOT / "experiments"
VECTORS = GEM / "vectors"
QUESTIONS = ROOT / "data" / "questions_reviewed.csv"
RESULTS = CLAUDE / "results"
CACHE = CLAUDE / "data" / "embeddings"

SEED = 42
RRF_K = 60
N_BOOT = 1000
MAX_PER_PERICOPE = 3
TOP_N = 10

# (label, vectors dir, dim, hf id, query prefix) -- only locally cached models
MODELS = [
    ("M1", "bge-m3", 1024, "BAAI/bge-m3", ""),
    ("M4", "multilingual-e5-large", 1024, "intfloat/multilingual-e5-large", "query: "),
]
CORPORA = [("hu_to_karoli_2011", "hu", "revised-karoli-2011"),
           ("hu_to_bsb", "hu", "bsb"),
           ("en_to_bsb", "en", "bsb")]
LEVELS = ["verse", "window", "pericope", "pericope-noheading"]
VARIANTS = ["verse_only", "window_only", "pericope_only", "pericope_noheading",
            "verse_window_rrf", "verse_pericope_rrf", "all_three_rrf",
            "all_three_weighted_rrf", "all_three_weighted_tuned"]
WEIGHT_GRID = [w for w in itertools.product([0.2, 0.3, 0.4, 0.5, 0.6],
                                            [0.1, 0.2, 0.3, 0.4],
                                            [0.1, 0.2, 0.3, 0.4])
               if abs(sum(w) - 1.0) < 1e-9]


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
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    if len(a) == 0:
        return 0.0, 0.0, 0.0
    d = a - b
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), size=(n_boot, len(d)))
    lo, hi = np.percentile(d[idx].mean(axis=1), [2.5, 97.5])
    return float(d.mean()), float(lo), float(hi)


def load_questions():
    rows = list(csv.DictReader(open(QUESTIONS, encoding="utf-8")))
    qs = []
    for r in rows:
        groups = [[v for v in g.split(";") if v]
                  for g in r["answer_groups"].split("|")] if r["answer_groups"] else []
        qs.append({
            "id": r["question_id"], "lang": r["lang"], "tag": r["tag"],
            "question": r["question"], "category": r["category"],
            "mirror_of": r["mirror_of"], "owner_review": r["owner_review"],
            "expected": set(v for v in r["expected_verses"].split(";") if v),
            "primary": set(v for v in r["primary_verses"].split(";") if v),
            "groups": [g for g in groups if g],
        })
    return qs


def score(top10, q):
    exp, pri = q["expected"], q["primary"]
    hits = [1 if v in exp else 0 for v in top10]
    out = {
        "r10": (sum(hits) / len(exp)) if exp else 0.0,
        "ndcg": (dcg(hits, 10) / idcg(len(exp), 10)) if exp else 0.0,
        "mrr": next((1.0 / i for i, v in enumerate(top10, 1) if v in exp), 0.0),
        "primary_hit5": 1.0 if (pri and any(v in pri for v in top10[:5])) else 0.0,
    }
    if q["groups"]:
        hit = sum(1 for g in q["groups"] if any(v in top10 for v in g))
        out["group_cov"] = hit / len(q["groups"])
        out["all_groups"] = 1.0 if hit == len(q["groups"]) else 0.0
    return out


def main():
    t0 = time.time()
    RESULTS.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)

    qs = load_questions()
    n_groups = sum(1 for q in qs if q["groups"])
    n_pri = sum(1 for q in qs if q["primary"])
    print(f"{len(qs)} reviewed questions: {n_pri} with primary verses, "
          f"{n_groups} with answer groups; "
          f"owner_review {dict((k, sum(1 for q in qs if q['owner_review'] == k)) for k in ('approved', 'edited', 'new'))}",
          flush=True)
    if any(q["owner_review"] for q in qs):
        print("NOTE: reviewed_by is 'claude (pending owner OK)' for every row — "
              "these numbers are provisional until the owner signs off.", flush=True)

    # ---- query embeddings (the 98 new questions have none in the round 2 set)
    from sentence_transformers import SentenceTransformer
    import torch
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    qvecs = {}
    for label, slug, dim, hf, prefix in MODELS:
        p = CACHE / f"r0_{slug}.npy"
        if p.exists():
            v = np.load(p)
            if v.shape[0] == len(qs):
                qvecs[label] = l2(v[:, :dim])
                print(f"  cached query vectors {label} {v.shape}", flush=True)
                continue
        print(f"  embedding {len(qs)} questions with {hf} on {device}", flush=True)
        m = SentenceTransformer(hf, device=device)
        v = m.encode([prefix + q["question"] for q in qs], batch_size=32,
                     convert_to_numpy=True, normalize_embeddings=False,
                     show_progress_bar=False)
        np.save(p, v.astype(np.float32))
        qvecs[label] = l2(v[:, :dim])
        del m
        print(f"    done {v.shape} ({time.time() - t0:.0f}s)", flush=True)

    # ---- corpus indexes, reused unchanged
    chunks = {}
    for _, slug, _, _, _ in MODELS:
        for _, _, text in CORPORA:
            for lvl in LEVELS:
                p = VECTORS / slug / text / lvl / "chunks.parquet"
                if p.exists():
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

    def ranked(slug, dim, text, label, idxs):
        rv, hr = {}, {}
        for lvl in LEVELS:
            p = VECTORS / slug / text / lvl / "vectors.npy"
            if not p.exists():
                continue
            vecs = l2(np.load(p)[:, :dim])
            cs = chunks[(slug, text, lvl)]
            if vecs.shape[0] != len(cs):
                raise RuntimeError(f"{slug}/{text}/{lvl}: {vecs.shape[0]} vs {len(cs)}")
            sims = qvecs[label][idxs] @ vecs.T
            rv[lvl], hr[lvl] = [], []
            for si, qi in enumerate(idxs):
                order = np.argsort(-sims[si])[:200]
                exp = qs[qi]["expected"]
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

    rows, per_q, baseline = [], [], {}

    for ckey, lang, text in CORPORA:
        idxs = [i for i, q in enumerate(qs) if q["lang"] == lang]
        rv, hr = ranked("bge-m3", 1024, text, "M1", idxs)
        pmap = v2p[("bge-m3", text)]
        for si, qi in enumerate(idxs):
            m = score(flooding_cap(rv["verse"][si], pmap), qs[qi])
            m["hr5"] = hr["verse"][si]
            baseline[(ckey, qi)] = m
    print(f"baseline ready ({time.time() - t0:.0f}s)", flush=True)

    SLICES = ["all", "narrow", "broad", "original", "gospel_parallel", "paul_ot",
              "david", "prophecy_messiah", "prophecy_end", "prophecy_hard",
              "has_groups"]

    def in_slice(q, s):
        if s == "all":
            return True
        if s in ("narrow", "broad"):
            return q["tag"] == s
        if s == "has_groups":
            return bool(q["groups"])
        return q["category"] == s

    for label, slug, dim, _, _ in MODELS:
        for ckey, lang, text in CORPORA:
            idxs = [i for i, q in enumerate(qs) if q["lang"] == lang]
            rv, hr = ranked(slug, dim, text, label, idxs)
            pmap = v2p[(slug, text)]

            rng = np.random.default_rng(SEED)
            perm = rng.permutation(len(idxs))
            tune = sorted(perm[: len(idxs) // 2].tolist())
            held = sorted(perm[len(idxs) // 2:].tolist())
            best_w, best_s = None, -1.0
            for wt in WEIGHT_GRID:
                tot = sum(score(flooding_cap(rrf_fuse(
                    [rv["verse"][si], rv["window"][si], rv["pericope"][si]],
                    weights=list(wt)), pmap), qs[idxs[si]])["r10"] for si in tune)
                if tot / len(tune) > best_s:
                    best_s, best_w = tot / len(tune), list(wt)

            for var in VARIANTS:
                if var == "pericope_noheading" and "pericope-noheading" not in rv:
                    continue
                sel = held if var == "all_three_weighted_tuned" else list(range(len(idxs)))
                got = {}
                for si in sel:
                    if var == "verse_only":
                        fused, h = rv["verse"][si], hr["verse"][si]
                    elif var == "window_only":
                        fused, h = rv["window"][si], hr["window"][si]
                    elif var == "pericope_only":
                        fused, h = rv["pericope"][si], hr["pericope"][si]
                    elif var == "pericope_noheading":
                        fused, h = rv["pericope-noheading"][si], hr["pericope-noheading"][si]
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
                        h = max(hr["verse"][si], hr["window"][si], hr["pericope"][si])
                    top10 = flooding_cap(fused, pmap)
                    m = score(top10, qs[idxs[si]])
                    m["hr5"] = h
                    got[si] = m
                    if label == "M1":
                        q = qs[idxs[si]]
                        per_q.append({
                            "corpus": ckey, "model": label, "variant": var,
                            "question_id": q["id"], "lang": q["lang"],
                            "tag": q["tag"], "category": q["category"],
                            "owner_review": q["owner_review"],
                            "n_expected": len(q["expected"]),
                            "n_primary": len(q["primary"]),
                            "n_groups": len(q["groups"]),
                            "Recall@10": round(m["r10"], 4),
                            "PrimaryHit@5": m["primary_hit5"],
                            "GroupCoverage@10": round(m.get("group_cov", float("nan")), 4)
                            if q["groups"] else "",
                            "AllGroups@10": m.get("all_groups", "") if q["groups"] else "",
                            "top10": ";".join(top10),
                        })

                for sl in SLICES:
                    ssel = [si for si in sel if in_slice(qs[idxs[si]], sl)]
                    if not ssel:
                        continue
                    r10 = [got[si]["r10"] for si in ssel]
                    ph5 = [got[si]["primary_hit5"] for si in ssel]
                    b10 = [baseline[(ckey, idxs[si])]["r10"] for si in ssel]
                    bp5 = [baseline[(ckey, idxs[si])]["primary_hit5"] for si in ssel]
                    d10, l10, h10 = paired_bootstrap(r10, b10)
                    dp5, lp5, hp5 = paired_bootstrap(ph5, bp5)
                    gsel = [si for si in ssel if qs[idxs[si]]["groups"]]
                    row = {
                        "model": label, "corpus": ckey, "variant": var, "slice": sl,
                        "n": len(ssel),
                        "Recall@10": round(float(np.mean(r10)), 4),
                        "PrimaryHit@5": round(float(np.mean(ph5)), 4),
                        "HitRate@5": round(float(np.mean(
                            [got[si]["hr5"] for si in ssel])), 4),
                        "MRR": round(float(np.mean(
                            [got[si]["mrr"] for si in ssel])), 4),
                        "nDCG@10": round(float(np.mean(
                            [got[si]["ndcg"] for si in ssel])), 4),
                        "GroupCoverage@10": (round(float(np.mean(
                            [got[si]["group_cov"] for si in gsel])), 4) if gsel else ""),
                        "AllGroups@10": (round(float(np.mean(
                            [got[si]["all_groups"] for si in gsel])), 4) if gsel else ""),
                        "n_with_groups": len(gsel),
                        "delta_R10_vs_M1_verse": round(d10, 4),
                        "ci95_lo_R10": round(l10, 4), "ci95_hi_R10": round(h10, 4),
                        "R10_significant": "yes" if (l10 > 0 or h10 < 0) else "no",
                        "delta_PH5_vs_M1_verse": round(dp5, 4),
                        "ci95_lo_PH5": round(lp5, 4), "ci95_hi_PH5": round(hp5, 4),
                        "PH5_significant": "yes" if (lp5 > 0 or hp5 < 0) else "no",
                        "tuned_weights": ("/".join(f"{x:g}" for x in best_w)
                                          if var == "all_three_weighted_tuned" else ""),
                    }
                    rows.append(row)
            print(f"  {label} {ckey:20s} done ({time.time() - t0:.0f}s)", flush=True)

    # ---- HU vs EN over mirror pairs, M1, best fusion
    mirror = []
    by_id = {q["id"]: i for i, q in enumerate(qs)}
    pairs = [(by_id[q["mirror_of"]], i) for i, q in enumerate(qs)
             if q["mirror_of"] and q["mirror_of"] in by_id]
    meta_pairs = len(pairs)

    with open(RESULTS / "r0_reviewed.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wr.writeheader()
        wr.writerows(rows)
    with open(RESULTS / "r0_reviewed_per_question.csv", "w", newline="",
              encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(per_q[0].keys()))
        wr.writeheader()
        wr.writerows(per_q)
    meta = {
        "seed": SEED, "n_boot": N_BOOT, "rrf_k": RRF_K, "top_n": TOP_N,
        "max_per_pericope": MAX_PER_PERICOPE,
        "question_file": str(QUESTIONS.relative_to(ROOT)),
        "n_questions": len(qs), "n_with_primary": n_pri,
        "n_with_groups": n_groups, "n_mirror_pairs": meta_pairs,
        "owner_review_pending": True,
        "reviewed_by": sorted({q["owner_review"] for q in qs}),
        "models_scored": [m[0] for m in MODELS],
        "models_not_scored": ["M5", "M6 (2560d)", "M6 (1536d)", "M6 (1024d)", "M7"],
        "why_partial": "the 98 new questions have no round 2 query embeddings and "
                       "only bge-m3 and multilingual-e5-large are in the local HF "
                       "cache; the Qwen3 models need the GPU run",
        "variants": VARIANTS, "slices": SLICES,
        "baseline": "M1 verse_only on this same reviewed question set",
        "rows": len(rows), "elapsed_sec": round(time.time() - t0, 1),
    }
    with open(RESULTS / "r0_reviewed_meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    print(f"\n{len(rows)} rows in {meta['elapsed_sec']}s -> "
          f"evaluation/cross-check/results/r0_reviewed.csv")
    for ckey, _, _ in CORPORA:
        sub = [r for r in rows if r["corpus"] == ckey and r["model"] == "M1"
               and r["slice"] == "all"]
        b = max(sub, key=lambda r: float(r["PrimaryHit@5"]))
        v = next(r for r in sub if r["variant"] == "verse_only")
        print(f"  {ckey}: best PrimaryHit@5 {b['PrimaryHit@5']} ({b['variant']}) "
              f"vs verse-only {v['PrimaryHit@5']}")


if __name__ == "__main__":
    main()
