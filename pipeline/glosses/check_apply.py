#!/usr/bin/env python3
"""Step 3 of the Hungarian gloss job: check the model's answers, list what a person should review,
and (with --apply) write the glosses into the local databases. Runs locally: no model.

    python3 pipeline/glosses/check_apply.py                       # check pilot + full answers in work/out
    python3 pipeline/glosses/check_apply.py --out out_flash       # a different answers folder
    python3 pipeline/glosses/check_apply.py --apply               # also update pipeline/v2db/out/bible_v2_*.sqlite

Writes  pipeline/glosses/work/review.csv     every answered word with its tier and flags, most frequent first
        pipeline/glosses/work/usage_hu.json  (--apply) the previous alignment-derived wording, kept for later

Tiers   A  a headword shares its stem with a word RK2011 or Károli really uses
        B  no shared stem (may still be right: a different but correct word, or a rare word)
Flags   uncertain   the model said so
        ending      a headword looks inflected (case ending / possessive)
        frequent    tier B on a word with 20+ occurrences - look at these first
        missing     no answer for this word yet

Corrections: put them in pipeline/glosses/reviewed.csv (columns: strong,headwords - headwords separated
by ';'). They override the model and are stored with source "reviewed".
Sources written to lexicon.gloss_hu_source: "reviewed", "gemini", "name" (taken from RK2011).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import sys
import unicodedata
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROOT = HERE.parent
WORK = HERE / "work"
DBS = ROOT / "v2db" / "out"
ENDINGS = re.compile(r"(ból|ből|nak|nek|val|vel|ban|ben|hoz|hez|höz|tól|től|ról|ről|ért|ját|jét|unk|ünk|tok|tek|tök)$")


def plain(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c)).lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    evidence = {}
    with open(WORK / "evidence.jsonl", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            evidence[e["strong"]] = e
    names = json.loads((WORK / "names.json").read_text(encoding="utf-8"))
    # Every answer file is validated against the batch it answers (same check the API runner applies),
    # so files written by hand or by an agent session are held to the same format.
    from run_gemini import expected_ids, parse_answer
    answers, bad = {}, []
    for path in sorted((WORK / args.out).glob("*.json"), key=lambda p: (p.stem.startswith("full_"), p.stem)):
        if path.name.startswith("_"):
            continue
        batch = WORK / "batches" / f"{path.stem}.txt"
        try:
            rows = parse_answer(path.read_text(encoding="utf-8"), expected_ids(batch.read_text(encoding="utf-8")))
        except (OSError, ValueError) as e:
            bad.append(f"{path.name}: {e}")
            continue
        for row in rows:
            answers[row["strong"]] = row            # a full_ answer replaces a pilot_ one
    if bad:
        print(f"{len(bad)} answer file(s) rejected - fix or delete them and run the batch again:")
        for b in bad[:20]:
            print("   " + b)
    reviewed = {}
    if (HERE / "reviewed.csv").exists():
        with open(HERE / "reviewed.csv", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                hw = [h.strip() for h in (r.get("headwords") or "").split(";") if h.strip()]
                if r.get("strong") and hw:
                    reviewed[r["strong"].strip()] = hw
    notes_ov = {}
    if (HERE / "notes_overrides.json").exists():
        notes_ov = json.loads((HERE / "notes_overrides.json").read_text(encoding="utf-8"))

    rows, counts = [], Counter()
    for strong, e in evidence.items():
        a = answers.get(strong)
        flags = []
        if not a:
            counts["missing"] += 1
            rows.append([strong, e["occurrences"], e["lemma"], e["gloss_en"], "", "", "missing", "", "; ".join(e["rk2011"][:5])])
            continue
        used = [plain(w) for w in e["rk2011"] + e["karoli"]]
        # every word of every headword counts ("tábort üt" matches "tábort"); short Hungarian words
        # (hit, bűn, nép, tíz, juh) are compared on 3 letters, longer ones on 4
        words = [plain(w.strip("-,()")) for h in a["headwords"] for w in h.split()]
        tier = "A" if any((len(w) >= 3 and u.startswith(w[:4])) or (len(w) == 2 and u == w)
                          for w in words for u in used) else "B"
        if a["uncertain"]:
            flags.append("uncertain")
        # "ending": a one-word headword that is letter for letter an inflected form the translation uses
        # (szívedből, parancsolatait) - not any word that merely ends like a case ending (nemrégiben)
        singles = [plain(h) for h in a["headwords"] if len(h.split()) == 1]
        if a["kind"] == "word" and any(h in used and ENDINGS.search(h) and len(h) > 6 for h in singles):
            flags.append("ending")
        if tier == "B" and e["occurrences"] >= 20 and a["kind"] == "word":
            flags.append("frequent")
        counts["tier " + tier] += 1
        for fl in flags:
            counts[fl] += 1
        rows.append([strong, e["occurrences"], e["lemma"], e["gloss_en"], "; ".join(a["headwords"]), tier,
                     " ".join(flags), notes_ov.get(strong, a["note"]), "; ".join(e["rk2011"][:5])])
    rows.sort(key=lambda r: -r[1])
    with open(WORK / "review.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["strong", "occurrences", "lemma", "gloss_en", "headwords", "tier", "flags", "note", "rk2011_uses"])
        w.writerows(rows)
    answered = len(evidence) - counts["missing"]
    print(f"words sent to the model: {len(evidence):,} | answered: {answered:,} | names from RK2011: {len(names):,} "
          f"| human corrections: {len(reviewed):,}")
    print("  " + " | ".join(f"{k}: {v:,}" for k, v in sorted(counts.items())))
    print(f"review list: {WORK / 'review.csv'}")

    if not args.apply:
        return
    final = {s: (n, "name") for s, n in names.items()}
    final.update({s: ("; ".join(a["headwords"]), "gemini") for s, a in answers.items()})
    final.update({s: ("; ".join(hw), "reviewed") for s, hw in reviewed.items()})
    previous = {}
    for path in sorted(DBS.glob("bible_v2_*.sqlite")):
        con = sqlite3.connect(path)
        cols = [r[1] for r in con.execute("PRAGMA table_info(lexicon)")]
        key = "strong" if "strong" in cols else cols[0]
        has_src = "gloss_hu_source" in cols
        n = 0
        for strong, old, src in con.execute(
                f"SELECT {key}, gloss_hu, {'gloss_hu_source' if has_src else 'NULL'} FROM lexicon").fetchall():
            if strong not in final:
                continue
            if src == "aligned" and old:
                previous.setdefault(strong, old)
            gloss, source = final[strong]
            if has_src:
                con.execute(f"UPDATE lexicon SET gloss_hu=?, gloss_hu_source=? WHERE {key}=?", (gloss, source, strong))
            else:
                con.execute(f"UPDATE lexicon SET gloss_hu=? WHERE {key}=?", (gloss, strong))
            n += 1
        con.commit()
        con.close()
        print(f"updated {path.name}: {n:,} lexicon rows")
    if previous:
        (WORK / "usage_hu.json").write_text(json.dumps(previous, ensure_ascii=False, indent=0), encoding="utf-8")
        print(f"previous RK2011 wording kept for {len(previous):,} words in {WORK / 'usage_hu.json'}")
    print("Note: the cloud database (D1) is not touched. Its lexicon rows need a separate update once reviewed.")


if __name__ == "__main__":
    main()
