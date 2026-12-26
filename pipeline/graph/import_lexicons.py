#!/usr/bin/env python3
"""Brown-Driver-Briggs outline entries for Hebrew words (PLAN_descriptions.md, step D5).

Source: openscriptures/HebrewLexicon - BrownDriverBriggs.xml and LexicalIndex.xml (Strong's number
-> BDB entry). The BDB text is public domain; the Open Scriptures files are CC BY 4.0. This edition
is the OUTLINE of each entry (senses and glosses), not the full printed article. The lexicon in the
Bible database already holds a BDB-based outline for most words, so an entry is added only where it
says clearly more: at least 120 characters and 1.5x the definition we already show.

Writes rows with source `bdb` into `descriptions` (pipeline/graph/out/graph.sqlite). Run after
import_descriptions.py. No model, no network.

Usage:  python3 pipeline/graph/import_lexicons.py
"""
import re
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src" / "bdb"
BIBLE = HERE.parent / "v2db/out/bible_v2_plan.sqlite"
NS = "{http://openscriptures.github.com/morphhb/namespace}"
NOTE = "Brown-Driver-Briggs Hebrew lexicon (1906), outline edition by Open Scriptures; text public domain, files CC BY 4.0."


def render(el, depth=0):
    """Entry -> plain text, each numbered sense on its own line."""
    out = el.text or ""
    for child in el:
        tag = child.tag.replace(NS, "")
        if tag == "sense":
            out += "\n" + "  " * depth + f"{child.get('n', '')}. " + render(child, depth + 1).strip()
        elif tag not in ("status", "page"):
            out += render(child, depth)
        out += child.tail or ""
    return out


def clean(text):
    lines = [" ".join(l.split()) for l in text.split("\n")]
    lines = [re.sub(r"^(\S+) \d+ (?=[a-z])", r"\1 ", l) for l in lines]      # the occurrence count after the lemma
    return "\n".join(l for l in lines if l.strip(" ."))


def main():
    by_strong = {}
    for e in ET.parse(SRC / "LexicalIndex.xml").getroot().iter(NS + "entry"):
        x = e.find(NS + "xref")
        if x is not None and x.get("strong") and x.get("bdb"):
            by_strong.setdefault("H" + x.get("strong"), []).append(x.get("bdb"))
    entries = {e.get("id"): e for e in ET.parse(SRC / "BrownDriverBriggs.xml").getroot().iter(NS + "entry")}
    b = sqlite3.connect(BIBLE)
    rows = []
    for strong, lemma, have, src in b.execute("SELECT strong, lemma, def_en, gloss_hu_source FROM lexicon WHERE strong LIKE 'H%'"):
        if src == "name" or strong not in by_strong:
            continue
        text = "\n\n".join(clean(render(entries[i])) for i in by_strong[strong] if i in entries)
        if len(text) >= 120 and len(text) >= 1.5 * len(have or ""):
            rows.append(("word", strong, "bdb", "en", lemma or "", text, NOTE, None))
    g = sqlite3.connect(HERE / "out" / "graph.sqlite")
    g.execute("DELETE FROM descriptions WHERE source = 'bdb'")
    g.executemany("INSERT OR REPLACE INTO descriptions VALUES (?,?,?,?,?,?,?,?)", rows)
    g.commit()
    print(f"Hebrew words with a fuller BDB outline: {len(rows)} (of {len(by_strong)} numbers in the index)")


if __name__ == "__main__":
    main()
