#!/usr/bin/env python3
"""Repair the lexicon in every pipeline/v2db/out/bible_v2_*.sqlite. Runs locally: parsing only, no model.
Run after build_local_db.py and apply_alignments.py --patch.

1. Hungarian gloss. `gloss_hu` (source "llm") was for 13,187 entries not a translation but a list of
   words that co-occur in the same verses (σύ -> "titeket, jézus, mondom, mondta, isten"). Now:
     - the 137 entries that had a real gloss followed by "(co-occurring words)" keep the real gloss, source "llm"
     - otherwise: the Hungarian words RK2011 actually uses for that Strong's number, most frequent first,
       taken from the word alignment (links where both methods agreed; single-method links only
       when there is nothing else); source "aligned".
       These are inflected forms as printed, not dictionary headwords.
     - nothing reliable: NULL (the UI then shows the English gloss)
3. English gloss of the wrong homograph. Same cause as 2, but the words are spelled alike, so the
   headword is right and only the meaning is wrong (H1004 בַּיִת "place" instead of "house", H5483 "swallow"
   instead of "horse"). Decided by how the BSB actually renders the word.
2. Wrong headword. The source lexicon kept one row per Strong's number, but STEPBible splits some numbers
   (H7462a "House of Shepherds", H7462b רָעָה "to pasture") and the first one won. Where the headword does
   not match the lemma the tokens actually carry, the matching TBESH/TBESG row is used instead.
"""
from __future__ import annotations

import gzip
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "out"
RAW = ROOT.parent / "evaluation" / "experiments" / "data" / "raw"
MIN_CONF = 0.80
TOP_FORMS = 3


def plain(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if not unicodedata.combining(c)) \
        .replace("־", " ").strip().lower()


def aligned_glosses() -> dict[str, str]:
    """{strong: "word, word, word"} - how RK2011 renders each Strong's number.
    Inflected forms are grouped by their first 5 letters (irigységből, irigykedik -> one group), a
    link both methods agreed on counts 1, a single-method link 0.5. Shown: up to TOP_FORMS groups that
    reach half the weight of the strongest one (so one-off stray links drop out), each by its most
    frequent, then shortest, form."""
    with gzip.open(OUT / "alignments" / "rk2011.json.gz", "rt", encoding="utf-8") as f:
        al = json.load(f)
    groups: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for rows in al.values():
        for r in rows:
            if r[1] and r[4] >= 0.55:
                w = re.sub(r"^\W+|\W+$", "", r[0].split()[-1]).lower()
                if w:
                    groups[r[1]][plain(w)[:5]][w] += 1.0 if r[4] >= MIN_CONF else 0.5
    out = {}
    for strong, g in groups.items():
        ranked = sorted(g.values(), key=lambda c: -sum(c.values()))
        top = sum(ranked[0].values())
        keep = [c for c in ranked[:TOP_FORMS] if sum(c.values()) >= top * 0.5]
        out[strong] = ", ".join(min(c, key=lambda w: (-c[w], len(w), w)) for c in keep)
    return out


def real_glosses() -> dict[str, str]:
    """The genuine Hungarian glosses: source rows shaped 'gloss, gloss (co-occurring words)'.
    Read from the source lexicon, so the script can be re-run safely."""
    con = sqlite3.connect(ROOT.parent / "evaluation" / "experiments" / "data" / "processed" / "word_tokens.sqlite")
    out = {}
    for strong, hu in con.execute("SELECT strong, gloss_hu_llm FROM lexicon WHERE gloss_hu_llm IS NOT NULL"):
        m = re.match(r"([GH])0*(\d+)", strong)
        if m and "(" in hu and hu.endswith(")"):
            out[f"{m.group(1)}{m.group(2)}"] = hu.split("(")[0].strip().rstrip(",")
    con.close()
    return out


def clean_def(text: str) -> str:
    """Source definitions carry <br>, <i>, <b>, <ref> markup; the database holds plain text."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip()


def lexicon_variants() -> dict[str, list[tuple]]:
    """{base strong: [(lemma, translit, gloss, definition)]} for every suffixed/unsuffixed TBES row."""
    out = defaultdict(list)
    for name in ("TBESH.txt", "TBESG.txt"):
        for line in open(RAW / name, encoding="utf-8"):
            p = line.rstrip("\n").split("\t")
            m = re.match(r"^([GH])0*(\d+)[a-zA-Z]?$", p[0].strip()) if len(p) >= 8 else None
            if m:
                out[f"{m.group(1)}{m.group(2)}"].append((p[3].strip(), p[4].strip(), p[6].strip(), clean_def(p[7])))
    return out


EN_STOP = set("the a an of to and in is was for be it that his her my your their our with on by as at from not he "
              "she they you i we him them this these those are were has have had will shall".split())


def bsb_renderings() -> dict[str, Counter]:
    """{strong: Counter(English word)} from the BSB's own tags."""
    with gzip.open(OUT / "alignments" / "bsb.json.gz", "rt", encoding="utf-8") as f:
        al = json.load(f)
    out: dict[str, Counter] = defaultdict(Counter)
    for rows in al.values():
        for r in rows:
            w = re.sub(r"\W", "", r[0]).lower()
            if r[1] and w and w not in EN_STOP:
                out[r[1]][w] += 1
    return out


def fit(gloss: str, used: Counter) -> float:
    """Share of the BSB's renderings of a word that the English gloss accounts for."""
    gw = [w for w in re.findall(r"[a-z]+", gloss.lower()) if w not in EN_STOP and len(w) > 2]
    hit = sum(n for w, n in used.items() if any(w.startswith(g[:5]) or g.startswith(w[:5]) for g in gw))
    return hit / max(1, sum(used.values()))


def better_homograph(strong, lemma, gloss, variants, bsb):
    """STEPBible splits some numbers into words spelled alike (H5483a 'swallow', H5483m 'horse'); the
    source lexicon kept the first. If the stored English gloss accounts for under 5% of how the BSB
    renders the word and another variant with the same lemma accounts for 30% or more, return that one.
    A name-like variant (capitalised) only replaces a name-like gloss."""
    used = bsb.get(strong)
    if not used or sum(used.values()) < 3 or fit(gloss, used) >= 0.05:
        return None
    cands = [v for v in variants.get(strong, []) if plain(v[0]) == plain(lemma) and v[2] != gloss
             and (not v[2][:1].isupper() or gloss[:1].isupper())]
    if not cands:
        return None
    best = max(cands, key=lambda v: (fit(v[2], used), -len(v[2])))
    return best if fit(best[2], used) >= 0.30 else None


def main():
    bsb = bsb_renderings()
    glosses = aligned_glosses()
    real = real_glosses()
    variants = lexicon_variants()
    for path in sorted(OUT.glob("bible_v2_*.sqlite")):
        con = sqlite3.connect(path)
        cols = [r[1] for r in con.execute("PRAGMA table_info(lexicon)")]
        key = "strong" if "strong" in cols else cols[0]

        # ---- 1. Hungarian gloss
        stats = Counter()
        if "gloss_hu" in cols:
            has_src = "gloss_hu_source" in cols
            src_col = "gloss_hu_source" if has_src else "NULL"
            for strong, cur_src in con.execute(f"SELECT {key}, {src_col} FROM lexicon").fetchall():
                if cur_src in ("gemini", "name", "reviewed"):   # written by pipeline/glosses/check_apply.py - never overwrite
                    stats["kept (" + cur_src + ")"] += 1
                    continue
                if strong in real:
                    new, src = real[strong], "llm"
                elif strong in glosses:
                    new, src = glosses[strong], "aligned"
                else:
                    new, src = None, None
                stats[src or "none"] += 1
                if has_src:
                    con.execute(f"UPDATE lexicon SET gloss_hu=?, gloss_hu_source=? WHERE {key}=?", (new, src, strong))
                else:
                    con.execute(f"UPDATE lexicon SET gloss_hu=? WHERE {key}=?", (new, strong))

        # ---- 2. headword that does not match the tokens
        tcols = [r[1] for r in con.execute("PRAGMA table_info(verse_tokens)")]
        lem: dict[str, Counter] = defaultdict(Counter)
        for (js,) in con.execute(f"SELECT {tcols[-1]} FROM verse_tokens"):
            for t in json.loads(js):
                strong, lemma = (t[4], t[3]) if isinstance(t, list) else (t.get("strong"), t.get("lemma"))
                if strong:
                    lem[strong][plain(lemma)] += 1
        fixed = 0
        for strong, lemma in con.execute(f"SELECT {key}, lemma FROM lexicon").fetchall():
            if strong not in lem:
                continue
            want = lem[strong].most_common(1)[0][0]
            if plain(lemma) == want:
                continue
            hit = next((v for v in variants.get(strong, []) if plain(v[0]) == want), None)
            if not hit:
                continue
            sets = {"lemma": hit[0], "translit": hit[1], "gloss_en": hit[2], "def_en": hit[3],
                    "lemma_plain": plain(hit[0])}
            sets = {k: v for k, v in sets.items() if k in cols}
            con.execute(f"UPDATE lexicon SET {','.join(k + '=?' for k in sets)} WHERE {key}=?", (*sets.values(), strong))
            fixed += 1
        # ---- 3. English gloss of the wrong homograph
        regloss = 0
        if "gloss_en" in cols:
            for strong, lemma, gloss in con.execute(f"SELECT {key}, lemma, gloss_en FROM lexicon").fetchall():
                pick = better_homograph(strong, lemma, gloss or "", variants, bsb)
                if pick:
                    sets = {k: v for k, v in {"gloss_en": pick[2], "def_en": pick[3]}.items() if k in cols}
                    con.execute(f"UPDATE lexicon SET {','.join(k + '=?' for k in sets)} WHERE {key}=?",
                                (*sets.values(), strong))
                    regloss += 1
        # ---- 4. markup left in definitions by an earlier run of steps 2 and 3
        cleaned = 0
        if "def_en" in cols:
            for strong, d in con.execute(f"SELECT {key}, def_en FROM lexicon WHERE def_en LIKE '%<%'").fetchall():
                con.execute(f"UPDATE lexicon SET def_en=? WHERE {key}=?", (clean_def(d), strong))
                cleaned += 1
        # ---- 5. durable manual overrides (gloss_en / def_en)
        ov_path = Path(__file__).resolve().parent / "lexicon_overrides.json"
        ov_count = 0
        if ov_path.exists():
            overrides = json.loads(ov_path.read_text(encoding="utf-8"))
            for strong, vals in overrides.items():
                sets = {k: v for k, v in vals.items() if k in cols}
                if sets:
                    con.execute(f"UPDATE lexicon SET {','.join(k + '=?' for k in sets)} WHERE {key}=?",
                                (*sets.values(), strong))
                    ov_count += 1
        con.commit()
        con.close()
        print(f"{path.name}: definitions cleaned of markup {cleaned} | manual overrides {ov_count}")
        print(f"{path.name}: gloss_hu {dict(stats)} | headwords corrected {fixed} | English gloss switched to the fitting homograph {regloss}")


if __name__ == "__main__":
    main()
