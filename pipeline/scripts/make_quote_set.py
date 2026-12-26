#!/usr/bin/env python3
"""A verbatim-quote question set for pipeline/scripts/run_benchmark.py --questions: short fragments of random
verses, as people type a half-remembered line ("vette a kenyeret"). 3-5 consecutive words from the
middle of a verse (rk2011 for hu, bsb for en). Expected = every verse of that translation containing
the fragment (FTS5 phrase match on the D1 mirror); primary = the source verse. Fixed seed.

    python3 pipeline/scripts/make_quote_set.py [--n 60] [--out evaluation/experiments/results/quote_set.json]
"""
import argparse
import json
import random
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
B = ROOT / "v2db/out/bible_v2_d1_mirror.sqlite"


def osis(con, vid):
    rem = vid % 10**8
    book = con.execute("SELECT osis FROM books WHERE ord = ?", (rem // 10**6,)).fetchone()[0]
    return f"{book}.{rem % 10**6 // 1000}.{rem % 1000}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--out", default=str(ROOT.parent / "evaluation/experiments/results/quote_set.json"))
    args = ap.parse_args()
    con = sqlite3.connect(B)
    rnd = random.Random(20261117)
    out = []
    for lang, o in (("hu", 2), ("en", 4)):
        ids = [r[0] for r in con.execute("SELECT id FROM verses WHERE id BETWEEN ? AND ?", (o * 10**8, o * 10**8 + 10**8 - 1))]
        while sum(1 for x in out if x["lang"] == lang) < args.n // 2:
            vid = rnd.choice(ids)
            text = con.execute("SELECT text FROM verses WHERE id = ?", (vid,)).fetchone()[0]
            words = re.findall(r"\w+", text)
            if len(words) < 8:
                continue
            k = rnd.randint(3, 5)
            i = rnd.randint(1, len(words) - k - 1)
            frag = " ".join(words[i:i + k])
            hits = [r[0] for r in con.execute(
                "SELECT rowid FROM verse_fts WHERE verse_fts MATCH ? AND rowid BETWEEN ? AND ?",
                ('"' + frag.replace('"', "") + '"', o * 10**8, o * 10**8 + 10**8 - 1))]
            if vid not in hits or len(hits) > 10:   # too common a phrase says nothing
                continue
            out.append({"id": len(out) + 1, "lang": lang, "question": frag,
                        "expected": ";".join(osis(con, h) for h in hits), "primary": osis(con, vid)})
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(len(out), "quotes ->", args.out)
    for x in out[:6] + out[-4:]:
        print(" ", x["lang"], repr(x["question"]), "->", x["primary"])


if __name__ == "__main__":
    main()
