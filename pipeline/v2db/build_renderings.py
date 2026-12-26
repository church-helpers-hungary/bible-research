#!/usr/bin/env python3
"""Build the `strong_renderings` table (plan PLAN_v2_port.md §3.4, M1).

Calls local_api.renderings_of() unchanged (no re-implementation) for every Strong's number that has
renderings in rk2011 or bsb, and writes

    strong_renderings(id INTEGER PRIMARY KEY, rk2011 TEXT, bsb TEXT)

with id = 1,000,000 + n (G) / 2,000,000 + n (H) and each column the JSON `[[word, count], ...]`
exactly as renderings_of() returns it (NULL when empty).

    python3 pipeline/v2db/build_renderings.py [--db pipeline/v2db/out/bible_v2_d1_mirror.sqlite]

local_api.py reads its own database (DB_PATH env var, default the compact sqlite); only rk2011 and
bsb alignments are used, which are complete in both the full and the D1-shaped file. The target
--db must not be the source database of local_api.py.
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

STRONG_RE = re.compile(r"^([GH])(\d{1,5})$")


def strong_id(s: str) -> int | None:
    m = STRONG_RE.match(s)
    if not m:
        return None
    return (1_000_000 if m.group(1) == "G" else 2_000_000) + int(m.group(2))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "v2db" / "out" / "bible_v2_d1_mirror.sqlite"))
    args = ap.parse_args()

    import local_api  # noqa: E402  (opens its own read connection at import)

    if Path(args.db).resolve() == Path(local_api.DB_PATH).resolve():
        raise SystemExit("--db must not be local_api.py's own database")
    local_api.renderings_of("G26")                       # builds local_api._RENDERINGS for rk2011 + bsb
    strongs = sorted(set(local_api._RENDERINGS["rk2011"]) | set(local_api._RENDERINGS["bsb"]))
    rows, skipped = [], []
    for s in strongs:
        sid = strong_id(s)
        if sid is None:
            skipped.append(s)
            continue
        r = local_api.renderings_of(s)
        enc = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":")) if v else None
        rows.append((sid, enc(r["rk2011"]), enc(r["bsb"])))
    ids = [r[0] for r in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate strong ids")

    con = sqlite3.connect(args.db)
    con.execute("DROP TABLE IF EXISTS strong_renderings")
    con.execute("CREATE TABLE strong_renderings (id INTEGER PRIMARY KEY, rk2011 TEXT, bsb TEXT)")
    con.executemany("INSERT INTO strong_renderings VALUES (?, ?, ?)", rows)
    con.commit()
    print(f"strong_renderings: {len(rows)} rows written to {args.db} "
          f"(rk2011 {len(local_api._RENDERINGS['rk2011'])}, bsb {len(local_api._RENDERINGS['bsb'])} keys; "
          f"skipped non-standard: {skipped[:20]}{'…' if len(skipped) > 20 else ''} ({len(skipped)}))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
