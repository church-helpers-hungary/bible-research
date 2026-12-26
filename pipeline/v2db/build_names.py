#!/usr/bin/env python3
"""`verse_names` for the Rust v2 Worker (M13): the person / place names in every verse, as
local_api.mark_names uses them, so the Worker can add `entity` to words without the graph.

Calls local_api.name_entities() and entity_info() unchanged (they read Neo4j; pipeline/graph/.env and a
running Neo4j are needed) and writes into the target database (default: the D1 mirror):

    verse_names(id INTEGER PRIMARY KEY, names TEXT)
      id     verse id (book_ord * 10^6 + chapter * 10^3 + verse) of the osis in the graph
      names  JSON {strong: [entity_id, prefix]}; prefix = fold(name_hu) without spaces, first 4
             characters (what is_name_word compares), null when the entity has no name_hu

    python3 pipeline/v2db/build_names.py [--db pipeline/v2db/out/bible_v2_d1_mirror.sqlite]

Also writes tests/fixtures/v2/name_words.json in the Rust repo with --fixture: Python's
is_name_word on a sample of real (surface, confidence, translation, entity) cases.
"""
from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "v2db" / "out" / "bible_v2_d1_mirror.sqlite"))
    ap.add_argument("--fixture", help="path for the is_name_word golden fixture (JSON)")
    args = ap.parse_args()
    if Path(args.db).name == "bible_v2_int_compact.sqlite":
        raise SystemExit("refusing to modify the source database")

    import local_api as L  # noqa: E402

    table = L.name_entities()
    if not table:
        raise SystemExit("no names: is Neo4j running (pipeline/graph/.env)?")
    info = L.entity_info()
    per_verse: dict[int, dict[str, list]] = {}
    skipped = 0
    for (osis, strong), ent in table.items():
        parts = osis.split(".")
        b = L.BOOKS_BY_OSIS.get(parts[0]) if len(parts) == 3 else None
        if not b or f"{parts[0]}.{int(parts[1])}.{int(parts[2])}" != osis:
            skipped += 1
            continue
        vid = b["ord"] * 1_000_000 + int(parts[1]) * 1_000 + int(parts[2])
        name = (info.get(ent) or {}).get("name_hu")
        prefix = L.fold(name).replace(" ", "")[:4] if name else None
        per_verse.setdefault(vid, {})[strong] = [ent, prefix]

    con = sqlite3.connect(args.db)
    con.execute("DROP TABLE IF EXISTS verse_names")
    con.execute("CREATE TABLE verse_names (id INTEGER PRIMARY KEY, names TEXT)")
    con.executemany("INSERT INTO verse_names VALUES (?, ?)",
                    [(v, json.dumps(n, ensure_ascii=False, separators=(",", ":"))) for v, n in sorted(per_verse.items())])
    con.commit()
    print(f"verse_names: {len(per_verse):,} verses, {len(table):,} (verse, strong) names "
          f"({skipped} skipped: non-canonical osis) -> {args.db}")

    if args.fixture:
        # real cases: every aligned word that has a name entry, sampled per translation
        rnd = random.Random(13)
        rows = []
        src = sqlite3.connect(f"file:{L.DB_PATH}?mode=ro", uri=True)
        for tid, ordn in L.TRANS_ORDS.items():
            lo = ordn * 100_000_000
            cases = []
            for vid, js in src.execute("SELECT id, words FROM verse_alignments WHERE id BETWEEN ? AND ?", (lo, lo + 99_999_999)):
                names = per_verse.get(vid % 100_000_000)
                if not names:
                    continue
                for w in json.loads(js):
                    if len(w) > 1 and w[1] in names:
                        cases.append((w[0], w[4] if len(w) > 4 else None, names[w[1]][0], names[w[1]][1]))
            for surface, conf, ent, prefix in rnd.sample(cases, min(1500, len(cases))):
                rows.append([surface, conf, tid, prefix, L.is_name_word(surface or "", conf, tid, ent)])
        david = next(i for i, e in info.items() if e.get("name_hu") == "Dávid")
        d_prefix = L.fold("Dávid").replace(" ", "")[:4]
        for surface in ["", "„Dávid", "Dávidnak", "dávid", "Ábrahám", "ábrahám", "The", "Lord", "1Dávid", "—Jézus",
                        "Éva", "ǅemal", "Σίμων", "of", "Of", "David", "david", "   ", "..."]:
            for tid in ("rk2011", "bsb", "kjv", "sblgnt"):
                for conf in (None, 0.5, 0.8, 0.9):
                    rows.append([surface, conf, tid, d_prefix, L.is_name_word(surface, conf, tid, david)])
        Path(args.fixture).write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")))
        print(f"fixture: {len(rows)} is_name_word cases -> {args.fixture}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
