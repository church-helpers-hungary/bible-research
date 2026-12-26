#!/usr/bin/env python3
"""Prepare the input bundle for the word-alignment GPU job (v2). Runs locally: parsing only, no model.

Reads   pipeline/v2db/out/bible_v2_int_compact.sqlite   verse texts + original-language tokens (verse_tokens)
        data/align_in/bsb_tables.tsv           Berean interlinear: the BSB's own Strong's tags
Writes  pipeline/alignment-gpu/input_bundle.json.gz
          orig     {osis: [[token_pos, strong, is_content]]}      Greek/Hebrew tokens that have a Strong's number
          bsb      {osis: [[surface, word, strong, token_pos]]}   real BSB tags, token_pos = position in verse_tokens
          bsb_renumber {osis: {bsb_number: [verse_tokens number, token_pos]}}  classic -> extended Strong's
          targets  {translation: {osis: [[surface, word]]}}       kjv, rk2011, karoli1908 - to be aligned
          lang     {translation: "hu" | "en"}

Tokenising rule: split on whitespace; a surface keeps its punctuation, so joining the surfaces
of a verse with spaces gives the verse back. `word` is the bare word used for matching.
"""
from __future__ import annotations

import csv
import difflib
import gzip
import json
import re
import sqlite3
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DB = ROOT / "v2db" / "out" / "bible_v2_int_compact.sqlite"
BSB_TSV = ROOT / "data" / "align_in" / "bsb_tables.tsv"
OUT_FILE = Path(__file__).parent / "input_bundle.json.gz"
TARGETS = {"kjv": "en", "rk2011": "hu", "karoli1908": "hu"}

WORD_RX = re.compile(r"\w[\w'’-]*", re.UNICODE)
OPENERS = "([{„“‘\"'«»"
BOOK_ORDER = ("Gen Exod Lev Num Deut Josh Judg Ruth 1Sam 2Sam 1Kgs 2Kgs 1Chr 2Chr Ezra Neh Esth Job Ps Prov Eccl "
              "Song Isa Jer Lam Ezek Dan Hos Joel Amos Obad Jonah Mic Nah Hab Zeph Hag Zech Mal Matt Mark Luke "
              "John Acts Rom 1Cor 2Cor Gal Eph Phil Col 1Thess 2Thess 1Tim 2Tim Titus Phlm Heb Jas 1Pet 2Pet "
              "1John 2John 3John Jude Rev").split()
BSB_BOOKS = dict(zip(
    ["Genesis", "Exodus", "Leviticus", "Numbers", "Deuteronomy", "Joshua", "Judges", "Ruth", "1 Samuel", "2 Samuel",
     "1 Kings", "2 Kings", "1 Chronicles", "2 Chronicles", "Ezra", "Nehemiah", "Esther", "Job", "Psalm", "Proverbs",
     "Ecclesiastes", "Song of Solomon", "Isaiah", "Jeremiah", "Lamentations", "Ezekiel", "Daniel", "Hosea", "Joel",
     "Amos", "Obadiah", "Jonah", "Micah", "Nahum", "Habakkuk", "Zephaniah", "Haggai", "Zechariah", "Malachi",
     "Matthew", "Mark", "Luke", "John", "Acts", "Romans", "1 Corinthians", "2 Corinthians", "Galatians", "Ephesians",
     "Philippians", "Colossians", "1 Thessalonians", "2 Thessalonians", "1 Timothy", "2 Timothy", "Titus",
     "Philemon", "Hebrews", "James", "1 Peter", "2 Peter", "1 John", "2 John", "3 John", "Jude", "Revelation"],
    BOOK_ORDER))
BSB_BOOKS["Psalms"] = "Ps"


def osis_of(vid: int) -> str:
    return f"{BOOK_ORDER[vid // 1_000_000 - 1]}.{vid // 1000 % 1000}.{vid % 1000}"


def is_content(lang: str, morph: str | None) -> bool:
    """True for nouns, verbs, adjectives, adverbs; False for articles, pronouns, prepositions,
    conjunctions, particles. Used so that 'szívedből' prefers καρδία over σου."""
    m = morph or ""
    if lang == "grc":
        return m.split("-")[0] in ("N", "V", "A", "ADV")
    parts = m.split("/")
    parts[0] = parts[0][1:]                       # drop the language letter (H / A)
    return any(p[:1] in ("N", "V", "A", "D") for p in parts)


# ------------------------------------------------------------------ tokenising
def strip_marks(s: str) -> str:
    return unicodedata.normalize("NFC", "".join(
        ch for ch in unicodedata.normalize("NFD", s) if not unicodedata.combining(ch)))


def norm_key(core: str) -> str:
    return strip_marks(core.lower()).strip("'’-_")


def tokenize(text: str) -> list[list[str]]:
    """Verse -> [[surface, word]]. Surfaces keep their punctuation and, joined with spaces, give
    the verse back; `word` is the bare word. Punctuation-only chunks are glued to a neighbouring
    word; chunks like 'word—word' are split into two words."""
    out: list[list[str]] = []
    pending = ""                                   # punctuation-only chunk waiting for the next word
    for chunk in text.split():
        ms = [m for m in WORD_RX.finditer(chunk) if norm_key(m.group())]
        if not ms:
            pending = f"{pending} {chunk}".strip()
            continue
        cuts = [0]
        for prev, m in zip(ms, ms[1:]):
            c = m.start()
            while c > prev.end() and chunk[c - 1] in OPENERS:
                c -= 1
            cuts.append(c)
        cuts.append(len(chunk))
        for k, m in enumerate(ms):
            surface = chunk[cuts[k]:cuts[k + 1]]
            if k == 0 and pending:
                surface, pending = f"{pending} {surface}", ""
            out.append([surface, m.group().strip("'’-_")])
    if pending:
        if out:
            out[-1][0] += " " + pending
        else:
            out.append([pending, ""])
    return out


# ------------------------------------------------------------------- BSB (gold)
def norm_strong(s: str | None) -> str | None:
    m = re.match(r"([GH])0*(\d+)", (s or "").strip())
    return f"{m.group(1)}{m.group(2)}" if m else None


def letters(s: str) -> str:
    """Original-language word reduced to bare letters, for matching BSB's base text to verse_tokens."""
    return "".join(ch for ch in strip_marks(s.lower()) if ch.isalpha()).replace("ς", "σ")


def load_bsb_table() -> dict[str, list[tuple[str, str | None, float, str]]]:
    """{osis: [(phrase, strong, original-order sort key, original word as bare letters)]} in BSB word order."""
    verses: dict[str, list] = defaultdict(list)
    cur = None
    with open(BSB_TSV, encoding="utf-8") as f:
        rd = csv.reader(f, delimiter="\t")
        head = next(rd)
        col = {h.strip(): i for i, h in enumerate(head)}
        c_heb, c_grk, c_vid = col["Heb Sort"], col["Greek Sort"], col["VerseId"]
        c_sh, c_sg, c_word = col["Str Heb"], col["Str Grk"], col["BSB version"]
        c_orig = col["WLC / Nestle Base TR RP WH NE NA SBL"]
        for r in rd:
            if len(r) <= c_word:
                continue
            vid = r[c_vid].strip()
            if vid:
                m = re.match(r"^(.*?)\s+(\d+):(\d+)$", vid)
                book = BSB_BOOKS.get(m.group(1)) if m else None
                cur = f"{book}.{int(m.group(2))}.{int(m.group(3))}" if book else None
            if not cur:
                continue
            sh, sg = r[c_sh].strip(), r[c_sg].strip()
            strong = norm_strong(f"H{sh}") if sh else (norm_strong(f"G{sg}") if sg else None)
            if not strong:
                continue
            sort = float(r[c_heb] or 0) or float(r[c_grk] or 0)
            verses[cur].append((r[c_word].strip(), strong, sort, letters(r[c_orig])))
    return verses


def tag_bsb(texts: dict[str, str], orig: dict[str, list], surf: dict[str, dict]):
    """({osis: [[surface, word, strong, token_pos]]}, renumber) - the BSB's own tags, mapped onto verse_tokens.
    The BSB uses classic Strong's numbers, verse_tokens (TAGNT/TAHOT) the extended ones (οἶδα = G1492 vs
    G6063). Where the number is not in the verse, the token is found by its spelling and the row takes the
    verse_tokens number; renumber = {osis: {bsb_number: [verse_tokens number, token_pos]}} records that."""
    table = load_bsb_table()
    out, renumber = {}, {}
    for osis, text in texts.items():
        words = tokenize(text)
        items = table.get(osis, [])
        # original token position: k-th occurrence of a Strong's number in the BSB base text
        # <-> k-th occurrence in verse_tokens (the two base texts tokenise almost identically)
        occ_pos: dict[str, list[int]] = defaultdict(list)
        for pos, strong, _ in orig.get(osis, []):
            occ_pos[strong].append(pos)
        seen: Counter = Counter()
        item_pos, item_strong = {}, {}
        by_order = sorted(range(len(items)), key=lambda i: items[i][2])
        for idx in by_order:
            st = items[idx][1]
            lst = occ_pos.get(st, [])
            item_pos[idx] = lst[min(seen[st], len(lst) - 1)] if lst else None
            item_strong[idx] = st
            seen[st] += 1
        free = {pos: st for pos, st, _ in orig.get(osis, [])}
        for pos in item_pos.values():
            free.pop(pos, None)
        spelled = surf.get(osis, {})
        for idx in by_order:                         # number not in the verse: find the token by spelling
            if item_pos[idx] is None and items[idx][3]:
                pos = next((p for p in free if spelled.get(p) == items[idx][3]), None)
                if pos is not None:
                    item_pos[idx], item_strong[idx] = pos, free.pop(pos)
                    renumber.setdefault(osis, {})[items[idx][1]] = [item_strong[idx], pos]
        flat = []                                   # (key, item index) for every word of every phrase
        for idx, (phrase, _, _, _) in enumerate(items):
            if phrase in ("-", "—", "vvv", ". . ."):
                continue
            for m in WORD_RX.finditer(phrase):
                key = norm_key(m.group())
                if key:
                    flat.append((key, idx))
        rows = [[s, w, None, None] for s, w in words]
        sm = difflib.SequenceMatcher(None, [norm_key(w) for _, w in words], [k for k, _ in flat], autojunk=False)
        for blk in sm.get_matching_blocks():
            for d in range(blk.size):
                idx = flat[blk.b + d][1]
                rows[blk.a + d][2:] = [item_strong[idx], item_pos[idx]]
        out[osis] = rows
    return out, renumber


def main():
    con = sqlite3.connect(SRC_DB)
    t_ord = dict(con.execute("SELECT id, ord FROM translations"))
    orig, surf = {}, {}
    for vid, lang, js in con.execute("SELECT id, lang, tokens FROM verse_tokens"):
        # compact token = [pos, surface, surface_plain, lemma, strong, morph, translit, gloss]
        toks = [t for t in json.loads(js) if t[4]]
        orig[osis_of(vid)] = [[t[0], t[4], int(is_content(lang, t[5]))] for t in toks]
        surf[osis_of(vid)] = {t[0]: letters(t[1]) for t in toks}

    def texts(tid):
        lo = t_ord[tid] * 100_000_000
        return {osis_of(i - lo): t for i, t in con.execute(
            "SELECT id, text FROM verses WHERE id BETWEEN ? AND ? ORDER BY id", (lo, lo + 99_999_999))}

    bsb, renumber = tag_bsb(texts("bsb"), orig, surf)
    n = sum(len(v) for v in bsb.values())
    print(f"bsb: {len(bsb):,} verses, {n:,} words, {sum(1 for v in bsb.values() for r in v if r[2]):,} tagged, "
          f"{sum(1 for v in bsb.values() for r in v if r[3]):,} with token_pos "
          f"({sum(len(v) for v in renumber.values()):,} numbers translated to verse_tokens numbering)")
    targets = {}
    for tid in TARGETS:
        targets[tid] = {o: tokenize(t) for o, t in texts(tid).items()}
        print(f"{tid}: {len(targets[tid]):,} verses, {sum(len(v) for v in targets[tid].values()):,} words")
    con.close()

    with gzip.open(OUT_FILE, "wt", encoding="utf-8") as f:
        json.dump({"orig": orig, "bsb": bsb, "bsb_renumber": renumber, "targets": targets, "lang": TARGETS}, f,
                  ensure_ascii=False, separators=(",", ":"))
    print(f"wrote {OUT_FILE} ({OUT_FILE.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
