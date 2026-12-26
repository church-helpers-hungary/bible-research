#!/usr/bin/env python3
"""Put back the hyphens the RK2011 source lost in compound names (2026-11-18).

The TheWord module evaluation/experiments/data/raw/Hkarolirev2011-TW.ont writes 51 compound names in 54 places
without their hyphen: "PaddanArámban" (Gen 31:18), "KirjatJeárim", "TiglatPileszer", while the same
verses elsewhere in RK2011 and in RÚF have "Paddan-Arám". A capital letter inside a Hungarian word
is always such a lost hyphen (checked: all 54 places are compound names; the other five Hungarian
translations have none), so a hyphen is put back between a lower-case and an upper-case letter.

Fixes RK2011 (ord 2) in `verses.text`, `verses.text_plain` and the surfaces of `verse_alignments.words`:
    python3 pipeline/v2db/fix_rk2011_hyphens.py --db pipeline/v2db/out/bible_v2_plan.sqlite          (translation_id rows)
    python3 pipeline/v2db/fix_rk2011_hyphens.py --db pipeline/v2db/out/bible_v2_d1_mirror.sqlite     (id rows, D1 shape)
    ... --sql remote_load/m18_rk2011_hyphens.sql   UPDATE statements for the online D1 (D1 shape only)
Idempotent. Rerun after rebuilding a database from bible_v2_int_compact.sqlite (kept as the source,
not modified). Afterwards rebuild hu_forms (build_hu_forms.py). Not fixed: the contentless verse_fts
rows of these 54 verses (keyword search still finds "paddanaramban", not "paddan" + "aramban") and
their Qdrant vectors (one word in a verse; negligible).
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path

LOST = re.compile(r"(?<=[a-záéíóöőúüű])(?=[A-ZÁÉÍÓÖŐÚÜŰ])")
LOST_PLAIN = re.compile(r"(?<=[a-z])(?=[A-Z])")


def fix(s, plain=False):
    return (LOST_PLAIN if plain else LOST).sub("-", s) if s else s


def q(v):
    return "NULL" if v is None else "'" + str(v).replace("'", "''") + "'"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--sql", help="also write UPDATE statements for the online D1")
    a = ap.parse_args()
    if Path(a.db).name == "bible_v2_int_compact.sqlite":
        raise SystemExit("refusing to modify the source database")
    con = sqlite3.connect(a.db)
    cols = {r[1] for r in con.execute("PRAGMA table_info(verses)")}
    d1 = "translation_id" not in cols
    where = "id BETWEEN 200000000 AND 299999999" if d1 else "translation_id = 'rk2011'"
    key = "id" if d1 else "osis_id"
    stmts = []
    n_v = n_a = 0
    for k, text, plain in con.execute(f"SELECT {key}, text, text_plain FROM verses WHERE {where}").fetchall():
        t2, p2 = fix(text), fix(plain, True)
        if (t2, p2) != (text, plain):
            con.execute(f"UPDATE verses SET text = ?, text_plain = ? WHERE {key} = ? AND {where}", (t2, p2, k))
            stmts.append(f"UPDATE verses SET text = {q(t2)}, text_plain = {q(p2)} WHERE id = {k};")
            n_v += 1
    acols = {r[1] for r in con.execute("PRAGMA table_info(verse_alignments)")}
    if acols:
        akey = "id" if "id" in acols else "osis_id"
        awhere = "id BETWEEN 200000000 AND 299999999" if "id" in acols else "translation_id = 'rk2011'"
        for k, words in con.execute(f"SELECT {akey}, words FROM verse_alignments WHERE {awhere} AND words GLOB '*[a-z][A-Z]*'").fetchall():
            ws = json.loads(words)
            changed = False
            for w in ws:
                if w and isinstance(w[0], str) and LOST.search(w[0]):
                    w[0] = fix(w[0])
                    changed = True
            if changed:
                new = json.dumps(ws, ensure_ascii=False, separators=(",", ":"))
                con.execute(f"UPDATE verse_alignments SET words = ? WHERE {akey} = ? AND {awhere}", (new, k))
                stmts.append(f"UPDATE verse_alignments SET words = {q(new)} WHERE id = {k};")
                n_a += 1
    con.commit()
    print(f"{a.db}: {n_v} verses, {n_a} alignment rows fixed")
    if a.sql:
        if not d1:
            raise SystemExit("--sql needs the D1-shaped database")
        Path(a.sql).parent.mkdir(parents=True, exist_ok=True)
        Path(a.sql).write_text("\n".join(stmts) + "\n")
        print(f"{len(stmts)} statements -> {a.sql}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
