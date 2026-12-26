#!/usr/bin/env python3
"""E9, second half: meaning -> Strong's number.

The round-2 spec asks: "embed the lexicon glosses with M1 and match the query
against them, returning ranked Strong's candidates. Compare two variants:
English glosses only, and English glosses plus LLM-translated Hungarian glosses
(marked machine-generated)." Scored by Recall@5 on 50 Hungarian and 50 English
words with expected Strong's numbers.

Gemini built the lexicon (evaluation/experiments/data/processed/word_tokens.sqlite, table
`lexicon`) and the test set (evaluation/experiments/questions/word_tests.csv) but produced no
results, leaving deliverable question 6 unanswered. This script closes that gap.

Index variants
  en          gloss_en only                        -- the spec's first variant
  en+hu       gloss_en + gloss_hu_llm              -- the spec's second variant
  en+def      gloss_en + def_en                    -- ablation: does the longer
                                                      lexicon definition help?
  en+hu+def   all three fields
Baselines
  L_char      TF-IDF over character 3-5 grams of the same text, per variant
                                                   -- is a neural model needed?

Writes evaluation/cross-check/results/e9_meaning.csv (one row per variant x query language),
e9_meaning_per_query.csv (one row per test, for error analysis) and
e9_meaning_meta.json. Vectors are cached as .npy so reruns are instant.
"""

import csv
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

CLAUDE = Path(__file__).resolve().parent.parent
GEMINI = CLAUDE.parent / "experiments"
DB = GEMINI / "data" / "processed" / "word_tokens.sqlite"
TESTS = GEMINI / "questions" / "word_tests.csv"
RESULTS = CLAUDE / "results"
CACHE = CLAUDE / "data" / "embeddings"

MODEL = "BAAI/bge-m3"
SEED = 42
K = 5

# field sets per variant, in index order
VARIANTS = {
    "en": ["gloss_en"],
    "en+hu": ["gloss_en", "gloss_hu_llm"],
    "en+def": ["gloss_en", "def_en"],
    "en+hu+def": ["gloss_en", "gloss_hu_llm", "def_en"],
}


def l2(v):
    v = np.asarray(v, dtype=np.float32)
    if v.ndim == 1:
        return v / max(float(np.linalg.norm(v)), 1e-12)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)


def load_lexicon():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute(
        "SELECT strong, lang, lemma, translit, gloss_en, def_en, gloss_hu_llm "
        "FROM lexicon ORDER BY strong")]
    con.close()
    return rows


def text_for(row, fields):
    parts = [(row.get(f) or "").strip() for f in fields]
    return " | ".join(p for p in parts if p)


def verbatim_overlap(query, texts_of_expected):
    """Does the query string, or one of its comma-separated terms, appear
    verbatim in the indexed text of an expected Strong's number?

    This matters because the Hungarian glosses in the lexicon and the Hungarian
    test queries were authored from the same list of theological terms, so for
    most Hungarian tests the answer's gloss literally contains the question.
    Scores on those tests measure string containment, not meaning lookup.
    Returns "full" (whole query present), "term" (one comma-term present) or "".
    """
    q = " ".join(query.lower().split())
    blob = [" ".join(t.lower().split()) for t in texts_of_expected]
    if any(q and q in b for b in blob):
        return "full"
    for term in (x.strip() for x in q.split(",")):
        if term and any(term in b for b in blob):
            return "term"
    return ""


def metrics(ranked_strongs, expected, k=K):
    top = ranked_strongs[:k]
    n = len(set(top) & expected)
    return {
        "recall": n / len(expected),
        "capped": n / min(len(expected), k),
        "hit": 1.0 if n else 0.0,
        "rr": next((1.0 / (i + 1) for i, s in enumerate(ranked_strongs) if s in expected), 0.0),
    }


def main():
    RESULTS.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    lex = load_lexicon()
    strongs = [r["strong"] for r in lex]
    tests = [r for r in csv.DictReader(open(TESTS, encoding="utf-8"))
             if r["test_type"] == "meaning_lookup"]
    queries = [t["query"] for t in tests]
    expected = [set(t["expected_strongs"].split(";")) for t in tests]

    n_hu = sum(1 for r in lex if (r["gloss_hu_llm"] or "").strip())
    print(f"lexicon {len(lex)} entries, {n_hu} with a Hungarian gloss; "
          f"{len(tests)} meaning tests", flush=True)

    from sentence_transformers import SentenceTransformer
    import torch
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    print(f"loading {MODEL} on {device}", flush=True)
    model = SentenceTransformer(MODEL, device=device)

    def encode(texts, cache_name):
        p = CACHE / f"e9_{cache_name}.npy"
        if p.exists():
            v = np.load(p)
            if v.shape[0] == len(texts):
                print(f"  cached {cache_name} {v.shape}", flush=True)
                return l2(v)
        t = time.time()
        v = model.encode(texts, batch_size=64, show_progress_bar=False,
                         convert_to_numpy=True, normalize_embeddings=False)
        np.save(p, v.astype(np.float32))
        print(f"  encoded {cache_name} {v.shape} in {time.time() - t:.1f}s", flush=True)
        return l2(v)

    q_vec = encode(queries, "queries")

    # character TF-IDF baseline needs the same texts, so build both per variant
    from sklearn.feature_extraction.text import TfidfVectorizer

    rows, per_query, meta = [], [], {
        "model": MODEL, "seed": SEED, "k": K, "device": device,
        "lexicon_entries": len(lex), "lexicon_with_hu_gloss": n_hu,
        "n_tests": len(tests),
        "variants": {k: v for k, v in VARIANTS.items()},
    }

    for vname, fields in VARIANTS.items():
        texts = [text_for(r, fields) for r in lex]
        nonempty = sum(1 for t in texts if t)
        mean_chars = sum(len(t) for t in texts) / len(texts)
        print(f"\n[{vname}] {nonempty} non-empty texts, mean {mean_chars:.0f} chars",
              flush=True)
        lex_vec = encode(texts, vname.replace("+", "_"))

        # dense: cosine of query against every gloss, best score per Strong's
        sims_all = q_vec @ lex_vec.T                      # (queries, entries)

        # lexical: char 3-5 grams over the same text
        tfidf = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5),
                                lowercase=True, min_df=2)
        X = tfidf.fit_transform(texts)
        Q = tfidf.transform(queries)
        lex_sims_all = np.asarray((Q @ X.T).todense(), dtype=np.float32)

        # leakage audit for THIS variant's indexed text
        by_strong = {}
        for r, txt in zip(lex, texts):
            by_strong.setdefault(r["strong"], []).append(txt)
        leak = [verbatim_overlap(t["query"],
                                 [x for s in expected[i] for x in by_strong.get(s, [])])
                for i, t in enumerate(tests)]
        meta.setdefault("leakage", {})[vname] = {
            lang: {
                "n": sum(1 for i, t in enumerate(tests) if t["query_lang"] == lang),
                "full": sum(1 for i, t in enumerate(tests)
                            if t["query_lang"] == lang and leak[i] == "full"),
                "term": sum(1 for i, t in enumerate(tests)
                            if t["query_lang"] == lang and leak[i] == "term"),
                "clean": sum(1 for i, t in enumerate(tests)
                             if t["query_lang"] == lang and leak[i] == ""),
            } for lang in ("hu", "en")
        }
        lk = meta["leakage"][vname]
        print(f"  leakage: hu full={lk['hu']['full']} term={lk['hu']['term']} "
              f"clean={lk['hu']['clean']} | en full={lk['en']['full']} "
              f"term={lk['en']['term']} clean={lk['en']['clean']}", flush=True)

        for engine, S in (("M1 (bge-m3)", sims_all), ("L (char TF-IDF)", lex_sims_all)):
            acc = {"hu": [], "en": []}
            acc_clean = {"hu": [], "en": []}
            for i, t in enumerate(tests):
                # one score per Strong's number = its best-scoring gloss entry,
                # i.e. walk the entries best-first and keep each code's first sight
                order = np.argsort(-S[i])[:200]
                ranked, seen = [], set()
                for j in order:
                    code = strongs[j]
                    if code not in seen:
                        seen.add(code)
                        ranked.append(code)
                m = metrics(ranked, expected[i])
                acc[t["query_lang"]].append(m)
                if leak[i] != "full":
                    acc_clean[t["query_lang"]].append(m)
                per_query.append({
                    "variant": vname, "engine": engine, "test_id": t["test_id"],
                    "query_lang": t["query_lang"], "query": t["query"],
                    "expected": t["expected_strongs"], "verbatim_overlap": leak[i],
                    "top5": ";".join(ranked[:K]),
                    "hit@5": int(m["hit"]), "recall@5": round(m["recall"], 4),
                    "rank_of_first_hit": (next((i2 + 1 for i2, c in enumerate(ranked)
                                                if c in expected[i]), "")),
                })
            for lang in ("hu", "en"):
                a, ac = acc[lang], acc_clean[lang]
                mean = (lambda xs, key: round(float(np.mean([x[key] for x in xs])), 4)
                        if xs else "")
                rows.append({
                    "variant": vname, "engine": engine, "query_lang": lang,
                    "n": len(a),
                    "Recall@5": mean(a, "recall"),
                    "CappedRecall@5": mean(a, "capped"),
                    "HitRate@5": mean(a, "hit"),
                    "MRR": mean(a, "rr"),
                    "n_clean": len(ac),
                    "Recall@5_clean": mean(ac, "recall"),
                    "HitRate@5_clean": mean(ac, "hit"),
                    "MRR_clean": mean(ac, "rr"),
                })
                print(f"  {engine:16s} {lang}: R@5={rows[-1]['Recall@5']} "
                      f"hit={rows[-1]['HitRate@5']} MRR={rows[-1]['MRR']} || "
                      f"leak-free n={len(ac)} hit={rows[-1]['HitRate@5_clean']} "
                      f"MRR={rows[-1]['MRR_clean']}", flush=True)
        del lex_vec, sims_all, lex_sims_all

    with open(RESULTS / "e9_meaning.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wr.writeheader()
        wr.writerows(rows)
    with open(RESULTS / "e9_meaning_per_query.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(per_query[0].keys()))
        wr.writeheader()
        wr.writerows(per_query)
    meta["elapsed_sec"] = round(time.time() - t0, 1)
    with open(RESULTS / "e9_meaning_meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    print(f"\ndone in {meta['elapsed_sec']}s -> evaluation/cross-check/results/e9_meaning*.csv")


if __name__ == "__main__":
    main()
