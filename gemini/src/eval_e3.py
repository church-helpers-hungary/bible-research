#!/usr/bin/env python3
"""
Experiment E3: End-to-end use case evaluation, original-language similarity against
OpenBible cross-references (votes >= 5), NT -> LXX quotation retrieval, and
generation of 10 worked examples + 5 LXX quotation check pairs in results/examples.md.
"""

import csv
import os
import random
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
os.environ.setdefault("HF_HOME", str(BASE_DIR / ".cache" / "huggingface"))

import numpy as np
import torch
from sentence_transformers import SentenceTransformer
from sklearn.preprocessing import normalize

from embed import (
    MODEL_HF_IDS,
    build_tfidf_strongs,
    clear_device_cache,
    embed_sentence_transformer,
    get_device,
    get_or_load_embeddings,
)
from load import (
    load_corpus,
    load_corpus_dict,
    load_cross_references,
    load_strongs_dict,
    osis_sort_key,
)

RESULTS_DIR = BASE_DIR / "results"

# 10 End-to-End Worked Example Queries (5 Hungarian, 5 English; 5 NT -> Greek, 5 OT -> Hebrew)
WORKED_QUERIES = [
    {
        "id": "EX1",
        "lang": "hu",
        "testament": "NT",
        "query": "ne aggódj, Isten gondot visel rád, imádságban vigyétek elé kéréseiteket",
        "query_en_gloss": "Don't worry, God cares for you; in prayer bring your requests before Him",
        "expected_hint": "Phil.4.6",
    },
    {
        "id": "EX2",
        "lang": "en",
        "testament": "NT",
        "query": "For God so loved the world that he gave his only begotten Son",
        "query_en_gloss": "For God so loved the world that he gave his only begotten Son",
        "expected_hint": "John.3.16",
    },
    {
        "id": "EX3",
        "lang": "hu",
        "testament": "NT",
        "query": "a hit a reménylett dolgoknak valósága, és a nem látott dolgokról való meggyőződés",
        "query_en_gloss": "Faith is the assurance of things hoped for, the conviction of things not seen",
        "expected_hint": "Heb.11.1",
    },
    {
        "id": "EX4",
        "lang": "en",
        "testament": "NT",
        "query": "man shall not live by bread alone, but by every word that proceeds from the mouth of God",
        "query_en_gloss": "Man shall not live by bread alone, but by every word of God",
        "expected_hint": "Matt.4.4",
    },
    {
        "id": "EX5",
        "lang": "hu",
        "testament": "NT",
        "query": "szeresd felebarátodat, mint magadat",
        "query_en_gloss": "Love your neighbor as yourself",
        "expected_hint": "Matt.22.39",
    },
    {
        "id": "EX6",
        "lang": "hu",
        "testament": "OT",
        "query": "Az Úr az én pásztorom, nem szűkölködöm",
        "query_en_gloss": "The Lord is my shepherd; I shall not want",
        "expected_hint": "Ps.23.1",
    },
    {
        "id": "EX7",
        "lang": "en",
        "testament": "OT",
        "query": "In the beginning God created the heavens and the earth",
        "query_en_gloss": "In the beginning God created the heavens and the earth",
        "expected_hint": "Gen.1.1",
    },
    {
        "id": "EX8",
        "lang": "en",
        "testament": "OT",
        "query": "Trust in the Lord with all your heart and do not lean on your own understanding",
        "query_en_gloss": "Trust in the Lord with all your heart and do not lean on your own understanding",
        "expected_hint": "Prov.3.5",
    },
    {
        "id": "EX9",
        "lang": "hu",
        "testament": "OT",
        "query": "Halld Izráel: az Úr, a mi Istenünk, egy Úr",
        "query_en_gloss": "Hear, O Israel: The Lord our God, the Lord is one",
        "expected_hint": "Deut.6.4",
    },
    {
        "id": "EX10",
        "lang": "en",
        "testament": "OT",
        "query": "He was pierced for our transgressions and crushed for our iniquities",
        "query_en_gloss": "He was pierced for our transgressions and crushed for our iniquities",
        "expected_hint": "Isa.53.5",
    },
]

# 5 NT -> LXX Quotation Check Pairs from specification
LXX_CHECK_PAIRS = [
    {
        "label": "Matthew 1:23 -> Isaiah 7:14",
        "nt_osis": ["Matt.1.23"],
        "lxx_targets": ["Isa.7.14"],
        "notes": "Virgin birth prophecy quotation",
    },
    {
        "label": "Romans 4:3 -> Genesis 15:6",
        "nt_osis": ["Rom.4.3"],
        "lxx_targets": ["Gen.15.6"],
        "notes": "Abraham believed God and it was credited to him as righteousness",
    },
    {
        "label": "Hebrews 10:5-7 -> Psalm 40:6-8 (LXX 39:7-9)",
        "nt_osis": ["Heb.10.5", "Heb.10.6", "Heb.10.7"],
        "lxx_targets": ["Ps.39.7", "Ps.39.8", "Ps.39.9"],
        "notes": "Sacrifice and offering you did not desire; behold, I have come to do your will",
    },
    {
        "label": "Acts 2:17 -> Joel 3:1 (LXX / Swete Joel 2:28)",
        "nt_osis": ["Acts.2.17"],
        "lxx_targets": ["Joel.2.28"],
        "notes": "I will pour out from my Spirit upon all flesh (numbered Joel.2.28 in Swete LXX; Swete Joel.3.1 is MT 4:1)",
    },
    {
        "label": "Matthew 4:4 -> Deuteronomy 8:3",
        "nt_osis": ["Matt.4.4"],
        "lxx_targets": ["Deut.8.3"],
        "notes": "Man shall not live on bread alone",
    },
]


def eval_xref_retrieval_dense(
    keys: list[str],
    vecs: np.ndarray,
    sampled_osis: list[str],
    xrefs: dict[str, set[str]],
    k: int = 10,
) -> dict:
    idx_map = {oid: i for i, oid in enumerate(keys)}
    key_set = set(keys)
    q_indices = [idx_map[oid] for oid in sampled_osis]
    Q = vecs[q_indices]
    sims = Q @ vecs.T  # (N, M)

    # Mask self-match
    for row_i, c_i in enumerate(q_indices):
        sims[row_i, c_i] = -2.0

    top_k_part = np.argpartition(-sims, kth=k - 1, axis=1)[:, :k]

    recalls = []
    capped_recalls = []
    precisions = []
    hits = []

    for row_i, oid in enumerate(sampled_osis):
        targets = xrefs.get(oid, set()) & key_set
        if not targets:
            continue
        top_cols = top_k_part[row_i]
        retrieved = {keys[c] for c in top_cols}
        n_match = len(retrieved & targets)
        recalls.append(n_match / len(targets))
        capped_recalls.append(n_match / min(len(targets), k))
        precisions.append(n_match / k)
        hits.append(1.0 if n_match > 0 else 0.0)

    return {
        "n_evaluated": len(recalls),
        "recall_at_10": round(float(np.mean(recalls)), 4),
        "recall_at_10_capped": round(float(np.mean(capped_recalls)), 4),
        "precision_at_10_xref_share": round(float(np.mean(precisions)), 4),
        "hit_rate_at_10": round(float(np.mean(hits)), 4),
    }


def eval_xref_retrieval_tfidf(
    keys: list[str],
    mat,
    sampled_osis: list[str],
    xrefs: dict[str, set[str]],
    k: int = 10,
) -> dict:
    idx_map = {oid: i for i, oid in enumerate(keys)}
    key_set = set(keys)
    q_indices = [idx_map[oid] for oid in sampled_osis]
    Q = mat[q_indices]
    sims = (Q @ mat.T).toarray()

    for row_i, c_i in enumerate(q_indices):
        sims[row_i, c_i] = -2.0

    top_k_part = np.argpartition(-sims, kth=k - 1, axis=1)[:, :k]

    recalls = []
    capped_recalls = []
    precisions = []
    hits = []

    for row_i, oid in enumerate(sampled_osis):
        targets = xrefs.get(oid, set()) & key_set
        if not targets:
            continue
        top_cols = top_k_part[row_i]
        retrieved = {keys[c] for c in top_cols}
        n_match = len(retrieved & targets)
        recalls.append(n_match / len(targets))
        capped_recalls.append(n_match / min(len(targets), k))
        precisions.append(n_match / k)
        hits.append(1.0 if n_match > 0 else 0.0)

    return {
        "n_evaluated": len(recalls),
        "recall_at_10": round(float(np.mean(recalls)), 4),
        "recall_at_10_capped": round(float(np.mean(capped_recalls)), 4),
        "precision_at_10_xref_share": round(float(np.mean(precisions)), 4),
        "hit_rate_at_10": round(float(np.mean(hits)), 4),
    }


def top_k_for_verse_dense(
    query_vec: np.ndarray,
    corpus_keys: list[str],
    corpus_vecs: np.ndarray,
    exclude_osis: set[str],
    k: int = 10,
) -> list[tuple[str, float]]:
    sims = corpus_vecs @ query_vec
    order = np.argsort(-sims)
    out = []
    for idx in order:
        oid = corpus_keys[idx]
        if oid in exclude_osis:
            continue
        out.append((oid, float(sims[idx])))
        if len(out) >= k:
            break
    return out


def top_k_for_verse_tfidf(
    query_vec_sparse,
    corpus_keys: list[str],
    corpus_mat_sparse,
    exclude_osis: set[str],
    k: int = 10,
) -> list[tuple[str, float]]:
    sims = (corpus_mat_sparse @ query_vec_sparse.T).toarray().ravel()
    order = np.argsort(-sims)
    out = []
    for idx in order:
        oid = corpus_keys[idx]
        if oid in exclude_osis:
            continue
        out.append((oid, float(sims[idx])))
        if len(out) >= k:
            break
    return out


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    xrefs = load_cross_references(min_votes=5)

    en_dict = load_corpus_dict("en")
    hu_dict = load_corpus_dict("hu")
    brenton_dict = load_corpus_dict("en_brenton")
    grc_nt_dict = load_corpus_dict("grc_nt")
    grc_lxx_dict = load_corpus_dict("grc_lxx")
    hbo_dict = load_corpus_dict("hbo")

    # 1. Evaluate Original-Language Cross-Reference Retrieval on 1,000 sampled OT (Hebrew)
    # and 1,000 sampled NT (Greek NT and combined Greek NT+LXX) verses with >= 1 valid cross-ref (votes >= 5)
    rng = random.Random(42)

    hbo_keys, _ = get_or_load_embeddings("M1", "hbo")
    hbo_key_set = set(hbo_keys)
    eligible_hbo = sorted(
        [k for k in hbo_keys if len(xrefs.get(k, set()) & hbo_key_set) >= 1],
        key=osis_sort_key,
    )
    sampled_hbo = sorted(rng.sample(eligible_hbo, min(1000, len(eligible_hbo))), key=osis_sort_key)

    grc_nt_keys, _ = get_or_load_embeddings("M1", "grc_nt")
    grc_lxx_keys, _ = get_or_load_embeddings("M1", "grc_lxx")
    grc_all_keys = grc_lxx_keys + grc_nt_keys
    grc_nt_key_set = set(grc_nt_keys)
    grc_all_key_set = set(grc_all_keys)

    rng_nt = random.Random(42)
    eligible_nt = sorted(
        [k for k in grc_nt_keys if len(xrefs.get(k, set()) & grc_nt_key_set) >= 1],
        key=osis_sort_key,
    )
    sampled_nt = sorted(rng_nt.sample(eligible_nt, min(1000, len(eligible_nt))), key=osis_sort_key)

    rng_all = random.Random(42)
    eligible_nt_all = sorted(
        [k for k in grc_nt_keys if len(xrefs.get(k, set()) & grc_all_key_set) >= 1],
        key=osis_sort_key,
    )
    sampled_nt_all = sorted(rng_all.sample(eligible_nt_all, min(1000, len(eligible_nt_all))), key=osis_sort_key)

    e3_rows = []

    # Hebrew (hbo -> hbo): M3, M1, M4, L
    print("=== Evaluating E3 Hebrew (hbo -> hbo) against OpenBible Cross-References (votes >= 5) ===")
    for model_id in ["M3", "M1", "M4"]:
        m_key = "M4_passage" if model_id == "M4" else model_id
        k_list, vecs = get_or_load_embeddings(m_key, "hbo")
        res = eval_xref_retrieval_dense(k_list, vecs, sampled_hbo, xrefs, k=10)
        row = {"corpus": "Hebrew OT (hbo->hbo)", "model": model_id, **res}
        e3_rows.append(row)
        print(row)

    k_hbo_l, mat_hbo_l, _ = build_tfidf_strongs("hbo")
    res_hbo_l = eval_xref_retrieval_tfidf(k_hbo_l, mat_hbo_l, sampled_hbo, xrefs, k=10)
    row_hbo_l = {"corpus": "Hebrew OT (hbo->hbo)", "model": "L", **res_hbo_l}
    e3_rows.append(row_hbo_l)
    print(row_hbo_l)

    # Greek NT (grc_nt -> grc_nt): M2, M1, M4, L
    print("\n=== Evaluating E3 Greek NT (grc_nt -> grc_nt) against OpenBible Cross-References (votes >= 5) ===")
    for model_id in ["M2", "M1", "M4"]:
        m_key = "M4_passage" if model_id == "M4" else model_id
        k_list, vecs = get_or_load_embeddings(m_key, "grc_nt")
        res = eval_xref_retrieval_dense(k_list, vecs, sampled_nt, xrefs, k=10)
        row = {"corpus": "Greek NT (grc_nt->grc_nt)", "model": model_id, **res}
        e3_rows.append(row)
        print(row)

    k_nt_l, mat_nt_l, _ = build_tfidf_strongs("grc_nt")
    res_nt_l = eval_xref_retrieval_tfidf(k_nt_l, mat_nt_l, sampled_nt, xrefs, k=10)
    row_nt_l = {"corpus": "Greek NT (grc_nt->grc_nt)", "model": "L", **res_nt_l}
    e3_rows.append(row_nt_l)
    print(row_nt_l)

    # Greek Combined NT+LXX (grc_nt -> grc_nt+grc_lxx): M2, M1, L
    print("\n=== Evaluating E3 Greek Full (grc_nt -> grc_nt+grc_lxx) against OpenBible Cross-References (votes >= 5) ===")
    for model_id in ["M2", "M1"]:
        m_key = model_id
        k_lxx, v_lxx = get_or_load_embeddings(m_key, "grc_lxx")
        k_nt, v_nt = get_or_load_embeddings(m_key, "grc_nt")
        k_comb = k_lxx + k_nt
        v_comb = np.vstack([v_lxx, v_nt])
        res = eval_xref_retrieval_dense(k_comb, v_comb, sampled_nt_all, xrefs, k=10)
        row = {"corpus": "Greek NT+LXX (grc_nt->grc_all)", "model": model_id, **res}
        e3_rows.append(row)
        print(row)

    k_all_l, mat_all_l, vec_all_l = build_tfidf_strongs("grc_all")
    res_all_l = eval_xref_retrieval_tfidf(k_all_l, mat_all_l, sampled_nt_all, xrefs, k=10)
    row_all_l = {"corpus": "Greek NT+LXX (grc_nt->grc_all)", "model": "L", **res_all_l}
    e3_rows.append(row_all_l)
    print(row_all_l)

    # Save e3.csv
    e3_csv = RESULTS_DIR / "e3.csv"
    with open(e3_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "corpus", "model", "n_evaluated",
                "recall_at_10", "recall_at_10_capped", "precision_at_10_xref_share", "hit_rate_at_10",
            ],
        )
        writer.writeheader()
        writer.writerows(e3_rows)

    # 2. Evaluate the 5 NT -> LXX Quotation Check Pairs
    print("\n=== Evaluating E3.4: 5 NT -> LXX Quotation Check Pairs ===")
    lxx_check_rows = []
    lxx_worked_details = []

    # Prepare models for grc_nt -> grc_lxx
    dense_models_grc = {}
    for model_id in ["M2", "M1"]:
        q_key = model_id
        p_key = model_id
        k_nt, v_nt = get_or_load_embeddings(q_key, "grc_nt")
        k_lxx, v_lxx = get_or_load_embeddings(p_key, "grc_lxx")
        dense_models_grc[model_id] = (
            {oid: i for i, oid in enumerate(k_nt)},
            v_nt,
            k_lxx,
            v_lxx,
        )

    # Prepare L (Strong's/Lemma TF-IDF) fitted across grc_all so NT and LXX share vocabulary
    s_nt = load_strongs_dict("grc_nt")
    s_lxx = load_strongs_dict("grc_lxx")
    lxx_keys_sorted, _ = load_corpus("grc_lxx")
    nt_keys_sorted, _ = load_corpus("grc_nt")
    lxx_docs = [" ".join(s_lxx.get(k, [])) for k in lxx_keys_sorted]
    mat_lxx_tfidf = normalize(vec_all_l.transform(lxx_docs), norm="l2", axis=1)

    for pair in LXX_CHECK_PAIRS:
        nt_osis_list = pair["nt_osis"]
        target_set = set(pair["lxx_targets"])
        pair_detail = {"pair": pair, "models": {}}

        for model_id in ["M2", "M1", "L"]:
            if model_id != "L":
                nt_map, v_nt, k_lxx, v_lxx = dense_models_grc[model_id]
                q_vecs = np.array([v_nt[nt_map[oid]] for oid in nt_osis_list])
                q_vec = q_vecs.mean(axis=0)
                q_vec = q_vec / max(np.linalg.norm(q_vec), 1e-12)
                sims = v_lxx @ q_vec
                order = np.argsort(-sims)
                ranked_keys = [k_lxx[i] for i in order]
                ranked_scores = [float(sims[i]) for i in order]
            else:
                q_doc = " ".join(tok for oid in nt_osis_list for tok in s_nt.get(oid, []))
                q_vec_sp = normalize(vec_all_l.transform([q_doc]), norm="l2", axis=1)
                sims = (mat_lxx_tfidf @ q_vec_sp.T).toarray().ravel()
                order = np.argsort(-sims)
                ranked_keys = [lxx_keys_sorted[i] for i in order]
                ranked_scores = [float(sims[i]) for i in order]

            # Find best rank among target_set
            best_rank = None
            best_target = None
            best_score = None
            for r_idx, oid in enumerate(ranked_keys):
                if oid in target_set:
                    best_rank = r_idx + 1
                    best_target = oid
                    best_score = ranked_scores[r_idx]
                    break

            top10 = [(ranked_keys[i], ranked_scores[i]) for i in range(10)]
            pair_detail["models"][model_id] = {
                "best_rank": best_rank,
                "best_target": best_target,
                "best_score": round(best_score, 4) if best_score is not None else None,
                "hit_at_1": best_rank == 1 if best_rank else False,
                "hit_at_5": best_rank <= 5 if best_rank else False,
                "hit_at_10": best_rank <= 10 if best_rank else False,
                "top10": top10,
            }
            lxx_check_rows.append({
                "check_pair": pair["label"],
                "nt_osis": "+".join(nt_osis_list),
                "target_lxx_osis": "/".join(pair["lxx_targets"]),
                "model": model_id,
                "matched_target": best_target,
                "rank": best_rank,
                "score": round(best_score, 4) if best_score is not None else None,
                "hit_at_1": int(best_rank == 1) if best_rank else 0,
                "hit_at_5": int(best_rank <= 5) if best_rank else 0,
                "hit_at_10": int(best_rank <= 10) if best_rank else 0,
            })
            print(
                f"{pair['label']:45s} | {model_id:3s} | "
                f"Rank={best_rank} ({best_target}, score={best_score:.4f})"
            )
        lxx_worked_details.append(pair_detail)

    lxx_csv = RESULTS_DIR / "e3_lxx_quotations.csv"
    with open(lxx_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "check_pair", "nt_osis", "target_lxx_osis", "model",
                "matched_target", "rank", "score", "hit_at_1", "hit_at_5", "hit_at_10",
            ],
        )
        writer.writeheader()
        writer.writerows(lxx_check_rows)

    # 3. Generate 10 Worked End-to-End Examples + 5 LXX Quotation Check Pairs in results/examples.md
    print("\n=== Generating 10 Worked End-to-End Examples (Step 1 -> Step 2 -> Step 3) ===")
    device = get_device()
    dtype = torch.float16 if device in ("mps", "cuda") else torch.float32
    st_m1 = SentenceTransformer(
        MODEL_HF_IDS["M1"],
        device=device,
        model_kwargs={"torch_dtype": dtype},
    )
    st_m1.max_seq_length = 128
    q_texts = [wq["query"] for wq in WORKED_QUERIES]
    q_vecs_m1 = embed_sentence_transformer(st_m1, q_texts, batch_size=16)
    del st_m1
    clear_device_cache(device)

    en_keys, en_vecs_m1 = get_or_load_embeddings("M1", "en")
    hu_keys, hu_vecs_m1 = get_or_load_embeddings("M1", "hu")

    hbo_keys_m1, hbo_vecs_m1 = get_or_load_embeddings("M1", "hbo")
    hbo_keys_m3, hbo_vecs_m3 = get_or_load_embeddings("M3", "hbo")
    hbo_idx_map = {oid: i for i, oid in enumerate(hbo_keys_m1)}

    grc_all_keys_m1 = dense_models_grc["M1"][2] + grc_nt_keys
    grc_all_vecs_m1 = np.vstack([dense_models_grc["M1"][3], dense_models_grc["M1"][1]])
    grc_all_keys_m2 = dense_models_grc["M2"][2] + grc_nt_keys
    grc_all_vecs_m2 = np.vstack([dense_models_grc["M2"][3], dense_models_grc["M2"][1]])
    grc_all_idx_map = {oid: i for i, oid in enumerate(grc_all_keys_m1)}
    grc_all_l_map = {oid: i for i, oid in enumerate(k_all_l)}

    md_lines = [
        "# End-to-End Worked Examples & Septuagint Quotation Checks (Experiment E3)",
        "",
        "This file contains:",
        "1. **10 End-to-End Worked Examples** (5 Hungarian queries and 5 English queries across NT/Greek and OT/Hebrew): `Question -> M1 (BAAI/bge-m3) best verse -> Original-language text (Greek or Hebrew) -> 10 nearest original-language verses` comparing `M2` (`SPhilBerta`), `M1` (`bge-m3`), and `L` (`Strong's/Lemma TF-IDF`) for Greek, and `M3` (`BEREL_3.0`), `M1` (`bge-m3`), and `L` (`Strong's TF-IDF`) for Hebrew.",
        "2. **5 New Testament Quotations of the Septuagint (LXX)** check pairs evaluated across `M2`, `M1`, `M4`, and `L`.",
        "",
        "---",
        "",
        "## Part 1: 10 End-to-End Worked Examples",
        "",
    ]

    for i, wq in enumerate(WORKED_QUERIES):
        q_vec = q_vecs_m1[i]
        if wq["lang"] == "hu":
            c_keys, c_vecs = hu_keys, hu_vecs_m1
        else:
            c_keys, c_vecs = en_keys, en_vecs_m1

        top5_step1 = top_k_for_verse_dense(q_vec, c_keys, c_vecs, exclude_osis=set(), k=5)
        best_osis, best_score = top5_step1[0]
        verse_xrefs = xrefs.get(best_osis, set())

        md_lines.append(f"### Example {i+1} ({wq['id']}): `{wq['query']}`")
        md_lines.append("")
        md_lines.append(f"- **Query Language:** {'Hungarian (`hu`)' if wq['lang'] == 'hu' else 'English (`en`)'}")
        if wq["lang"] == "hu":
            md_lines.append(f"- **English Gloss:** *{wq['query_en_gloss']}*")
        md_lines.append(f"- **Step 1 (`M1: BAAI/bge-m3` Top Match):** **`{best_osis}`** (cosine = `{best_score:.4f}`)")
        top5_str = ", ".join(f"`{oid}` ({sc:.4f})" for oid, sc in top5_step1)
        md_lines.append(f"- **Step 1 Top-5 Candidates:** {top5_str}")
        md_lines.append(f"- **Matched Verse (English BSB):** {en_dict.get(best_osis, '')}")
        md_lines.append(f"- **Matched Verse (Hungarian Károli):** {hu_dict.get(best_osis, '')}")

        if best_osis in grc_nt_dict:
            orig_lang = "Ancient Greek (NT — SBLGNT, searched against combined Greek NT + Swete LXX)"
            orig_text = grc_nt_dict[best_osis]
            md_lines.append(f"- **Step 2 Original Text ({orig_lang}):** `{orig_text}`")
            md_lines.append(f"- **OpenBible Cross-References (votes ≥ 5):** {len(verse_xrefs)} verses")
            md_lines.append("")

            q_idx = grc_all_idx_map[best_osis]
            res_m2 = top_k_for_verse_dense(
                grc_all_vecs_m2[q_idx], grc_all_keys_m2, grc_all_vecs_m2, {best_osis}, k=10
            )
            res_m1 = top_k_for_verse_dense(
                grc_all_vecs_m1[q_idx], grc_all_keys_m1, grc_all_vecs_m1, {best_osis}, k=10
            )
            q_idx_l = grc_all_l_map[best_osis]
            res_l = top_k_for_verse_tfidf(
                mat_all_l[q_idx_l], k_all_l, mat_all_l, {best_osis}, k=10
            )
            model_runs = [
                ("M2 (`bowphs/SPhilBerta`)", res_m2),
                ("M1 (`BAAI/bge-m3`)", res_m1),
                ("L (`Strong's / Lemma TF-IDF`)", res_l),
            ]
        else:
            orig_lang = "Biblical Hebrew (OT — Westminster Leningrad Codex, consonantal)"
            orig_text = hbo_dict[best_osis]
            md_lines.append(f"- **Step 2 Original Text ({orig_lang}):** `{orig_text}`")
            md_lines.append(f"- **OpenBible Cross-References (votes ≥ 5):** {len(verse_xrefs)} verses")
            md_lines.append("")

            q_idx = hbo_idx_map[best_osis]
            res_m3 = top_k_for_verse_dense(
                hbo_vecs_m3[q_idx], hbo_keys_m3, hbo_vecs_m3, {best_osis}, k=10
            )
            res_m1 = top_k_for_verse_dense(
                hbo_vecs_m1[q_idx], hbo_keys_m1, hbo_vecs_m1, {best_osis}, k=10
            )
            res_l = top_k_for_verse_tfidf(
                mat_hbo_l[q_idx], k_hbo_l, mat_hbo_l, {best_osis}, k=10
            )
            model_runs = [
                ("M3 (`dicta-il/BEREL_3.0` mean-pooled)", res_m3),
                ("M1 (`BAAI/bge-m3`)", res_m1),
                ("L (`Strong's TF-IDF`)", res_l),
            ]

        is_greek_example = best_osis in grc_nt_dict
        for m_title, top10_list in model_runs:
            xref_hits = sum(1 for oid, _ in top10_list if oid in verse_xrefs)
            md_lines.append(f"#### Step 3 Original-Language Top-10 Nearest Verses — {m_title} (OpenBible XRef hits: {xref_hits}/10)")
            md_lines.append("")
            md_lines.append("| Rank | OSIS ID | Cosine | XRef | Original-Language Text | English Translation (BSB / Brenton) |")
            md_lines.append("| --- | --- | --- | --- | --- | --- |")
            for rank_i, (oid, sc) in enumerate(top10_list, start=1):
                is_xr = "Yes" if oid in verse_xrefs else "-"
                if is_greek_example:
                    orig_v = grc_nt_dict.get(oid) or grc_lxx_dict.get(oid, "")
                else:
                    orig_v = hbo_dict.get(oid, "")
                en_v = en_dict.get(oid) or brenton_dict.get(oid) or hu_dict.get(oid, "")
                if len(orig_v) > 95:
                    orig_v = orig_v[:92] + "..."
                if len(en_v) > 105:
                    en_v = en_v[:102] + "..."
                md_lines.append(f"| {rank_i} | `{oid}` | {sc:.4f} | {is_xr} | `{orig_v}` | {en_v} |")
            md_lines.append("")

        md_lines.append("---")
        md_lines.append("")

    # Part 2: 5 NT -> LXX Quotation Check Pairs
    md_lines.append("## Part 2: New Testament Quotations of the Septuagint (5 Check Pairs)")
    md_lines.append("")
    md_lines.append("| Check Pair | NT Verse(s) | Target LXX Verse(s) | M2 (`SPhilBerta`) Rank (Score) | M1 (`bge-m3`) Rank (Score) | L (`Strong's TF-IDF`) Rank (Score) |")
    md_lines.append("| --- | --- | --- | --- | --- | --- |")

    for item in lxx_worked_details:
        p = item["pair"]
        m_res = item["models"]
        md_lines.append(
            f"| {p['label']} | `{', '.join(p['nt_osis'])}` | `{', '.join(p['lxx_targets'])}` | "
            f"**#{m_res['M2']['best_rank']}** (`{m_res['M2']['best_score']:.4f}`) | "
            f"**#{m_res['M1']['best_rank']}** (`{m_res['M1']['best_score']:.4f}`) | "
            f"**#{m_res['L']['best_rank']}** (`{m_res['L']['best_score']:.4f}`) |"
        )
    md_lines.append("")

    for item in lxx_worked_details:
        p = item["pair"]
        nt_greek = " ".join(grc_nt_dict.get(oid, "") for oid in p["nt_osis"])
        nt_eng = " ".join(en_dict.get(oid, "") for oid in p["nt_osis"])
        lxx_greek = " ".join(grc_lxx_dict.get(oid, "") for oid in p["lxx_targets"] if oid in grc_lxx_dict)
        lxx_eng = " ".join(brenton_dict.get(oid, "") or en_dict.get(oid, "") for oid in p["lxx_targets"])

        md_lines.append(f"### Quotation Pair: {p['label']}")
        md_lines.append("")
        md_lines.append(f"- **NT Greek (`{', '.join(p['nt_osis'])}`):** `{nt_greek}`")
        md_lines.append(f"- **NT English (BSB):** {nt_eng}")
        md_lines.append(f"- **Swete LXX Greek (`{', '.join(p['lxx_targets'])}`):** `{lxx_greek}`")
        md_lines.append(f"- **LXX English (Brenton):** {lxx_eng}")
        md_lines.append("")

        for model_id, m_label in [
            ("M2", "M2 (`bowphs/SPhilBerta`)"),
            ("M1", "M1 (`BAAI/bge-m3`)"),
            ("L", "L (`Strong's / Lemma TF-IDF`)"),
        ]:
            m_info = item["models"][model_id]
            md_lines.append(
                f"#### {m_label} — Target `{m_info['best_target']}` retrieved at **Rank #{m_info['best_rank']}** (cosine = `{m_info['best_score']:.4f}`)"
            )
            md_lines.append("")
            md_lines.append("| Rank | LXX OSIS ID | Cosine | Target Match | Swete LXX Greek Text | Brenton English Text |")
            md_lines.append("| --- | --- | --- | --- | --- | --- |")
            for r_i, (oid, sc) in enumerate(m_info["top10"], start=1):
                is_t = "**TARGET**" if oid in set(p["lxx_targets"]) else "-"
                g_txt = grc_lxx_dict.get(oid, "")
                e_txt = brenton_dict.get(oid, "") or en_dict.get(oid, "")
                if len(g_txt) > 90:
                    g_txt = g_txt[:87] + "..."
                if len(e_txt) > 100:
                    e_txt = e_txt[:97] + "..."
                md_lines.append(f"| {r_i} | `{oid}` | {sc:.4f} | {is_t} | `{g_txt}` | {e_txt} |")
            md_lines.append("")

    examples_path = RESULTS_DIR / "examples.md"
    examples_path.write_text("\n".join(md_lines), encoding="utf-8")
    print(f"\nSaved E3 tables to {e3_csv}, {lxx_csv}, and worked examples to {examples_path}")


if __name__ == "__main__":
    main()
