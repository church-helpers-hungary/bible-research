#!/usr/bin/env python3
"""Hungarian names for people, places and groups, one per ENTITY (not one per Strong's number).

Before: `entities.name_hu` was the lexicon's name gloss of the Strong's number, so every bearer
of G2455 was "Júda" (also Judas Iscariot), and names came in whatever case the gloss had
("Mátyást", "Évának"). Entities whose Strong's number had no name gloss had no Hungarian name.

Now, for each entity: the words that carry its Strong's number in ITS OWN verses are collected
from the aligned Hungarian translations (RK2011 first, then RUF, EFO, UF), and the dictionary
form is chosen:
  1. the form that the other forms are case endings of ("Júdás" <- "Júdásnak", "Júdást");
  2. else the common beginning of the forms ("Mátyást", "Mátyásra" -> "Mátyás"; "Évának", "Évát"
     -> "Éva": a final á/é that only appears before endings is shortened);
  3. a single inflected form loses its ending only when the English name shows it is an ending
     ("Matuzsálemet" / Methuselah -> "Matuzsálem"; "Lót" / Lot stays).
Fallbacks: the old per-Strong's name, then the lexicon's Hungarian gloss of the word (common nouns
such as "fáraó", "szombat"). No model. Writes `entities.name_hu` and the table `entity_names_hu`
(entity_id, name_hu, how, forms) in pipeline/graph/out/graph.sqlite; run after build_graph_tables.py.

Usage:  python3 pipeline/graph/hungarian_names.py [--dry]
"""
import difflib
import json
import re
import sqlite3
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BIBLE = HERE.parent / "v2db/out/bible_v2_plan.sqlite"
TRANSLATIONS = ["rk2011", "ruf", "efo", "uf"]
MIN_CONF = 0.8
ENDINGS = set("""nak nek hoz hez höz ban ben ból ből ról ről tól től val vel ra re ba be on en ön n ig ért
                 ot et öt at t é ék nál nél ig ként ul ül hoz nak ot i ék éhoz ének ét éval ével""".split())
STOP = set("""a az és de hogy mert ő ők én te mi ti is ha akkor így majd azután ekkor pedig azért innen ezután
              úr isten király fia fiai leánya ember""".split())
LONG = {"á": "a", "é": "e"}


def fold(s):
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def clean(surface):
    return re.sub(r"^[^\w]+|[^\w]+$", "", surface or "")


def is_form_of(form, stem):
    """Is `form` the word `stem` with a case ending (possibly after a lengthened final vowel)?"""
    if form == stem:
        return True
    if form.startswith(stem) and fold(form[len(stem):]).lstrip("-") in {fold(e) for e in ENDINGS}:
        return True
    if stem and stem[-1] in "ae":
        long = stem[:-1] + {"a": "á", "e": "é"}[stem[-1]]
        if form.startswith(long) and form[len(long):] in ENDINGS:
            return True
    return False


def lcp(words):
    p = words[0]
    for w in words[1:]:
        while not w.startswith(p):
            p = p[:-1]
    return p


def near(a, b):
    return difflib.SequenceMatcher(None, fold(a), fold(b)).ratio()


def choose(forms: Counter, name_en: str):
    """(name, how, attested) from the counted surface forms of one entity."""
    if not forms:
        return None, None, False
    total = sum(forms.values())
    ends = {fold(e) for e in ENDINGS}
    if len(forms) > 1:
        # every form is the same beginning + a case ending ("Rómában", "Rómába", "Rómát" -> "Róma")
        p = lcp(list(forms))
        if len(p) >= 3 and all(f == p or fold(f[len(p):]).lstrip("-") in ends for f in forms):
            if p not in forms and p[-1] in LONG:
                p = p[:-1] + LONG[p[-1]]
            return p, "common beginning", p in forms
    best = max(forms, key=lambda s: (sum(n for f, n in forms.items() if is_form_of(f, s)), -len(s)))
    cover = sum(n for f, n in forms.items() if is_form_of(f, best))
    if len(forms) > 1 and cover >= 0.6 * total and cover > forms[best]:
        return best, "stem of its forms", True
    if len(forms) > 1 and cover >= 0.6 * total:
        return best, "most common form", True
    form = forms.most_common(1)[0][0]
    # one inflected form: drop the ending only if that brings it closer to the English name
    # ("Matuzsálemet" / Methuselah -> "Matuzsálem", "Szeleukiába" / Seleucia -> "Szeleukia"; "Lót" / Lot stays)
    for end in sorted(ENDINGS, key=len, reverse=True):
        if form.endswith(end) and len(form) - len(end) >= 3:
            stem = form[:-len(end)]
            if stem[-1] in LONG:
                stem = stem[:-1] + LONG[stem[-1]]
            if name_en and near(stem, name_en) > near(form, name_en) + 0.02:
                return stem, "ending removed", False
    return form, "single form", True


def main():
    g = sqlite3.connect(HERE / "out" / "graph.sqlite")
    b = sqlite3.connect(BIBLE)
    ents = {r[0]: r for r in g.execute("SELECT id, kind, name_en, name_hu, strong FROM entities WHERE kind <> 'event'")}
    wanted = defaultdict(set)                      # osis -> {(entity, strong)}
    for osis, eid, strong in g.execute("SELECT osis_id, entity_id, strong FROM verse_entities WHERE via='name'"):
        wanted[osis].add((eid, strong))
    old = {i: r[3] for i, r in ents.items()}
    if g.execute("SELECT name FROM sqlite_master WHERE name='entity_names_hu'").fetchone():
        # a second run starts from the original per-Strong's names, not from its own output
        old.update({i: n for i, n in g.execute("SELECT entity_id, old_name FROM entity_names_hu")})
    gloss = {s: h for s, h in b.execute("SELECT strong, gloss_hu FROM lexicon WHERE gloss_hu IS NOT NULL AND gloss_hu <> ''")}

    forms = {t: defaultdict(Counter) for t in TRANSLATIONS}
    for t in TRANSLATIONS:
        for osis, words in b.execute("SELECT osis_id, words FROM verse_alignments WHERE translation_id=?", (t,)):
            want = wanted.get(osis)
            if not want:
                continue
            by_strong = defaultdict(list)
            for w in json.loads(words):
                if len(w) > 1 and w[1] and (len(w) < 5 or w[4] is None or w[4] >= MIN_CONF):
                    by_strong[w[1]].append(clean(w[0]))
            for eid, strong in want:
                for s in by_strong.get(strong, []):
                    if s[:1].isupper() and s.lower() not in STOP and len(s) >= 2:
                        forms[t][eid][s] += 1

    rows, how_count = [], Counter()
    for eid, (_, kind, name_en, _, strong) in ents.items():
        name = how = used = None
        attested = False
        for t in TRANSLATIONS:
            name, how, attested = choose(forms[t].get(eid, Counter()), name_en)
            if name:
                used = forms[t][eid]
                how = f"{how} ({t})"
                break
        prev = old.get(eid)
        lex = gloss.get(strong) if strong else None
        if lex and (";" in lex or len(lex) > 30 or near(lex, name_en or "") < 0.5):
            lex = None                                   # a meaning ("víz"), not a name
        if name and used:
            top = used.most_common(1)[0][0]
            weak = sum(used.values()) <= 2 or not attested
            if prev and prev != name and weak and is_form_of(top, prev):
                name, how = prev, f"old per-Strong's name (its form: {top})"            # "Júdáé" -> Júda
            elif prev and prev != name and weak and fold(prev) == fold(name):
                name, how = prev, "old per-Strong's name (same letters)"                # keep the attested accents
            elif prev and prev != name and weak and near(prev, name) < 0.6 \
                    and near(name, name_en or "") < near(prev, name_en or ""):
                name, how = prev, f"old per-Strong's name (new form is another name: {name})"   # Simeon / Niger
            elif lex and weak and len(lex) < len(top) and top.lower().startswith(lex.lower()):
                name, how = top[:len(lex)], f"lexicon gloss as stem (its form: {top})"  # "Fáraóra" -> Fáraó
            if lex and kind in ("other", "group", "being") and fold(lex) == fold(name) and lex != name:
                name, how = lex, "lexicon gloss (common noun)"                          # "Szombat" -> szombat
        if not name and prev:
            name, how = prev, "old per-Strong's name"
        if not name and lex:
            name, how = (lex[:1].upper() + lex[1:] if kind in ("person", "place") else lex), "lexicon gloss"
        how_count[re.sub(r" \(.*", "", how) if how else "none"] += 1
        rows.append((eid, name, how, json.dumps(dict(used.most_common(6)), ensure_ascii=False) if used else None, old.get(eid)))

    changed = [(ents[r[0]][2], r[4], r[1], r[2]) for r in rows if r[1] and r[4] and r[1] != r[4]]
    filled = sum(1 for r in rows if r[1] and not r[4])
    print(f"{len(rows)} entities: {sum(1 for r in rows if r[1])} have a Hungarian name "
          f"(before {sum(1 for r in rows if r[4])}); {filled} newly filled, {len(changed)} changed")
    for k, n in how_count.most_common():
        print(f"  {k:<26} {n}")
    if "--dry" in sys.argv:
        return rows, changed
    g.execute("DROP TABLE IF EXISTS entity_names_hu")
    g.execute("CREATE TABLE entity_names_hu (entity_id TEXT PRIMARY KEY, name_hu TEXT, how TEXT, forms TEXT, old_name TEXT)")
    g.executemany("INSERT INTO entity_names_hu VALUES (?,?,?,?,?)", rows)
    g.executemany("UPDATE entities SET name_hu = ? WHERE id = ?", [(r[1], r[0]) for r in rows])
    g.commit()
    return rows, changed


if __name__ == "__main__":
    main()
