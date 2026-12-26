#!/usr/bin/env python3
"""Correct the Hungarian NAME glosses of the lexicon (the word shown for a Strong's number).

The name glosses (gloss_hu_source = 'name') were one surface form per Strong's number, taken
from the alignment: often inflected ("Gátba", "Sémet", "Rómát") and blind to a number that
stands for different Hungarian names (G2455 Ἰούδας = "Júdás" the apostle AND "Júda" the
patriarch - the gloss said only "Júda").

For each such Strong's number, every RK2011 word aligned to it (confidence >= 0.8, capitalised)
is grouped under its dictionary form with the rules of hungarian_names.py; the gloss becomes the
dictionary form(s) that carry at least 15 % of the occurrences (and at least 3), commonest first,
joined by "; " - e.g. G2455 -> "Júdás; Júda". A gloss is changed only when the evidence is at
least 3 occurrences. No model.

Writes the lexicon table of pipeline/v2db/out/bible_v2_plan.sqlite and of the compact database the local
API reads; the old glosses are kept in table `lexicon_name_gloss_old`. The Cloudflare D1 copy is
NOT touched (pipeline/scripts/d1_sync_lexicon.py does that).

Usage:  python3 pipeline/graph/fix_name_glosses.py [--dry]
"""
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from hungarian_names import BIBLE, MIN_CONF, STOP, clean, is_form_of, fold, lcp, ENDINGS, LONG   # noqa: E402

COMPACT = HERE.parent / "v2db/out/bible_v2_int_compact.sqlite"


def stems(forms: Counter):
    """[(dictionary form, occurrences)] for the surface forms of one Strong's number."""
    ends = {fold(e) for e in ENDINGS}
    names = sorted(forms, key=lambda s: (len(s), s))
    groups = {}                                   # stem -> count
    owner = {}
    for f in names:                               # shortest first: a stem is seen before its inflections
        home = next((s for s in groups if is_form_of(f, s)), None)
        if home is None:
            groups[f] = 0
            home = f
        owner[f] = home
        groups[home] += forms[f]
    # a group whose stem is itself only an inflected form: "Rómát", "Rómában" with no "Róma" attested
    out = Counter()
    members = defaultdict(list)
    for f, s in owner.items():
        members[s].append(f)
    merged = {}
    safe = {fold(e) for e in """nak nek ban ben ba be ból ből ra re ról ről tól től hoz hez höz val vel
                                 ot et öt at t ig nál nél ért""".split()}
    for s in list(groups):
        for t in list(groups):
            if s != t and s not in merged and t not in merged:
                p = lcp([s, t])
                if len(p) >= 3 and all(fold(x[len(p):]).lstrip("-") in safe for x in (s, t)) and p not in groups:
                    q = p[:-1] + LONG[p[-1]] if p[-1] in LONG else p
                    merged[s] = merged[t] = q
    for s, n in groups.items():
        out[merged.get(s, s)] += n
    return out.most_common()


def main():
    b = sqlite3.connect(BIBLE)
    glosses = {s: g for s, g in b.execute("SELECT strong, gloss_hu FROM lexicon WHERE gloss_hu_source='name'")}
    forms = defaultdict(Counter)
    for (words,) in b.execute("SELECT words FROM verse_alignments WHERE translation_id='rk2011'"):
        for w in json.loads(words):
            if len(w) > 1 and w[1] in glosses and (len(w) < 5 or w[4] is None or w[4] >= MIN_CONF):
                s = clean(w[0])
                if s[:1].isupper() and s.lower() not in STOP and len(s) >= 2:
                    forms[w[1]][s] += 1
    changes = []
    plain = lambda x: fold(x).replace("-", "")
    for strong, old in glosses.items():
        if old.isupper() or old in ("Isten", "Úr"):                   # "ÚR", "Isten": possessive forms, not names
            continue
        st = stems(forms.get(strong, Counter()))
        total = sum(n for _, n in st)
        if total < 3 or not st:
            continue
        share = dict(st)
        top, top_n = st[0]
        first = old
        if old != top and share.get(old, 0) < 0.15 * total:
            if is_form_of(old, top):                                  # "Gátba" -> "Gát"
                first = top
            elif top_n >= 5 and top_n >= 0.6 * total and plain(top).startswith(plain(old)):
                first = top                                           # "Nebukad" -> "Nebukadneccar"
        if plain(first) == plain(old):
            first = old                                               # same letters: keep the gloss's accents
        names = [first]
        for name, n in st:                                            # a second, really different name
            if name == first or n < 5 or n < 0.15 * total or len(names) >= 3 or share.get(first, 0) < 3:
                continue
            if any(name == x + k for x in names for k in ("k", "ok", "ek", "ök", "ak")):
                continue                                              # a plural ("Baalok")
            if any(plain(name) == plain(x) or name.startswith(x + "-") or x.startswith(name + "-") for x in names):
                continue
            names.append(name)
        if len(names) > 1:                                            # commonest first
            names.sort(key=lambda x: -share.get(x, 0))
        new = "; ".join(names)
        if new != old:
            changes.append((strong, old, new, dict(forms[strong].most_common(6))))
    print(f"{len(glosses)} name glosses, {len(changes)} to change")
    if "--dry" in sys.argv:
        return changes
    for path in (BIBLE, COMPACT):
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE IF NOT EXISTS lexicon_name_gloss_old (strong TEXT PRIMARY KEY, gloss_hu TEXT)")
        db.executemany("INSERT OR IGNORE INTO lexicon_name_gloss_old VALUES (?,?)", [(c[0], c[1]) for c in changes])
        db.executemany("UPDATE lexicon SET gloss_hu = ? WHERE strong = ?", [(c[2], c[0]) for c in changes])
        db.commit()
        print(f"  updated {path.name}")
    return changes


if __name__ == "__main__":
    main()
