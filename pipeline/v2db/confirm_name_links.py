#!/usr/bin/env python3
"""Show the machine word links that a name confirms (2026-11-18).

The reader links a Hungarian word to its Strong's number only when the machine alignment is at least
ALIGN_MIN_CONF (0.8) sure (Rust src/v2/verse.rs). About 9,200 names in the six Hungarian translations
were aligned right but less sure (0.55-0.79), so they were plain text: "Paddan-Arámban" (Gen 31:18,
0.55), "Izmael", "Kédár" (1Chr 1:29). Here an entry [surface, strong, pos, "m", conf < 0.8] becomes
[surface, strong, pos, "mn", 0.8] when the verse names an entity with that Strong's number
(graph verse_entities) and the word begins with that entity's Hungarian name (folded; the last letter
may differ: "Évának" / Éva, "Mózesnek" / Mózes). "mn" = machine, confirmed by the name; it stays a
machine link (is_machine). The original confidence is not kept.

    python3 pipeline/v2db/confirm_name_links.py --db pipeline/v2db/out/bible_v2_plan.sqlite        (translation_id rows)
    python3 pipeline/v2db/confirm_name_links.py --db pipeline/v2db/out/bible_v2_d1_mirror.sqlite   (D1 shape, id rows)
        [--sql DIR]  UPDATE statements for the online D1, 400 a file
Idempotent. Needs pipeline/graph/out/graph.sqlite (names after fix_compound_names.py). Rerun after the
alignments or the Hungarian names change.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HU = {"karoli1908": 1, "rk2011": 2, "uf": 7, "ruf": 8, "knb": 9, "efo": 10}
MIN = 0.8


def fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn" and c.isalpha())


def norm(strong: str) -> str:
    m = re.match(r"([HG])0*(\d+)", strong or "")
    return f"{m.group(1)}{m.group(2)}" if m else ""


def q(v: str) -> str:
    return "'" + v.replace("'", "''") + "'"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--sql")
    a = ap.parse_args()
    if Path(a.db).name == "bible_v2_int_compact.sqlite":
        raise SystemExit("refusing to modify the source database")
    g = sqlite3.connect(ROOT / "graph/out/graph.sqlite")
    names = {i: fold(h) for i, h in g.execute("SELECT id, name_hu FROM entities WHERE name_hu <> ''")}
    by_verse: dict[tuple[str, str], list[str]] = {}
    for o, e, s in g.execute("SELECT osis_id, entity_id, strong FROM verse_entities WHERE strong <> ''"):
        n = names.get(e, "")
        if len(n) >= 3:
            by_verse.setdefault((o, norm(s)), []).append(n)

    def confirmed(osis: str, w: list) -> bool:
        if len(w) < 5 or not w[1] or w[3] != "m" or (w[4] if w[4] is not None else 1) >= MIN:
            return False
        f = fold(w[0])
        return any(f.startswith(n[:max(3, len(n) - 1)]) for n in by_verse.get((osis, norm(w[1])), []))

    con = sqlite3.connect(a.db)
    cols = {r[1] for r in con.execute("PRAGMA table_info(verse_alignments)")}
    d1 = "id" in cols
    if d1:
        book = {o: b for b, o in con.execute("SELECT osis, ord FROM books")}
        rows = con.execute("SELECT id, words FROM verse_alignments WHERE id / 100000000 IN (%s)" % ",".join(map(str, HU.values()))).fetchall()
        osis_of = lambda i: f"{book[i % 10**8 // 10**6]}.{i % 10**6 // 1000}.{i % 1000}"
    else:
        rows = con.execute("SELECT translation_id || '|' || osis_id, words FROM verse_alignments WHERE translation_id IN (%s)"
                           % ",".join(q(t) for t in HU)).fetchall()
        osis_of = lambda k: k.split("|", 1)[1]
    stmts, n_rows, n_words = [], 0, 0
    for k, words in rows:
        ws = json.loads(words)
        osis = osis_of(k)
        hit = 0
        for w in ws:
            if confirmed(osis, w):
                w[3], w[4] = "mn", MIN
                hit += 1
        if not hit:
            continue
        new = json.dumps(ws, ensure_ascii=False, separators=(",", ":"))
        if d1:
            con.execute("UPDATE verse_alignments SET words = ? WHERE id = ?", (new, k))
            stmts.append(f"UPDATE verse_alignments SET words = {q(new)} WHERE id = {k};")
        else:
            t, o = k.split("|", 1)
            con.execute("UPDATE verse_alignments SET words = ? WHERE translation_id = ? AND osis_id = ?", (new, t, o))
        n_rows += 1
        n_words += hit
    con.commit()
    print(f"{a.db}: {n_words:,} name links confirmed in {n_rows:,} verses")
    if a.sql:
        if not d1:
            raise SystemExit("--sql needs the D1-shaped database")
        out = Path(a.sql)
        out.mkdir(parents=True, exist_ok=True)
        for i in range(0, len(stmts), 400):
            (out / f"m19_name_links_{i // 400 + 1:02d}.sql").write_text("\n".join(stmts[i:i + 400]) + "\n")
        print(f"{len(stmts):,} statements -> {out}/m19_name_links_NN.sql")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
