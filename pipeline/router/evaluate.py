#!/usr/bin/env python3
"""Try the example-comparison query router and compare it with today's rules.

The router puts a query into one of six question types by comparing its bge-m3 vector (the
same vector the vector search already makes) with the example questions in examples.json.
No training, no local model: embeddings come from Cloudflare Workers AI (@cf/baai/bge-m3),
the token is read from ~/.upcloud.env. The rules baseline is today's /v2/names answer from the
local API (http://127.0.0.1:8787).

Test data: test_queries.json (written separately from the examples) + the 198 benchmark
questions from eval_questions, all of which are passage-finding questions ("topic") even when
they name people ("Hol idézi Pál ...") - the hard case for name rules.

Usage:  python3 pipeline/router/evaluate.py
Writes pipeline/router/out/embeddings.json (cache) and pipeline/router/out/results.json.
"""
import json
import os
import sqlite3
import sys
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
API = os.environ.get("API", "http://127.0.0.1:8787")
CACHE = HERE / "out" / "embeddings.json"
INTENTS = ["topic", "name_lookup", "relation", "pair", "events", "word_study"]
TOP_K = 3


def token():
    for line in Path("~/.upcloud.env").expanduser().read_text().splitlines():
        if line.startswith("export CLOUDFLARE_API_TOKEN="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("CLOUDFLARE_API_TOKEN not found in ~/.upcloud.env")


def http_json(url, data=None, headers=None):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def embed_all(texts):
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    todo = [t for t in dict.fromkeys(texts) if t not in cache]
    if todo:
        auth = {"Authorization": f"Bearer {token()}"}
        account = http_json("https://api.cloudflare.com/client/v4/accounts", headers=auth)["result"][0]["id"]
        url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/baai/bge-m3"
        for i in range(0, len(todo), 50):
            batch = todo[i:i + 50]
            body = http_json(url, {"text": batch}, auth)
            if not body.get("success"):
                sys.exit(f"Workers AI failed: {body.get('errors')}")
            for t, v in zip(batch, body["result"]["data"]):
                cache[t] = v
        CACHE.write_text(json.dumps(cache))
        print(f"embedded {len(todo)} new texts on Workers AI")
    return {t: np.asarray(cache[t], dtype=np.float32) for t in texts}


def names_answer(q):
    lang = "bsb" if all(ord(c) < 128 for c in q) else "rk2011"
    url = f"{API}/v2/names?q={urllib.parse.quote(q)}&translation={lang}"
    return http_json(url)


def rules_intent(res):
    """What today's rules do with a query, as a question type."""
    a = res.get("graph_answer", res.get("answer"))     # the rules' own answer, before the router gates it
    if a and a["type"] == "relation":
        return "events" if a["rel"] == "events" else "relation"
    if a and a["type"] == "pair":
        return "pair"
    if res.get("names"):
        return "name_lookup"            # today: name card shown, no answer
    return "topic"


def masked(q, res):
    """The query with every name found in it replaced by X ("Dávid fiai" -> "X fiai")."""
    for n in res.get("names", []):
        q = q.replace(n["word"], "X")
    return q


def main():
    ex = {k: v for k, v in json.loads((HERE / "examples.json").read_text()).items() if k in INTENTS}
    tests = {k: v for k, v in json.loads((HERE / "test_queries.json").read_text()).items() if k in INTENTS}
    bench = [r[0] for r in sqlite3.connect(ROOT / "v2db/out/bible_v2_plan.sqlite").execute(
        "SELECT question FROM eval_questions ORDER BY id")]
    test_items = [(q, k, "test") for k, qs in tests.items() for q in qs] + [(q, "topic", "benchmark") for q in bench]
    ex_items = [(q, k) for k, qs in ex.items() for q in qs]

    print("asking the local API for names and today's rules ...")
    answers = {q: names_answer(q) for q in {q for q, _ in ex_items} | {q for q, _, _ in test_items}}
    variants = {"raw": lambda q: q, "masked": lambda q: masked(q, answers[q])}
    emb = embed_all([f(q) for f in variants.values() for q in answers])

    results = {}
    for vname, f in variants.items():
        ex_vecs = {k: np.stack([emb[f(q)] for q, kk in ex_items if kk == k]) for k in INTENTS}
        rows = []
        for q, gold, src in test_items:
            v = emb[f(q)]
            scores = {k: float(np.sort(ex_vecs[k] @ v)[-TOP_K:].mean()) for k in INTENTS}
            ranked = sorted(scores.items(), key=lambda x: -x[1])
            rows.append({"q": q, "gold": gold, "src": src, "pred": ranked[0][0], "score": ranked[0][1],
                         "margin": ranked[0][1] - ranked[1][1], "rules": rules_intent(answers[q])})
        results[vname] = rows

    def acc(rows, key):
        return sum(r[key] == r["gold"] for r in rows) / len(rows)

    def report(title, rows, key):
        by = defaultdict(list)
        for r in rows:
            by[r["gold"]].append(r)
        cells = " · ".join(f"{k} {sum(r[key] == k for r in by[k])}/{len(by[k])}" for k in INTENTS if by[k])
        print(f"  {title:<34} {acc(rows, key):6.1%}   {cells}")

    out = {}
    for vname, rows in results.items():
        test_rows = [r for r in rows if r["src"] == "test"]
        bench_rows = [r for r in rows if r["src"] == "benchmark"]
        print(f"\n== router on {vname} query text ==")
        report("rules, test set (72)", test_rows, "rules")
        report("router, test set (72)", test_rows, "pred")
        report("rules, benchmark (198, all topic)", bench_rows, "rules")
        report("router, benchmark (198)", bench_rows, "pred")
        # router with fallback: below the margin the rules decide (today's behaviour)
        for m in (0.0, 0.01, 0.02, 0.03, 0.05):
            for r in rows:
                r[f"fb{m}"] = r["pred"] if r["margin"] >= m else r["rules"]
            t, b = acc(test_rows, f"fb{m}"), acc(bench_rows, f"fb{m}")
            sure = sum(r["margin"] >= m for r in rows) / len(rows)
            print(f"  router, rules below margin {m:<5}   test {t:6.1%}   benchmark {b:6.1%}   router decides {sure:5.1%}")
        conf = Counter((r["gold"], r["pred"]) for r in test_rows if r["gold"] != r["pred"])
        print("  router mistakes on the test set:", dict(conf))
        out[vname] = rows
    (HERE / "out" / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("\nwritten pipeline/router/out/results.json")


if __name__ == "__main__":
    main()
