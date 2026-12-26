#!/usr/bin/env python3
"""Run the 198 benchmark questions through the live API and print the metrics.

Same definitions as evaluation/cross-check/src/eval_r0_reviewed.py score() (the eval page used to compute these
in the browser; that runner was removed). Each question is searched in its own language; the
top-10 verse hits of /v2/search are scored against the reviewed expected verses.

Usage:  python3 pipeline/scripts/run_benchmark.py [--api http://127.0.0.1:8787] [--out evaluation/experiments/results/benchmark_live.json]
            [--fusion '{"keyword_weight": 0.5, "phrase_weight": 2}'] [--questions evaluation/experiments/results/quote_set.json] [--workers 4]

--questions: another question set, JSON [{id, lang, question, expected, primary}] (verses ";"-joined),
e.g. the verbatim-quote set of pipeline/scripts/make_quote_set.py.
"""
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
import sqlite3
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8787")
    ap.add_argument("--out", default=str(ROOT.parent / "evaluation" / "experiments" / "results" / "benchmark_live.json"))
    ap.add_argument("--fusion", default=None, help="JSON object sent as the request's fusion")
    ap.add_argument("--questions", default=None)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    fusion = json.loads(args.fusion) if args.fusion else None
    if args.questions:
        rows = [(x["id"], x["lang"], x["question"], x["expected"], x.get("primary") or x["expected"], None)
                for x in json.loads(Path(args.questions).read_text())]
    else:
        rows = sqlite3.connect(ROOT / "v2db/out/bible_v2_plan.sqlite").execute(
            "SELECT id, lang, question, expected, primary_verses, answer_groups FROM eval_questions ORDER BY id").fetchall()
    split = lambda s: [v.strip() for v in (s or "").split(";") if v.strip()]
    per_q, failed, t0 = [], [], time.time()
    def ask(row):
        body = {"q": row[2], "lang": row[1]}
        if fusion:
            body["fusion"] = fusion
        req = urllib.request.Request(f"{args.api}/v2/search", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return json.load(r)
            except Exception as err:
                last = err
                time.sleep(2)
        return last

    with ThreadPoolExecutor(args.workers) as pool:
        answers = list(pool.map(ask, rows))
    for (qid, lang, question, expected, primary, groups), res in zip(rows, answers):
        if isinstance(res, Exception):
            failed.append((qid, str(res)))
            continue
        top10 = [h["verse"]["osis"] for h in res.get("hits", [])][:10]
        exp, pri = split(expected), split(primary)
        first = next((i for i, v in enumerate(top10) if v in exp), None)
        row = {"id": qid, "lang": lang, "route": res.get("route"), "top10": top10,
               "recall": len([v for v in top10 if v in exp]) / len(exp) if exp else 0.0,
               "primary5": float(any(v in pri for v in top10[:5])),
               "hit5": float(any(v in exp for v in top10[:5])),
               "mrr": 1 / (first + 1) if first is not None else 0.0}
        g = [split(x) for x in (groups or "").split("|") if x.strip()]      # groups: "A;B|C;D"
        if g:
            row["group"] = sum(any(v in top10 for v in grp) for grp in g) / len(g)
        per_q.append(row)

    def mean(key, items):
        vals = [r[key] for r in items if key in r]
        return (sum(vals) / len(vals), len(vals)) if vals else (None, 0)

    print(f"{len(per_q)} questions in {time.time() - t0:.0f} s, {len(failed)} failed")
    for label, items in (("all", per_q), ("hu", [r for r in per_q if r["lang"] == "hu"]), ("en", [r for r in per_q if r["lang"] == "en"])):
        parts = []
        for key, name in (("recall", "Recall@10"), ("primary5", "PrimaryHit@5"), ("hit5", "HitRate@5"), ("mrr", "MRR"), ("group", "GroupCoverage@10")):
            m, n = mean(key, items)
            parts.append(f"{name} {m:.3f}" + (f" (n={n})" if key == "group" else "") if m is not None else f"{name} -")
        print(f"  {label:<3} n={len(items):<3} " + " · ".join(parts))
    for qid, err in failed[:5]:
        print("  failed:", qid, err)
    Path(args.out).parent.mkdir(exist_ok=True)
    Path(args.out).write_text(json.dumps({"api": args.api, "fusion": fusion, "questions": args.questions, "when": time.strftime("%Y-%m-%d %H:%M"), "rows": per_q, "failed": failed}, indent=1))
    print("written", args.out)


if __name__ == "__main__":
    main()
