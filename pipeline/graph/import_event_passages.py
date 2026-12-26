#!/usr/bin/env python3
"""Hungarian text for events (PLAN_descriptions.md, step D6).

No open source describes the 490 Theographic events, and their titles are English. What the Bible
text itself offers in Hungarian: the section headings of the translation over the event's verses,
and the verses the event begins with. That is written to `descriptions` (source `passage`, lang hu):
  title  the first section heading
  text   "Szakaszcímek: A · B · C" (at most 8) + the first one or two verses with their reference
It is the Bible text, not a dictionary article - the page labels it so. No model, no network.

Usage:  python3 pipeline/graph/import_event_passages.py
"""
import re
import sqlite3
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BIBLE = HERE.parent / "v2db/out/bible_v2_plan.sqlite"
TRANSLATION = "ruf"                      # finest Hungarian section headings (2,653)
MAX_HEADINGS, MAX_VERSE_CHARS = 8, 320
NOTE = "Section headings and opening verses of the event's passage in the Hungarian translation (RÚF 2014); not a dictionary text."


def main():
    b = sqlite3.connect(BIBLE)
    books = {o: (n, name) for o, n, name in b.execute("SELECT osis, ord, name_hu FROM books")}
    rows = b.execute("SELECT osis_id, book, chapter, verse, text FROM verses WHERE translation_id=?", (TRANSLATION,)).fetchall()
    rows.sort(key=lambda r: (books[r[1]][0], r[2], r[3]))
    order = {r[0]: i for i, r in enumerate(rows)}
    text = {r[0]: " ".join((r[4] or "").split()) for r in rows}
    strip = lambda t: re.sub(r"\s*\((?:[^()]*\d[^()]*)\)\s*$", "", " ".join(t.split()))   # "(Mt 8,5-13)": parallel places
    heads = sorted((order[s], order[e], strip(t)) for s, e, t in b.execute(
        "SELECT osis_start, osis_end, title FROM headings WHERE translation_id=?", (TRANSLATION,))
        if s in order and e in order and t)
    head_of = {}
    for s, e, t in heads:
        for i in range(s, e + 1):
            head_of.setdefault(i, t)

    def ref(osis):
        bk, c, v = osis.split(".")
        return f"{books[bk][1]} {c}:{v}"

    g = sqlite3.connect(HERE / "out" / "graph.sqlite")
    verses = defaultdict(list)
    for eid, osis in g.execute("SELECT entity_id, osis_id FROM verse_entities WHERE entity_id IN "
                               "(SELECT id FROM entities WHERE kind='event')"):
        if osis in order:
            verses[eid].append(osis)
    out, no_heading = [], 0
    for eid, vs in verses.items():
        vs.sort(key=order.get)
        titles = list(dict.fromkeys(head_of[order[o]] for o in vs if order[o] in head_of))
        if not titles:
            no_heading += 1
        shown = titles[:MAX_HEADINGS]
        parts = []
        if shown:
            more = f" … (+{len(titles) - len(shown)})" if len(titles) > len(shown) else ""
            parts.append("Szakaszcímek: " + " · ".join(shown) + more)
        first = text[vs[0]]
        if len(vs) > 1 and order[vs[1]] == order[vs[0]] + 1 and len(first) + len(text[vs[1]]) <= MAX_VERSE_CHARS:
            first += " " + text[vs[1]]
        if len(first) > MAX_VERSE_CHARS:
            first = first[:MAX_VERSE_CHARS].rsplit(" ", 1)[0] + " …"
        parts.append(f"{ref(vs[0])}: {first}")
        out.append(("entity", eid, "passage", "hu", shown[0] if shown else "", "\n\n".join(parts), NOTE, None))
    g.execute("DELETE FROM descriptions WHERE source = 'passage'")
    g.executemany("INSERT OR REPLACE INTO descriptions VALUES (?,?,?,?,?,?,?,?)", out)
    g.commit()
    n = g.execute("SELECT COUNT(*) FROM entities WHERE kind='event'").fetchone()[0]
    print(f"events with Hungarian passage text: {len(out)} of {n} ({no_heading} without a section heading)")


if __name__ == "__main__":
    main()
