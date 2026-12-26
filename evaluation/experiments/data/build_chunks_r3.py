#!/usr/bin/env python3
"""Build chunks and query bundles for Round 3 (E10 prefixes and reviewed questions).

Outputs:
  - evaluation/experiments/data/chunks/revised-karoli-2011__xlmr__prefixes.json
  - evaluation/experiments/data/chunks/bsb__xlmr__prefixes.json
  - evaluation/experiments/data/chunks/queries_reviewed_bundle.json
"""

import csv
import json
import os
import sys
from pathlib import Path
from transformers import AutoTokenizer

BASE_DIR = Path(__file__).resolve().parent.parent
PROC_DIR = BASE_DIR / "data" / "processed"
CHUNKS_DIR = BASE_DIR / "data" / "chunks"
ROOT_DIR = BASE_DIR.parent
QUESTIONS_PATH = ROOT_DIR / "data" / "questions_reviewed.csv"

HU_BOOK_NAMES = {
    'Gen': '1Mózes', 'Exod': '2Mózes', 'Lev': '3Mózes', 'Num': '4Mózes', 'Deut': '5Mózes',
    'Josh': 'Józsué', 'Judg': 'Bírák', 'Ruth': 'Ruth', '1Sam': '1Sámuel', '2Sam': '2Sámuel',
    '1Kgs': '1Királyok', '2Kgs': '2Királyok', '1Chr': '1Krónika', '2Chr': '2Krónika',
    'Ezra': 'Ezsdrás', 'Neh': 'Nehémiás', 'Esth': 'Eszter', 'Job': 'Jób', 'Ps': 'Zsoltárok',
    'Prov': 'Példabeszédek', 'Eccl': 'Prédikátor', 'Song': 'Énekek éneke', 'Isa': 'Ézsaiás',
    'Jer': 'Jeremiás', 'Lam': 'Siralmak', 'Ezek': 'Ezékiel', 'Dan': 'Dániel', 'Hos': 'Hóseás',
    'Joel': 'Jóel', 'Amos': 'Ámósz', 'Obad': 'Abdiás', 'Jonah': 'Jónás', 'Mic': 'Mikeás',
    'Nah': 'Náhum', 'Hab': 'Habakuk', 'Zeph': 'Zofóniás', 'Hag': 'Haggeus', 'Zech': 'Zakariás',
    'Mal': 'Malakiás', 'Matt': 'Máté', 'Mark': 'Márk', 'Luke': 'Lukács', 'John': 'János',
    'Acts': 'Apostolok cselekedetei', 'Rom': 'Róma', '1Cor': '1Korinthus', '2Cor': '2Korinthus',
    'Gal': 'Galata', 'Eph': 'Efézus', 'Phil': 'Filippi', 'Col': 'Kolossé',
    '1Thess': '1Thesszalonika', '2Thess': '2Thesszalonika', '1Tim': '1Timóteus', '2Tim': '2Timóteus',
    'Titus': 'Titusz', 'Phlm': 'Filemon', 'Heb': 'Zsidók', 'Jas': 'Jakab',
    '1Pet': '1Péter', '2Pet': '2Péter', '1John': '1János', '2John': '2János', '3John': '3János',
    'Jude': 'Júdás', 'Rev': 'Jelenések'
}

EN_BOOK_NAMES = {
    'Gen': 'Genesis', 'Exod': 'Exodus', 'Lev': 'Leviticus', 'Num': 'Numbers', 'Deut': 'Deuteronomy',
    'Josh': 'Joshua', 'Judg': 'Judges', 'Ruth': 'Ruth', '1Sam': '1 Samuel', '2Sam': '2 Samuel',
    '1Kgs': '1 Kings', '2Kgs': '2 Kings', '1Chr': '1 Chronicles', '2Chr': '2 Chronicles',
    'Ezra': 'Ezra', 'Neh': 'Nehemiah', 'Esth': 'Esther', 'Job': 'Job', 'Ps': 'Psalms',
    'Prov': 'Proverbs', 'Eccl': 'Ecclesiastes', 'Song': 'Song of Solomon', 'Isa': 'Isaiah',
    'Jer': 'Jeremiah', 'Lam': 'Lamentations', 'Ezek': 'Ezekiel', 'Dan': 'Daniel', 'Hos': 'Hosea',
    'Joel': 'Joel', 'Amos': 'Amos', 'Obad': 'Obadiah', 'Jonah': 'Jonah', 'Mic': 'Micah',
    'Nah': 'Nahum', 'Hab': 'Habakkuk', 'Zeph': 'Zephaniah', 'Hag': 'Haggai', 'Zech': 'Zechariah',
    'Mal': 'Malachi', 'Matt': 'Matthew', 'Mark': 'Mark', 'Luke': 'Luke', 'John': 'John',
    'Acts': 'Acts', 'Rom': 'Romans', '1Cor': '1 Corinthians', '2Cor': '2 Corinthians',
    'Gal': 'Galatians', 'Eph': 'Ephesians', 'Phil': 'Philippians', 'Col': 'Colossians',
    '1Thess': '1 Thessalonians', '2Thess': '2 Thessalonians', '1Tim': '1 Timothy', '2Tim': '2 Timothy',
    'Titus': 'Titus', 'Phlm': 'Philemon', 'Heb': 'Hebrews', 'Jas': 'James',
    '1Pet': '1 Peter', '2Pet': '2 Peter', '1John': '1 John', '2John': '2 John', '3John': '3 John',
    'Jude': 'Jude', 'Rev': 'Revelation'
}

sys.path.insert(0, str(BASE_DIR / "src"))
from load import osis_sort_key


def main():
    CHUNKS_DIR.mkdir(parents=True, exist_ok=True)
    print("Loading tokenizer BAAI/bge-m3...")
    tok = AutoTokenizer.from_pretrained("BAAI/bge-m3")

    # 1. Hungarian Revised Karoli 2011 prefixes
    print("Building Hungarian E10 prefixes...")
    with open(PROC_DIR / "hu_karoli_2011.json", encoding="utf-8") as f:
        hu_dict = json.load(f)

    hu_keys = sorted(hu_dict.keys(), key=osis_sort_key)
    hu_ref_chunks = []
    hu_book_chunks = []

    for i, oid in enumerate(hu_keys):
        raw_text = hu_dict[oid]
        parts = oid.split(".")
        book = parts[0]
        ch = parts[1]
        v = parts[2]
        bname = HU_BOOK_NAMES[book]

        # Refprefix: Book C:V — text
        t_ref = f"{bname} {ch}:{v} — {raw_text}"
        hu_ref_chunks.append({
            "chunk_id": f"revised-karoli-2011__verse-refprefix__{i:05d}__{oid}",
            "level": "verse-refprefix",
            "verse_ids": [oid],
            "text": t_ref,
            "translation": "revised-karoli-2011",
            "lang": "hu",
            "heading": None,
            "is_split_part": False,
            "token_count": len(tok.tokenize(t_ref)),
        })

        # Bookprefix: Book — text
        t_book = f"{bname} — {raw_text}"
        hu_book_chunks.append({
            "chunk_id": f"revised-karoli-2011__verse-bookprefix__{i:05d}__{oid}",
            "level": "verse-bookprefix",
            "verse_ids": [oid],
            "text": t_book,
            "translation": "revised-karoli-2011",
            "lang": "hu",
            "heading": None,
            "is_split_part": False,
            "token_count": len(tok.tokenize(t_book)),
        })

    with open(CHUNKS_DIR / "revised-karoli-2011__xlmr__prefixes.json", "w", encoding="utf-8") as f:
        json.dump({
            "verse-refprefix": hu_ref_chunks,
            "verse-bookprefix": hu_book_chunks,
        }, f, ensure_ascii=False)
    print(f"Saved {len(hu_ref_chunks)} refprefix and {len(hu_book_chunks)} bookprefix chunks for Revised Karoli 2011.")

    # 2. English BSB prefixes
    print("Building English BSB E10 prefixes...")
    with open(PROC_DIR / "en_bsb.json", encoding="utf-8") as f:
        bsb_dict = json.load(f)

    bsb_keys = sorted(bsb_dict.keys(), key=osis_sort_key)
    bsb_ref_chunks = []
    bsb_book_chunks = []

    for i, oid in enumerate(bsb_keys):
        raw_text = bsb_dict[oid]
        parts = oid.split(".")
        book = parts[0]
        ch = parts[1]
        v = parts[2]
        bname = EN_BOOK_NAMES[book]

        # Refprefix: Book C:V — text
        t_ref = f"{bname} {ch}:{v} — {raw_text}"
        bsb_ref_chunks.append({
            "chunk_id": f"bsb__verse-refprefix__{i:05d}__{oid}",
            "level": "verse-refprefix",
            "verse_ids": [oid],
            "text": t_ref,
            "translation": "bsb",
            "lang": "en",
            "heading": None,
            "is_split_part": False,
            "token_count": len(tok.tokenize(t_ref)),
        })

        # Bookprefix: Book — text
        t_book = f"{bname} — {raw_text}"
        bsb_book_chunks.append({
            "chunk_id": f"bsb__verse-bookprefix__{i:05d}__{oid}",
            "level": "verse-bookprefix",
            "verse_ids": [oid],
            "text": t_book,
            "translation": "bsb",
            "lang": "en",
            "heading": None,
            "is_split_part": False,
            "token_count": len(tok.tokenize(t_book)),
        })

    with open(CHUNKS_DIR / "bsb__xlmr__prefixes.json", "w", encoding="utf-8") as f:
        json.dump({
            "verse-refprefix": bsb_ref_chunks,
            "verse-bookprefix": bsb_book_chunks,
        }, f, ensure_ascii=False)
    print(f"Saved {len(bsb_ref_chunks)} refprefix and {len(bsb_book_chunks)} bookprefix chunks for BSB.")

    # 3. Reviewed questions bundle (198 rows)
    print(f"Reading reviewed questions from {QUESTIONS_PATH}...")
    questions = []
    with open(QUESTIONS_PATH, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            questions.append(row)

    print(f"Loaded {len(questions)} reviewed questions.")
    with open(CHUNKS_DIR / "queries_reviewed_bundle.json", "w", encoding="utf-8") as f:
        json.dump({
            "questions_reviewed": questions,
        }, f, ensure_ascii=False, indent=2)
    print(f"Saved queries_reviewed_bundle.json with {len(questions)} questions.")


if __name__ == "__main__":
    main()
