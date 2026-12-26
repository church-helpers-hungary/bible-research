#!/usr/bin/env python3
"""
Builds data/chunks/queries_bundle.json containing all query sets for GPU embedding:
- E7: 100 natural user questions (50 HU, 50 EN)
- E2 / E6: 50 Nave's topics (EN and HU)
- E5: 1,000 sampled paired verses (seed=42) for hu_2011 <-> en_bsb and hu_1908 <-> en_bsb
- E9: 19,570 STEPBible lexicon glosses (en_only and en_plus_hu_llm) + 100 meaning queries
- Runtime check: 100 BSB verses + precomputed local M1 (bge-m3) vectors & local environment info
  to verify GPU vs local cosine similarity > 0.999 and record both environments in meta.json.
"""

import csv
import json
import os
import platform
import sqlite3
import sys

import numpy as np
import sentence_transformers
import tokenizers
import torch
import transformers
from sentence_transformers import SentenceTransformer

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE_DIR, "src"))
sys.path.insert(0, os.path.join(BASE_DIR, "data"))

from eval_e2 import TOPICS_50
from load import osis_sort_key, sample_stratified_paired_verses
from word_search import DB_PATH

PROC_DIR = os.path.join(BASE_DIR, "data", "processed")
CHUNKS_DIR = os.path.join(BASE_DIR, "data", "chunks")
QUEST_DIR = os.path.join(BASE_DIR, "questions")
os.makedirs(CHUNKS_DIR, exist_ok=True)


def main():
    with open(os.path.join(PROC_DIR, "hu_karoli_2011.json"), encoding="utf-8") as f:
        hu2011 = json.load(f)
    with open(os.path.join(PROC_DIR, "hu_karoli.json"), encoding="utf-8") as f:
        hu1908 = json.load(f)
    with open(os.path.join(PROC_DIR, "en_bsb.json"), encoding="utf-8") as f:
        bsb = json.load(f)

    keys_hu2011 = sorted(hu2011.keys(), key=osis_sort_key)
    keys_hu1908 = sorted(hu1908.keys(), key=osis_sort_key)
    keys_bsb = sorted(bsb.keys(), key=osis_sort_key)

    sampled_2011 = sample_stratified_paired_verses(keys_hu2011, keys_bsb, n_samples=1000, seed=42)
    sampled_1908 = sample_stratified_paired_verses(keys_hu1908, keys_bsb, n_samples=1000, seed=42)

    # E7 questions
    with open(os.path.join(QUEST_DIR, "questions.csv"), encoding="utf-8") as f:
        e7_rows = list(csv.DictReader(f))

    # E9 lexicon + meaning queries
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    lex_rows = conn.execute(
        "SELECT strong, lang, lemma, translit, gloss_en, def_en, gloss_hu_llm FROM lexicon WHERE gloss_en != '' ORDER BY strong"
    ).fetchall()
    conn.close()

    texts_en_only = []
    texts_en_hu = []
    lex_strongs = []
    for r in lex_rows:
        lex_strongs.append(r["strong"])
        en_str = f"{r['gloss_en']}. {r['def_en']}"
        texts_en_only.append(en_str)
        if r["gloss_hu_llm"]:
            texts_en_hu.append(f"{r['gloss_en']} | [machine-generated HU]: {r['gloss_hu_llm']}. {r['def_en']}")
        else:
            texts_en_hu.append(en_str)

    with open(os.path.join(QUEST_DIR, "word_tests.csv"), encoding="utf-8") as f:
        wt_rows = [r for r in csv.DictReader(f) if r["test_type"] == "meaning_lookup"]

    # 100-verse sample for local vs GPU runtime check
    runtime_100_osis = sampled_2011[:100]
    runtime_100_texts = [bsb[oid] for oid in runtime_100_osis]

    print("Loading local M1 (BAAI/bge-m3) vectors on 100-verse sample from data/embeddings/M1_en.npy...")
    with open(os.path.join(BASE_DIR, "data", "embeddings", "keys_en.json"), encoding="utf-8") as f:
        m1_keys = json.load(f)
    m1_en_arr = np.load(os.path.join(BASE_DIR, "data", "embeddings", "M1_en.npy"))
    m1_key_to_idx = {str(k): idx for idx, k in enumerate(m1_keys)}
    local_vecs = np.array([m1_en_arr[m1_key_to_idx[oid]] for oid in runtime_100_osis], dtype=np.float32)
    device = "mps" if torch.backends.mps.is_available() else "cpu"

    local_env = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "device": device,
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "sentence_transformers": sentence_transformers.__version__,
        "tokenizers": tokenizers.__version__,
    }

    bundle = {
        "e7_questions": [
            {
                "id": r["question_id"],
                "lang": r["lang"],
                "type": r["tag"],
                "question": r["question"],
                "expected_verses": r["expected_verses"].split(";"),
            }
            for r in e7_rows
        ],
        "e2_topics_en": [t[0].lower() for t in TOPICS_50],
        "e2_topics_hu": [t[1] for t in TOPICS_50],
        "e5_sampled_2011_osis": sampled_2011,
        "e5_sampled_2011_hu": [hu2011[k] for k in sampled_2011],
        "e5_sampled_2011_en": [bsb[k] for k in sampled_2011],
        "e5_sampled_1908_osis": sampled_1908,
        "e5_sampled_1908_hu": [hu1908[k] for k in sampled_1908],
        "e5_sampled_1908_en": [bsb[k] for k in sampled_1908],
        "e5_1908_all_osis": keys_hu1908,
        "e5_1908_all_hu": [hu1908[k] for k in keys_hu1908],
        "e9_lex_strongs": lex_strongs,
        "e9_lex_en": texts_en_only,
        "e9_lex_en_hu": texts_en_hu,
        "e9_word_queries": [r["query"] for r in wt_rows],
        "runtime_check_100_osis": runtime_100_osis,
        "runtime_check_100_texts": runtime_100_texts,
        "local_runtime_env": local_env,
        "local_runtime_m1_vecs": local_vecs.tolist(),
    }

    out_path = os.path.join(CHUNKS_DIR, "queries_bundle.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(bundle, f, ensure_ascii=False)
    print(f"Saved {out_path} ({os.path.getsize(out_path) / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
