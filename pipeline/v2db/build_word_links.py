#!/usr/bin/env python3
"""`word_links` for the Rust v2 Worker: Old and New Testament words joined through the Septuagint.

Abbott-Smith's Greek lexicon (public domain, already the Greek `def_en` in `lexicon`) opens many
entries with "[in LXX for אֵל, גִּבּוֹר, ...]": the Hebrew words the Greek Old Testament translates
with this Greek word. Each Hebrew word is matched to a Hebrew lexicon entry by its lemma:

  * exact (with vowel points) -> sure link
  * only without vowel points -> the commonest such entry, marked `uncertain`

Both directions are stored, so a Hebrew word lists the Greek words it was translated with:

    word_links(id INTEGER PRIMARY KEY, links TEXT)
      id     Strong id (G: 1,000,000 + n, H: 2,000,000 + n)
      links  JSON [{strong, lemma, translit, gloss_hu, gloss_en, occurrences, uncertain}], commonest first

Writes the D1 mirror only (never the source database), and a CSV of all pairs for the graph:

    python3 pipeline/v2db/build_word_links.py [--db pipeline/v2db/out/bible_v2_d1_mirror.sqlite]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import unicodedata as u
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEB = re.compile(r"[֐-׿]+(?:[֐-׿ ]*[֐-׿])?")
LXX = re.compile(r"\[\s*(?:in\s+)?LXX[^\]]*?\bfor\b([^\]]*)\]")


def nfc(s: str) -> str:
    return u.normalize("NFC", s or "").strip()


def bare(s: str) -> str:
    """Consonants only: no vowel points or accents."""
    return "".join(c for c in u.normalize("NFD", s) if u.category(c) != "Mn").replace(" ", "")


def sid(strong: str) -> int:
    n = int(re.sub(r"\D", "", strong))
    return (1_000_000 if strong[0] == "G" else 2_000_000) + n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "v2db" / "out" / "bible_v2_d1_mirror.sqlite"))
    ap.add_argument("--csv", default=str(ROOT / "v2db" / "out" / "word_links.csv"))
    args = ap.parse_args()
    if Path(args.db).name == "bible_v2_int_compact.sqlite":
        raise SystemExit("refusing to modify the source database")
    con = sqlite3.connect(args.db)

    occ = {s: n for s, n in con.execute(
        "SELECT l.strong, coalesce(i.occurrences, 0) FROM lexicon l LEFT JOIN strong_index i ON i.id = l.id")}
    mt = dict(con.execute("SELECT id, gloss_mt FROM word_hu WHERE gloss_mt <> ''"))
    info = {}
    exact: dict[str, list[str]] = {}
    loose: dict[str, list[str]] = {}
    for i, strong, lemma, translit, gloss_en, gloss_hu in con.execute(
            "SELECT id, strong, lemma, translit, gloss_en, gloss_hu FROM lexicon"):
        info[strong] = {"strong": strong, "lemma": lemma, "translit": translit or "",
                        "gloss_hu": gloss_hu or mt.get(i) or "", "gloss_en": gloss_en or "",
                        "occurrences": occ.get(strong, 0)}
        if strong.startswith("H") and lemma:
            exact.setdefault(nfc(lemma), []).append(strong)
            loose.setdefault(bare(lemma), []).append(strong)

    pairs: dict[tuple[str, str], bool] = {}  # (greek, hebrew) -> uncertain
    n_greek = n_linked = n_words = n_missing = 0
    for g, d in con.execute("SELECT strong, def_en FROM lexicon WHERE strong LIKE 'G%' AND def_en LIKE '%LXX%'"):
        m = LXX.search(d or "")
        if not m:
            continue
        n_greek += 1
        found = False
        for w in HEB.findall(m.group(1)):
            n_words += 1
            c = exact.get(nfc(w))
            sure = bool(c)
            c = c or loose.get(bare(w))
            if not c:
                n_missing += 1
                continue
            h = max(c, key=lambda s: occ.get(s, 0))
            unc = not sure or len(c) > 1
            pairs[(g, h)] = pairs.get((g, h), True) and unc
            found = True
        n_linked += found

    links: dict[str, list[dict]] = {}
    for (g, h), unc in pairs.items():
        links.setdefault(g, []).append({**info[h], "uncertain": unc})
        links.setdefault(h, []).append({**info[g], "uncertain": unc})
    con.execute("DROP TABLE IF EXISTS word_links")
    con.execute("CREATE TABLE word_links (id INTEGER PRIMARY KEY, links TEXT)")
    con.executemany("INSERT INTO word_links VALUES (?, ?)", [
        (sid(s), json.dumps(sorted(v, key=lambda x: (x["uncertain"], -x["occurrences"])), ensure_ascii=False))
        for s, v in links.items()])
    con.commit()
    with open(args.csv, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["greek", "hebrew", "uncertain"])
        for (g, h), unc in sorted(pairs.items()):
            w.writerow([g, h, int(unc)])
    print(f"greek entries with an LXX list {n_greek}, linked {n_linked}; hebrew words {n_words}, "
          f"unmatched {n_missing}; pairs {len(pairs)} (uncertain {sum(pairs.values())}); rows {len(links)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
