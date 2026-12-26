#!/usr/bin/env python3
"""Word forms of the Hungarian Bibles (2026-11-18): hu_forms(form TEXT PRIMARY KEY, word TEXT, sure INTEGER).

    form  a Hungarian word folded (lower case, accents dropped): "testverei"
    word  the spelling the Hungarian Bibles use for it most: "testvérei"
    sure  1 when that spelling differs from the form and holds at least SHARE of the uses, so a
          form that is also a word without accents ("a", "kerek") is left alone

Counted over the six Hungarian translations (ords 1, 2, 7, 8, 9, 10). The Worker restores the
accents of a query's words from the sure rows before embedding ("Jezus testverei" -> "Jézus
testvérei"; bge-m3 reads Hungarian without accents badly), and takes no word of the texts for a
mistyped name ("Szeresd" is no typo of "Szered").

    python3 pipeline/v2db/build_hu_forms.py [--db pipeline/v2db/out/bible_v2_d1_mirror.sqlite]
Rerun when the Hungarian texts change. Table from migration 0009 (Rust API).
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HU_ORDS = (1, 2, 7, 8, 9, 10)
SHARE = 0.6
WORD = re.compile(r"[^\W\d_]+")


def fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "v2db" / "out" / "bible_v2_d1_mirror.sqlite"))
    args = ap.parse_args()
    if Path(args.db).name == "bible_v2_int_compact.sqlite":
        raise SystemExit("refusing to modify the source database")
    con = sqlite3.connect(args.db)
    by_form: dict[str, Counter] = defaultdict(Counter)
    for o in HU_ORDS:
        for (text,) in con.execute("SELECT text FROM verses WHERE id / 100000000 = ?", (o,)):
            for w in WORD.findall(re.sub(r"<[^>]+>", " ", text or "")):
                w = unicodedata.normalize("NFC", w.lower())
                by_form[fold(w)][w] += 1
    rows = []
    for form, c in by_form.items():
        word, n = c.most_common(1)[0]
        rows.append((form, word, int(word != form and n >= SHARE * sum(c.values()))))
    rows.sort()
    con.execute("DROP TABLE IF EXISTS hu_forms")
    con.execute("CREATE TABLE hu_forms (form TEXT PRIMARY KEY, word TEXT NOT NULL, sure INTEGER NOT NULL)")
    con.executemany("INSERT INTO hu_forms VALUES (?, ?, ?)", rows)
    con.commit()
    print(f"hu_forms: {len(rows):,} folded forms, {sum(r[2] for r in rows):,} with sure accents -> {args.db}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
