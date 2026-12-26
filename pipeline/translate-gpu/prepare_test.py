#!/usr/bin/env python3
"""Build test_items.json: a fixed sample of English texts of every kind we would translate, each with
the Hungarian names the translator must use (from the graph). No model.

Usage:  python3 pipeline/translate-gpu/prepare_test.py
"""
import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
g = sqlite3.connect(HERE.parent / "graph/out/graph.sqlite")

BRIEFS = ["Paul@Act.7.58-2Pe=G3972G", "Judas@Mat.10.4-Act=G2455H", "Heber@Jdg.4.11-=H2268H", "Mary@Mat.27.56-Jhn=G3137K",
          "Nimshi@1Ki.19.16-2Ch=H5250", "Zechariah@2Ch.24.20-Luk=H2148w", "Pharaoh@Exo.3.10-Rom=H6547J",
          "Ebed-melech@Jer.38.7-=H5663", "Cushan-rishathaim@Jdg.3.8-=H3573", "Sergius_Paulus@Act.13.7=G4588",
          "Judah@Gen.29.35-Rev=H3063G", "Bethlehem@Gen.35.16-Jhn=H1035G", "Melchizedek@Gen.14.18-Heb=H4442",
          "Ruth@Rut.1.4-Mat=H7327", "Simon@Mat.27.32-Luk=G4613J", "Lydia@Act.16.14-=G3070"]
EVENTS = ["event:297", "event:345", "event:59", "event:289", "event:379", "event:12", "event:1", "event:295"]
PARTS = [("easton", "word", "G5485", 900), ("easton", "entity", "Barnabas@%", 900), ("smith", "entity", "Bethlehem@Gen%", 900),
         ("smith", "word", "G3850", 900), ("isbe", "word", "H2617", 1200), ("isbe", "entity", "Manoah@%", 900),
         ("isbe", "word", "G1343", 1200), ("easton", "word", "H1285", 900)]
HITCHCOCK = ["Aaron@Exo%", "Bethlehem@Gen%", "Abagtha@%", "Ruth@%", "Melchizedek@%"]

hu_of = defaultdict(set)
for en, hu in g.execute("SELECT name_en, name_hu FROM entities WHERE name_hu IS NOT NULL AND name_hu <> '' AND kind <> 'event'"):
    hu_of[en].add(hu)


def glossary(text, own=None):
    """English names in the text that have exactly one Hungarian form in the graph."""
    out = dict(own or {})
    for w in dict.fromkeys(re.findall(r"[A-Z][a-z]+(?:-[a-z]+)*", text)):
        if w not in out and len(hu_of.get(w, ())) == 1:
            out[w] = next(iter(hu_of[w]))
    return out


items = []
for eid in BRIEFS:
    r = g.execute("SELECT name_en, name_hu, brief FROM entities WHERE id = ?", (eid,)).fetchone()
    if r and r[2]:
        items.append({"kind": "one-liner", "about": r[0], "text": r[2], "names": glossary(r[2], {r[0]: r[1]} if r[1] else None)})
for eid in EVENTS:
    r = g.execute("SELECT name_en FROM entities WHERE id = ?", (eid,)).fetchone()
    if r:
        items.append({"kind": "event title", "about": "", "text": r[0], "names": glossary(r[0])})
for pat in HITCHCOCK:
    r = g.execute("SELECT d.title, d.text, e.name_hu FROM descriptions d JOIN entities e ON e.id = d.target_id "
                  "WHERE d.source = 'hitchcock' AND d.target_id LIKE ? LIMIT 1", (pat,)).fetchone()
    if r:
        items.append({"kind": "name meaning", "about": r[0], "text": r[1], "names": {r[0]: r[2]} if r[2] else {}})
for source, kind, pat, n in PARTS:
    r = g.execute("SELECT title, text FROM descriptions WHERE source = ? AND target_kind = ? AND target_id LIKE ? "
                  "ORDER BY length(text) DESC LIMIT 1", (source, kind, pat)).fetchone()
    if r:
        text = r[1][:n].rsplit(". ", 1)[0] + "."
        items.append({"kind": f"{source} article", "about": r[0], "text": text, "names": glossary(text)})
for i, it in enumerate(items):
    it["n"] = i
(HERE / "test_items.json").write_text(json.dumps(items, ensure_ascii=False, indent=1))
print(len(items), "items,", sum(len(i["text"]) for i in items), "characters")
for it in items:
    print(f"{it['n']:>2} {it['kind']:<14} {it['text'][:70]!r}  names={dict(list(it['names'].items())[:4])}")
