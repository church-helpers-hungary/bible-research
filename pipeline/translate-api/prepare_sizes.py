#!/usr/bin/env python3
"""Extra test texts at both ends of the size range (Aron: "test with smaller and larger text too"):
very short texts (single glosses, a two-word title) and whole long articles (5,000-11,000 characters).
Same record format as pipeline/translate-gpu/test_items.json; numbered from 100. No model.

Usage:  python3 pipeline/translate-api/prepare_sizes.py
"""
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "translate-gpu"))
from prepare_test import glossary                     # noqa: E402  (names the translator must use)

g = sqlite3.connect(ROOT / "graph/out/graph.sqlite")
b = sqlite3.connect(ROOT / "v2db/out/bible_v2_plan.sqlite")
items = []
for strong in ("H2617", "H3727", "G3874", "H1350"):            # word glosses: 1-3 words
    gloss = b.execute("SELECT gloss_en FROM lexicon WHERE strong = ?", (strong,)).fetchone()[0]
    items.append({"kind": "word gloss", "about": strong, "text": gloss, "names": {}})
items.append({"kind": "event title", "about": "", "text": "Jesus Walks on Water", "names": {"Jesus": "Jézus"}})
for source, pat in (("isbe", "Ruth@%"), ("easton", "H1285"), ("isbe", "G5485")):
    title, text = g.execute("SELECT title, text FROM descriptions WHERE source = ? AND target_id LIKE ? "
                            "ORDER BY length(text) DESC LIMIT 1", (source, pat)).fetchone()
    items.append({"kind": f"{source} article (whole)", "about": title, "text": text, "names": glossary(text)})
for i, it in enumerate(items):
    it["n"] = 100 + i
(HERE / "test_items_sizes.json").write_text(json.dumps(items, ensure_ascii=False, indent=1))
for it in items:
    print(it["n"], it["kind"], len(it["text"]), repr(it["text"][:60]))
