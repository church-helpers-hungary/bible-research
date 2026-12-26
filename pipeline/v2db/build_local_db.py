#!/usr/bin/env python3
"""Build the API v2 D1 database locally as SQLite, to measure its size.

Usage:  python pipeline/v2db/build_local_db.py            (from bible-research/)
Output: pipeline/v2db/out/bible_v2_plan.sqlite  - schema exactly as in the plan
        pipeline/v2db/out/bible_v2_d1.sqlite    - WITHOUT ROWID / D1-tuned variant
        pipeline/v2db/out/size_report.md        - sizes, rows, estimated D1 writes

Real data:  all six texts, Greek NT tokens (TAGNT via word_tokens.sqlite),
            Hebrew OT tokens (parsed from raw TAHOT, complete), lexicon,
            strong_index, verse_terms (Strong's TF-IDF), headings, verse_map
            (Hebrew numbering), evaluation questions.
Alignments: verse_alignments is read from pipeline/v2db/out/alignments/<translation>.json.gz
            (written by pipeline/v2db/apply_alignments.py from the GPU job's output):
            [word, strong, token_pos, source, confidence]; source "bsb" = the BSB's
            own tags, "m" = machine alignment. token_pos is the position in verse_tokens.
"""
from __future__ import annotations

import csv
import gzip
import json
import math
import random
import re
import sqlite3
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
G = ROOT.parent / "evaluation" / "experiments" / "data"
OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)
random.seed(42)

# --------------------------------------------------------------------- books
BOOKS = [  # osis, en, hu
    ("Gen", "Genesis", "1Mózes"), ("Exod", "Exodus", "2Mózes"), ("Lev", "Leviticus", "3Mózes"),
    ("Num", "Numbers", "4Mózes"), ("Deut", "Deuteronomy", "5Mózes"), ("Josh", "Joshua", "Józsué"),
    ("Judg", "Judges", "Bírák"), ("Ruth", "Ruth", "Ruth"), ("1Sam", "1 Samuel", "1Sámuel"),
    ("2Sam", "2 Samuel", "2Sámuel"), ("1Kgs", "1 Kings", "1Királyok"), ("2Kgs", "2 Kings", "2Királyok"),
    ("1Chr", "1 Chronicles", "1Krónika"), ("2Chr", "2 Chronicles", "2Krónika"), ("Ezra", "Ezra", "Ezsdrás"),
    ("Neh", "Nehemiah", "Nehémiás"), ("Esth", "Esther", "Eszter"), ("Job", "Job", "Jób"),
    ("Ps", "Psalms", "Zsoltárok"), ("Prov", "Proverbs", "Példabeszédek"), ("Eccl", "Ecclesiastes", "Prédikátor"),
    ("Song", "Song of Songs", "Énekek éneke"), ("Isa", "Isaiah", "Ézsaiás"), ("Jer", "Jeremiah", "Jeremiás"),
    ("Lam", "Lamentations", "Jeremiás siralmai"), ("Ezek", "Ezekiel", "Ezékiel"), ("Dan", "Daniel", "Dániel"),
    ("Hos", "Hosea", "Hóseás"), ("Joel", "Joel", "Jóel"), ("Amos", "Amos", "Ámósz"), ("Obad", "Obadiah", "Abdiás"),
    ("Jonah", "Jonah", "Jónás"), ("Mic", "Micah", "Mikeás"), ("Nah", "Nahum", "Náhum"), ("Hab", "Habakkuk", "Habakuk"),
    ("Zeph", "Zephaniah", "Sofóniás"), ("Hag", "Haggai", "Haggeus"), ("Zech", "Zechariah", "Zakariás"),
    ("Mal", "Malachi", "Malakiás"), ("Matt", "Matthew", "Máté"), ("Mark", "Mark", "Márk"), ("Luke", "Luke", "Lukács"),
    ("John", "John", "János"), ("Acts", "Acts", "Apostolok cselekedetei"), ("Rom", "Romans", "Róma"),
    ("1Cor", "1 Corinthians", "1Korinthus"), ("2Cor", "2 Corinthians", "2Korinthus"), ("Gal", "Galatians", "Galata"),
    ("Eph", "Ephesians", "Efezus"), ("Phil", "Philippians", "Filippi"), ("Col", "Colossians", "Kolossé"),
    ("1Thess", "1 Thessalonians", "1Thesszalonika"), ("2Thess", "2 Thessalonians", "2Thesszalonika"),
    ("1Tim", "1 Timothy", "1Timóteus"), ("2Tim", "2 Timothy", "2Timóteus"), ("Titus", "Titus", "Titusz"),
    ("Phlm", "Philemon", "Filemon"), ("Heb", "Hebrews", "Zsidók"), ("Jas", "James", "Jakab"),
    ("1Pet", "1 Peter", "1Péter"), ("2Pet", "2 Peter", "2Péter"), ("1John", "1 John", "1János"),
    ("2John", "2 John", "2János"), ("3John", "3 John", "3János"), ("Jude", "Jude", "Júdás"),
    ("Rev", "Revelation", "Jelenések"),
]
BOOK_ORD = {b[0]: i + 1 for i, b in enumerate(BOOKS)}
SCROLLMAPPER = {
    "Genesis": "Gen", "Exodus": "Exod", "Leviticus": "Lev", "Numbers": "Num", "Deuteronomy": "Deut",
    "Joshua": "Josh", "Judges": "Judg", "Ruth": "Ruth", "I Samuel": "1Sam", "II Samuel": "2Sam",
    "I Kings": "1Kgs", "II Kings": "2Kgs", "I Chronicles": "1Chr", "II Chronicles": "2Chr", "Ezra": "Ezra",
    "Nehemiah": "Neh", "Esther": "Esth", "Job": "Job", "Psalms": "Ps", "Proverbs": "Prov",
    "Ecclesiastes": "Eccl", "Song of Solomon": "Song", "Isaiah": "Isa", "Jeremiah": "Jer",
    "Lamentations": "Lam", "Ezekiel": "Ezek", "Daniel": "Dan", "Hosea": "Hos", "Joel": "Joel", "Amos": "Amos",
    "Obadiah": "Obad", "Jonah": "Jonah", "Micah": "Mic", "Nahum": "Nah", "Habakkuk": "Hab",
    "Zephaniah": "Zeph", "Haggai": "Hag", "Zechariah": "Zech", "Malachi": "Mal", "Matthew": "Matt",
    "Mark": "Mark", "Luke": "Luke", "John": "John", "Acts": "Acts", "Romans": "Rom",
    "I Corinthians": "1Cor", "II Corinthians": "2Cor", "Galatians": "Gal", "Ephesians": "Eph",
    "Philippians": "Phil", "Colossians": "Col", "I Thessalonians": "1Thess", "II Thessalonians": "2Thess",
    "I Timothy": "1Tim", "II Timothy": "2Tim", "Titus": "Titus", "Philemon": "Phlm", "Hebrews": "Heb",
    "James": "Jas", "I Peter": "1Pet", "II Peter": "2Pet", "I John": "1John", "II John": "2John",
    "III John": "3John", "Jude": "Jude", "Revelation of John": "Rev",
}
TAHOT_BOOKS = dict(zip(
    "Gen Exo Lev Num Deu Jos Jdg Rut 1Sa 2Sa 1Ki 2Ki 1Ch 2Ch Ezr Neh Est Job Psa Pro Ecc Sng Isa Jer Lam "
    "Ezk Dan Hos Jol Amo Oba Jon Mic Nam Hab Zep Hag Zec Mal".split(),
    [b[0] for b in BOOKS[:39]]))

TRANSLATIONS = [
    ("karoli1908", "hu", "Károli Gáspár (1908)", "Public domain", 1),
    ("rk2011", "hu", "Revideált Károli (2011)", "© Veritas Kiadó - permission required", 1),
    ("kjv", "en", "King James Version", "Public domain", 1),
    ("bsb", "en", "Berean Standard Bible", "CC0", 1),
    ("sblgnt", "grc", "SBL Greek New Testament / TAGNT", "CC BY 4.0", 1),
    ("wlc", "hbo", "Westminster Leningrad Codex / TAHOT", "Text PD, tagging CC BY 4.0", 1),
    ("uf", "hu", "Újfordítású Biblia (1990)", "© Magyar Bibliatársulat", 1),
    ("ruf", "hu", "Revideált Új Fordítás (2014)", "© Magyar Bibliatársulat", 1),
    ("knb", "hu", "Káldi-Neovulgata Biblia", "© Szent Jeromos Katolikus Bibliatársulat", 1),
    ("efo", "hu", "Biblia: Egyszerű fordítás (2012)", "© Bible League International", 1),
]


def split_osis(o: str):
    b, c, v = o.split(".")
    return b, int(c), int(v)


def strip_marks(s: str) -> str:
    """Drop combining marks: accents, breathings, niqqud, cantillation."""
    return unicodedata.normalize("NFC", "".join(
        ch for ch in unicodedata.normalize("NFD", s) if not unicodedata.combining(ch)))


def norm_strong(s: str | None) -> str | None:
    if not s:
        return None
    m = re.match(r"([GH])0*(\d+)", s)
    return f"{m.group(1)}{m.group(2)}" if m else None


def dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def load_json(name):
    return json.load(open(G / "processed" / name, encoding="utf-8"))


# ------------------------------------------------------------ original texts
def parse_tahot():
    """Return {osis: [token dicts]} for the whole Hebrew OT, English numbering,
    plus verse_map rows for the Hebrew-numbered differences."""
    rx = re.compile(r"^([1-3]?[A-Z][a-z]{1,2})\.(\d+)\.(\d+)(?:\((\d+)\.(\d+)\))?#(\d+)=(\S+)")
    verses: dict[str, list] = defaultdict(list)
    vmap: dict[str, str] = {}
    for i in range(1, 5):
        for line in open(G / "raw" / f"TAHOT_{i}.txt", encoding="utf-8"):
            m = rx.match(line)
            if not m:
                continue
            bk, ch, vs, hch, hvs = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4), m.group(5)
            book = TAHOT_BOOKS.get(bk)
            if not book:
                continue
            if vs == 0:  # psalm superscription: attach to v1 (English convention)
                vs = 1
            osis = f"{book}.{ch}.{vs}"
            if hch and (int(hch), int(hvs)) != (ch, vs):
                vmap[f"{book}.{hch}.{hvs}"] = osis
            col = line.rstrip("\n").split("\t")
            surface = col[1].replace("/", "").replace("\\", "")
            dstr = col[4] if len(col) > 4 else ""
            sm = re.search(r"\{(H\d+)[A-Za-z]?\}", dstr)
            strong = norm_strong(sm.group(1)) if sm else norm_strong(dstr)
            lemma = None
            if len(col) > 11:
                lm = re.search(r"\{H\d+[A-Za-z]?=([^=]+)=", col[11])
                lemma = lm.group(1) if lm else None
            verses[osis].append({
                "pos": len(verses[osis]) + 1,
                "surface": surface,
                "surface_plain": strip_marks(surface),
                "lemma": lemma,
                "strong": strong,
                "morph": col[5] if len(col) > 5 else None,
                "translit": col[2].replace("/", "") if len(col) > 2 else None,
                "gloss": col[3].replace("/", "") if len(col) > 3 else None,
            })
    return verses, vmap


def greek_tokens():
    con = sqlite3.connect(G / "processed" / "word_tokens.sqlite")
    rows = con.execute("""
        SELECT v.osis_id, w.position, w.surface, w.surface_n, w.lemma, w.strong, w.morph, w.translit, w.gloss_en
        FROM word_tokens w JOIN verses v USING(verse_id)
        WHERE w.lang='grc' AND v.verse_id >= 24491 ORDER BY w.verse_id, w.position""")
    out: dict[str, list] = defaultdict(list)
    for osis, pos, surf, surf_n, lemma, strong, morph, tr, gloss in rows:
        out[osis].append({"pos": pos, "surface": surf, "surface_plain": surf_n, "lemma": lemma,
                          "strong": norm_strong(strong), "morph": morph, "translit": tr, "gloss": gloss})
    lex = con.execute("SELECT strong, lemma, lemma_n, translit, translit_key, gloss_en, def_en, gloss_hu_llm "
                      "FROM lexicon").fetchall()
    return out, lex


# --------------------------------------------------------------- translations
def scrollmapper_csv(path: Path) -> dict[str, str]:
    out = {}
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            b = SCROLLMAPPER.get(row["Book"])
            if b and row["Text"].strip():
                out[f"{b}.{int(row['Chapter'])}.{int(row['Verse'])}"] = row["Text"].strip()
    return out


def headings_from_parquet(tid: str, slug: str):
    import pandas as pd
    df = pd.read_parquet(ROOT.parent / "evaluation" / "experiments" / "vectors" / "bge-m3" / slug / "pericope" / "chunks.parquet")
    rows, cur = [], None
    for r in df.itertuples():
        vids = list(r.verse_ids)
        if cur and cur[3] == r.heading and r.is_split_part:
            cur[2] = vids[-1]
            continue
        if cur:
            rows.append(tuple(cur))
        cur = [tid, vids[0], vids[-1], r.heading]
    if cur:
        rows.append(tuple(cur))
    return [r for r in rows if r[3]]


# ------------------------------------------------------------------- build
def verse_id(osis: str) -> int:
    b, c, v = split_osis(osis)
    return BOOK_ORD[b] * 1_000_000 + c * 1_000 + v


def strong_id(s: str) -> int:
    return (1 if s[0] == "G" else 2) * 1_000_000 + int(s[1:])


T_ORD = {t[0]: i + 1 for i, t in enumerate(TRANSLATIONS)}
TOKEN_KEYS = ["pos", "surface", "surface_plain", "lemma", "strong", "morph", "translit", "gloss"]


def build_int(variant: str, data: dict) -> Path:
    """Variant C: integer keys. `int_compact` also stores tokens as positional
    arrays and untagged alignment words as [word]."""
    compact = variant == "int_compact"
    path = OUT / f"bible_v2_{variant}.sqlite"
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    con.executescript(open(Path(__file__).parent / "schema_int.sql").read())
    con.executemany("INSERT INTO translations VALUES (?,?,?,?,?,?)",
                    [(t[0], T_ORD[t[0]], *t[1:]) for t in TRANSLATIONS])
    con.executemany("INSERT INTO books VALUES (?,?,?,?,?)",
                    [(o, BOOK_ORD[o], "OT" if BOOK_ORD[o] <= 39 else "NT", hu, en) for o, en, hu in BOOKS])
    con.executemany("INSERT OR REPLACE INTO verses VALUES (?,?,?)", [
        (T_ORD[tid] * 100_000_000 + verse_id(o), text, plain if plain != text else None)
        for tid, texts in data["texts"].items() for o, (text, plain) in texts.items()])
    con.executemany("INSERT OR REPLACE INTO verse_map VALUES (?,?,?)", data["verse_map"])
    con.executemany("INSERT OR REPLACE INTO headings VALUES (?,?,?,?)", data["headings"])
    tok_rows = []
    for o, lang, js in data["verse_tokens"]:
        if compact:
            js = dumps([[t[k] for k in TOKEN_KEYS] for t in json.loads(js)])
        tok_rows.append((verse_id(o), lang, js))
    con.executemany("INSERT INTO verse_tokens VALUES (?,?,?)", tok_rows)
    con.executemany("INSERT INTO strong_index VALUES (?,?,?,?,?,?)",
                    [(strong_id(r[0]), *r) for r in data["strong_index"]])
    con.executemany("INSERT OR REPLACE INTO lexicon VALUES (?,?,?,?,?,?,?,?,?,?)",
                    [(strong_id(r[0]), *r) for r in data["lexicon"]])
    al_rows = []
    for tid, o, js in data["alignments"]:
        if compact:
            js = dumps([w if w[1] is not None else [w[0]] for w in json.loads(js)])
        al_rows.append((T_ORD[tid] * 100_000_000 + verse_id(o), js))
    con.executemany("INSERT INTO verse_alignments VALUES (?,?)", al_rows)
    con.executemany("INSERT INTO verse_terms VALUES (?,?)", [(verse_id(o), t) for o, t in data["verse_terms"]])
    con.executemany("INSERT INTO eval_questions VALUES (?,?,?,?,?,?,?,?,?)", data["eval_questions"])
    con.commit()
    con.execute("VACUUM")
    con.close()
    return path


def build(variant: str, data: dict) -> Path:
    if variant.startswith("int"):
        return build_int(variant, data)
    path = OUT / f"bible_v2_{variant}.sqlite"
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    con.executescript(open(Path(__file__).parent / f"schema_{variant}.sql").read())
    d1 = variant == "d1"

    con.executemany("INSERT INTO translations VALUES (?,?,?,?,?)", TRANSLATIONS)
    con.executemany("INSERT INTO books VALUES (?,?,?,?,?)",
                    [(o, BOOK_ORD[o], "OT" if BOOK_ORD[o] <= 39 else "NT", hu, en) for o, en, hu in BOOKS])

    vrows = []
    for tid, texts in data["texts"].items():
        for osis, (text, plain) in texts.items():
            b, c, v = split_osis(osis)
            if d1:
                vrows.append((tid, b, c, v, text, plain if plain != text else None))
            else:
                vrows.append((tid, osis, b, c, v, text, plain))
    con.executemany(f"INSERT OR REPLACE INTO verses VALUES ({','.join('?' * len(vrows[0]))})", vrows)

    con.executemany("INSERT OR REPLACE INTO verse_map VALUES (?,?,?)", data["verse_map"])
    con.executemany("INSERT OR REPLACE INTO headings VALUES (?,?,?,?)", data["headings"])
    con.executemany("INSERT INTO verse_tokens VALUES (?,?,?)", data["verse_tokens"])
    con.executemany("INSERT INTO strong_index VALUES (?,?,?,?,?)", data["strong_index"])
    if d1:
        con.executemany("INSERT INTO lexicon VALUES (?,?,?,?,?,?,?,?,?)", data["lexicon"])
    else:
        con.executemany("INSERT INTO lexicon VALUES (?,?,?,?,?,?,?,?)", [r[:8] for r in data["lexicon"]])
    con.executemany("INSERT INTO verse_alignments VALUES (?,?,?)", data["alignments"])
    con.executemany("INSERT INTO verse_terms VALUES (?,?)", data["verse_terms"])
    con.executemany("INSERT INTO eval_questions VALUES (?,?,?,?,?,?,?,?,?)", data["eval_questions"])
    con.commit()
    con.execute("VACUUM")
    con.close()
    return path


def table_stats(path: Path):
    con = sqlite3.connect(path)
    tables = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    stats = []
    for t in tables:
        rows = con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
        # bytes of the table b-tree plus every index on it (incl. autoindexes)
        idx = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name=?", (t,))]
        tbytes = con.execute("SELECT coalesce(sum(pgsize),0) FROM dbstat WHERE name=?", (t,)).fetchone()[0]
        ibytes = sum(con.execute("SELECT coalesce(sum(pgsize),0) FROM dbstat WHERE name=?", (i,)).fetchone()[0]
                     for i in idx)
        # D1 bills one written row for the table row plus one per index entry
        stats.append((t, rows, len(idx), rows * (1 + len(idx)), tbytes, ibytes))
    total = path.stat().st_size
    con.close()
    return stats, total


def main():
    print("loading texts ...", file=sys.stderr)
    heb, heb_map = parse_tahot()
    grk, lex = greek_tokens()

    wlc_text = {}
    for osis, toks in heb.items():
        parts = []
        for t in toks:
            parts.append(t["surface"] + ("" if t["surface"].endswith("־") else " "))
        txt = "".join(parts).strip()
        wlc_text[osis] = (txt, strip_marks(txt))
    nt = load_json("grc_nt.json")
    nt_plain = load_json("grc_nt_unaccented.json")
    karoli = load_json("hu_karoli.json")
    rk = load_json("hu_karoli_2011.json")
    uf = load_json("hu_uf.json")
    ruf = load_json("hu_ruf.json")
    knb = load_json("hu_knb.json")
    efo = load_json("hu_efo.json")
    bsb = load_json("en_bsb.json")
    kjv = scrollmapper_csv(G / "raw" / "KJV.csv")

    texts = {
        "karoli1908": {k: (v, strip_marks(v)) for k, v in karoli.items()},
        "rk2011": {k: (v, strip_marks(v)) for k, v in rk.items()},
        "uf": {k: (v, strip_marks(v)) for k, v in uf.items()},
        "ruf": {k: (v, strip_marks(v)) for k, v in ruf.items()},
        "knb": {k: (v, strip_marks(v)) for k, v in knb.items()},
        "efo": {k: (v, strip_marks(v)) for k, v in efo.items()},
        "kjv": {k: (v, v) for k, v in kjv.items()},
        "bsb": {k: (v, v) for k, v in bsb.items()},
        "sblgnt": {k: (v, nt_plain.get(k, strip_marks(v))) for k, v in nt.items()},
        "wlc": wlc_text,
    }

    orig = {**heb, **grk}
    verse_tokens = [(o, "grc" if o in grk else "hbo", dumps(t)) for o, t in orig.items()]

    # concordance + TF-IDF
    hits = defaultdict(list)
    for o, toks in orig.items():
        for t in toks:
            if t["strong"]:
                hits[t["strong"]].append(f"{o}:{t['pos']}")
    strong_index = []
    for s, hs in hits.items():
        vs = {h.rsplit(":", 1)[0] for h in hs}
        bb = Counter(h.split(".")[0] for h in hs)
        strong_index.append((s, len(hs), len(vs), dumps(dict(bb)), dumps(hs)))

    df = Counter()
    tf_by_verse = {}
    for o, toks in orig.items():
        c = Counter(t["strong"] for t in toks if t["strong"])
        tf_by_verse[o] = c
        df.update(c.keys())
    n_lang = {"G": len(grk), "H": len(heb)}
    verse_terms = []
    for o, c in tf_by_verse.items():
        w = {s: (1 + math.log(n)) * math.log(n_lang[s[0]] / df[s]) for s, n in c.items()}
        norm = math.sqrt(sum(x * x for x in w.values())) or 1.0
        w = {s: round(x / norm, 3) for s, x in sorted(w.items(), key=lambda kv: -kv[1]) if x / norm >= 0.0005}
        verse_terms.append((o, dumps(w)))

    lexicon = [(s, lemma, tr, tr_key, gl, de, hu, "llm" if hu else None, lemma_n)
               for s, lemma, lemma_n, tr, tr_key, gl, de, hu in lex]

    # Word alignments come from the GPU job (pipeline/alignment-gpu/) via pipeline/v2db/apply_alignments.py.
    # No synthetic fallback: a verse without alignment gets its words untagged.
    print("loading word alignments ...", file=sys.stderr)
    alignments = []
    for tid in ("kjv", "bsb", "karoli1908", "rk2011", "uf", "ruf", "knb", "efo"):
        p_al = OUT / "alignments" / f"{tid}.json.gz"
        if not p_al.exists():
            print(f"  WARNING: {p_al} missing - {tid} words will be untagged "
                  f"(run pipeline/alignment-gpu/run.sh, then pipeline/v2db/apply_alignments.py)", file=sys.stderr)
        real = json.load(gzip.open(p_al, "rt", encoding="utf-8")) if p_al.exists() else {}
        for osis, (text, _) in texts[tid].items():
            rows = real.get(osis) or [[w, None, None, None, None] for w in text.split()]
            alignments.append((tid, osis, dumps(rows)))

    headings = (headings_from_parquet("bsb", "bsb")
                + headings_from_parquet("rk2011", "revised-karoli-2011")
                + [tuple(r) for r in load_json("hu_ruf_headings.json")]
                + [tuple(r) for r in load_json("hu_efo_headings.json")])
    verse_map = [("wlc", native, osis) for native, osis in heb_map.items()]

    eval_q = []
    with open(ROOT.parent / "evaluation" / "data" / "questions_reviewed.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            eval_q.append((r["question_id"], r["lang"], r["tag"], r["category"], r["question"],
                           r["expected_verses"], r["primary_verses"], r["answer_groups"], r["owner_review"]))

    data = dict(texts=texts, verse_tokens=verse_tokens, strong_index=strong_index, lexicon=lexicon,
                alignments=alignments, verse_terms=verse_terms, headings=headings, verse_map=verse_map,
                eval_questions=eval_q)

    # how much would a compact (positional array) token encoding save?
    keys = ["pos", "surface", "surface_plain", "lemma", "strong", "morph", "translit", "gloss"]
    obj_bytes = sum(len(r[2].encode()) for r in verse_tokens)
    arr_bytes = sum(len(dumps([[t[k] for k in keys] for t in orig[r[0]]]).encode()) for r in verse_tokens)

    report = []
    summary = ["| Variant | File | Size | Rows | D1 rows written | Free-plan load days (95k/day) |",
               "| --- | --- | ---: | ---: | ---: | ---: |"]
    for variant in ("plan", "d1", "int", "int_compact"):
        print(f"building {variant} ...", file=sys.stderr)
        p = build(variant, data)
        stats, total = table_stats(p)
        writes = sum(s[3] for s in stats)
        summary.append(f"| `{variant}` | {p.name} | {total / 1e6:.0f} MB | {sum(s[1] for s in stats):,} | "
                       f"{writes:,} | {math.ceil(writes / 95_000)} |")
        report += [f"## Variant `{variant}` - {p.name}: **{total / 1e6:.1f} MB**", "",
                   "| Table | Rows | Indexes | D1 rows written | Table MB | Index MB |",
                   "| --- | ---: | ---: | ---: | ---: | ---: |"]
        for t, rows, ni, w, tb, ib in stats:
            report.append(f"| {t} | {rows:,} | {ni} | {w:,} | {tb / 1e6:.1f} | {ib / 1e6:.1f} |")
        report += [f"| **total** | **{sum(s[1] for s in stats):,}** | | **{writes:,}** | "
                   f"**{sum(s[4] for s in stats) / 1e6:.1f}** | **{sum(s[5] for s in stats) / 1e6:.1f}** |", ""]
    report = ["# API v2 database - local size measurement", "",
              "Generated by `pipeline/v2db/build_local_db.py`. `verse_alignments` is real "
              "(BSB interlinear tags + machine alignment). D1 free limit: 500 MB per database.", "",
              *summary, "",
              "D1 rows written = rows x (1 + indexes on the table, incl. SQLite's hidden autoindex "
              "for a non-integer PRIMARY KEY); verified against local workerd D1.", "",
              *report]
    report += ["## Token JSON encoding", "",
               f"- `verse_tokens` as objects (plan): {obj_bytes / 1e6:.1f} MB of JSON",
               f"- as positional arrays: {arr_bytes / 1e6:.1f} MB "
               f"({100 * (1 - arr_bytes / obj_bytes):.0f}% smaller)", ""]
    (OUT / "size_report.md").write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report))


if __name__ == "__main__":
    main()
