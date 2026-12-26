#!/usr/bin/env python3
"""Make a D1-shaped copy of the v2 database for parity testing (plan PLAN_v2_port.md §6, M1).

The remote D1 `bible_v2` holds only the first N rows of some tables (d1_load.py loads each table with
`SELECT * FROM t LIMIT .. OFFSET ..`, i.e. in rowid / primary-key order, and records N per table in
pipeline/scripts/.d1_load_state.json). This script copies the source sqlite and, for every table in that state
file, deletes every row after the first N in the same order. Tables not in the state file are kept.

    python3 pipeline/v2db/make_d1_mirror.py [--src pipeline/v2db/out/bible_v2_int_compact.sqlite]
                                   [--out pipeline/v2db/out/bible_v2_d1_mirror.sqlite]

The source file is never modified. Prints per-table and per-translation-ord counts.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "scripts" / ".d1_load_state.json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(ROOT / "v2db" / "out" / "bible_v2_int_compact.sqlite"))
    ap.add_argument("--out", default=str(ROOT / "v2db" / "out" / "bible_v2_d1_mirror.sqlite"))
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--full", action="store_true",
                    help="keep every row (remote D1 is complete since M12, 2026-11-17); no truncation")
    args = ap.parse_args()

    src, out = Path(args.src).resolve(), Path(args.out).resolve()
    if src == out:
        raise SystemExit("--out must differ from --src")
    loaded = {} if args.full else json.loads(Path(args.state).read_text())["loaded_tables"]

    # Read-only copy through the backup API (consistent even if the source is open elsewhere).
    if out.exists():
        out.unlink()
    with sqlite3.connect(f"file:{src}?mode=ro", uri=True) as s, sqlite3.connect(out) as d:
        s.backup(d)
    con = sqlite3.connect(out)
    for tbl, n in loaded.items():
        total = con.execute(f"SELECT count(*) FROM {tbl}").fetchone()[0]
        if total > n:
            # Same order as d1_load.py's `SELECT * ... LIMIT OFFSET` (no ORDER BY): rowid tables by
            # rowid, WITHOUT ROWID tables by primary key. `rowid` is not available on the latter.
            without_rowid = "WITHOUT ROWID" in con.execute(
                "SELECT sql FROM sqlite_master WHERE name = ?", (tbl,)).fetchone()[0].upper()
            if without_rowid:
                raise SystemExit(f"{tbl}: partial WITHOUT ROWID table not supported ({n} of {total})")
            con.execute(f"DELETE FROM {tbl} WHERE rowid NOT IN (SELECT rowid FROM {tbl} LIMIT {n})")
        kept = con.execute(f"SELECT count(*) FROM {tbl}").fetchone()[0]
        flag = "" if kept == n else f"  !! state says {n}"
        print(f"{tbl:18} {total:>8} -> {kept:>8}{flag}")
    con.commit()
    for tbl in ("verses", "verse_alignments"):
        rows = con.execute(f"SELECT id / 100000000, count(*) FROM {tbl} GROUP BY 1").fetchall()
        print(f"{tbl} per ord: " + ", ".join(f"{o}:{c}" for o, c in rows))
    con.execute("VACUUM")
    con.close()
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
