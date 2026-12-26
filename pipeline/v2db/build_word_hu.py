#!/usr/bin/env python3
"""`word_hu` for the Rust v2 Worker (M13): what /v2/words/{strong} now adds from the graph store and
the machine-translation store, precomputed with local_api's own functions:

    word_hu(id INTEGER PRIMARY KEY, gloss_mt TEXT, definition_hu TEXT, descriptions TEXT)
      id             Strong id (G: 1,000,000 + n, H: 2,000,000 + n)
      gloss_mt       hu_text(gloss_en): the `gloss_hu` fallback when the lexicon has no gloss_hu
      definition_hu  format_definition(hu_text(def_en) or "")
      descriptions   JSON of descriptions_for("word", strong) after add_hungarian (text_hu / title_hu),
                     as send_json returns it

Only rows with something non-empty are written. Reads pipeline/graph/out/graph.sqlite and
pipeline/graph/out/translations.sqlite through local_api; rerun when either changes (and bump DATA_VERSION).

    python3 pipeline/v2db/build_word_hu.py [--db pipeline/v2db/out/bible_v2_d1_mirror.sqlite]
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "v2db" / "out" / "bible_v2_d1_mirror.sqlite"))
    args = ap.parse_args()
    if Path(args.db).name == "bible_v2_int_compact.sqlite":
        raise SystemExit("refusing to modify the source database")

    import local_api as L  # noqa: E402

    rows, n_desc, n_def, n_gloss = [], 0, 0, 0
    for strong, gloss_en, def_en in L.con.execute("SELECT strong, gloss_en, def_en FROM lexicon ORDER BY id"):
        m = re.fullmatch(r"([GH])(\d+)", strong or "")
        if not m:
            continue
        sid = (1_000_000 if m.group(1) == "G" else 2_000_000) + int(m.group(2))
        desc = L.descriptions_for("word", strong)
        L.add_hungarian(desc)
        definition_hu = L.format_definition(L.hu_text(def_en) or "")
        gloss_mt = L.hu_text(gloss_en)
        if not (desc or definition_hu or gloss_mt):
            continue
        n_desc += bool(desc)
        n_def += bool(definition_hu)
        n_gloss += bool(gloss_mt)
        rows.append((sid, gloss_mt, definition_hu or None,
                     json.dumps(desc, ensure_ascii=False, separators=(",", ":")) if desc else None))

    con = sqlite3.connect(args.db)
    con.execute("DROP TABLE IF EXISTS word_hu")
    con.execute("CREATE TABLE word_hu (id INTEGER PRIMARY KEY, gloss_mt TEXT, definition_hu TEXT, descriptions TEXT)")
    con.executemany("INSERT INTO word_hu VALUES (?, ?, ?, ?)", rows)
    con.commit()
    print(f"word_hu: {len(rows):,} rows (descriptions {n_desc:,}, definition_hu {n_def:,}, gloss_mt {n_gloss:,}) -> {args.db}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
