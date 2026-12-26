#!/usr/bin/env python3
"""Replay fixture for the Rust RRF fusion (plan PLAN_v2_port.md §6: recorded Qdrant responses).

Runs local_api.search_qdrant_rrf() unchanged on a fixed query list (live Workers AI + Qdrant,
read-only), records the raw Qdrant hits of each of the searches (in Python's job order) and
Python's fused result, and writes them as JSON:

    [{"q", "lang", "weights": [v, w, p], "clw", "results": [[{score, payload: {verse_ids, heading}}]],
      "sorted": [[osis, score]], "details": {osis: {cos, heading, ranks: [[lvl, r]], scores: [[lvl, s]]}}}]

    python3 pipeline/v2db/gen_rrf_replay.py --out /path/to/bible-api/tests/fixtures/v2/rrf_replay.json
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

QUERIES = [
    ("szeretet", "hu", None, None), ("Isten szeretete", "hu", None, None), ("a hegyi beszéd", "hu", None, None),
    ("hegyi beszéd boldogmondások", "hu", None, None), ("megbocsátás", "hu", None, None),
    ("Jézus feltámadása", "hu", None, None), ("ne féljetek", "hu", None, None), ("love your enemies", "en", None, None),
    ("the good shepherd", "en", None, None), ("faith without works", "en", None, None),
    ("where was Jesus born", "en", None, None), ("a", "hu", None, None), ("🙂", "en", None, None),
    ("szeretet", "en", None, None), ("love", "hu", None, None),
    ("szeretet", "hu", (1.0, 0.0, 0.0), None), ("szeretet", "hu", (0.0, 0.0, 1.0), None),
    ("the good shepherd", "en", (0.2, 0.5, 0.3), None), ("megbocsátás", "hu", (0.5, 0.25, 0.25), 0.0),
    ("love your enemies", "en", None, 0.0), ("Isten országa", "hu", (0.0, 1.0, 0.0), 0.75),
    ("bűnbocsánat és kegyelem", "hu", None, None), ("creation of the world", "en", (0.34, 0.33, 0.33), None),
    ("x" * 500, "hu", None, None),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    import local_api as L  # noqa: E402

    sess = L.qdrant_session()
    real_post = sess.post
    recorded: dict = {}
    lock = threading.Lock()

    def post(url, *a, **kw):
        r = real_post(url, *a, **kw)
        if "/points/search" in url:
            must = kw["json"]["filter"]["must"]
            key = (must[0]["match"]["value"], must[1]["match"]["value"])
            res = r.json().get("result", []) if r.status_code == 200 else []
            with lock:
                recorded[key] = [{"score": h["score"], "payload": {"verse_ids": h["payload"].get("verse_ids", []),
                                                                   "heading": h["payload"].get("heading")}} for h in res]
        return r

    sess.post = post
    out = []
    default_clw = L.CROSS_LANG_WEIGHT
    for q, lang, w, clw in QUERIES:
        L.CROSS_LANG_WEIGHT = default_clw if clw is None else clw
        w = w or (0.50, 0.25, 0.25)
        recorded.clear()
        sorted_v, det = L.search_qdrant_rrf(q, lang=lang, fusion={"verse_weight": w[0], "window_weight": w[1],
                                                                  "pericope_weight": w[2]})
        other = "en" if lang == "hu" else "hu"
        srcs = [lang] + ([other] if L.CROSS_LANG_WEIGHT > 0 else [])
        results = [recorded[(s, lvl)] for s in srcs for lvl in ("verse", "window", "pericope")]
        out.append({"q": q, "lang": lang, "weights": list(w), "clw": L.CROSS_LANG_WEIGHT, "results": results,
                    "sorted": [[o, s] for o, s in (sorted_v or [])],
                    "details": {o: {"cos": d["cos"], "heading": d["heading"], "ranks": list(d["ranks"].items()),
                                    "scores": list(d["scores"].items())} for o, d in (det or {}).items()}})
        print(f"{q[:30]!r:34} {lang} w={w} clw={L.CROSS_LANG_WEIGHT}: {len(sorted_v or [])} verses")
    L.CROSS_LANG_WEIGHT = default_clw
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(f"wrote {len(out)} cases to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
