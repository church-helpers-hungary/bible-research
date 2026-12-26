#!/usr/bin/env python3
"""
Data loading and stratified sampling utilities for the Bible vector search evaluation.
"""

import json
import random
from collections import defaultdict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROC_DIR = BASE_DIR / "data" / "processed"
EMB_DIR = BASE_DIR / "data" / "embeddings"

CORPUS_FILES = {
    "en": "en_bsb.json",
    "en_brenton": "en_brenton.json",
    "hu": "hu_karoli.json",
    "grc_nt": "grc_nt.json",
    "grc_nt_unacc": "grc_nt_unaccented.json",
    "grc_lxx": "grc_lxx.json",
    "grc_lxx_unacc": "grc_lxx_unaccented.json",
    "hbo": "hbo_wlc.json",
}

STRONGS_FILES = {
    "hbo": "strongs_hbo.json",
    "grc_nt": "strongs_grc_nt.json",
    "grc_lxx": "strongs_grc_lxx.json",
}

OT_BOOKS = [
    "Gen", "Exod", "Lev", "Num", "Deut", "Josh", "Judg", "Ruth", "1Sam", "2Sam",
    "1Kgs", "2Kgs", "1Chr", "2Chr", "Ezra", "Neh", "Esth", "Job", "Ps", "Prov",
    "Eccl", "Song", "Isa", "Jer", "Lam", "Ezek", "Dan", "Hos", "Joel", "Amos",
    "Obad", "Jonah", "Mic", "Nah", "Hab", "Zeph", "Hag", "Zech", "Mal",
]

NT_BOOKS = [
    "Matt", "Mark", "Luke", "John", "Acts", "Rom", "1Cor", "2Cor", "Gal", "Eph",
    "Phil", "Col", "1Thess", "2Thess", "1Tim", "2Tim", "Titus", "Phlm", "Heb",
    "Jas", "1Pet", "2Pet", "1John", "2John", "3John", "Jude", "Rev",
]

BOOK_ORDER = {b: i for i, b in enumerate(OT_BOOKS + NT_BOOKS)}


def osis_sort_key(osis_id: str) -> tuple[int, int, int]:
    parts = osis_id.split(".")
    book = parts[0]
    ch = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    v = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
    return (BOOK_ORDER.get(book, 999), ch, v)


def load_corpus_dict(lang: str) -> dict[str, str]:
    if lang == "en_nt":
        full = load_corpus_dict("en")
        nt_set = set(NT_BOOKS)
        return {k: v for k, v in full.items() if k.split(".")[0] in nt_set}
    if lang == "en_ot":
        full = load_corpus_dict("en")
        ot_set = set(OT_BOOKS)
        return {k: v for k, v in full.items() if k.split(".")[0] in ot_set}
    if lang == "grc_all":
        lxx = load_corpus_dict("grc_lxx")
        nt = load_corpus_dict("grc_nt")
        return {**lxx, **nt}
    fname = CORPUS_FILES[lang]
    with open(PROC_DIR / fname, "r", encoding="utf-8") as f:
        return json.load(f)


def load_corpus(lang: str) -> tuple[list[str], list[str]]:
    """Return sorted (osis_ids, texts) for a given language code."""
    d = load_corpus_dict(lang)
    keys = sorted(d.keys(), key=osis_sort_key)
    texts = [d[k] for k in keys]
    return keys, texts


def load_strongs_dict(lang: str) -> dict[str, list[str]]:
    if lang == "grc_all":
        lxx = load_strongs_dict("grc_lxx")
        nt = load_strongs_dict("grc_nt")
        return {**lxx, **nt}
    fname = STRONGS_FILES[lang]
    with open(PROC_DIR / fname, "r", encoding="utf-8") as f:
        return json.load(f)


def load_naves_topics() -> dict[str, list[str]]:
    with open(PROC_DIR / "naves_topics.json", "r", encoding="utf-8") as f:
        return json.load(f)


def load_cross_references(min_votes: int = 5) -> dict[str, set[str]]:
    with open(PROC_DIR / "cross_references.json", "r", encoding="utf-8") as f:
        raw = json.load(f)
    filtered = {}
    for src, targets in raw.items():
        valid = {t for t, votes in targets.items() if votes >= min_votes}
        if valid:
            filtered[src] = valid
    return filtered


def load_dataset_stats() -> dict:
    with open(PROC_DIR / "dataset_stats.json", "r", encoding="utf-8") as f:
        return json.load(f)


def sample_stratified_paired_verses(
    keys_a: list[str],
    keys_b: list[str],
    n_samples: int = 1000,
    seed: int = 42,
) -> list[str]:
    """
    Sample exactly n_samples OSIS IDs present in both keys_a and keys_b,
    stratified proportionally by book, using a fixed random seed (seed=42).
    """
    shared = sorted(set(keys_a) & set(keys_b), key=osis_sort_key)
    if len(shared) <= n_samples:
        return shared

    by_book = defaultdict(list)
    for k in shared:
        by_book[k.split(".")[0]].append(k)

    books = sorted(by_book.keys(), key=lambda b: BOOK_ORDER.get(b, 999))
    total = len(shared)

    rng = random.Random(seed)
    # Largest remainder method for exact proportional allocation summing to n_samples
    exact_quotas = {b: (len(by_book[b]) * n_samples) / total for b in books}
    int_quotas = {b: min(len(by_book[b]), max(1, int(exact_quotas[b]))) for b in books}

    diff = n_samples - sum(int_quotas.values())
    if diff > 0:
        remainders = sorted(
            books,
            key=lambda b: (exact_quotas[b] - int_quotas[b], len(by_book[b])),
            reverse=True,
        )
        for b in remainders:
            if diff == 0:
                break
            if int_quotas[b] < len(by_book[b]):
                int_quotas[b] += 1
                diff -= 1
    elif diff < 0:
        remainders = sorted(
            books,
            key=lambda b: (exact_quotas[b] - int_quotas[b], len(by_book[b])),
        )
        for b in remainders:
            if diff == 0:
                break
            if int_quotas[b] > 1:
                int_quotas[b] -= 1
                diff += 1

    sampled = []
    for b in books:
        pool = list(by_book[b])
        rng.shuffle(pool)
        sampled.extend(pool[: int_quotas[b]])

    return sorted(sampled, key=osis_sort_key)
