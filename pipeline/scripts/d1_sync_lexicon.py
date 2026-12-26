#!/usr/bin/env python3
"""Bring the cloud lexicon (D1) in line with the local one, writing only what differs.

The daily loader (d1_load.py) uploads each table once. The lexicon was uploaded on 2026-11-12 and
changed locally afterwards (Hungarian headwords, corrected English meanings, cleaned definitions).
This script reads the cloud rows, compares them column by column with
pipeline/v2db/out/bible_v2_int_compact.sqlite, and sends an UPDATE for every row that differs - one row
write each (three if an indexed column changed), instead of re-uploading all 19,570 rows.

  python3 pipeline/scripts/d1_sync_lexicon.py            # compare only, change nothing
  python3 pipeline/scripts/d1_sync_lexicon.py --apply    # send the updates, then compare again

Safe to re-run: a second run finds nothing to do.
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from d1_load import LOCAL_DB, execute_sql_file, format_val   # same quoting and retry logic as the loader

DB = "cfa906b8-7369-4295-869e-54d66a343224"
WRANGLER_DIR = os.environ.get("BIBLE_API_DIR", str(Path(__file__).resolve().parents[3] / "bible-api"))
PAGE = 500
BATCH = 200            # UPDATE statements per file


def remote_rows(cols: list[str]) -> dict[int, tuple]:
    out: dict[int, tuple] = {}
    last = -1
    while True:
        sql = f"SELECT {','.join(cols)} FROM lexicon WHERE id > {last} ORDER BY id LIMIT {PAGE}"
        res = subprocess.run(["npx", "wrangler", "d1", "execute", DB, "--remote", "--json", "--command", sql],
                             cwd=WRANGLER_DIR, capture_output=True, text=True)
        if res.returncode != 0:
            sys.exit(f"Reading the cloud lexicon failed:\n{res.stderr[-1500:]}\n{res.stdout[-1500:]}")
        rows = json.loads(res.stdout[res.stdout.index("["):])[0]["results"]
        if not rows:
            return out
        for r in rows:
            out[r["id"]] = tuple(r[c] for c in cols)
        last = rows[-1]["id"]
        print(f"  read {len(out):,} cloud rows", end="\r", flush=True)


def diff(cols: list[str]):
    con = sqlite3.connect(LOCAL_DB)
    local = {r[0]: r for r in con.execute(f"SELECT {','.join(cols)} FROM lexicon")}
    con.close()
    remote = remote_rows(cols)
    print()
    changes, per_col = [], Counter()
    for rid, lrow in local.items():
        rrow = remote.get(rid)
        if rrow is None:
            sys.exit(f"Row {rid} is missing in the cloud lexicon - run the loader first.")
        changed = {c: lrow[i] for i, c in enumerate(cols) if lrow[i] != rrow[i]}
        if changed:
            changes.append((rid, changed))
            per_col.update(changed.keys())
    extra = set(remote) - set(local)
    return changes, per_col, extra, len(local)


def main():
    con = sqlite3.connect(LOCAL_DB)
    cols = [r[1] for r in con.execute("PRAGMA table_info(lexicon)")]
    con.close()

    changes, per_col, extra, total = diff(cols)
    print(f"local rows {total:,} | rows that differ in the cloud: {len(changes):,} | cloud-only rows: {len(extra)}")
    for c, n in per_col.most_common():
        print(f"  {c}: {n:,}")
    if "--apply" not in sys.argv:
        print("Nothing was changed. Run with --apply to send the updates.")
        return
    if not changes:
        print("Already in line.")
        return

    statements = [f"UPDATE lexicon SET {', '.join(f'{c} = {format_val(v)}' for c, v in ch.items())} WHERE id = {rid};"
                  for rid, ch in changes]
    too_big = [len(s.encode()) for s in statements if len(s.encode()) > 95_000]
    if too_big:
        sys.exit(f"an UPDATE is over D1's statement limit: {too_big}")
    for i in range(0, len(statements), BATCH):
        with tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False, encoding="utf-8") as tf:
            tf.write("\n".join(statements[i:i + BATCH]) + "\n")
            path = Path(tf.name)
        try:
            execute_sql_file(path, DB, "remote")
        finally:
            path.unlink(missing_ok=True)
        print(f"  sent {min(i + BATCH, len(statements)):,}/{len(statements):,} updates", end="\r", flush=True)
    print()

    changes, _, _, _ = diff(cols)
    print(f"after the update, rows that still differ: {len(changes):,}")
    if changes:
        sys.exit(1)


if __name__ == "__main__":
    main()
