#!/usr/bin/env python3
"""Build SQLite FTS5 databases for Revised Karoli 2011 and BSB (Experiment E12).

For Revised Karoli 2011:
  - unicode61 remove_diacritics 0 on raw text
  - Hungarian Snowball stemmed text
For BSB:
  - unicode61 on raw text
  - Porter stemmed text

Outputs:
  - fts/revised-karoli-2011.sqlite
  - fts/bsb.sqlite
"""

import json
import re
import sqlite3
from pathlib import Path
import snowballstemmer

BASE_DIR = Path(__file__).resolve().parent.parent
PROC_DIR = BASE_DIR / "data" / "processed"
ROOT_DIR = BASE_DIR.parent
FTS_DIR = ROOT_DIR / "fts"
FTS_DIR.mkdir(parents=True, exist_ok=True)

# Also create evaluation/experiments/fts if needed
(BASE_DIR / "fts").mkdir(parents=True, exist_ok=True)

hu_stemmer = snowballstemmer.stemmer("hungarian")
en_stemmer = snowballstemmer.stemmer("english")

def tokenize_words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())

def stem_hungarian(text: str) -> str:
    words = tokenize_words(text)
    return " ".join(hu_stemmer.stemWords(words))

def stem_english(text: str) -> str:
    words = tokenize_words(text)
    return " ".join(en_stemmer.stemWords(words))

def build_hu_fts():
    db_path = FTS_DIR / "revised-karoli-2011.sqlite"
    if db_path.exists():
        db_path.unlink()
    
    print(f"Building {db_path}...")
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("""
    CREATE VIRTUAL TABLE verses_fts USING fts5(
        raw_text,
        stemmed_text,
        verse_id UNINDEXED,
        tokenize = 'unicode61 remove_diacritics 0'
    )
    """)
    
    with open(PROC_DIR / "hu_karoli_2011.json", encoding="utf-8") as f:
        hu_data = json.load(f)
    
    rows = []
    for oid, text in hu_data.items():
        st = stem_hungarian(text)
        rows.append((text, st, oid))
    
    cur.executemany("INSERT INTO verses_fts (raw_text, stemmed_text, verse_id) VALUES (?, ?, ?)", rows)
    conn.commit()
    conn.close()
    
    # Symlink to evaluation/experiments/fts if needed
    dest = BASE_DIR / "fts" / "revised-karoli-2011.sqlite"
    if not dest.exists():
        try:
            dest.symlink_to(db_path)
        except Exception:
            pass
    print(f"Indexed {len(rows)} verses in {db_path}.")

def build_en_fts():
    db_path = FTS_DIR / "bsb.sqlite"
    if db_path.exists():
        db_path.unlink()
    
    print(f"Building {db_path}...")
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("""
    CREATE VIRTUAL TABLE verses_fts USING fts5(
        raw_text,
        stemmed_text,
        verse_id UNINDEXED,
        tokenize = 'unicode61 remove_diacritics 0'
    )
    """)
    
    with open(PROC_DIR / "en_bsb.json", encoding="utf-8") as f:
        bsb_data = json.load(f)
    
    rows = []
    for oid, text in bsb_data.items():
        st = stem_english(text)
        rows.append((text, st, oid))
    
    cur.executemany("INSERT INTO verses_fts (raw_text, stemmed_text, verse_id) VALUES (?, ?, ?)", rows)
    conn.commit()
    conn.close()
    
    dest = BASE_DIR / "fts" / "bsb.sqlite"
    if not dest.exists():
        try:
            dest.symlink_to(db_path)
        except Exception:
            pass
    print(f"Indexed {len(rows)} verses in {db_path}.")

def main():
    build_hu_fts()
    build_en_fts()

if __name__ == "__main__":
    main()
