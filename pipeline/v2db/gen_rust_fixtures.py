#!/usr/bin/env python3
"""Golden fixtures for the Rust v2 Worker's `cargo test` (plan PLAN_v2_port.md §6, Rust unit tests).

Runs local_api.py / morph.py functions and writes their outputs as JSON (compact, one file each):

    fold.json          [[input, fold(input)], ...]: every code point U+0000-U+2FFF alone, plus every
                       book name / short form and mixed strings
    word_edges.json    [[word, re.sub(r"^[^\\w]+|[^\\w]+$", "", word)], ...] for every distinct alignment
                       word with a non-ASCII non-alphanumeric char or a combining mark, plus samples
    pericopes.json     {set: [[vid, heading index or -1], ...]} run-length encoded over every verse id
                       in the verses table, for the heading sets rk2011, bsb, ruf, efo (vids.json: those ids)
    range_labels.json  [[first_ref, last_ref, range_label], ...]
    definitions.json.gz  [[strong, def_en, format_definition(def_en)], ...] for every lexicon row (gzip)
    morph.json         [[code, lang, describe(code, lang)], ...] for every distinct (morph, lang) token

    python3 pipeline/v2db/gen_rust_fixtures.py --out /path/to/bible-api/tests/fixtures/v2
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def dump(path: Path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
    print(f"{path.name}: {len(obj)} entries, {path.stat().st_size // 1024} KB")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", help="comma-separated fixture names (without .json)")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    only = set(args.only.split(",")) if args.only else None
    want = lambda n: only is None or n in only

    import local_api as L  # noqa: E402
    import morph  # noqa: E402
    con = L.con

    if want("fold"):
        items = [chr(cp) for cp in range(0x3000) if not 0xD800 <= cp <= 0xDFFF]
        for b in L.BOOKS_BY_ORD.values():
            items += [b["name_hu"], b["name_en"], b["osis"]]
        items += [n for names in L._SHORT.values() for n in names.split()]
        items += ["  Ján 3,16 ", "1. Kor", "Énekek éneke", "Ő ű ŐŰ", "a,,b", "x́y", "İstanbul", "ﬁ", "Ａ",
                  "naïve café", "Σίσυφος", "דָּבָר", "Ž̌z", "\t a \n", "Mózes I.", "Zsolt.", "1Móz", "Bír.", ""]
        dump(out / "fold.json", [[s, L.fold(s)] for s in items])

    if want("word_edges"):
        strip = lambda w: re.sub(r"^[^\w]+|[^\w]+$", "", w)
        words = set()
        for (js,) in con.execute("SELECT words FROM verse_alignments"):
            for w in json.loads(js):
                if w and isinstance(w[0], str):
                    words.add(w[0])
        words = sorted(words)
        import unicodedata as ud
        rnd = random.Random(7)
        diff_all = [w for w in words if strip(w) != w]
        # every word whose stripped edges are not plain ASCII punctuation, or that holds a combining
        # mark (where Python's \w and naive alphanumeric tests differ); plus random samples
        special = [w for w in words if any(ord(c) > 127 and (not c.isalnum() or ud.category(c).startswith("M")) for c in w)]
        diff = [[w, strip(w)] for w in sorted(set(special) | set(rnd.sample(diff_all, min(5000, len(diff_all)))))]
        same = [[w, w] for w in rnd.sample([w for w in words if strip(w) == w], 3000)]
        extra = [[w, strip(w)] for w in ["“Hello,”", "—", "_x_", "á", "́á", "ἀγάπη·", "‘’", "", "12)", "(3"]]
        dump(out / "word_edges.json", diff + same + extra)

    if want("pericopes"):
        vids = sorted({r[0] % 100_000_000 for r in con.execute("SELECT id FROM verses")})
        res = {}
        for tid in ("rk2011", "bsb", "ruf", "efo"):
            index = {id(h): i for i, h in enumerate(L.HEADINGS_INDEX[tid])}
            rle, prev = [], None
            for vid in vids:
                b = L.BOOKS_BY_ORD[vid // 1_000_000]["osis"]
                osis = f"{b}.{vid % 1_000_000 // 1_000}.{vid % 1_000}"
                s, e, title = L.get_pericope_for_osis(osis, tid)
                if title is None:
                    i = -1
                else:
                    i = next(k for k, h in enumerate(L.HEADINGS_INDEX[tid]) if h[2] == s and h[3] == e and h[4] == title
                             and h[0] <= vid <= h[1])
                if i != prev:
                    rle.append([vid, i])
                    prev = i
            res[tid] = rle
            del index
        dump(out / "pericopes.json", res)
        dump(out / "vids.json", vids)

    if want("range_labels"):
        refs = ["Máté 22:34", "Máté 22:40", "Máté 23:2", "1János 1:5", "1János 2:11", "János 3:16", "Róma 1:1",
                "Ének 2:1", "Song of Songs 2:1", "Song of Songs 3:2", "Psalms 119:176", "Psalms 120:1",
                "Mózes I. 1:1", "Mózes I. 1:3", "Nope 1:1", "John.3", "A B C 1:2"]
        rows = []
        for a in refs:
            for b in refs:
                try:
                    rows.append([a, b, L.range_label([{"ref": a}, {"ref": b}])])
                except Exception as e:  # noqa: BLE001
                    rows.append([a, b, None])
        dump(out / "range_labels.json", rows)

    if want("definitions"):
        import gzip
        rows = [[s, d, L.format_definition(d)] for s, d in con.execute("SELECT strong, def_en FROM lexicon ORDER BY id")]
        path = out / "definitions.json.gz"
        path.write_bytes(gzip.compress(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
        print(f"{path.name}: {len(rows)} entries, {path.stat().st_size // 1024} KB")

    if want("references"):
        base = ["Jn 3,16-18", "Ján 3,16", "John 3:16-18", "Jn 3.12,1-20", "Ján 3,16; 4,1-5", "Ján 3-4", "Mt 5-6",
                "1Kor 13", "1 Kor 13,4-7", "1. Kor 13", "Ps 23", "Zsolt 23", "Zs 23,1", "Psalms 151", "Gen 1", "1Móz 1,1",
                "Én 2,1", "Song 2:1", "Jel 22,21", "Rev 22:21", "Jud 1,1", "Bír 5", "Mt 28,19-21", "Ps 119", "Ps 1-150",
                "Ján 3 16", "szeretet", "Kor 13", "Mózes 1", "Song of Songs 2:1", "Song of 3", "1 Sam 3", "2Kir 5,1",
                "3Jn 1", "Jn3,16", "jn 3,16", "JN 3,16", "Ján. 3,16", "Ján 3, 16", "Ján 3 ,16", "Ján 3,16 - 18",
                "Ján 3,16;17", "Ján 3,16 ; 17 ; 4,1", "Ján 3;4", "Ján 3,16,,17", "Ján 3,", "Ján 3,a", "Ján 3-",
                "Ján 3 - 5", "Ján 3,16-", "Ján 0", "Ján 3,0", "Jn 3,16\n17", "  Jn 3,16  ", "Jn", "Jn ", "3", "1",
                "1Kor", "1 1", "Ef 2,8-9", "Fil 4,13", "Péld 3,5-6", "Ézs 53", "ApCsel 2,1-4", "Gal 5,22.23",
                "Jak 1:5", "1Pt 5:7", "1Jn 4,8", "Mk 16,15", "Lk 2", "Obad 1", "Abd 1", "Jude 3", "Júd 3",
                "Phlm 1", "Filem 1,1", "Kol 3,1-4", "1Thess 4,13", "1Tessz 4", "2 Tim 3,16", "Zsid 11,1", "Róm 8,28",
                "Rom 8,28-39", "Joh 1,1", "Mát 5,3", "Máté 5,3", "Márk 1,1", "Lukács 1,1", "János 1,1", "Ruth 1,16",
                "Eszt 4,14", "Jób 19,25", "Préd 3,1", "Siral 3,22", "Ez 37", "Dán 3", "Hós 6,6", "Jóel 2,28",
                "Ám 5,24", "Jón 1", "Mik 6,8", "Náh 1", "Hab 2,4", "Zof 3,17", "Hag 1", "Zak 9,9", "Mal 3,10",
                "Isa 53:5", "Jer 29:11", "Lam 3:22-23", "Ezek 36:26", "Dan 3", "Hos 6:6", "Matt 5:3-12", "Mark 1:1",
                "Luke 2:1-20", "Acts 2:1-4", "1Cor 13:4-7", "2Cor 5:17", "Eph 2:8-9", "Phil 4:13", "Col 3", "Heb 11",
                "Jas 2:26", "1Pet 5:7", "1John 4:8", "Rev 21", "Genesis 1", "Exodus 20", "Psalm 23", "Proverbs 3:5",
                "Ps. 23", "Zs. 23", "Ján 99,1", "Ján 3,999", "Mt 1-40", "Gen 1-50", "Ps 1;2;3", "Ps 1, 2", "Ps 1.2",
                "Ps 1:2", "Ps 1:2-3,5,7-9", "Ps 1:2 - 3", "1 . Kor 13", "1.Kor 13", "1 .Kor 13", "2 Móz 20", "4Móz 6,24-26",
                "Én én 2", "Énekek 2", "Énekek éneke 2", "Ének 2", "Songs 2", "Cant 2", "Qoh 1", "Apoc 1", "Ap 1",
                "Csel 1", "Ro 1", "Re 1", "Jo 1", "Ja 1", "Ma 1", "Mi 1", "Na 1", "Ne 1", "Ru 1", "Es 1", "Ez 1",
                "Joel 1", "Jon 1", "Ezra 1", "Ezr 1", "Neh 1", "Hag 1:1", "1Ki 1", "2Ch 1", "1Th 1", "2Th 1",
                "Jn 3,16 18", "Jn 3,16-18a", "Jn ٣", "Ján ³", "Jn 3,16!", "Jn 3:16?", "„Jn 3,16”", "(Jn 3,16)",
                "Jn\t3,16", "Jn\u00a03,16", "Jn 3\u00a0,16", "Ő 1", "Ű 1", "Ö 1", "ü 1", "Ár 1", "ÁÉÍ 1", "Jézus",
                "hegyi beszéd", "a hegyi beszéd", "love your enemies", "G26", "agapé G26", "Jn 3,16 G26", "",
                "Ján 3,16-18; 4", "Ján 3; 4,1", "Ján 3,16; 4-5", "Ján 3-4; 5", "Ján 3-4; 5,1", "Ján 3,16;  ;17",
                "Ján 3,16;", ";Ján 3", "Jn 1-2-3", "Jn 1:2:3", "Jn 1,2:3", "Jn 001", "Jn 1,001"]
        rows = []
        for q in base:
            q = q.encode().decode("unicode_escape") if "\\" in q else q
            m = L.REF_RE.match(q)
            book = L.resolve_book(m.group(1)) if m else None
            try:
                r = L.parse_reference(q, "rk2011")
            except Exception as e:  # noqa: BLE001
                r = None
            rows.append([q, book, [r[0], [list(x) for x in r[1]]] if r else None])
        dump(out / "references.json", rows)

    if want("morph"):
        codes = set()
        for lang, js in con.execute("SELECT lang, tokens FROM verse_tokens"):
            for t in json.loads(js):
                codes.add((t[5] or "", lang))
        rows = []
        for code, lang in sorted(codes):
            try:
                rows.append([code, lang, morph.describe(code, lang)])
            except Exception as e:  # noqa: BLE001  (Python crashes on this code: Rust must not panic)
                rows.append([code, lang, {"error": type(e).__name__}])
        dump(out / "morph.json", rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
