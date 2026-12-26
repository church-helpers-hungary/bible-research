#!/usr/bin/env python3
"""Option B columns for /v2/words/{strong}/occurrences (plan PLAN_v2_port.md §3.5, CPU gate 1).

Adds to the target database (default: the D1-shaped mirror; never the source sqlite):

    verse_terms.norm        REAL  Python's `sum(w * w for w in json.loads(terms).values()) ** 0.5`
                                  (0.0 for an empty / missing terms object)
    strong_index.verse_ids  TEXT  JSON int array of the distinct verse ids of `hits`, first-seen order

    python3 pipeline/v2db/build_option_b.py [--db pipeline/v2db/out/bible_v2_d1_mirror.sqlite]

Rows changed: every verse_terms row (31,056) and every strong_index row (13,910). For the remote
D1 the same values must be loaded (owner decision: ~45k row writes); this script does not do that.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "v2db" / "out" / "bible_v2_d1_mirror.sqlite"))
    args = ap.parse_args()
    db = Path(args.db).resolve()
    if db.name in ("bible_v2_int_compact.sqlite", "bible_v2_int.sqlite", "bible_v2_d1.sqlite"):
        raise SystemExit(f"refusing to modify a source database: {db}")
    con = sqlite3.connect(db)
    ords = {osis: o for osis, o in con.execute("SELECT osis, ord FROM books")}

    cols = {r[1] for r in con.execute("PRAGMA table_info(verse_terms)")}
    if "norm" not in cols:
        con.execute("ALTER TABLE verse_terms ADD COLUMN norm REAL")
    cols = {r[1] for r in con.execute("PRAGMA table_info(strong_index)")}
    if "verse_ids" not in cols:
        con.execute("ALTER TABLE strong_index ADD COLUMN verse_ids TEXT")

    norms = []
    for vid, terms in con.execute("SELECT id, terms FROM verse_terms").fetchall():
        t = json.loads(terms) if terms else {}
        norms.append((sum(w * w for w in t.values()) ** 0.5, vid))
    con.executemany("UPDATE verse_terms SET norm = ? WHERE id = ?", norms)

    ids = []
    for sid, hits in con.execute("SELECT id, hits FROM strong_index").fetchall():
        seen: dict[int, None] = {}
        for h in json.loads(hits) if hits else []:
            b, c, v = h.partition(":")[0].split(".")
            seen.setdefault(ords[b] * 1_000_000 + int(c) * 1_000 + int(v), None)
        ids.append((json.dumps(list(seen), separators=(",", ":")) if seen else None, sid))
    con.executemany("UPDATE strong_index SET verse_ids = ? WHERE id = ?", ids)
    con.commit()
    print(f"{db.name}: verse_terms.norm {len(norms)} rows, strong_index.verse_ids {len(ids)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
