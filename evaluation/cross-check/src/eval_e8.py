#!/usr/bin/env python3
"""
E8: original-language similarity by chunking level, and fused.

Round-2 spec, "E8: Original-language similarity by level and fused".

Benchmark:  OpenBible cross-references, votes >= 5, 1,000 queries, seed 42.
Corpora:    Hebrew OT (WLC), Greek NT (SBLGNT), Greek NT -> NT+LXX (Swete).
Levels:     verse, window, pericope -- each its own index.
Variants:   L (Strong's TF-IDF), M2 (SPhilBERTa), M3 (BEREL 3.0), M1 (bge-m3);
            L+M2 and L+M3 fused with RRF at verse level and across all levels.
Metrics:    Recall@10, capped Recall@10, HitRate@10, plus a paired bootstrap
            95% interval on Recall@10 against "M1, verse" within each corpus.
Extra sets: 30 hand-picked thematic parallels that share no Strong's numbers,
            and the 5 NT -> LXX quotation check pairs.

Reads Gemini's vectors/, data/chunks/ and questions/ read-only.
Writes evaluation/cross-check/results/e8.csv, e8_thematic.csv, e8_lxx_quotations.csv, e8_meta.json.

IMPORTANT (differs from evaluation/experiments/src/eval_e8.py): each model's index was built
from its own tokenizer's chunk file, because the long-pericope split threshold
is counted with the model's own tokenizer. The pericope counts therefore
diverge (wlc: xlmr 4345 vs berel 3622; sblgnt: xlmr 3394 vs sphilberta 1535;
lxx-swete: xlmr 14039 vs sphilberta 4624), so the chunk file must be chosen
per model or every pericope-level row is scored against the wrong chunks.
"""

import csv
import json
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy import sparse

CLAUDE_DIR = Path(__file__).resolve().parent.parent
GEMINI_DIR = CLAUDE_DIR.parent / "experiments"
sys.path.insert(0, str(GEMINI_DIR / "src"))

from eval_e3 import LXX_CHECK_PAIRS  # noqa: E402
from load import load_cross_references, osis_sort_key  # noqa: E402

RESULTS_DIR = CLAUDE_DIR / "results"
VECTORS_DIR = GEMINI_DIR / "vectors"
CHUNKS_DIR = GEMINI_DIR / "data" / "chunks"
QUEST_DIR = GEMINI_DIR / "questions"

SEED = 42
N_QUERIES = 1000
K = 10
RRF_K = 60
N_BOOTSTRAP = 1000
LEVELS = ["verse", "window", "pericope"]

# model_type -> (vectors subdir, chunk-file tokenizer suffix)
MODEL_INDEX = {
    "L": (None, "xlmr"),              # TF-IDF built over the xlmr chunking
    "bge-m3": ("bge-m3", "xlmr"),
    "sphilberta": ("sphilberta", "sphilberta"),
    "berel-3.0": ("berel-3.0", "berel"),
}

LABELS = {
    "L": "L (Strong's TF-IDF)",
    "bge-m3": "M1 (bge-m3)",
    "sphilberta": "M2 (SPhilBERTa)",
    "berel-3.0": "M3 (BEREL 3.0)",
}


def l2(v):
    v = np.asarray(v, dtype=np.float32)
    if v.ndim == 1:
        return v / max(float(np.linalg.norm(v)), 1e-12)
    n = np.linalg.norm(v, axis=1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def rrf_fuse(ranked_lists, k=RRF_K, depth=200):
    scores = defaultdict(float)
    for rl in ranked_lists:
        for i, item in enumerate(rl[:depth]):
            scores[item] += 1.0 / (k + i + 1)
    return sorted(scores, key=lambda x: -scores[x])


# ---------------------------------------------------------------- index loading

_chunks_cache = {}


def chunks_for(text_slug, tok, level):
    key = (text_slug, tok)
    if key not in _chunks_cache:
        with open(CHUNKS_DIR / f"{text_slug}__{tok}.json", encoding="utf-8") as f:
            _chunks_cache[key] = json.load(f)
    return _chunks_cache[key][level]


class Index:
    """One (model, corpus, level) index: chunk vectors plus verse<->chunk maps."""

    def __init__(self, model_type, text_slugs, level):
        self.model_type = model_type
        self.level = level
        subdir, tok = MODEL_INDEX[model_type]
        self.chunks = []
        mats = []
        for slug in text_slugs:
            cs = chunks_for(slug, tok, level)
            if model_type == "L":
                m = sparse.load_npz(
                    VECTORS_DIR / "tfidf-strongs" / slug / level / "matrix.npz"
                ).tocsr().astype(np.float32)
            else:
                m = np.load(VECTORS_DIR / subdir / slug / level / "vectors.npy")
                m = m.astype(np.float32)
            if m.shape[0] != len(cs):
                raise RuntimeError(
                    f"{model_type}/{slug}/{level}: {m.shape[0]} vectors vs "
                    f"{len(cs)} chunks from {slug}__{tok}.json"
                )
            self.chunks.extend(cs)
            mats.append(m)
        if model_type == "L":
            self.mat = sparse.vstack(mats).tocsr() if len(mats) > 1 else mats[0]
        else:
            self.mat = l2(np.vstack(mats) if len(mats) > 1 else mats[0])

        self.v2c = defaultdict(list)
        for ci, c in enumerate(self.chunks):
            for vid in c["verse_ids"]:
                self.v2c[vid].append(ci)
        self.verse_ids = [c["verse_ids"][0] for c in self.chunks] if level == "verse" else None

    def rank(self, qv, top_chunks=150):
        """Rank verse ids by the best score of any chunk containing them."""
        cis = self.v2c.get(qv)
        if not cis:
            return []
        if self.model_type == "L":
            if len(cis) == 1:
                q = self.mat[cis[0]]
                sims = np.asarray(self.mat.dot(q.T).todense()).ravel()
            else:
                q = np.asarray(self.mat[cis].mean(axis=0)).ravel()
                sims = np.asarray(self.mat.dot(q)).ravel()
        else:
            q = l2(self.mat[cis[0]] if len(cis) == 1 else self.mat[cis].mean(axis=0))
            sims = self.mat @ q
        n = min(top_chunks, sims.shape[0])
        cand = np.argpartition(-sims, n - 1)[:n]
        cand = cand[np.argsort(-sims[cand])]
        best = {}
        for ci in cand:
            sc = float(sims[ci])
            for vid in self.chunks[ci]["verse_ids"]:
                if vid != qv and sc > best.get(vid, -2.0):
                    best[vid] = sc
        return sorted(best, key=lambda v: -best[v])


# -------------------------------------------------------------------- scoring

def per_query_scores(ranked_per_q, targets_per_q, k=K):
    rec, cap, hit = [], [], []
    for ranked, tg in zip(ranked_per_q, targets_per_q):
        if not tg:
            continue
        n = len(set(ranked[:k]) & tg)
        rec.append(n / len(tg))
        cap.append(n / min(len(tg), k))
        hit.append(1.0 if n else 0.0)
    return np.array(rec), np.array(cap), np.array(hit)


def paired_bootstrap(a, b, n=N_BOOTSTRAP, seed=SEED):
    """95% interval on mean(a) - mean(b), resampling query indices together."""
    if a.size == 0 or a.size != b.size:
        return None, None
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, a.size, size=(n, a.size))
    d = a[idx].mean(axis=1) - b[idx].mean(axis=1)
    return float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


# ----------------------------------------------------------------------- main

def main():
    t_start = time.time()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    xrefs = load_cross_references(min_votes=5)

    # Corpora: (label, query corpus slug, index corpus slugs, models, neural model)
    corpora = [
        ("Hebrew OT (WLC)", "wlc", ["wlc"], ["L", "berel-3.0", "bge-m3"], "berel-3.0"),
        ("Greek NT (SBLGNT)", "sblgnt", ["sblgnt"], ["L", "sphilberta", "bge-m3"], "sphilberta"),
        # L is dropped here: Swete has no openly licensed Strong's lemmas (round-2 spec).
        ("Greek NT+LXX (SBLGNT+Swete)", "sblgnt", ["sblgnt", "lxx-swete"],
         ["sphilberta", "bge-m3"], "sphilberta"),
    ]

    rows, meta = [], {"seed": SEED, "n_queries": N_QUERIES, "k": K, "rrf_k": RRF_K,
                      "n_bootstrap": N_BOOTSTRAP, "min_votes": 5, "corpora": {}}

    for label, q_slug, idx_slugs, models, neural in corpora:
        print(f"\n=== {label} ===", flush=True)
        # Sample queries: verses present in the query corpus with >=1 target in the index.
        q_verse_ids = set(chunks_for(q_slug, "xlmr", "verse")[i]["verse_ids"][0]
                          for i in range(len(chunks_for(q_slug, "xlmr", "verse"))))
        idx_verse_ids = set()
        for s in idx_slugs:
            idx_verse_ids |= {c["verse_ids"][0] for c in chunks_for(s, "xlmr", "verse")}

        valid = sorted([v for v in xrefs
                        if v in q_verse_ids and (xrefs[v] & idx_verse_ids)],
                       key=osis_sort_key)
        rng = random.Random(SEED)
        rng.shuffle(valid)
        sample = sorted(valid[:N_QUERIES], key=osis_sort_key)
        targets = [xrefs[v] & idx_verse_ids for v in sample]
        meta["corpora"][label] = {
            "index_slugs": idx_slugs,
            "n_candidate_queries": len(valid),
            "n_queries": len(sample),
            "index_verses": len(idx_verse_ids),
            "mean_targets_per_query": round(float(np.mean([len(t) for t in targets])), 3),
        }
        print(f"  {len(sample)} queries of {len(valid)} eligible; "
              f"index {len(idx_verse_ids)} verses; "
              f"{meta['corpora'][label]['mean_targets_per_query']} targets/query", flush=True)

        ranked = {}   # (model, level) -> list of ranked verse lists
        recalls = {}  # (model, level) -> per-query recall array
        for mt in models:
            for lvl in LEVELS:
                t0 = time.time()
                ix = Index(mt, idx_slugs, lvl)
                r = [ix.rank(qv) for qv in sample]
                rec, cap, hit = per_query_scores(r, targets)
                ranked[(mt, lvl)] = r
                recalls[(mt, lvl)] = rec
                rows.append({
                    "corpus": label, "model": LABELS[mt], "level": lvl, "fused": "no",
                    "vector_count": ix.mat.shape[0],
                    "Recall@10": round(float(rec.mean()), 4),
                    "CappedRecall@10": round(float(cap.mean()), 4),
                    "HitRate@10": round(float(hit.mean()), 4),
                })
                print(f"  {LABELS[mt]:22s} {lvl:9s} R@10={rec.mean():.4f} "
                      f"cap={cap.mean():.4f} hit={hit.mean():.4f} "
                      f"({time.time()-t0:.0f}s)", flush=True)
                del ix

        # Fusions: L + neural at verse, and across all three levels (spec).
        # On NT+LXX there is no L, so fuse the neural model with M1 instead and say so.
        if "L" in models:
            pair, pair_label = ("L", neural), f"L + {LABELS[neural]}"
        else:
            pair, pair_label = (neural, "bge-m3"), f"{LABELS[neural]} + {LABELS['bge-m3']}"

        fv = [rrf_fuse([ranked[(pair[0], "verse")][i], ranked[(pair[1], "verse")][i]])
              for i in range(len(sample))]
        rec, cap, hit = per_query_scores(fv, targets)
        recalls[("fused", "verse")] = rec
        rows.append({"corpus": label, "model": pair_label, "level": "verse",
                     "fused": "RRF verse", "vector_count": "",
                     "Recall@10": round(float(rec.mean()), 4),
                     "CappedRecall@10": round(float(cap.mean()), 4),
                     "HitRate@10": round(float(hit.mean()), 4)})
        print(f"  {pair_label:22s} {'verse':9s} R@10={rec.mean():.4f} "
              f"cap={cap.mean():.4f} hit={hit.mean():.4f}  [fused]", flush=True)

        fa = [rrf_fuse([ranked[(m, l)][i] for m in pair for l in LEVELS])
              for i in range(len(sample))]
        rec, cap, hit = per_query_scores(fa, targets)
        recalls[("fused", "all_three")] = rec
        rows.append({"corpus": label, "model": pair_label, "level": "all_three",
                     "fused": "RRF all 3 levels", "vector_count": "",
                     "Recall@10": round(float(rec.mean()), 4),
                     "CappedRecall@10": round(float(cap.mean()), 4),
                     "HitRate@10": round(float(hit.mean()), 4)})
        print(f"  {pair_label:22s} {'all_three':9s} R@10={rec.mean():.4f} "
              f"cap={cap.mean():.4f} hit={hit.mean():.4f}  [fused]", flush=True)

        # Bootstrap every row of this corpus against two references:
        #  - M1 verse-only, which the round-2 done-when asks for everywhere;
        #  - the best single lexical model at verse level (L, or M2 where L is
        #    dropped), which is the comparison E8's decision question needs:
        #    "does fusing TF-IDF with SPhilBERTa or BEREL beat TF-IDF alone?"
        base = recalls[("bge-m3", "verse")]
        ref_key = ("L", "verse") if "L" in models else (neural, "verse")
        ref_label = LABELS[ref_key[0]] + " verse"
        base2 = recalls[ref_key]
        for r in rows:
            if r["corpus"] != label:
                continue
            if r["fused"] == "no":
                mt = next(k for k, v in LABELS.items() if v == r["model"])
                key = (mt, r["level"])
            else:
                key = ("fused", r["level"])
            lo, hi = paired_bootstrap(recalls[key], base)
            r["delta_R10_vs_M1_verse"] = round(float(recalls[key].mean() - base.mean()), 4)
            r["ci95_lo"] = round(lo, 4) if lo is not None else ""
            r["ci95_hi"] = round(hi, 4) if hi is not None else ""
            r["significant"] = "yes" if (lo is not None and (lo > 0 or hi < 0)) else "no"
            lo2, hi2 = paired_bootstrap(recalls[key], base2)
            r["baseline2"] = ref_label
            r["delta_R10_vs_baseline2"] = round(float(recalls[key].mean() - base2.mean()), 4)
            r["b2_ci95_lo"] = round(lo2, 4) if lo2 is not None else ""
            r["b2_ci95_hi"] = round(hi2, 4) if hi2 is not None else ""
            r["b2_significant"] = "yes" if (lo2 is not None and (lo2 > 0 or hi2 < 0)) else "no"

    cols = ["corpus", "model", "level", "fused", "vector_count", "Recall@10",
            "CappedRecall@10", "HitRate@10", "delta_R10_vs_M1_verse",
            "ci95_lo", "ci95_hi", "significant",
            "baseline2", "delta_R10_vs_baseline2", "b2_ci95_lo", "b2_ci95_hi",
            "b2_significant"]
    with open(RESULTS_DIR / "e8.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"\nwrote {RESULTS_DIR / 'e8.csv'} ({len(rows)} rows)", flush=True)

    # ------------------------------------------------ 30 thematic parallels
    print("\n=== thematic parallels (no shared Strong's) ===", flush=True)
    with open(QUEST_DIR / "thematic_parallels.csv", encoding="utf-8") as f:
        tests = list(csv.DictReader(f))

    idx_cache = {}

    def get_index(mt, slug, lvl):
        key = (mt, slug, lvl)
        if key not in idx_cache:
            idx_cache[key] = Index(mt, [slug], lvl)
        return idx_cache[key]

    th_rows = []
    for t in tests:
        lang, qv = t["lang"], t["query_verse"]
        slug = "wlc" if lang == "hbo" else "sblgnt"
        neural = "berel-3.0" if lang == "hbo" else "sphilberta"
        exp = set(t["target_verses"].split(";"))

        r = {mt: get_index(mt, slug, "verse").rank(qv) for mt in ("L", neural, "bge-m3")}
        r_fused = rrf_fuse([r["L"], r[neural]])
        # Does using the surrounding pericope as the query help a thematic query?
        r_per = get_index(neural, slug, "pericope").rank(qv)

        def hit(rl):
            return int(any(v in exp for v in rl[:K]))

        th_rows.append({
            "parallel_id": t["parallel_id"], "lang": lang, "query_verse": qv,
            "targets": t["target_verses"], "theme": t["theme"],
            "L_hit10": hit(r["L"]), "neural_hit10": hit(r[neural]),
            "m1_hit10": hit(r["bge-m3"]), "fused_hit10": hit(r_fused),
            "neural_pericope_hit10": hit(r_per),
            "L_top5": ";".join(r["L"][:5]),
            "neural_top5": ";".join(r[neural][:5]),
            "m1_top5": ";".join(r["bge-m3"][:5]),
            "fused_top5": ";".join(r_fused[:5]),
        })

    with open(RESULTS_DIR / "e8_thematic.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(th_rows[0].keys()))
        w.writeheader()
        w.writerows(th_rows)
    for col in ("L_hit10", "neural_hit10", "m1_hit10", "fused_hit10", "neural_pericope_hit10"):
        print(f"  {col:24s} HitRate@10 = {np.mean([r[col] for r in th_rows]):.4f}", flush=True)
    meta["thematic"] = {
        "n": len(th_rows),
        "hitrate10": {c: round(float(np.mean([r[c] for r in th_rows])), 4)
                      for c in ("L_hit10", "neural_hit10", "m1_hit10",
                                "fused_hit10", "neural_pericope_hit10")},
    }

    # ------------------------------------------------ 5 NT -> LXX quotations
    print("\n=== NT -> LXX quotation pairs ===", flush=True)
    lxx_rows = []
    nt_v = {mt: Index(mt, ["sblgnt"], "verse") for mt in ("sphilberta", "bge-m3")}
    lxx_v = {mt: Index(mt, ["lxx-swete"], "verse") for mt in ("sphilberta", "bge-m3")}

    for pair in LXX_CHECK_PAIRS:
        row = {"label": pair["label"], "nt_verse": ";".join(pair["nt_osis"]),
               "expected_lxx": ";".join(pair["lxx_targets"]), "notes": pair["notes"]}
        exp = set(pair["lxx_targets"])
        for mt, short in (("sphilberta", "sphilberta"), ("bge-m3", "bge_m3")):
            nt_map = {v: i for i, v in enumerate(nt_v[mt].verse_ids)}
            rows_i = [nt_map[v] for v in pair["nt_osis"] if v in nt_map]
            q = l2(nt_v[mt].mat[rows_i].mean(axis=0))
            sims = lxx_v[mt].mat @ q
            order = np.argsort(-sims)
            ranked = [lxx_v[mt].verse_ids[i] for i in order]
            rank = next((i + 1 for i, v in enumerate(ranked) if v in exp), None)
            row[f"rank_{short}"] = rank
            row[f"{short}_top3"] = ";".join(ranked[:3])
            row[f"{short}_in_top10"] = int(rank is not None and rank <= 10)
        lxx_rows.append(row)
        print(f"  {pair['label']:48s} M2 rank={row['rank_sphilberta']:>4} "
              f"M1 rank={row['rank_bge_m3']:>4}", flush=True)

    with open(RESULTS_DIR / "e8_lxx_quotations.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(lxx_rows[0].keys()))
        w.writeheader()
        w.writerows(lxx_rows)

    meta["lxx_quotations"] = {
        "sphilberta_top10": sum(r["sphilberta_in_top10"] for r in lxx_rows),
        "bge_m3_top10": sum(r["bge_m3_in_top10"] for r in lxx_rows),
        "n": len(lxx_rows),
    }
    meta["elapsed_sec"] = round(time.time() - t_start, 1)
    meta["chunk_file_per_model"] = {k: v[1] for k, v in MODEL_INDEX.items()}
    with open(RESULTS_DIR / "e8_meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    print(f"\ndone in {meta['elapsed_sec']}s -> evaluation/cross-check/results/e8*.csv + e8_meta.json")


if __name__ == "__main__":
    main()
