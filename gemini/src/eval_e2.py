#!/usr/bin/env python3
"""
Experiment E2: Topic retrieval against Nave's Topical Bible.

Evaluates 50 Nave's topics (each with >= 10 assigned verses) in English and Hungarian:
- English query -> English verses (M1, M2, M4)
- Hungarian query -> Hungarian verses (M1, M4)
- Hungarian query -> English verses (M1, M4)

Saves summary and per-topic results to results/e2.csv and results/e2_per_topic.csv.
"""

import csv
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
os.environ.setdefault("HF_HOME", str(BASE_DIR / ".cache" / "huggingface"))

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

from embed import MODEL_HF_IDS, clear_device_cache, embed_sentence_transformer, get_device, get_or_load_embeddings
from load import load_naves_topics

RESULTS_DIR = BASE_DIR / "results"

# 50 Nave's topics with >= 10 verses each and their Hungarian translations
TOPICS_50 = [
    ("ADOPTION", "örökbefogadás, istenfiúság"),
    ("ASCENSION", "Jézus mennybemenetele"),
    ("ATHEISM", "ateizmus, istentagadás"),
    ("AVENGER OF BLOOD", "vérbosszuló"),
    ("BAPTISM", "keresztség"),
    ("BARRENNESS", "meddőség"),
    ("BETROTHAL", "eljegyzés"),
    ("BIRTHRIGHT", "elsőszülöttségi jog"),
    ("BOASTING", "dicsekvés"),
    ("BORROWING", "kölcsönkérés"),
    ("BREAD", "kenyér"),
    ("BRIBERY", "megvesztegetés"),
    ("BURIAL", "temetés"),
    ("CHASTISEMENT", "fenyítés, isteni fegyelmezés"),
    ("CHASTITY", "tisztaság, szüzesség"),
    ("CIRCUMCISION", "körülmetélés"),
    ("CONFESSION", "bűnvallás, megvallás"),
    ("CONTENTMENT", "megelégedettség"),
    ("CROSS", "kereszt"),
    ("CRUELTY", "kegyetlenség"),
    ("DARKNESS", "sötétség"),
    ("DEBT", "adósság"),
    ("DEDICATION", "odaszánás, felszentelés"),
    ("DIVORCE", "válás, házasság felbontása"),
    ("DRUNKENNESS", "részegség"),
    ("ENVY", "irigység"),
    ("FAITHFULNESS", "hűség"),
    ("FALL OF MAN", "az ember bűnesete"),
    ("FASTING", "böjtölés"),
    ("FLATTERY", "hízelgés"),
    ("FOOL", "bolond, ostoba ember"),
    ("FORGIVENESS", "megbocsátás"),
    ("GLORY", "dicsőség"),
    ("GLUTTONY", "falánkság, torkosság"),
    ("GODLESSNESS", "istentelenség"),
    ("GOOD FOR EVIL", "jóval fizetni a gonoszért"),
    ("GUEST", "vendég"),
    ("HATRED", "gyűlölet"),
    ("HOPE", "reménység"),
    ("HUNGER", "éhség"),
    ("INHERITANCE", "örökség"),
    ("INSPIRATION", "ihletettség, sugalmazás"),
    ("JUSTICE", "igazságosság"),
    ("LEPROSY", "lepra, poklosság"),
    ("LIGHT", "világosság"),
    ("LONGEVITY", "hosszú élet"),
    ("MARTYRDOM", "mártíromság, vértanúság"),
    ("MERCY", "irgalmasság, könyörület"),
    ("ORPHAN", "árva"),
    ("PATIENCE", "türelem, állhatatosság"),
]


def evaluate_topics(
    query_vecs: np.ndarray,
    corpus_keys: list[str],
    corpus_vecs: np.ndarray,
    topic_targets: list[set[str]],
    k: int = 20,
) -> tuple[dict, list[dict]]:
    corpus_key_set = set(corpus_keys)
    sims = query_vecs @ corpus_vecs.T  # (50, M)
    top_k_idx = np.argpartition(-sims, kth=k - 1, axis=1)[:, :k]

    recalls = []
    capped_recalls = []
    hits_list = []
    per_topic = []

    for i, target_set in enumerate(topic_targets):
        valid_targets = target_set & corpus_key_set
        if not valid_targets:
            continue
        row_idx = top_k_idx[i]
        # Sort top-k by score descending
        row_idx = row_idx[np.argsort(-sims[i, row_idx])]
        retrieved_keys = {corpus_keys[idx] for idx in row_idx}
        n_hits = len(retrieved_keys & valid_targets)
        rec = n_hits / len(valid_targets)
        cap_rec = n_hits / min(len(valid_targets), k)
        recalls.append(rec)
        capped_recalls.append(cap_rec)
        hits_list.append(1.0 if n_hits > 0 else 0.0)
        per_topic.append({
            "topic_en": TOPICS_50[i][0],
            "topic_hu": TOPICS_50[i][1],
            "n_topic_verses": len(valid_targets),
            "hits_at_20": n_hits,
            "recall_at_20": round(rec, 4),
            "recall_at_20_capped": round(cap_rec, 4),
        })

    summary = {
        "recall_at_20": round(float(np.mean(recalls)), 4),
        "recall_at_20_capped": round(float(np.mean(capped_recalls)), 4),
        "hit_rate_at_20": round(float(np.mean(hits_list)), 4),
        "mean_hits_at_20": round(float(np.mean([p["hits_at_20"] for p in per_topic])), 2),
    }
    return summary, per_topic


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    device = get_device()
    naves = load_naves_topics()

    en_queries = [t[0].lower() for t in TOPICS_50]
    hu_queries = [t[1] for t in TOPICS_50]
    topic_targets = [set(naves[t[0]]) for t in TOPICS_50]

    # Embed queries per model
    dtype = torch.float16 if device in ("mps", "cuda") else torch.float32
    query_embeddings = {}
    for model_id in ["M1", "M2", "M4"]:
        st_model = SentenceTransformer(
            MODEL_HF_IDS[model_id],
            device=device,
            model_kwargs={"torch_dtype": dtype},
        )
        st_model.max_seq_length = 128
        prefix = "query: " if model_id == "M4" else ""
        query_embeddings[(model_id, "en")] = embed_sentence_transformer(
            st_model, en_queries, batch_size=50, prefix=prefix
        )
        if model_id in ("M1", "M4"):
            query_embeddings[(model_id, "hu")] = embed_sentence_transformer(
                st_model, hu_queries, batch_size=50, prefix=prefix
            )
        del st_model
        clear_device_cache(device)

    configs = [
        ("en->en", "en", "en", ["M1", "M2", "M4"]),
        ("hu->hu", "hu", "hu", ["M1", "M4"]),
        ("hu->en", "hu", "en", ["M1", "M4"]),
    ]

    summary_rows = []
    all_per_topic_rows = []

    for label, q_lang, c_lang, models in configs:
        for model_id in models:
            c_key_name = "M4_passage" if model_id == "M4" else model_id
            c_keys, c_vecs = get_or_load_embeddings(c_key_name, c_lang)
            q_vecs = query_embeddings[(model_id, q_lang)]
            summ, per_top = evaluate_topics(q_vecs, c_keys, c_vecs, topic_targets, k=20)
            row = {
                "direction": label,
                "query_lang": q_lang,
                "corpus_lang": c_lang,
                "model": model_id,
                "n_topics": len(TOPICS_50),
                **summ,
            }
            summary_rows.append(row)
            for pt in per_top:
                all_per_topic_rows.append({"direction": label, "model": model_id, **pt})
            print(
                f"{label:10s} | {model_id:4s} | "
                f"Recall@20={summ['recall_at_20']:.4f} "
                f"CappedR@20={summ['recall_at_20_capped']:.4f} "
                f"HitRate@20={summ['hit_rate_at_20']:.4f} "
                f"MeanHits@20={summ['mean_hits_at_20']:.2f}"
            )

    out_csv = RESULTS_DIR / "e2.csv"
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "direction", "query_lang", "corpus_lang", "model", "n_topics",
                "recall_at_20", "recall_at_20_capped", "hit_rate_at_20", "mean_hits_at_20",
            ],
        )
        writer.writeheader()
        writer.writerows(summary_rows)

    per_top_csv = RESULTS_DIR / "e2_per_topic.csv"
    with open(per_top_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "direction", "model", "topic_en", "topic_hu",
                "n_topic_verses", "hits_at_20", "recall_at_20", "recall_at_20_capped",
            ],
        )
        writer.writeheader()
        writer.writerows(all_per_topic_rows)

    print(f"\nSaved E2 results to {out_csv} and {per_top_csv}")


if __name__ == "__main__":
    main()
