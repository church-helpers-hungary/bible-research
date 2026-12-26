"""E4b: does contrastive fine-tuning fix BEREL's monolingual Hebrew retrieval?

The spec's E4 only asks about hbo<->en. But Gemini's E3 found that frozen
mean-pooled BEREL (R@10 = 0.1547) LOSES to a Strong's TF-IDF bag of words
(0.2074) on monolingual hbo->hbo cross-reference retrieval. That is the
anisotropic-BERT-cone problem, which is independent of the "no English"
problem, and contrastive training is the standard fix for it. This script
separates the two.

Metric definitions mirror evaluation/experiments/src/eval_e3.py exactly (Recall@10, capped
Recall@10, Precision@10, HitRate@10 against OpenBible xrefs with votes >= 5,
self-match masked) so numbers are directly comparable.

IMPORTANT: queries are restricted to the 9 held-out E4 test books. Gemini's
0.1547 is over all 39 OT books, which for a FINE-TUNED model would score it
partly on its own training data. The frozen column here is recomputed on the
held-out sample so frozen and tuned are compared on identical queries.
"""
import argparse, csv, json, random, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
GEM = ROOT.parent / "experiments"
RESULTS = ROOT / "results"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from e4_run import build_st_model, encode, device  # noqa: E402
from e4_eval import load_pairs  # noqa: E402

MIN_VOTES = 5
K = 10
SEED = 42


def osis_sort_key(o):
    b, c, v = o.rsplit(".", 2)[0], *o.rsplit(".", 2)[1:]
    return (b, int(c), int(v))


def book_of(o):
    return o.rsplit(".", 2)[0]


def load_xrefs(min_votes=MIN_VOTES):
    raw = json.load(open(GEM / "data" / "processed" / "cross_references.json", encoding="utf-8"))
    return {k: {t for t, votes in v.items() if votes >= min_votes} for k, v in raw.items()}


def eval_xref_sparse(keys, mat, sampled, xrefs, k=K):
    """Same metric for the sparse TF-IDF matrix (Model L)."""
    idx = {o: i for i, o in enumerate(keys)}
    key_set = set(keys)
    q_i = [idx[o] for o in sampled]
    sims = (mat[q_i] @ mat.T).toarray()
    for r, c in enumerate(q_i):
        sims[r, c] = -2.0
    topk = np.argpartition(-sims, kth=k - 1, axis=1)[:, :k]
    rec, capped, prec, hits = [], [], [], []
    for r, o in enumerate(sampled):
        targets = xrefs.get(o, set()) & key_set
        if not targets:
            continue
        retrieved = {keys[c] for c in topk[r]}
        n = len(retrieved & targets)
        rec.append(n / len(targets))
        capped.append(n / min(len(targets), k))
        prec.append(n / k)
        hits.append(1.0 if n > 0 else 0.0)
    return {
        "n_evaluated": len(rec),
        "recall_at_10": round(float(np.mean(rec)), 4),
        "recall_at_10_capped": round(float(np.mean(capped)), 4),
        "precision_at_10_xref_share": round(float(np.mean(prec)), 4),
        "hit_rate_at_10": round(float(np.mean(hits)), 4),
    }


def build_tfidf_strongs(keys):
    """Model L, built exactly as evaluation/experiments/src/embed.py:build_tfidf_strongs does."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.preprocessing import normalize
    sd = json.load(open(GEM / "data" / "processed" / "strongs_hbo.json", encoding="utf-8"))
    docs = [" ".join(sd.get(k, [])) for k in keys]
    vec = TfidfVectorizer(token_pattern=r"(?u)\b\w+\b", lowercase=False)
    return normalize(vec.fit_transform(docs), norm="l2", axis=1).astype(np.float32)


def eval_xref(keys, vecs, sampled, xrefs, k=K):
    """Byte-for-byte the same metric as evaluation/experiments/src/eval_e3.py:eval_xref_retrieval_dense."""
    idx = {o: i for i, o in enumerate(keys)}
    key_set = set(keys)
    q_i = [idx[o] for o in sampled]
    sims = vecs[q_i] @ vecs.T
    for r, c in enumerate(q_i):
        sims[r, c] = -2.0
    topk = np.argpartition(-sims, kth=k - 1, axis=1)[:, :k]
    rec, capped, prec, hits = [], [], [], []
    for r, o in enumerate(sampled):
        targets = xrefs.get(o, set()) & key_set
        if not targets:
            continue
        retrieved = {keys[c] for c in topk[r]}
        n = len(retrieved & targets)
        rec.append(n / len(targets))
        capped.append(n / min(len(targets), k))
        prec.append(n / k)
        hits.append(1.0 if n > 0 else 0.0)
    return {
        "n_evaluated": len(rec),
        "recall_at_10": round(float(np.mean(rec)), 4),
        "recall_at_10_capped": round(float(np.mean(capped)), 4),
        "precision_at_10_xref_share": round(float(np.mean(prec)), 4),
        "hit_rate_at_10": round(float(np.mean(hits)), 4),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tuned-path", default=str(ROOT / "data" / "models" / "berel-e4-finetuned"))
    ap.add_argument("--scope", choices=["test-books", "all-books"], default="test-books")
    args = ap.parse_args()

    hbo = json.load(open(GEM / "data" / "processed" / "hbo_wlc.json", encoding="utf-8"))
    keys = sorted(hbo, key=osis_sort_key)
    texts = [hbo[k] for k in keys]
    xrefs = load_xrefs()
    key_set = set(keys)

    pairs = load_pairs()
    test_books = set(pairs["test_books"])
    pool = [k for k in keys if len(xrefs.get(k, set()) & key_set) >= 1]
    if args.scope == "test-books":
        pool = [k for k in pool if book_of(k) in test_books]
    pool = sorted(pool, key=osis_sort_key)
    sampled = sorted(random.Random(SEED).sample(pool, min(1000, len(pool))), key=osis_sort_key)
    print(f"device={device()} scope={args.scope} corpus={len(keys)} eligible={len(pool)} "
          f"sampled={len(sampled)}")

    rows = []
    # 1. Cross-check against Gemini's cached frozen vectors, if the scope matches theirs.
    gem_npy = GEM / "data" / "embeddings" / "M3_hbo.npy"
    if gem_npy.exists():
        gem_keys = json.load(open(GEM / "data" / "embeddings" / "keys_hbo.json", encoding="utf-8"))
        gv = np.load(gem_npy)
        res = eval_xref(gem_keys, gv, sampled, xrefs)
        res.update(model="BEREL-frozen (Gemini M3_hbo.npy)", scope=args.scope)
        rows.append(res); print(" ", res)

    # 2. My own frozen encode, as a reproducibility check on the pooling.
    frozen = build_st_model()
    fv, _ = encode(frozen, texts, cache="BEREL-frozen_hbo_full")
    del frozen
    res = eval_xref(keys, fv, sampled, xrefs)
    res.update(model="BEREL-frozen (recomputed)", scope=args.scope)
    rows.append(res); print(" ", res)

    # 3. The fine-tuned checkpoint.
    tp = Path(args.tuned_path)
    if tp.exists():
        tuned = build_st_model(str(tp))
        tv, _ = encode(tuned, texts, cache="BEREL-finetuned_hbo_full")
        del tuned
        res = eval_xref(keys, tv, sampled, xrefs)
        res.update(model="BEREL-finetuned", scope=args.scope)
        rows.append(res); print(" ", res)
    else:
        print(f"  [skip] no fine-tuned checkpoint at {tp}")

    # 4. Model L on the SAME scope -- without this there is no way to tell whether
    #    the tuned model beats the non-neural baseline on these particular books.
    mat = build_tfidf_strongs(keys)
    res = eval_xref_sparse(keys, mat, sampled, xrefs)
    res.update(model="L (Strong's TF-IDF)", scope=args.scope)
    rows.append(res); print(" ", res)

    out = RESULTS / "e4_mono.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["model", "scope", "n_evaluated", "recall_at_10",
                                          "recall_at_10_capped", "precision_at_10_xref_share",
                                          "hit_rate_at_10"], extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print("wrote", out)


if __name__ == "__main__":
    main()
