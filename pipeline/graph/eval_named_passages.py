#!/usr/bin/env python3
"""Measure the title channel on named-passage questions (vectorizer step V4).

For each question in pipeline/graph/named_passage_tests.json the live API is asked (/v2/search) and two
things are checked against the expected named passage in pipeline/graph/out/named_passages.json:
  top3  - one of the first 3 result passages lies inside the expected ranges (the plan's gate: >= 90 %)
  top1  - the first result passage does
  card  - the passage is offered by name (named_passages[0].id)
The questions were written by Claude, partly in the list's own wording - a human-written set is
still needed for a fair figure.

Usage:  python3 pipeline/graph/eval_named_passages.py [--api http://127.0.0.1:8787]
"""
import json
import sqlite3
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
API = sys.argv[sys.argv.index("--api") + 1] if "--api" in sys.argv else "http://127.0.0.1:8787"


def main():
    db = sqlite3.connect(HERE.parent / "v2db/out/bible_v2_plan.sqlite")
    ordn = {r[0]: r[1] for r in db.execute("SELECT osis, ord FROM books")}
    rows = sorted(db.execute("SELECT osis_id, book, chapter, verse FROM verses WHERE translation_id='rk2011'"),
                  key=lambda r: (ordn[r[1]], r[2], r[3]))
    pos = {r[0]: i for i, r in enumerate(rows)}
    expected = {}
    for p in json.loads((HERE / "out/named_passages.json").read_text()):
        expected[p["id"]] = {rows[i][0] for r in p["ranges"] for i in range(pos[r["start"]], pos[r["end"]] + 1)}
    tests = json.loads((HERE / "named_passage_tests.json").read_text())
    n = {"top1": 0, "top3": 0, "card": 0}
    for t in tests:
        req = urllib.request.Request(f"{API}/v2/search", data=json.dumps({"q": t["q"], "lang": t["lang"]}).encode(),
                                     headers={"Content-Type": "application/json"})
        res = json.load(urllib.request.urlopen(req, timeout=60))
        exp = expected[t["id"]]
        inside = [any(v["osis"] in exp for v in p["verses"] if v.get("is_hit") or p["view"] != "pericope")
                  or p["anchor_osis"] in exp for p in res["passages"][:3]]
        named = res.get("named_passages") or []
        ok = {"top1": bool(inside[:1] and inside[0]), "top3": any(inside), "card": bool(named and named[0]["id"] == t["id"])}
        for k in n:
            n[k] += ok[k]
        best = (res["debug"].get("title_hits") or [{}])[0]
        if not (ok["top1"] and ok["card"]):
            print(f"  {'top1' if ok['top1'] else 'top3' if ok['top3'] else 'MISS':<5} {'card' if ok['card'] else '-':<5} "
                  f"{t['q']:<40} first: {res['passages'][0]['ref']:<24} title: {best.get('label', '-')[:28]} {best.get('cos', '')}"
                  + (f"  shown: {named[0]['name']}" if named and not ok['card'] else ""))
    total = len(tests)
    print(f"\n{total} questions   first result {n['top1']} ({n['top1'] / total:.0%})   "
          f"in first 3 {n['top3']} ({n['top3'] / total:.0%})   offered by name {n['card']} ({n['card'] / total:.0%})")


if __name__ == "__main__":
    main()
