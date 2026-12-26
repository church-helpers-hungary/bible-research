#!/usr/bin/env python3
"""Turn the GPU job's candidates into verse_alignments. Runs locally: arithmetic only, no model.

Reads   pipeline/alignment-gpu/input_bundle.json.gz          surfaces, real BSB tags, original tokens
        pipeline/alignment-gpu/output/candidates_<t>.json.gz  per word: neural + statistical candidate
Writes  pipeline/v2db/out/alignments/<t>.json.gz             {osis: [[surface, strong, token_pos, source, confidence]]}
        (with --patch) verse_alignments in every pipeline/v2db/out/bible_v2_*.sqlite

Sources:  "bsb" = the Berean interlinear's own tag (confidence 1.0)
          "m"   = machine alignment; confidence says how it was decided, see decide().

Usage:  python pipeline/v2db/apply_alignments.py [--patch] [--report]
"""
from __future__ import annotations

import gzip
import json
import sqlite3
import sys
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JOB = ROOT / "alignment-gpu"
OUT = Path(__file__).resolve().parent / "out"
ALIGN_DIR = OUT / "alignments"

SAME_MIN = 0.20  # both methods name the same Strong's number: enough if one of them reaches this
SOLO_N = 0.50    # encoder alone: the two words must pick each other, with at least this score
SOLO_S = 0.60    # statistics alone need this

# Function words of the translation. They may only be linked to a function word of the original
# (te -> σύ, az -> ὁ, nem -> לֹא), never to a noun or verb: BSB tags whole phrases ("[the] Lord",
# "is my shepherd"), which would otherwise give 'az' -> κύριος and 'én' -> רָעָה.
FUNCTION_WORDS = {
    "hu": set("""a az egy es s is hogy nem ne de mert vagy meg el ki be fel le ha mint pedig azert tehat hanem
        en te o mi ti ok engem teged ot minket titeket oket nekem neked neki nekunk nektek nekik ez azt ezt
        ezek azok aki ami akik amik akit amit amely amelyek volt van lesz e majd mar meg csak sem se ugy igy
        ott itt akkor most altal ra rajta nala tole vele benne obenne ahogy amint mikor amikor hat ime""".split()),
    "en": set("""a an the and of to in that is was for it with as be by on not he she they his her him them i
        you we me my our your this which or are were but from at so shall will unto thou thee thy thine ye
        hath have had has there their when who whom then if do did does doth am been being into out up no nor
        these those its us than upon also shalt wilt art hast""".split()),
}

BOOK_ORDER = ("Gen Exod Lev Num Deut Josh Judg Ruth 1Sam 2Sam 1Kgs 2Kgs 1Chr 2Chr Ezra Neh Esth Job Ps Prov Eccl "
              "Song Isa Jer Lam Ezek Dan Hos Joel Amos Obad Jonah Mic Nah Hab Zeph Hag Zech Mal Matt Mark Luke "
              "John Acts Rom 1Cor 2Cor Gal Eph Phil Col 1Thess 2Thess 1Tim 2Tim Titus Phlm Heb Jas 1Pet 2Pet "
              "1John 2John 3John Jude Rev").split()


def norm_key(word: str) -> str:
    s = "".join(ch for ch in unicodedata.normalize("NFD", word.lower()) if not unicodedata.combining(ch))
    return s.strip("'’-_")


def decide(cand, content, is_function_word, claimed=frozenset()):
    """cand = [n_strong, n_pos, n_score, mutual, cosine, s_strong, s_pos, s_score]
    content = {token_pos: is_content}.  Returns (strong, token_pos, confidence, how) or None.

    agree     both methods name the same Strong's number              -> 0.80 .. 0.99
    neural    only the encoder is sure, statistics silent             -> 0.55 .. 0.75
    stat      only the corpus statistics are sure, encoder silent     -> 0.55 .. 0.75
    conflict  both are sure of different words; content beats         -> 0.40 .. 0.55
              function, then the token no other word of the verse
              already owns (claimed), then the higher score"""
    ns, npos, nsc, mutual, _cos, ss, spos, ssc = cand
    if is_function_word:                       # may only link to a function word of the original,
        if ns is None or ns != ss or content.get(npos, 1) or min(nsc, ssc) < SAME_MIN:
            return None                        # and only when both methods say so
    if ns is not None and ns == ss and max(nsc, ssc) >= SAME_MIN:
        return ns, npos if npos is not None else spos, 0.80 + 0.19 * (1 - (1 - nsc) * (1 - ssc)), "agree"
    n_solo = ns is not None and mutual and nsc >= SOLO_N
    s_solo = ss is not None and ssc >= SOLO_S
    if n_solo and s_solo:
        n_c, s_c = content.get(npos, 1), content.get(spos, 1)
        n_taken, s_taken = npos in claimed, spos in claimed     # token already owned by an "agree" word
        pick_n = bool(n_c) if n_c != s_c else (s_taken if n_taken != s_taken else nsc >= ssc)
        strong, pos, sc = (ns, npos, nsc) if pick_n else (ss, spos, ssc)
        return strong, pos, 0.40 + 0.15 * sc, "conflict"
    if n_solo:
        return ns, npos, 0.55 + 0.20 * nsc, "neural"
    if s_solo:
        return ss, spos, 0.55 + 0.20 * ssc, "stat"
    return None


def build(report: bool = False):
    with gzip.open(JOB / "input_bundle.json.gz", "rt", encoding="utf-8") as f:
        bundle = json.load(f)
    orig = bundle["orig"]
    result = {"bsb": {o: [[s, st, pos, "bsb", 1.0] if st else [s, None, None, None, None]
                          for s, _, st, pos in rows] for o, rows in bundle["bsb"].items()}}
    renumber = bundle.get("bsb_renumber", {})
    for tid, verses in bundle["targets"].items():
        with gzip.open(JOB / "output" / f"candidates_{tid}.json.gz", "rt", encoding="utf-8") as f:
            cands = json.load(f)
        stop = FUNCTION_WORDS[bundle["lang"][tid]]
        how = Counter()
        out = {}
        for osis, rows in verses.items():
            content = {t[0]: t[2] for t in orig.get(osis, [])}
            ren = renumber.get(osis, {})
            recs = []
            vc = [ren[c[0]] + c[2:] if c[1] is None and c[0] in ren else c      # classic -> verse_tokens number
                  for c in cands.get(osis) or [[None, None, 0, 0, 0, None, None, 0]] * len(rows)]
            func = [norm_key(word) in stop for _, word in rows]
            first = [decide(c, content, f) for c, f in zip(vc, func)]
            claimed = frozenset(d[1] for d in first if d and d[3] == "agree" and d[1] is not None)
            for (surface, word), cand, f in zip(rows, vc, func):
                d = decide(cand, content, f, claimed)
                how[d[3] if d else "untagged"] += 1
                recs.append([surface, d[0], d[1], "m", round(d[2], 2)] if d else [surface, None, None, None, None])
            out[osis] = recs
        result[tid] = out
        if report:
            n = sum(how.values())
            print(f"{tid}: {n:,} words | " + " | ".join(f"{k} {100 * v / n:.1f}%" for k, v in how.most_common()))
    return result


def vid_of(osis: str) -> int:
    b, c, v = osis.split(".")
    return (BOOK_ORDER.index(b) + 1) * 1_000_000 + int(c) * 1000 + int(v)


def dumps(o):
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def patch_databases(result: dict):
    for path in sorted(OUT.glob("bible_v2_*.sqlite")):
        con = sqlite3.connect(path)
        cols = [r[1] for r in con.execute("PRAGMA table_info(verse_alignments)")]
        n = 0
        if cols[0] == "id":                                             # integer-key variants
            t_ord = dict(con.execute("SELECT id, ord FROM translations"))
            compact = "compact" in path.name
            for tid, verses in result.items():
                for osis, rows in verses.items():
                    js = dumps([r if r[1] is not None else [r[0]] for r in rows] if compact else rows)
                    n += con.execute("UPDATE verse_alignments SET words=? WHERE id=?",
                                     (js, t_ord[tid] * 100_000_000 + vid_of(osis))).rowcount
        else:
            for tid, verses in result.items():
                for osis, rows in verses.items():
                    n += con.execute(f"UPDATE verse_alignments SET {cols[2]}=? WHERE {cols[0]}=? AND {cols[1]}=?",
                                     (dumps(rows), tid, osis)).rowcount
        con.commit()
        con.close()
        print(f"patched {path.name}: {n:,} rows")


def main():
    result = build(report=True)
    ALIGN_DIR.mkdir(parents=True, exist_ok=True)
    for tid, verses in result.items():
        with gzip.open(ALIGN_DIR / f"{tid}.json.gz", "wt", encoding="utf-8") as f:
            json.dump(verses, f, ensure_ascii=False, separators=(",", ":"))
        words = sum(len(v) for v in verses.values())
        tagged = sum(1 for v in verses.values() for r in v if r[1])
        print(f"{tid}: {len(verses):,} verses, {words:,} words, {tagged:,} tagged ({100 * tagged / words:.1f}%)")
    if "--patch" in sys.argv:
        patch_databases(result)


if __name__ == "__main__":
    main()
