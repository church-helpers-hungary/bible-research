#!/usr/bin/env python3
"""Step 1 of the Hungarian gloss job. Runs locally: parsing only, no model.

Reads   pipeline/v2db/out/bible_v2_int_compact.sqlite   lexicon, strong_index
        pipeline/v2db/out/alignments/*.json.gz          how RK2011 / Károli 1908 / BSB render each word
Writes  pipeline/glosses/work/evidence.jsonl            one line per word that goes to the model
        pipeline/glosses/work/batches/full_NNNN.txt     the same, 20 entries per file, most frequent first
        pipeline/glosses/work/batches/pilot_NNNN.txt    300-word pilot (100 frequent, 100 middle, 100 once-only)
        pipeline/glosses/work/names.json                names taken straight from RK2011 (no model needed)

A batch file is exactly the text placed after pipeline/glosses/prompt.md in one request.
"""
from __future__ import annotations

import gzip
import json
import random
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "v2db" / "out" / "bible_v2_int_compact.sqlite"
ALIGN = ROOT / "v2db" / "out" / "alignments"
WORK = Path(__file__).resolve().parent / "work"
BATCH_SIZE = 20
DEF_CHARS = 600
TOP_FORMS = 8


def plain(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c)).lower()


def renderings(tid: str) -> dict[str, Counter]:
    """{strong: Counter(surface word as printed)} from links both methods agreed on (or BSB's own tags)."""
    with gzip.open(ALIGN / f"{tid}.json.gz", "rt", encoding="utf-8") as f:
        al = json.load(f)
    out: dict[str, Counter] = defaultdict(Counter)
    for rows in al.values():
        for i, r in enumerate(rows):
            if r[1] and r[4] >= 0.8:
                w = re.sub(r"^\W+|\W+$", "", r[0].split()[-1])
                if w:
                    out[r[1]][(w, i == 0)] += 1          # remember if it was the first word of the verse
    return out


def lowered(c: Counter) -> Counter:
    out: Counter = Counter()
    for (w, _), n in c.items():
        out[w.lower()] += n
    return out


def name_form(c: Counter) -> str | None:
    """Hungarian form of a proper name: the word must be capitalised away from the start of a verse in
    at least 80% of its uses; then the shortest form of the most frequent stem (nominative is shortest)."""
    mid = Counter()
    for (w, first), n in c.items():
        if not first:
            mid[w] += n
    total = sum(mid.values())
    if total < 2 or sum(n for w, n in mid.items() if w[:1].isupper()) < 0.8 * total:
        return None
    stems: dict[str, Counter] = defaultdict(Counter)
    for w, n in mid.items():
        stems[plain(w)[:4]][w] += n
    best = max(stems.values(), key=lambda s: sum(s.values()))
    return min(best, key=lambda w: (len(w), -best[w]))


def main():
    con = sqlite3.connect(DB)
    occ = dict(con.execute("SELECT strong, occurrences FROM strong_index"))
    lex = [r for r in con.execute("SELECT strong, lemma, translit, gloss_en, def_en FROM lexicon") if r[0] in occ]
    con.close()
    rk, k08, bsb = renderings("rk2011"), renderings("karoli1908"), renderings("bsb")

    names, entries = {}, []
    for strong, lemma, translit, gloss_en, def_en in lex:
        if (gloss_en or " ")[0].isupper():
            form = name_form(rk[strong])
            if form:
                names[strong] = form
                continue
        fmt = lambda c: ", ".join(f"{w}×{n}" for w, n in lowered(c[strong]).most_common(TOP_FORMS)) or "–"
        definition = re.sub(r"<[^>]+>", " ", def_en or "")
        definition = re.sub(r"\s+", " ", definition)[:DEF_CHARS]
        text = (f"### {strong} | {lemma} ({translit}) | occurs {occ[strong]}×\n"
                f"EN: {gloss_en}\nDEF: {definition}\n"
                f"RK2011: {fmt(rk)}\nKároli: {fmt(k08)}\nBSB: {fmt(bsb)}\n")
        entries.append({"strong": strong, "occurrences": occ[strong], "lemma": lemma, "gloss_en": gloss_en,
                        "rk2011": [w for w, _ in lowered(rk[strong]).most_common(TOP_FORMS)],
                        "karoli": [w for w, _ in lowered(k08[strong]).most_common(TOP_FORMS)], "text": text})
    entries.sort(key=lambda e: (-e["occurrences"], e["strong"]))

    (WORK / "batches").mkdir(parents=True, exist_ok=True)
    for old in (WORK / "batches").glob("*.txt"):
        old.unlink()
    with open(WORK / "evidence.jsonl", "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    (WORK / "names.json").write_text(json.dumps(names, ensure_ascii=False, indent=0), encoding="utf-8")

    def write(prefix, items):
        for b in range(0, len(items), BATCH_SIZE):
            chunk = items[b:b + BATCH_SIZE]
            (WORK / "batches" / f"{prefix}_{b // BATCH_SIZE + 1:04d}.txt").write_text(
                "\n".join(e["text"] for e in chunk), encoding="utf-8")
        return (len(items) + BATCH_SIZE - 1) // BATCH_SIZE

    n_full = write("full", entries)
    rnd = random.Random(2026)
    frequent = [e for e in entries if e["occurrences"] >= 100]
    middle = [e for e in entries if 5 <= e["occurrences"] < 100]
    once = [e for e in entries if e["occurrences"] == 1]

    def half_half(pool, n):                       # half Greek, half Hebrew
        g = [e for e in pool if e["strong"][0] == "G"]
        h = [e for e in pool if e["strong"][0] == "H"]
        return rnd.sample(g, min(n // 2, len(g))) + rnd.sample(h, min(n - n // 2, len(h)))

    pilot = half_half(frequent, 100) + half_half(middle, 100) + half_half(once, 100)
    n_pilot = write("pilot", pilot)

    chars = sum(len(e["text"]) for e in entries)
    print(f"words for the model: {len(entries):,} in {n_full} batches ({chars:,} characters of evidence)")
    print(f"pilot: {len(pilot)} words in {n_pilot} batches")
    print(f"names taken from RK2011 without a model: {len(names):,}")
    print(f"written to {WORK}")


if __name__ == "__main__":
    main()
