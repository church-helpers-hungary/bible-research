#!/usr/bin/env python3
"""`verse_fts` for the Rust v2 Worker: the keyword leg of the hybrid search (BM25 next to bge-m3).

A contentless FTS5 table over the two text translations of /v2/search: rk2011 (hu) and bsb (en).
The rowid is the verse row id (translation ord x 10^8 + verse id), so a query keeps to one
translation with a rowid range. Accents are removed by the tokenizer (unicode61 remove_diacritics 2)
and the Worker's query side folds the same way; Hungarian endings are handled by prefix queries.

    CREATE VIRTUAL TABLE verse_fts USING fts5(text, content='', tokenize='unicode61 remove_diacritics 2')

Writes the D1 mirror only, never the source database:

    python3 pipeline/v2db/build_verse_fts.py [--db pipeline/v2db/out/bible_v2_d1_mirror.sqlite]
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORDS = {"rk2011": 2, "bsb": 4}
SCHEMA = ("CREATE VIRTUAL TABLE verse_fts USING fts5(text, content='', "
          "tokenize='unicode61 remove_diacritics 2')")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "v2db" / "out" / "bible_v2_d1_mirror.sqlite"))
    args = ap.parse_args()
    if Path(args.db).name == "bible_v2_int_compact.sqlite":
        raise SystemExit("refusing to modify the source database")
    con = sqlite3.connect(args.db)
    con.execute("DROP TABLE IF EXISTS verse_fts")
    con.execute(SCHEMA)
    for t, o in ORDS.items():
        con.execute("INSERT INTO verse_fts (rowid, text) SELECT id, text FROM verses WHERE id BETWEEN ? AND ?",
                    (o * 10**8, o * 10**8 + 10**8 - 1))
        n = con.execute("SELECT count(*) FROM verses WHERE id BETWEEN ? AND ?", (o * 10**8, o * 10**8 + 10**8 - 1)).fetchone()[0]
        print(f"{t}: {n:,} verses")
    con.commit()
    probe = con.execute("SELECT rowid FROM verse_fts WHERE verse_fts MATCH 'vett* AND kenyer*' "
                        "AND rowid BETWEEN 200000000 AND 299999999 ORDER BY bm25(verse_fts) LIMIT 5").fetchall()
    print("probe 'vett* kenyer*' (rk2011):", [r[0] for r in probe])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
