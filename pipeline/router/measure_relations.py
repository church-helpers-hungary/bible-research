#!/usr/bin/env python3
"""Measure family-question detection and accent-less search against the running Rust API.

For every case in relation_tests.json (and each Hungarian query again without accents):
  - /v2/names: which relation the shown answer gives (none when there is no relation answer or it
    is held back), and how it was found (answer["by"]: word / stem / typo / meaning).
  - /v2/search (accent-less queries only): how many of the top 10 verses of the accented query the
    accent-less query also finds.

    python3 pipeline/router/measure_relations.py [--api http://127.0.0.1:8790] [--x noaccent,nostem,nomeaning]
                                        [--label name] [--no-search]
Writes pipeline/router/out/relations_<label>.json.
"""
import argparse
import json
import unicodedata
import urllib.parse
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


def fold(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def get(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


def post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8790")
    ap.add_argument("--x", default="")
    ap.add_argument("--label", default="run")
    ap.add_argument("--no-search", action="store_true")
    a = ap.parse_args()
    tests = {k: v for k, v in json.loads((HERE / "relation_tests.json").read_text()).items() if not k.startswith("_")}
    cases = []
    for g, rows in tests.items():
        for q, ok in rows:
            hu = not q.isascii() or q.split()[0] in ("Kinek", "Ki", "Kik", "Kit", "Kivel")
            cases.append({"group": g, "mode": "accents" if hu else "en", "q": q, "ok": ok})
            if hu:
                cases.append({"group": g, "mode": "plain", "q": fold(q), "ok": ok, "accented": q})

    def names(c):
        trans = "rk2011" if c["mode"] != "en" else "bsb"
        url = f"{a.api}/v2/names?q={urllib.parse.quote(c['q'])}&translation={trans}"
        if a.x:
            url += "&x=" + urllib.parse.quote(a.x)
        d = get(url)
        ans = d.get("graph_answer") or {}
        rel = ans.get("rel") if ans.get("type") == "relation" and not d.get("answer_held_back") else None
        c["got"], c["by"] = rel, ans.get("by")
        c["good"] = (rel in c["ok"]) if c["ok"] else rel is None
        return c

    with ThreadPoolExecutor(4) as ex:
        cases = list(ex.map(names, cases))

    tot = defaultdict(lambda: [0, 0])
    for c in cases:
        for k in [(c["group"], c["mode"]), ("all", c["mode"])]:
            tot[k][0] += c["good"]
            tot[k][1] += 1
    print(f"== {a.label}  (x={a.x or '-'})")
    for g in list(tests) + ["all"]:
        print(f"  {g:10}" + "".join(f"  {m}: {tot[(g, m)][0]:>2}/{tot[(g, m)][1]:<2}" for m in ["accents", "plain", "en"] if tot[(g, m)][1]))
    for c in cases:
        if not c["good"]:
            print(f"    miss {c['group']:9} {c['mode']:7} {c['q']:42} -> {c['got']} ({c['by']})")
    by = defaultdict(int)
    for c in cases:
        if c["got"]:
            by[c["by"]] += 1
    print("  found by:", dict(by))

    overlaps = []
    if not a.no_search:
        def top(q):
            body = {"q": q, "lang": "hu"}
            if a.x:
                body["x"] = a.x
            d = post(f"{a.api}/v2/search", body)
            return [h["verse"]["osis"] for h in d.get("hits", [])[:10]]

        plain = [c for c in cases if c["mode"] == "plain"]
        with ThreadPoolExecutor(4) as ex:
            ref = list(ex.map(lambda c: top(c["accented"]), plain))
            got = list(ex.map(lambda c: top(c["q"]), plain))
        for c, r, g in zip(plain, ref, got):
            c["search_overlap"] = len(set(r) & set(g)) / max(1, len(r))
            overlaps.append(c["search_overlap"])
        print(f"  search: accent-less top 10 shares {sum(overlaps) / len(overlaps):.0%} of the accented top 10 "
              f"(mean over {len(overlaps)}; identical lists: {sum(o == 1 for o in overlaps)})")
    out = HERE / "out" / f"relations_{a.label}.json"
    out.write_text(json.dumps({"x": a.x, "cases": cases}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
