#!/usr/bin/env python3
"""Resumable Cloudflare D1 Data Loader for Bible API v2.

Streams data from the locally verified database (`pipeline/v2db/out/bible_v2_int_compact.sqlite`)
into Cloudflare D1 in daily batches.

Safety & Limits:
  - Caps writes at 92,000 per run to stay strictly below D1 Free's 100,000/day limit.
  - Tracks state in `pipeline/scripts/.d1_load_state.json` (resumes automatically).
  - Uses batch SQL files executed via `wrangler d1 execute --file`.

Usage:
  # Check status & plan:
  python pipeline/scripts/d1_load.py --status

  # Test locally against workerd:
  python pipeline/scripts/d1_load.py --local

  # Execute live batch against remote D1 (bible_v2):
  python pipeline/scripts/d1_load.py --remote
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL_DB = ROOT / "v2db" / "out" / "bible_v2_int_compact.sqlite"
STATE_FILE = Path(__file__).parent / ".d1_load_state.json"
MAX_WRITES_PER_DAY = 92_000
BATCH_SIZE = 400  # max rows per wrangler d1 execute file run


def get_statement_row_limit(table_name: str) -> int:
    """Returns safe row limit per INSERT statement to stay well below D1's 100KB limit."""
    if table_name in ("verse_tokens", "verse_alignments", "strong_index", "verse_terms"):
        return 15
    return 50


def get_table_sequence():
    """Returns list of (table_name, write_multiplier) in priority loading order."""
    return [
        # Phase 1: Core metadata & search texts
        ("translations", 1),
        ("books", 1),
        ("headings", 1),
        ("verse_map", 1),
        ("eval_questions", 1),
        ("verses", 1),       # ~155,472 rows (loads over 2 days)
        # Phase 2: Lexicon, original tokens, concordance, TF-IDF
        ("verse_tokens", 1), # 31,056 rows
        ("strong_index", 1), # 13,910 rows
        ("lexicon", 3),      # 19,570 rows + 2 secondary indexes = ~58,710 writes
        ("verse_terms", 1),  # 31,056 rows
        # Phase 3: Word alignments
        ("verse_alignments", 1), # 124,416 rows
    ]


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"loaded_tables": {}, "current_table": None, "last_row_offset": 0, "history": []}


def save_state(state: dict):
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def format_val(val) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, (int, float)):
        return str(val)
    # Escape single quotes for SQL
    s = str(val).replace("'", "''")
    return f"'{s}'"


MAX_STMT_BYTES = 80_000   # D1 rejects a statement over 100,000 bytes; stay clear of it


def build_statements(tbl: str, cols: list[str], rows: list[tuple], stmt_limit: int) -> list[str]:
    """INSERT statements for `rows`, each under MAX_STMT_BYTES.
    Rows are packed by size, not only by count. A single row that is too big on its own (strong_index
    hits for G3588, H853, G2532: 130-290 KB) is inserted with its largest text column cut short and
    completed with `UPDATE ... SET col = col || '...'` statements, so the stored value is identical."""
    col_str = ",".join(cols)
    head = f"INSERT OR REPLACE INTO {tbl} ({col_str}) VALUES\n"
    out, cur, cur_bytes = [], [], 0

    def flush():
        nonlocal cur, cur_bytes
        if cur:
            out.append(head + ",\n".join(cur) + ";")
            cur, cur_bytes = [], 0

    for r in rows:
        val = f"({','.join(format_val(v) for v in r)})"
        size = len(val.encode("utf-8"))
        if size > MAX_STMT_BYTES:
            flush()
            big = max((i for i, v in enumerate(r) if isinstance(v, str)), key=lambda i: len(r[i]))
            text = r[big]
            # cut on characters; hits/terms are ASCII JSON, and the byte check below guards the rest
            step = MAX_STMT_BYTES // 2
            parts = [text[i:i + step] for i in range(0, len(text), step)]
            first = list(r)
            first[big] = parts[0]
            out.append(head + f"({','.join(format_val(v) for v in first)});")
            for part in parts[1:]:
                out.append(f"UPDATE {tbl} SET {cols[big]} = {cols[big]} || {format_val(part)} "
                           f"WHERE {cols[0]} = {format_val(r[0])};")
            continue
        if cur and (len(cur) >= stmt_limit or cur_bytes + size > MAX_STMT_BYTES):
            flush()
        cur.append(val)
        cur_bytes += size
    flush()
    too_big = [len(st.encode("utf-8")) for st in out if len(st.encode("utf-8")) > 95_000]
    if too_big:
        raise RuntimeError(f"statement still over the D1 limit: {too_big}")
    return out


def execute_sql_file(sql_path: Path, db_name: str, mode: str, attempts: int = 4):
    """Runs one batch file. Cloudflare's API occasionally answers a valid request with a transient
    error (seen 2026-11-12: "Authentication error [code: 10000]" on a batch that passed on retry), so
    a failed batch is retried with a pause. Every statement is INSERT OR REPLACE, or an append that
    follows its own INSERT in the same file, so re-running a batch gives the same rows."""
    cmd = ["npx", "wrangler", "d1", "execute", db_name, f"--{mode}", "--file", str(sql_path), "-y"]
    for attempt in range(1, attempts + 1):
        res = subprocess.run(cmd, cwd=os.environ.get("BIBLE_API_DIR", str(Path(__file__).resolve().parents[3] / "bible-api")), capture_output=True, text=True)
        if res.returncode == 0:
            return
        err = [l for l in (res.stderr + res.stdout).splitlines() if "ERROR" in l or "code:" in l]
        print(f"\nBatch failed (attempt {attempt}/{attempts}): {' | '.join(err)[:400]}", file=sys.stderr, flush=True)
        if attempt < attempts:
            time.sleep(15 * attempt)
    print(f"Error executing batch in D1:\n{res.stderr[-3000:]}\n{res.stdout[-3000:]}", file=sys.stderr, flush=True)
    raise RuntimeError("D1 execution failed")


def main():
    parser = argparse.ArgumentParser(description="Resumable D1 Data Loader")
    parser.add_argument("--db", type=str, default="cfa906b8-7369-4295-869e-54d66a343224", help="D1 database name or UUID")
    parser.add_argument("--local", action="store_true", help="Run against local D1")
    parser.add_argument("--remote", action="store_true", help="Run against remote production D1")
    parser.add_argument("--status", action="store_true", help="Print load status and exit")
    parser.add_argument("--limit-writes", type=int, default=MAX_WRITES_PER_DAY, help="Max writes for this run")
    args = parser.parse_args()

    if not LOCAL_DB.exists():
        print(f"Error: Local source database not found at {LOCAL_DB}", file=sys.stderr)
        print("Run `evaluation/experiments/.venv/bin/python pipeline/v2db/build_local_db.py` first.", file=sys.stderr)
        sys.exit(1)

    con = sqlite3.connect(LOCAL_DB)
    state = load_state()
    table_plan = get_table_sequence()

    if args.status:
        print("=== D1 Data Loading Status ===")
        total_rows_db = 0
        total_rows_loaded = 0
        for tbl, mult in table_plan:
            count = con.execute(f"SELECT count(*) FROM {tbl}").fetchone()[0]
            loaded = state["loaded_tables"].get(tbl, 0)
            status = "DONE" if loaded >= count else (f"IN PROGRESS ({loaded:,}/{count:,})" if loaded > 0 else "PENDING")
            print(f"  {tbl:18s}: {status:<25s} (total rows: {count:,})")
            total_rows_db += count
            total_rows_loaded += min(loaded, count)
        print(f"\nOverall Progress: {total_rows_loaded:,} / {total_rows_db:,} rows "
              f"({total_rows_loaded / total_rows_db * 100:.1f}%)")
        sys.exit(0)

    if not (args.local or args.remote):
        print("Specify either --local or --remote (or --status). Run with --help for details.")
        sys.exit(1)

    mode = "remote" if args.remote else "local"
    print(f"Starting D1 load run (mode: {mode}, db: {args.db}, max writes: {args.limit_writes:,})...")

    writes_this_run = 0
    t0 = time.time()

    for tbl, mult in table_plan:
        total_in_tbl = con.execute(f"SELECT count(*) FROM {tbl}").fetchone()[0]
        offset = state["loaded_tables"].get(tbl, 0)

        if offset >= total_in_tbl:
            continue

        print(f"\nLoading table '{tbl}' (remaining: {total_in_tbl - offset:,} rows, multiplier: {mult}x)...")
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({tbl})").fetchall()]
        col_str = ",".join(cols)

        stmt_limit = get_statement_row_limit(tbl)
        batch_limit = 100 if tbl in ("verse_tokens", "verse_alignments", "strong_index", "verse_terms") else BATCH_SIZE

        while offset < total_in_tbl:
            rows_needed = min(batch_limit, total_in_tbl - offset)
            cost = rows_needed * mult
            if writes_this_run + cost > args.limit_writes:
                print(f"\nReached write quota limit for this run ({writes_this_run:,} writes used).")
                print("Stopping run cleanly. Re-run tomorrow to continue.")
                save_state(state)
                con.close()
                return

            rows = con.execute(f"SELECT * FROM {tbl} LIMIT {rows_needed} OFFSET {offset}").fetchall()
            
            statements = build_statements(tbl, cols, rows, stmt_limit)

            sql = "\n".join(statements) + "\n"

            with tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False) as tf:
                tf.write(sql)
                tf_path = Path(tf.name)

            try:
                execute_sql_file(tf_path, args.db, mode)
            finally:
                tf_path.unlink(missing_ok=True)

            offset += len(rows)
            writes_this_run += cost
            state["loaded_tables"][tbl] = offset
            save_state(state)
            print(f"  [{tbl}] loaded {offset:,}/{total_in_tbl:,} rows (total run writes: {writes_this_run:,})", end="\r")

        print(f"  [{tbl}] Complete ({total_in_tbl:,} rows).")

    save_state(state)
    con.close()
    elapsed = time.time() - t0
    print(f"\nAll eligible tables finished for this run in {elapsed:.1f}s. Total writes used: {writes_this_run:,}.")


if __name__ == "__main__":
    main()
