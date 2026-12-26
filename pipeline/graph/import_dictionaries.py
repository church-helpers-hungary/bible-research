#!/usr/bin/env python3
"""Smith's Bible Dictionary, the International Standard Bible Encyclopedia and Hitchcock's Bible
Names for graph items and words (PLAN_descriptions.md, step D9).

Sources (texts public domain):
  smith      Smith's Bible Dictionary (1863)        pipeline/graph/src/bibledict_hf/smith.jsonl      (Hugging Face
  hitchcock  Hitchcock's Bible Names (1869)          pipeline/graph/src/bibledict_hf/hitchcock.jsonl   JWBickel/BibleDictionaries)
  isbe       International Standard Bible            pipeline/graph/src/isbe_sword/  (CrossWire SWORD module ISBE 2.2,
             Encyclopedia (1915, ed. James Orr)      "DistributionLicense=Public Domain"; zLD format, decoded here)

People and places - never by name alone. An article is cut into its parts (Smith: the "+" items;
ISBE: in an article with "(1)", "(2)" ... paragraphs, each paragraph that cites verses; otherwise the
whole article is one part). A part is
given to the item that (a) bears the name in the title and (b) has the most of the part's Bible
references among its own verses. For a title that only begins with the name ("JUDAS ISCARIOT" for
Judas) two shared verses are required. Hitchcock gives the meaning of a NAME, the same for every
bearer, so there the name is enough.

Words: an article that was not given to any person or place is attached to the Strong's numbers
whose English gloss equals its title, and to the numbers listed by hand in pipeline/graph/key_words.txt
(same file as for Easton; titles that this dictionary lacks are skipped).

Writes rows with source smith / isbe / hitchcock into `descriptions` (pipeline/graph/out/graph.sqlite).
Run after import_descriptions.py. No model, no network.

Usage:  python3 pipeline/graph/import_dictionaries.py [--report]
"""
import html
import json
import re
import sqlite3
import struct
import sys
import unicodedata
import zlib
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
BIBLE = HERE.parent / "v2db/out/bible_v2_plan.sqlite"
MAX_CHARS = 12000
NOTES = {
    "smith": "Smith's Bible Dictionary (1863), public domain; data file from the Hugging Face dataset JWBickel/BibleDictionaries.",
    "isbe": "International Standard Bible Encyclopedia (1915, ed. James Orr), public domain; text from the CrossWire SWORD module ISBE 2.2.",
    "hitchcock": "Hitchcock's Bible Names Dictionary (1869), public domain; data file from the Hugging Face dataset JWBickel/BibleDictionaries.",
}
GEO = r"mount|mountains? of|valley of|city of|river|brook|sea of|land of|wilderness of|plain of|the|pool of|well of|hill of|waters of|book of"
BOOK_ALIASES = {"psalm": "Ps", "psalms": "Ps", "song of solomon": "Song", "canticles": "Song", "revelation": "Rev",
                "the acts": "Acts", "philippians": "Phil", "philemon": "Phlm"}


def key(name):
    s = unicodedata.normalize("NFD", (name or "").lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"\(.*?\)", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def title_keys(title):
    """(exact keys, loose keys) of an article title. 'HALAK, MOUNT' -> halak; 'Abia, Abiah, Or Abijah'
    -> each; 'JUDAS ISCARIOT' -> loosely judas."""
    exact, loose = set(), set()
    t = re.sub(r"\(.*?\)", "", title)
    for part in re.split(r";|,? or (?=[A-Za-z])", t, flags=re.I):
        part = part.strip(" ,")
        m = re.match(rf"^(.+?),\s*(?:{GEO})$", part, flags=re.I)
        if m:
            part = m.group(1)
        pieces = [p.strip() for p in part.split(",")] if "," in part and not m else [part]
        if len(pieces) > 1 and not all(len(p.split()) == 1 for p in pieces):
            rest = part.split(",", 1)[1].strip().lower()
            if not rest.endswith(" of") and rest != "of" and key(pieces[0]):
                loose.add(key(pieces[0]))                # "PAUL, THE APOSTLE" -> loosely paul; not "PETER, EPISTLES OF"
            pieces = [part]                              # "Age, Old": not a list of names
        for p in pieces:
            k = key(p)
            if not k:
                continue
            exact.add(k)
            if " " in k and "," not in p and "'s" not in p.lower() and " of " not in f" {k} ":
                loose.add(k.split(" ")[0])
    return exact, loose - exact


def read_isbe():
    d = str(SRC / "isbe_sword/modules/lexdict/zld/isbe/isbe")
    idx, dat, zdx, zdt = (open(d + e, "rb").read() for e in (".idx", ".dat", ".zdx", ".zdt"))
    blocks, out = {}, []
    for i in range(len(idx) // 8):
        o, s = struct.unpack_from("<II", idx, i * 8)
        k, rest = dat[o:o + s].split(b"\r\n", 1)
        b, n = struct.unpack_from("<II", rest, 0)
        if b not in blocks:
            bo, bs = struct.unpack_from("<II", zdx, b * 8)
            blocks[b] = zlib.decompress(zdt[bo:bo + bs])
        eo, es = struct.unpack_from("<II", blocks[b], 4 + n * 8)
        out.append((k.decode(), blocks[b][eo:eo + es].rstrip(b"\0").decode("utf-8", "replace")))
    return out


def osis_refs(spec):
    """'Bible:Exod.6.16-Exod.6.20' -> verses (a range inside one chapter is filled in)."""
    out = set()
    for one in spec.replace("Bible:", "").split():
        a, _, b = one.partition("-")
        out.add(a)
        if b:
            out.add(b)
            pa, pb = a.split("."), b.split(".")
            if len(pa) == 3 and len(pb) == 3 and pa[:2] == pb[:2] and pa[2].isdigit() and pb[2].isdigit():
                out |= {f"{pa[0]}.{pa[1]}.{v}" for v in range(int(pa[2]), min(int(pb[2]), int(pa[2]) + 200) + 1)}
    return out


def isbe_parts(xml):
    """[(text, verses)] - the '(1) ...' paragraphs are separate parts; `head` is what precedes them."""
    paras = re.findall(r"<p>(.*?)</p>", xml, flags=re.S) or [xml]
    items = []
    for p in paras:
        refs = set().union(*(osis_refs(r) for r in re.findall(r'osisRef="([^"]+)"', p))) if "osisRef" in p else set()
        text = " ".join(html.unescape(re.sub(r"<[^>]+>", "", p)).split())
        if text:
            items.append((text, refs))
    numbered = [i for i, (t, _) in enumerate(items) if re.match(r"\(\d+\)", t)]
    if len(numbered) < 2:
        return "", [("\n\n".join(t for t, _ in items), set().union(*(r for _, r in items)) if items else set())]
    # every paragraph with references is a part of its own: the numbering is not reliable (in
    # "SIMON (2)" the father of Judas follows "(6) A man of Cyrene" without a number)
    head = "\n\n".join(t for t, _ in items[:numbered[0]])
    return head, [(t, r) for t, r in items[numbered[0]:] if r]


def smith_refs(text, books):
    out = set()
    for group in re.findall(r"\(([^()]*\d+:\d+[^()]*)\)", text):
        book = None
        for piece in group.split(";"):
            m = re.match(r"\s*((?:[1-3] )?[A-Za-z][A-Za-z ]*?)?\s*(\d+):([\d,\- ]+)", piece)
            if not m:
                continue
            if m.group(1):
                book = books.get(m.group(1).strip().lower())
            if not book:
                continue
            for v in m.group(3).replace(" ", "").split(","):
                a, _, b = v.partition("-")
                if a.isdigit():
                    out |= {f"{book}.{m.group(2)}.{n}" for n in range(int(a), min(int(b) if b.isdigit() else int(a), int(a) + 200) + 1)}
    return out


def smith_parts(defs, books):
    head, parts = [], []
    for d in defs:
        d = re.sub(r"\[\[?\d+\]([^\]]*)\]?", r"\1", d)          # "[[2]Armenia]" -> "Armenia"
        if d.lstrip().startswith("+"):
            for seg in re.split(r"(?:^|\s)\+\s+", d):
                if seg.strip():
                    parts.append((seg.strip(), smith_refs(seg, books)))
        elif len(d) < 200 and not re.search(r"\d+:\d+", d):
            head.append(d.strip())                               # "(house of bread)."
        else:
            parts.append((d.strip(), smith_refs(d, books)))
    return " ".join(head), parts


def clip(text):
    if len(text) <= MAX_CHARS:
        return text
    cut = text[:MAX_CHARS].rsplit("\n\n", 1)[0] if "\n\n" in text[MAX_CHARS // 2:MAX_CHARS] else text[:MAX_CHARS].rsplit(". ", 1)[0] + "."
    return cut + f"\n\n[…] (the article continues: {len(text):,} characters in all)"


def main():
    g = sqlite3.connect(HERE / "out" / "graph.sqlite")
    b = sqlite3.connect(BIBLE)
    books = {name.lower(): osis for osis, name in b.execute("SELECT osis, name_en FROM books")}
    books.update(BOOK_ALIASES)

    kinds = {i: k for i, k in g.execute("SELECT id, kind FROM entities WHERE kind <> 'event'")}
    names = defaultdict(set)
    # a group word is not a name of the person ("Christian" under Jesus), nor is a variant form
    # that is listed nowhere as a name ("Lord" under Jesus)
    for eid, n in g.execute("SELECT entity_id, name_en FROM entity_names WHERE form <> 'theographic_id' "
                            "AND form NOT LIKE '(same%' AND form <> 'Group'"):
        if eid in kinds and key(n):
            names[eid].add(key(n))
    for eid, n in g.execute("SELECT entity_id, name_en FROM entity_names WHERE form = 'Group'"):
        if kinds.get(eid) == "group" and key(n):
            names[eid].add(key(n))
    for eid, n in g.execute("SELECT id, name_en FROM entities WHERE kind <> 'event'"):
        names[eid].add(key(n))
    by_name = defaultdict(set)
    for eid, ks in names.items():
        for k in ks:
            by_name[k].add(eid)
    verses = defaultdict(set)
    for osis, eid in g.execute("SELECT osis_id, entity_id FROM verse_entities"):
        verses[eid].add(osis)

    articles = {"smith": [], "isbe": []}                     # source -> [(title, head, parts)]
    for line in open(SRC / "bibledict_hf" / "smith.jsonl"):
        rec = json.loads(line)
        head, parts = smith_parts(rec["definitions"], books)
        articles["smith"].append((rec["term"], head, parts))
    for title, xml in read_isbe():
        head, parts = isbe_parts(xml)
        articles["isbe"].append((title.title() if title.isupper() else title, head, parts))

    rows, report = [], defaultdict(int)
    lexicon = b.execute("SELECT strong, gloss_en, gloss_hu_source FROM lexicon").fetchall()
    known = {s for s, _, _ in lexicon}
    for source, arts in articles.items():
        got = defaultdict(list)                              # entity -> [(title, head, text)]
        used = set()                                         # article indexes given to an entity
        for n, (title, head, parts) in enumerate(arts):
            exact, loose = title_keys(title)
            cands = {e: True for k in exact for e in by_name.get(k, ())}
            for k in loose:
                for e in by_name.get(k, ()):
                    cands.setdefault(e, False)
            if not cands:
                continue
            for text, refs in parts:
                if not refs or text.lower().startswith("see "):
                    continue
                best = sorted(((len(refs & verses[e]), e) for e in cands), reverse=True)
                hits, eid = best[0]
                if hits < (1 if cands[eid] else 2) or len(best) > 1 and best[1][0] == hits:
                    report[f"{source}: part left (no verse of a bearer, or a tie)"] += 1
                    continue
                got[eid].append((title, head, text))
                used.add(n)
        for eid, segs in got.items():
            by_title = defaultdict(list)
            for title, head, text in segs:
                by_title[title].append((head, text))
            for title, ps in by_title.items():               # one row per article
                body = "\n\n".join(dict.fromkeys(([ps[0][0]] if ps[0][0] else []) + [t for _, t in ps]))
                rows.append(("entity", eid, source, "en", title, clip(body), NOTES[source], None))
            report[f"{source}: {kinds[eid] if kinds[eid] in ('person', 'place') else 'other'}"] += 1

        # words: articles not given to a person or place, by the word's English gloss + the hand list
        topics = {}
        for n, (title, head, parts) in enumerate(arts):
            if n in used:
                continue
            text = "\n\n".join(([head] if head else []) + [t for t, _ in parts])
            if len(text) >= 200 and not text.lower().startswith("see "):
                for k in title_keys(title)[0]:
                    topics.setdefault(k, (title, text))
        have = set()
        for strong, gloss, src in lexicon:
            if src == "name":
                continue
            for term in dict.fromkeys(key(x) for x in re.split(r"[,;/:]", gloss or "")):
                if len(term) >= 3 and term in topics:
                    rows.append(("word", strong, source, "en", topics[term][0], clip(topics[term][1]), NOTES[source], None))
                    have.add((strong, topics[term][0]))
                    report[f"{source}: word by gloss"] += 1
                    break
        for line in (HERE / "key_words.txt").read_text().splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            title, strongs = (x.strip() for x in line.split("|"))
            hit = next((topics[k] for k in title_keys(title)[0] if k in topics), None)
            if not hit:
                continue
            for strong in strongs.split():
                if strong in known and (strong, hit[0]) not in have:
                    rows.append(("word", strong, source, "en", hit[0], clip(hit[1]), NOTES[source], None))
                    have.add((strong, hit[0]))
                    report[f"{source}: word by hand list"] += 1

    for line in open(SRC / "bibledict_hf" / "hitchcock.jsonl"):
        rec = json.loads(line)
        meaning = "; ".join(rec["definitions"]).strip()
        for eid in by_name.get(key(rec["term"]), ()):
            if kinds[eid] in ("person", "place") and meaning:
                rows.append(("entity", eid, "hitchcock", "en", rec["term"], meaning, NOTES["hitchcock"], None))
                report["hitchcock: name meaning"] += 1

    g.execute("DELETE FROM descriptions WHERE source IN ('smith', 'isbe', 'hitchcock')")
    g.executemany("INSERT OR REPLACE INTO descriptions VALUES (?,?,?,?,?,?,?,?)", rows)
    g.commit()
    for k in sorted(report):
        print(f"  {k:<52} {report[k]}")
    if "--report" in sys.argv:
        name = {i: (a, br) for i, a, br in g.execute("SELECT id, name_en, brief FROM entities")}
        for kind, eid, source, _, title, text, _, _ in rows:
            if kind == "entity" and source != "hitchcock":
                print(f"{source:<6} {eid[:34]:<34} {(name[eid][1] or '')[:40]:<40} <- {title[:24]:<24} {' '.join(text.split())[:90]}")


if __name__ == "__main__":
    main()
