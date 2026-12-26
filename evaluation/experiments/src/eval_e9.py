#!/usr/bin/env python3
"""Experiment E9 Evaluation:
1. Concordance verification:
   - Verifies occurrence counts of 20 common Greek & Hebrew words (WT_C01..WT_C20)
     against STEPBible TAGNT & TAHOT (results/e9_concordance.csv).
   - Verifies lemma (accented & unaccented), fuzzy transliteration (agape, hesed, chesed),
     and FTS5 surface-form (surface_n) lookups.
2. Meaning -> Strong's Candidate Ranking:
   - Evaluates M1 (bge-m3) and L (character TF-IDF 3-5 grams) on 50 Hungarian and 50 English
     meaning queries against 4 lexicon indexing variants:
     * en: gloss_en only (clean, leak-free cross-lingual benchmark)
     * en+hu: gloss_en + gloss_hu_llm (contains test set contamination in Hungarian)
     * en+def: gloss_en + def_en (definition dilution ablation)
     * en+hu+def: gloss_en + gloss_hu_llm + def_en
   - Audits exact string and term leakage on Hungarian queries against the expected Strong's entries.
   - Outputs results/e9_concordance.csv, results/e9_meaning.csv, results/e9_meaning_per_query.csv,
     results/e9_meaning_meta.json, and results/e9.csv.
"""

import csv
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))
sys.path.insert(0, str(BASE_DIR / "data"))

from word_search import (
    BASE_DIR as WS_BASE_DIR,
    DB_PATH,
    PROC_DIR as WS_PROC_DIR,
    RAW_DIR as WS_RAW_DIR,
    TAGNT_TO_OSIS,
    TAHOT_TO_OSIS,
    BibleConcordance,
    build_word_tokens_db,
    normalize_strong,
    strip_greek_diacritics_lower,
    strip_hebrew_niqqud,
)

PROC_DIR = Path(WS_PROC_DIR)
RAW_DIR = Path(WS_RAW_DIR)

QUEST_DIR = BASE_DIR / "questions"
RESULTS_DIR = BASE_DIR / "results"
VECTORS_DIR = BASE_DIR / "vectors" / "bge-m3" / "queries"
CLAUDE_EMB_DIR = BASE_DIR.parent / "cross-check" / "data" / "embeddings"

SEED = 42
K = 5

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


def compute_stepbible_reference_counts() -> Counter:
    """Directly count Strong's occurrences in raw STEPBible TAGNT and TAHOT files."""
    counts = Counter()
    with open(PROC_DIR / "hu_karoli_2011.json", encoding="utf-8") as f:
        k2011 = json.load(f)
    with open(PROC_DIR / "en_bsb.json", encoding="utf-8") as f:
        bsb = json.load(f)
    with open(PROC_DIR / "hbo_wlc.json", encoding="utf-8") as f:
        wlc = json.load(f)
    with open(PROC_DIR / "grc_nt.json", encoding="utf-8") as f:
        sbl = json.load(f)
    valid_osis = set(k2011) | set(bsb) | set(wlc) | set(sbl)

    for fn in ["TAGNT_1.txt", "TAGNT_2.txt"]:
        p = RAW_DIR / fn
        if not p.exists():
            continue
        with open(p, encoding="utf-8") as f:
            for line in f:
                if not line or line.startswith("#") or "\t" not in line:
                    continue
                cols = line.rstrip("\n").split("\t")
                if len(cols) < 6:
                    continue
                ref_col = cols[0]
                m = re.match(r"^([1-3]?[A-Za-z]+)\.(\d+)\.(\d+)#", ref_col)
                if not m:
                    continue
                if "SBL" not in cols[5] and "=NKO" not in ref_col:
                    continue
                osis_b = TAGNT_TO_OSIS.get(m.group(1))
                if not osis_b:
                    continue
                surface_n = strip_greek_diacritics_lower(cols[1].split(" (")[0].strip())
                if not surface_n:
                    continue
                c3 = cols[3].strip()
                s = normalize_strong(c3.split("=")[0] if "=" in c3 else c3)
                if s:
                    counts[s] += 1

    for idx in range(1, 5):
        p = RAW_DIR / f"TAHOT_{idx}.txt"
        if not p.exists():
            continue
        with open(p, encoding="utf-8") as f:
            for line in f:
                if not line or line.startswith("#") or "\t" not in line:
                    continue
                cols = line.rstrip("\n").split("\t")
                if len(cols) < 9:
                    continue
                m = re.match(r"^([1-3]?[A-Za-z]+)\.(\d+)\.(\d+)#\d+=(L|K)", cols[0])
                if not m:
                    continue
                osis_b = TAHOT_TO_OSIS.get(m.group(1))
                if not osis_b:
                    continue
                oid = f"{osis_b}.{int(m.group(2))}.{int(m.group(3))}"
                if oid not in valid_osis:
                    continue
                surface_n = strip_hebrew_niqqud(cols[1].replace("/", "").strip())
                if not surface_n:
                    continue
                raw_s = cols[8].strip()
                if not raw_s:
                    mb = re.search(r"\{([GH]\d+[A-Za-z]?)\}", cols[4])
                    raw_s = mb.group(1) if mb else cols[4]
                s = normalize_strong(raw_s)
                if s:
                    counts[s] += 1
    return counts


def text_for(row, fields):
    parts = [(row.get(f) or "").strip() for f in fields]
    return " | ".join(p for p in parts if p)


def verbatim_overlap(query, texts_of_expected):
    """Detect whether query or any comma-separated sub-term appears in expected glosses."""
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


def paired_bootstrap(a, b, n_boot=1000, seed=42):
    d = np.asarray(a, dtype=np.float64) - np.asarray(b, dtype=np.float64)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), size=(n_boot, len(d)))
    lo, hi = np.percentile(d[idx].mean(axis=1), [2.5, 97.5])
    return float(d.mean()), float(lo), float(hi)


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    VECTORS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Concordance verification
    print("\n1. Running E9 Concordance Verification...")
    if not os.path.exists(DB_PATH):
        build_word_tokens_db()
    conc = BibleConcordance(DB_PATH)

    with open(QUEST_DIR / "word_tests.csv", encoding="utf-8") as f:
        tests = list(csv.DictReader(f))

    conc_tests = [t for t in tests if t["test_type"] == "concordance_count"]
    ref_counts = compute_stepbible_reference_counts()

    conc_rows = []
    exact_matches = 0
    for r in conc_tests:
        s_code = r["query"]
        lemma = r["lemma"]
        translit = r["translit"]

        res_strong = conc.search_strong(s_code, limit=3)
        res_lemma_acc = conc.search_lemma(lemma, limit=1)
        lemma_unacc = (
            strip_greek_diacritics_lower(lemma)
            if r["query_lang"] == "grc"
            else strip_hebrew_niqqud(lemma)
        )
        res_lemma_unacc = conc.search_lemma(lemma_unacc, limit=1)
        res_translit = conc.search_translit(translit, limit=1)
        res_surf_fts = conc.search_surface(lemma_unacc, limit=1)

        db_cnt = res_strong["total_occurrences"]
        step_cnt = ref_counts[s_code]
        is_equal = (db_cnt == step_cnt and db_cnt > 0)
        if is_equal:
            exact_matches += 1

        top_books = sorted(res_strong["counts_per_book"].items(), key=lambda x: -x[1])[:3]
        top_books_str = ", ".join(f"{b}:{c}" for b, c in top_books)

        conc_rows.append({
            "test_id": r["test_id"],
            "lang": r["query_lang"],
            "strong": s_code,
            "lemma": lemma,
            "translit": translit,
            "gloss": r["notes"],
            "db_count": db_cnt,
            "stepbible_count": step_cnt,
            "counts_equal": is_equal,
            "lemma_acc_hits": res_lemma_acc["total_occurrences"],
            "lemma_unacc_hits": res_lemma_unacc["total_occurrences"],
            "translit_hits": res_translit["total_occurrences"],
            "surface_fts5_hits": res_surf_fts["total_occurrences"],
            "unique_verses": res_strong["unique_verses"],
            "top_3_books": top_books_str,
        })

    with open(RESULTS_DIR / "e9_concordance.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(conc_rows[0].keys()))
        w.writeheader()
        w.writerows(conc_rows)
    print(f"   Concordance count check: {exact_matches}/{len(conc_tests)} equal to STEPBible.")

    # 2. Meaning -> Strong's
    print("\n2. Evaluating E9 Meaning -> Strong's...")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    lex = [dict(r) for r in conn.execute(
        "SELECT strong, lang, lemma, translit, gloss_en, def_en, gloss_hu_llm FROM lexicon ORDER BY strong"
    ).fetchall()]
    conn.close()

    strongs = [r["strong"] for r in lex]
    meaning_tests = [t for t in tests if t["test_type"] == "meaning_lookup"]
    queries = [t["query"] for t in meaning_tests]
    expected = [set(t["expected_strongs"].split(";")) for t in meaning_tests]

    # Pre-cached embeddings from CLAUDE_EMB_DIR or local VECTORS_DIR
    def get_emb(name, texts_fn):
        local_p = VECTORS_DIR / f"{name}.npy"
        claude_p = CLAUDE_EMB_DIR / f"{name}.npy"
        if local_p.exists():
            return l2(np.load(local_p))
        if claude_p.exists():
            shutil.copy(claude_p, local_p)
            return l2(np.load(local_p))
        # Compute if not cached
        import torch
        from sentence_transformers import SentenceTransformer
        device = "mps" if torch.backends.mps.is_available() else "cpu"
        m = SentenceTransformer("BAAI/bge-m3", device=device)
        vecs = m.encode(texts_fn(), batch_size=128, normalize_embeddings=True, show_progress_bar=True)
        np.save(local_p, vecs.astype(np.float16))
        return l2(vecs)

    q_vec = get_emb("e9_queries", lambda: queries)

    rows, per_query = [], []
    meta = {
        "model": "BAAI/bge-m3",
        "lexicon_entries": len(lex),
        "meaning_tests": len(meaning_tests),
        "leakage": {},
    }

    for vname, fields in VARIANTS.items():
        texts = [text_for(r, fields) for r in lex]
        vec_name = f"e9_{vname.replace('+', '_')}"
        lex_vec = get_emb(vec_name, lambda: texts)

        sims_all = q_vec @ lex_vec.T

        # Character TF-IDF baseline
        tfidf = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), lowercase=True, min_df=2)
        X = tfidf.fit_transform(texts)
        Q = tfidf.transform(queries)
        lex_sims_all = np.asarray((Q @ X.T).todense(), dtype=np.float32)

        # Leakage audit
        by_strong = defaultdict(list)
        for r, txt in zip(lex, texts):
            by_strong[r["strong"]].append(txt)
        leak = [verbatim_overlap(t["query"], [x for s in expected[i] for x in by_strong.get(s, [])])
                for i, t in enumerate(meaning_tests)]

        meta["leakage"][vname] = {
            lang: {
                "n": sum(1 for i, t in enumerate(meaning_tests) if t["query_lang"] == lang),
                "full": sum(1 for i, t in enumerate(meaning_tests) if t["query_lang"] == lang and leak[i] == "full"),
                "term": sum(1 for i, t in enumerate(meaning_tests) if t["query_lang"] == lang and leak[i] == "term"),
                "clean": sum(1 for i, t in enumerate(meaning_tests) if t["query_lang"] == lang and leak[i] == ""),
            }
            for lang in ("hu", "en")
        }
        lk = meta["leakage"][vname]
        print(f"  [{vname}] leakage: hu full={lk['hu']['full']} term={lk['hu']['term']} clean={lk['hu']['clean']} | "
              f"en full={lk['en']['full']} term={lk['en']['term']} clean={lk['en']['clean']}")

        for engine, S in (("M1 (bge-m3)", sims_all), ("L (char TF-IDF)", lex_sims_all)):
            acc = {"hu": [], "en": []}
            acc_clean = {"hu": [], "en": []}
            for i, t in enumerate(meaning_tests):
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

                if engine == "M1 (bge-m3)":
                    per_query.append({
                        "variant": vname,
                        "engine": engine,
                        "test_id": t["test_id"],
                        "query_lang": t["query_lang"],
                        "query": t["query"],
                        "expected": t["expected_strongs"],
                        "verbatim_overlap": leak[i],
                        "top5": ";".join(ranked[:K]),
                        "hit@5": int(m["hit"]),
                        "recall@5": round(m["recall"], 4),
                        "rank_of_first_hit": (next((i2 + 1 for i2, c in enumerate(ranked) if c in expected[i]), "")),
                    })

            for lang in ("hu", "en"):
                a, ac = acc[lang], acc_clean[lang]
                mean_fn = lambda xs, key: round(float(np.mean([x[key] for x in xs])), 4) if xs else ""
                rows.append({
                    "variant": vname,
                    "engine": engine,
                    "query_lang": lang,
                    "n": len(a),
                    "Recall@5": mean_fn(a, "recall"),
                    "CappedRecall@5": mean_fn(a, "capped"),
                    "HitRate@5": mean_fn(a, "hit"),
                    "MRR": mean_fn(a, "rr"),
                    "n_clean": len(ac),
                    "Recall@5_clean": mean_fn(ac, "recall"),
                    "HitRate@5_clean": mean_fn(ac, "hit"),
                    "MRR_clean": mean_fn(ac, "rr"),
                })
                print(f"    {engine:16s} {lang}: R@5={rows[-1]['Recall@5']} HitRate@5={rows[-1]['HitRate@5']} MRR={rows[-1]['MRR']} || clean_n={len(ac)} clean_HitRate@5={rows[-1]['HitRate@5_clean']}")

    with open(RESULTS_DIR / "e9_meaning.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wr.writeheader()
        wr.writerows(rows)

    with open(RESULTS_DIR / "e9_meaning_per_query.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(per_query[0].keys()))
        wr.writeheader()
        wr.writerows(per_query)

    with open(RESULTS_DIR / "e9_meaning_meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    # Legacy e9.csv for backward compatibility
    e9_legacy_rows = []
    for r in rows:
        if r["engine"] == "M1 (bge-m3)":
            e9_legacy_rows.append({
                "query_lang": r["query_lang"],
                "lexicon_variant": r["variant"],
                "queries": r["n"],
                "lexicon_size": len(lex),
                "Recall@5": r["Recall@5"],
                "HitRate@5": r["HitRate@5"],
                "MRR": r["MRR"],
                "n_clean": r["n_clean"],
                "HitRate@5_clean": r["HitRate@5_clean"],
            })
    with open(RESULTS_DIR / "e9.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(e9_legacy_rows[0].keys()))
        wr.writeheader()
        wr.writerows(e9_legacy_rows)

    print("\nSaved results/e9_concordance.csv, results/e9_meaning.csv, results/e9_meaning_per_query.csv, results/e9_meaning_meta.json, and results/e9.csv.")


if __name__ == "__main__":
    main()
