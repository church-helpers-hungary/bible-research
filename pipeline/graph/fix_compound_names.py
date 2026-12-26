#!/usr/bin/env python3
"""Hungarian names of compound places and people (2026-11-18): "Paddan-Arám" was stored as "Arám",
"Timnat-Szerah" as "TimnatSzerah".

hungarian_names.py takes a name from the Hungarian words aligned to the entity's Strong's number. For
compound names that went wrong two ways: the RK2011 source had lost the hyphen ("TimnatSzerahot",
fixed in the text by pipeline/v2db/fix_rk2011_hyphens.py), and some verses align only one part ("Arám" of
Paddan-Arám), which then won the count. Here, for every entity whose English name has a hyphen and
whose Hungarian name has none:
  1. a capital inside the name is a lost hyphen: "BaalPerácim" -> "Baal-Perácim";
  2. else the hyphenated words of its own verses (RÚF, RK2011, EFO, UF) that hold the current name
     ("Paddan-Arámban" holds "Arám") and look like the English name more than the current name does;
     their dictionary form by hungarian_names.choose ("Paddan-Arámban", "Paddan-Arámba" -> "Paddan-Arám").
Names the Hungarian Bible writes as one word ("Bétsemes", "Benhadad") have no hyphenated form in the
text and stay. Updates entities.name_hu and entity_names_hu (how = compound ...); then run
pipeline/graph/sync_names_neo4j.py. No model.

Usage:  python3 pipeline/graph/fix_compound_names.py [--dry]
"""
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from hungarian_names import ENDINGS, fold, is_form_of, near  # noqa: E402

BIBLE = HERE.parent / "v2db/out/bible_v2_plan.sqlite"
TRANSLATIONS = ("ruf", "rk2011", "efo", "uf")
LOST = re.compile(r"(?<=[a-záéíóöőúüű])(?=[A-ZÁÉÍÓÖŐÚÜŰ])")
HYPHENED = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)+")


def stem_of(words: Counter, en: str) -> str:
    """The dictionary form that the most of the forms are case endings of: "Paddan-Arám" for
    "Paddan-Arámba", "-ból", "-ban" (not "Paddan-Arámba", which only "-ban" would extend)."""
    stems = set(words)
    for w in words:
        for e in ENDINGS:
            if w.endswith(e) and len(w) - len(e) >= 3:
                stems.add(w[:-len(e)])
    # most forms covered; then closest to the English name (one form: "Asterót-Karnaimban" ->
    # "Asterót-Karnaim" / Ashteroth-karnaim; "Rabbat-Ammón" stays, its "-n" is no ending here)
    score = lambda st: (sum(n for f, n in words.items() if is_form_of(f, st)), round(near(st, en), 3), st in words)
    return max(stems, key=score)


def main():
    dry = "--dry" in sys.argv
    g = sqlite3.connect(HERE / "out" / "graph.sqlite")
    b = sqlite3.connect(BIBLE)
    rows = [r for r in g.execute("SELECT id, name_en, name_hu FROM entities WHERE kind IN ('person', 'place') "
                                 "AND name_hu NOT LIKE '%-%' AND name_hu <> ''")
            # a hyphenated English name, or one the Hungarian name does not contain ("Paddan" / "Arám")
            if "-" in r[1] or (LOST.search(r[2]) or fold(r[1].split()[0]) not in fold(r[2]) and near(r[2], r[1]) < 0.5)]
    fixes = []
    for eid, en, hu in rows:
        if LOST.search(hu):
            fixes.append((eid, en, hu, LOST.sub("-", hu), "compound: lost hyphen"))
            continue
        words = Counter()
        for t in TRANSLATIONS:                      # RÚF and RK2011 spellings first; the others only without them
            for (osis,) in g.execute("SELECT DISTINCT osis_id FROM verse_entities WHERE entity_id = ?", (eid,)):
                for (text,) in b.execute("SELECT text FROM verses WHERE osis_id = ? AND translation_id = ?", (osis, t)):
                    for w in HYPHENED.findall(text or ""):
                        # it holds the current name, and the English name when that has no hyphen
                        if w[:1].isupper() and fold(hu) in fold(w) and ("-" in en or fold(en.split()[0]) in fold(w)):
                            words[w] += 1
            if words and t == "rk2011":
                break
        if not words:
            continue
        # only the words closest to the English name ("Aram-Maakába", not "Aram-Naharaimba", for Aram-maacah)
        best = max(near(w, en) for w in words)
        words = Counter({w: n for w, n in words.items() if near(w, en) >= best - 0.1})
        name, how = stem_of(words, en), "stem of its forms"
        if name and "-" in name and near(name, en) > near(hu, en):
            fixes.append((eid, en, hu, name, f"compound: {how} of {dict(words.most_common(4))}"))
    for eid, en, hu, new, how in fixes:
        print(f"  {en:28} {hu:16} -> {new:24} {how[:90]}")
    print(f"{len(rows)} hyphenated English names without a hyphen in Hungarian; {len(fixes)} fixed")
    if dry:
        return
    g.executemany("UPDATE entities SET name_hu = ? WHERE id = ?", [(f[3], f[0]) for f in fixes])
    g.executemany("UPDATE entity_names_hu SET name_hu = ?, how = ? WHERE entity_id = ?", [(f[3], f[4], f[0]) for f in fixes])
    g.commit()


if __name__ == "__main__":
    main()
