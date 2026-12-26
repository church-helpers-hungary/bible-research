#!/usr/bin/env python3
"""Measure the people/places/events vectors on questions that describe someone without the name.

Asks Neo4j with the same exact two-vector scan the API uses (query vector from Workers AI, cached) and reports whether an
expected item is first / among the first 3, with the cosine of the first hit. With --benchmark it
also shows how close the nearest item is for the 198 ordinary passage questions (where no
suggestion should appear), to choose the threshold. Questions written by Claude.

Usage:  gemini/.venv/bin/python3 graph/eval_entities.py [--benchmark]
"""
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import embed_items                                         # noqa: E402
from load_neo4j import Neo4j, read_env                     # noqa: E402

embed_items.CACHE = HERE / "out" / "entity_query_cache.npz"
Q = """MATCH (e:Entity) WHERE e.embedding IS NOT NULL
       WITH e, vector.similarity.cosine(e.embedding, $v) + vector.similarity.cosine(e.embedding_brief, $v) - 1 AS cos
       ORDER BY cos DESC LIMIT 5
       RETURN e.id AS id, e.kind AS kind, coalesce(e.name_hu, e.name_en) AS name, cos"""
# vector.similarity.cosine returns (1 + cosine) / 2, so the sum minus 1 is the mean of the two cosines


def main():
    db, emb = Neo4j(read_env()), embed_items.Embedder()
    tests = json.loads((HERE / "entity_tests.json").read_text())
    vecs = emb.embed([t["q"] for t in tests])
    top1 = top3 = 0
    right, wrong = [], []
    for t, v in zip(tests, vecs):
        hits = db.run(Q, v=v.tolist())
        ok = [any(h["id"] == i or h["id"].startswith(i + "@") for i in t["ids"]) for h in hits]
        top1 += ok[0]
        top3 += any(ok[:3])
        (right if ok[0] else wrong).append(hits[0]["cos"])
        if not ok[0]:
            print(f"  {'top3' if any(ok[:3]) else 'MISS'}  {t['q']:<52} -> " +
                  " | ".join(f"{h['name']} {h['cos']:.2f}" for h in hits[:3]))
    n = len(tests)
    print(f"\n{n} questions   first {top1} ({top1 / n:.0%})   in first 3 {top3} ({top3 / n:.0%})")
    print(f"cosine of the first hit: right answers min {min(right):.2f} median {np.median(right):.2f}"
          + (f"; wrong answers max {max(wrong):.2f}" if wrong else ""))
    if "--benchmark" in sys.argv:
        qs = [r[0] for r in sqlite3.connect(HERE.parent / "v2db/out/bible_v2_plan.sqlite").execute(
            "SELECT question FROM eval_questions ORDER BY id")]
        cos = [db.run(Q, v=v.tolist())[0]["cos"] for v in emb.embed(qs)]
        print(f"198 passage questions: nearest item cosine median {np.median(cos):.2f}, 90th pct "
              f"{np.percentile(cos, 90):.2f}, max {max(cos):.2f}; above 0.60: {sum(c >= 0.60 for c in cos)}, "
              f"above 0.62: {sum(c >= 0.62 for c in cos)}, above 0.65: {sum(c >= 0.65 for c in cos)}")
        print("first hits at or above 0.60 / 0.62 / 0.65 - right:", *(sum(c >= x for c in right) for x in (0.60, 0.62, 0.65)),
              " wrong:", *(sum(c >= x for c in wrong) for x in (0.60, 0.62, 0.65)))


if __name__ == "__main__":
    main()
