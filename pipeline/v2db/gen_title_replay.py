#!/usr/bin/env python3
"""Replay fixture for the Rust title channel (M13): for a fixed query list, the Qdrant title points
(local_api.qdrant_titles, live, read-only) and local_api.title_hits() on exactly those points.

    python3 pipeline/v2db/gen_title_replay.py --out /path/to/bible-api/tests/fixtures/v2/title_replay.json

Each case: {"q", "cands": [{"score", "payload": {kind, title_id, label, text, lang, ranges}}],
            "hits": [{kind, id, label, matched, cos, ranges, strong}]}
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

QUERIES = ["a hegyi beszéd", "Jézus hegyi beszéde", "hegyi beszéd boldogmondások", "the sermon on the mount",
           "a tékozló fiú", "the prodigal son", "az irgalmas samaritánus", "the good samaritan", "nagy missziói parancs",
           "a nagy parancsolat", "Isten szeretete", "szeretet himnusza", "love chapter", "teremtés", "the creation",
           "Dávid és Góliát", "the ten commandments", "tízparancsolat", "az utolsó vacsora", "the last supper",
           "az élet kenyere", "ne féljetek", "szeretet", "🙂", "Mi történt a pünkösdkor?"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    import local_api as L  # noqa: E402

    out = []
    real = L.qdrant_titles
    for q in QUERIES:
        vec = L.get_embedding(q)
        cands = real(vec) or []
        L.qdrant_titles = lambda _v, c=cands: c          # title_hits sees exactly these points
        hits = L.title_hits(vec, q)
        L.qdrant_titles = real
        out.append({"q": q,
                    "cands": [{"score": cos, "payload": {"kind": it["kind"], "title_id": it["id"], "label": it["label"],
                                                          "text": it["text"], "lang": it["lang"], "ranges": it["ranges"]}}
                              for cos, it in cands],
                    "hits": [{k: h[k] for k in ("kind", "id", "label", "matched", "cos", "ranges", "strong")} for h in hits]})
        print(f"{q[:30]!r:34} {len(cands)} points, {len(hits)} hits, strong {sum(h['strong'] for h in hits)}")
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(f"wrote {len(out)} cases to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
