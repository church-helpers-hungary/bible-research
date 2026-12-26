#!/usr/bin/env python3
"""Dictionary descriptions for graph items and for Old / New Testament words (PLAN_descriptions.md, step D1).

Source used here: Easton's Bible Dictionary (M. G. Easton, 1897, public domain), as parsed from the
CCEL edition by the Theographic project (pipeline/graph/src/theographic/easton.json, people.json, places.json;
compilation CC BY-SA 4.0). No model, no network.

  * people and places: the Easton entries Theographic links to a person / place, carried over to our
    entity through the Theographic match made in build_graph_tables.py;
  * words: an Easton entry that is not a person or place ("Grace", "Faith", "Atonement") is attached to
    every Strong's number whose English gloss is that term - the theological article for the word.

Also records where the descriptions we already had come from: the TIPNR summaries and articles are
marked `tipnr` with the note that STEPBible states they were written by an AI model.

Writes table `descriptions` in pipeline/graph/out/graph.sqlite:
  target_kind ('entity' | 'word'), target_id (entity id | Strong's number), source, lang, title, text, note, url

Usage:  python3 pipeline/graph/import_descriptions.py
"""
import json
import re
import sqlite3
import unicodedata
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
TG = HERE / "src" / "theographic"
BIBLE = HERE.parent / "v2db/out/bible_v2_plan.sqlite"
AI_NOTE = "STEPBible TIPNR description; STEPBible states these were created with an AI model (Claude 3)."
EASTON_NOTE = "Easton's Bible Dictionary (1897), public domain; text via Theographic / CCEL."


def plain(md):
    """Markdown from the Theographic export -> plain text (verse links keep their label)."""
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md or "")
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n\s*\n\s*", "\n\n", t).strip()


def fold(s):
    s = unicodedata.normalize("NFD", (s or "").lower())
    return re.sub(r"[^a-z ]+", "", "".join(c for c in s if unicodedata.category(c) != "Mn")).strip()


def main():
    g = sqlite3.connect(HERE / "out" / "graph.sqlite")
    cols = [r[1] for r in g.execute("PRAGMA table_info(descriptions)")]
    if cols and "url" not in cols:
        g.execute("DROP TABLE descriptions")
    g.execute("""CREATE TABLE IF NOT EXISTS descriptions (target_kind TEXT, target_id TEXT, source TEXT, lang TEXT,
                 title TEXT, text TEXT, note TEXT, url TEXT, PRIMARY KEY (target_kind, target_id, source, title))""")
    g.execute("DELETE FROM descriptions WHERE source IN ('tipnr', 'easton')")   # other importers keep their rows
    rows = []

    # 1. what we already have: TIPNR
    for eid, brief, article in g.execute("SELECT id, brief, article FROM entities WHERE article IS NOT NULL AND article <> ''"):
        rows.append(("entity", eid, "tipnr", "en", brief or "", article, AI_NOTE))

    # 2. Easton -> entities, through the Theographic record ids
    ours = {tid: eid for eid, tid in g.execute("SELECT entity_id, name_en FROM entity_names WHERE form='theographic_id'")}
    easton = {r["id"]: r["fields"] for r in json.load(open(TG / "easton.json"))}
    linked = defaultdict(list)                      # entity -> [easton record ids]
    for table in ("people", "places"):
        for rec in json.load(open(TG / f"{table}.json")):
            eid = ours.get(rec["id"])
            if eid:
                linked[eid] += [e for e in rec["fields"].get("eastons", []) if e in easton]
    n_ent = 0
    for eid, ids in linked.items():
        parts = []
        for e in sorted(set(ids), key=lambda x: easton[x].get("index", 0)):
            text = plain(easton[e].get("dictText"))
            if text:
                parts.append((easton[e].get("termLabel", ""), text))
        if parts:
            n_ent += 1
            rows.append(("entity", eid, "easton", "en", parts[0][0], "\n\n".join(t for _, t in parts), EASTON_NOTE))

    # 3. Easton -> words: entries that are not a person or place, by the word's English gloss
    topics = defaultdict(list)
    for f in sorted(easton.values(), key=lambda f: f.get("index", 0)):
        if f.get("matchType") == "unmatched" and f.get("dictText"):
            topics[fold(f.get("termLabel"))].append((f.get("termLabel"), plain(f["dictText"])))
    b = sqlite3.connect(BIBLE)
    n_word = {"G": 0, "H": 0}
    used_topics = set()
    for strong, gloss, src in b.execute("SELECT strong, gloss_en, gloss_hu_source FROM lexicon"):
        if src == "name":                           # names get their description as people / places
            continue
        for term in dict.fromkeys(fold(x) for x in re.split(r"[,;/]", gloss or "")):
            if term and term in topics and len(term) >= 3:
                label = topics[term][0][0]
                text = "\n\n".join(t for _, t in topics[term])
                if len(text) < 200:                 # a one-line cross-reference, not an article
                    continue
                rows.append(("word", strong, "easton", "en", label, text, EASTON_NOTE))
                n_word[strong[0]] += 1
                used_topics.add(term)
                break
    # 4. key theological words by hand (pipeline/graph/key_words.txt): the gloss is phrased differently from the
    #    Easton title ("kindness" / Mercy), or the word needs a second article (Hades and Hell)
    known = {s for (s,) in b.execute("SELECT strong FROM lexicon")}
    have = {(r[1], r[4]) for r in rows if r[0] == "word"}
    n_key = 0
    for line in (HERE / "key_words.txt").read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        title, strongs = (x.strip() for x in line.split("|"))
        if fold(title) not in topics:               # an article Theographic tied to a person or place
            topics[fold(title)] = [(f["termLabel"], plain(f["dictText"])) for f in
                                   sorted(easton.values(), key=lambda f: f.get("index", 0))
                                   if fold(f.get("termLabel")) == fold(title) and f.get("dictText")]
        if not topics[fold(title)]:
            raise SystemExit(f"key_words.txt: no Easton article '{title}'")
        label, text = topics[fold(title)][0][0], "\n\n".join(t for _, t in topics[fold(title)])
        for strong in strongs.split():
            if strong not in known:
                raise SystemExit(f"key_words.txt: {strong} is not in the lexicon")
            if (strong, label) not in have:
                rows.append(("word", strong, "easton", "en", label, text, EASTON_NOTE))
                have.add((strong, label))
                n_key += 1
    g.executemany("INSERT OR IGNORE INTO descriptions VALUES (?,?,?,?,?,?,?,NULL)", rows)
    g.commit()
    print(f"key words by hand: {n_key} articles added")

    n_entities = g.execute("SELECT COUNT(*) FROM entities WHERE kind <> 'event'").fetchone()[0]
    n_events = g.execute("SELECT COUNT(*) FROM entities WHERE kind = 'event'").fetchone()[0]
    lex = b.execute("SELECT COUNT(*) FROM lexicon WHERE gloss_hu_source IS NOT 'name'").fetchone()[0]
    print(f"entities (people, places, groups ...): {n_entities}")
    print(f"  with a TIPNR description (AI-written)   {sum(1 for r in rows if r[2] == 'tipnr')}")
    print(f"  with an Easton entry (1897)             {n_ent}")
    print(f"events: {n_events} - no dictionary source here")
    print(f"words that are not names: {lex}")
    print(f"  with an Easton article                  Greek {n_word['G']}, Hebrew {n_word['H']}  ({len(used_topics)} of {len(topics)} Easton topics used)")


if __name__ == "__main__":
    main()
