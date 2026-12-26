#!/usr/bin/env python3
"""Graph-side tables for the Rust v2 Worker (M14), precomputed with local_api's own functions.
The graph structure itself stays in Neo4j; these are the parts local_api reads from local files:

    entity_desc(id TEXT, part INTEGER, chunk TEXT, PRIMARY KEY (id, part))
        JSON of descriptions_for("entity", id) after add_hungarian, split into chunks of at most
        CHUNK characters (D1 statements are limited to 100 KB); the Worker concatenates by part.
    hu_en(en TEXT PRIMARY KEY, hu TEXT)
        hu_text(en) for every English text add_hungarian may look up in a graph answer: entity
        brief / summary and event titles (name_en of kind "event" or id "event:...") ; `en` stripped.
    name_forms(ord INTEGER, form TEXT, names TEXT, other INTEGER, PRIMARY KEY (ord, form))
        local_api.name_forms(trans) per translation ord, for the forms used as a name at least once:
        names = JSON [[entity, n], ...] in Counter order, other = how often the form is not a name.

Needs Neo4j (pipeline/graph/.env), pipeline/graph/out/graph.sqlite and pipeline/graph/out/translations.sqlite; rerun when the
graph or the translations change (and bump DATA_VERSION).

    python3 pipeline/v2db/build_graph_d1.py [--db pipeline/v2db/out/bible_v2_d1_mirror.sqlite]
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
CHUNK = 40_000
LAUNCH = ["karoli1908", "rk2011", "kjv", "bsb", "sblgnt", "wlc", "uf", "ruf", "knb", "efo"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "v2db" / "out" / "bible_v2_d1_mirror.sqlite"))
    args = ap.parse_args()
    if Path(args.db).name == "bible_v2_int_compact.sqlite":
        raise SystemExit("refusing to modify the source database")

    import local_api as L  # noqa: E402

    ents = L.graph_query("MATCH (e:Entity) RETURN e.id AS id, e.kind AS kind, e.name_en AS name_en, "
                         "e.brief AS brief, e.summary AS summary ORDER BY e.id")
    desc_rows, hu = [], {}
    for e in ents:
        desc = L.descriptions_for("entity", e["id"])
        if desc:
            L.add_hungarian(desc)
            js = json.dumps(desc, ensure_ascii=False, separators=(",", ":"))
            for i in range(0, len(js), CHUNK):
                desc_rows.append((e["id"], i // CHUNK, js[i:i + CHUNK]))
        texts = [e.get("brief"), e.get("summary")]
        if e.get("kind") == "event" or str(e["id"]).startswith("event:"):
            texts.append(e.get("name_en"))
        for t in texts:
            if isinstance(t, str) and t.strip() and t.strip() not in hu:
                h = L.hu_text(t)
                if h:
                    hu[t.strip()] = h

    form_rows = []
    for t in LAUNCH:
        nf = L.name_forms(t)
        names, other = nf["names"], nf["other"]
        for form in sorted(names):          # forms never used as a name are never a match
            form_rows.append((L.TRANS_ORDS[t], form,
                              json.dumps([[k, n] for k, n in names[form].items()], ensure_ascii=False, separators=(",", ":")),
                              other.get(form, 0)))

    con = sqlite3.connect(args.db)
    for ddl in ["DROP TABLE IF EXISTS entity_desc", "DROP TABLE IF EXISTS hu_en", "DROP TABLE IF EXISTS name_forms",
                "CREATE TABLE entity_desc (id TEXT NOT NULL, part INTEGER NOT NULL, chunk TEXT NOT NULL, PRIMARY KEY (id, part))",
                "CREATE TABLE hu_en (en TEXT PRIMARY KEY, hu TEXT NOT NULL)",
                "CREATE TABLE name_forms (ord INTEGER NOT NULL, form TEXT NOT NULL, names TEXT NOT NULL, other INTEGER NOT NULL, PRIMARY KEY (ord, form))"]:
        con.execute(ddl)
    con.executemany("INSERT INTO entity_desc VALUES (?, ?, ?)", desc_rows)
    con.executemany("INSERT INTO hu_en VALUES (?, ?)", sorted(hu.items()))
    con.executemany("INSERT INTO name_forms VALUES (?, ?, ?, ?)", form_rows)
    con.commit()
    print(f"entity_desc: {len(desc_rows):,} rows ({len({r[0] for r in desc_rows}):,} entities), "
          f"hu_en: {len(hu):,}, name_forms: {len(form_rows):,} -> {args.db}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
