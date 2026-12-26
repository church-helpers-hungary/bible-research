#!/usr/bin/env python3
"""Extract UF, RUF, and KNB from the v1 Rust API database, map to canonical OSIS,
extract RUF section headings, and build word-level alignments (verse_alignments).

Reads:
  - the v1 API's D1 database as SQLite (path in V1_DB)
  - pipeline/v2db/out/bible_v2_int_compact.sqlite
  - pipeline/alignment-gpu/input_bundle.json.gz
  - pipeline/alignment-gpu/output/candidates_rk2011.json.gz
  - pipeline/alignment-gpu/output/candidates_karoli1908.json.gz

Writes:
  - evaluation/experiments/data/processed/hu_uf.json
  - evaluation/experiments/data/processed/hu_ruf.json
  - evaluation/experiments/data/processed/hu_knb.json
  - evaluation/experiments/data/processed/hu_ruf_headings.json
  - pipeline/alignment-gpu/output/candidates_{uf,ruf,knb}.json.gz
  - pipeline/v2db/out/alignments/{uf,ruf,knb}.json.gz
"""
from __future__ import annotations

import gzip
import json
import os
import math
import re
import sqlite3
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT.parent / "evaluation" / "experiments" / "data" / "processed"
JOB = ROOT / "alignment-gpu"
OUT = Path(__file__).resolve().parent / "out"
ALIGN_DIR = OUT / "alignments"
V1_DB = Path(os.environ.get("V1_DB", "v1.sqlite"))  # copyrighted translations: bring your own copy
V2_DB = OUT / "bible_v2_int_compact.sqlite"

sys.path.insert(0, str(JOB))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from align_gpu import statistical_all  # noqa: E402
from apply_alignments import FUNCTION_WORDS, decide, norm_key  # noqa: E402
from prepare_input import tokenize  # noqa: E402

H3_RX = re.compile(r"<h3[^>]*>(.*?)</h3>", re.S | re.I)


def clean_html(text: str) -> str:
    txt = H3_RX.sub(" ", text)
    txt = re.sub(r"<[^>]+>", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def stems(text: str) -> set[str]:
    s = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
    return {w[:5] for w in re.findall(r"\w+", s) if len(w) >= 4}


def align_chapter_dp(src_verses: list[tuple[int, str]], rk_chapter: dict[int, str]) -> dict[int, str]:
    """Monotonically align `src_verses` [(v_num, text)] to canonical `rk_chapter` {v_num: text}.
    Handles omitted Textus Receptus verses (1->0) and split verses (2->1) cleanly."""
    rk_nums = sorted(rk_chapter)
    m, n = len(src_verses), len(rk_nums)
    if not m or not n:
        return {v: t for v, t in src_verses}

    src_stems = [stems(t) for _, t in src_verses]
    rk_stems = [stems(rk_chapter[v]) for v in rk_nums]

    def sim(st_a: set[str], st_b: set[str], va: int, vb: int) -> float:
        overlap = len(st_a & st_b) / max(1, min(len(st_a), len(st_b), 6))
        pos_pen = 0.08 * min(abs(va - vb), 5)
        return overlap - pos_pen

    # DP states: dp[i][j] = best score aligning src_verses[:i] to rk_nums[:j]
    NEG_INF = -1e9
    dp = [[NEG_INF] * (n + 1) for _ in range(m + 1)]
    back = [[None] * (n + 1) for _ in range(m + 1)]
    dp[0][0] = 0.0
    for j in range(1, n + 1):
        dp[0][j] = dp[0][j - 1] - 0.35
        back[0][j] = (0, j - 1, "skip_rk")

    for i in range(1, m + 1):
        va, sa = src_verses[i - 1][0], src_stems[i - 1]
        for j in range(1, n + 1):
            vb, sb = rk_nums[j - 1], rk_stems[j - 1]
            # 1-to-1 match
            sc1 = dp[i - 1][j - 1] + sim(sa, sb, va, vb)
            best, bptr = sc1, (i - 1, j - 1, "1:1")
            # skip RK verse (omitted verse in src, e.g. TR omission)
            sc_skip = dp[i][j - 1] - 0.35
            if sc_skip > best:
                best, bptr = sc_skip, (i, j - 1, "skip_rk")
            # merge 2 src verses into 1 RK verse (split verse in src)
            if i >= 2:
                va0, sa0 = src_verses[i - 2][0], src_stems[i - 2]
                sc_m2 = dp[i - 2][j - 1] + sim(sa0 | sa, sb, va0, vb) - 0.20
                if sc_m2 > best:
                    best, bptr = sc_m2, (i - 2, j - 1, "2:1")
            dp[i][j] = best
            back[i][j] = bptr

    out: dict[int, str] = {}
    i, j = m, n
    pairs = []
    while i > 0 or j > 0:
        pi, pj, op = back[i][j]
        if op == "1:1":
            pairs.append((rk_nums[j - 1], src_verses[i - 1][1]))
        elif op == "2:1":
            pairs.append((rk_nums[j - 1], src_verses[i - 2][1] + " " + src_verses[i - 1][1]))
        i, j = pi, pj
    for vn, txt in reversed(pairs):
        out[vn] = (out[vn] + " " + txt).strip() if vn in out else txt
    return out


def map_knb_special(book: str, ch: int, v: int) -> str | None:
    """Map KNB's Catholic Dan 3 and Esth 3,4,5,8,10 verse numbers to Hebrew/Hungarian native refs,
    returning None for deuterocanonical additions."""
    if book == "Dan":
        if ch in (13, 14):
            return None
        if ch == 3:
            if 24 <= v <= 90:
                return None
            if 91 <= v <= 100:
                return f"Dan.3.{v - 67}"  # 91..97 -> Dan.3.24..30, 98..100 -> Dan.3.31..33 (-> Dan.4.1..3 via vmap)
    elif book == "Esth":
        if ch == 3:
            if 14 <= v <= 20 or v >= 24:
                return None
            if v in (21, 22):
                return "Esth.3.14"
            if v == 23:
                return "Esth.3.15"
        elif ch == 4:
            if v >= 19:
                return None
            if v in (13, 14):
                return "Esth.4.13"
            if v == 15:
                return "Esth.4.14"
            if v in (16, 17):
                return "Esth.4.16" if v == 17 else "Esth.4.15"
            if v == 18:
                return "Esth.4.17"
        elif ch == 5:
            if 3 <= v <= 17:
                return None
            if v >= 18:
                return f"Esth.5.{v - 15}"  # 18..29 -> Esth.5.3..14
        elif ch == 8:
            if 15 <= v <= 39:
                return None
            if v in (13, 14):
                return "Esth.8.13"
            if v in (40, 41):
                return "Esth.8.14"
            if v >= 42:
                return f"Esth.8.{v - 27}"  # 42..44 -> Esth.8.15..17
        elif ch == 10 and v >= 4:
            return None
    return f"{book}.{ch}.{v}"


def extract_texts_and_headings():
    con1 = sqlite3.connect(V1_DB)
    con2 = sqlite3.connect(V2_DB)
    books = dict(con2.execute("SELECT ord, osis FROM books").fetchall())
    book_ord = {osis: ord_id for ord_id, osis in books.items()}
    vmap = dict(con2.execute("SELECT native_ref, osis_id FROM verse_map").fetchall())
    vmap["3John.1.15"] = "3John.1.14"
    vmap["Rev.12.18"] = "Rev.12.17"

    rk_by_ch: dict[tuple[str, int], dict[int, str]] = defaultdict(dict)
    rk_osis_ordered = []
    for vid, txt in con2.execute("SELECT id, text FROM verses WHERE id BETWEEN 200000000 AND 299999999 ORDER BY id"):
        v = vid - 200_000_000
        b, c, vn = books[v // 1_000_000], v // 1000 % 1000, v % 1000
        rk_by_ch[(b, c)][vn] = txt
        rk_osis_ordered.append(f"{b}.{c}.{vn}")

    # Recover Psalm 119:100..176 where bible_verses_id = 0 in search_translations
    ps119_extra = {0: {}, 2: {}}
    for tid_num, base_id in [(0, 48121), (2, 48123)]:
        for v in range(100, 177):
            row = con1.execute("SELECT text FROM bible_verse_translation WHERE id = ? AND trans = ?",
                               (base_id + 3 * (v - 100), tid_num)).fetchone()
            if row and row[0] and row[0].strip():
                ps119_extra[tid_num][v] = row[0]

    texts_out = {}
    ruf_raw_headings = []

    for trans_num, tid in [(0, "uf"), (1, "ruf"), (2, "knb")]:
        rows = con1.execute("""
            SELECT v.bible_books_id, v.chapter, v.verse, t.text
            FROM bible_verse_translation t
            JOIN bible_verses v ON v.id = t.bible_verses_id
            WHERE t.trans = ?
            ORDER BY v.bible_books_id, v.chapter, v.verse
        """, (trans_num,)).fetchall()
        if trans_num in ps119_extra:
            for v, txt in ps119_extra[trans_num].items():
                rows.append((19, 119, v, txt))
            rows.sort(key=lambda r: (r[0], r[1], r[2]))

        if tid == "knb":
            # In KNB, Isa 9 and Hos 2 already use canonical chapter/verse boundaries except Hos 2 having 25 verses
            # First group by mapped (book, ch) and align chapters where verse counts differ
            by_ch: dict[tuple[str, int], list[tuple[int, str]]] = defaultdict(list)
            for b_id, c, v, raw_txt in rows:
                if not raw_txt or not raw_txt.strip():
                    continue
                b = books[b_id]
                nat = map_knb_special(b, c, v)
                if nat is None:
                    continue
                # In KNB Isa 9:1..20 is canonical Isa 9:1..20 (plus v21 = Isa 9:21), so don't shift Isa 9 via vmap
                if b == "Isa" and c == 9:
                    osis = f"Isa.9.{v}"
                elif b == "Hos" and c in (1, 2):
                    osis = vmap.get(nat, nat)
                else:
                    osis = vmap.get(nat, nat)
                ob, oc, ov = osis.split(".")
                clean = clean_html(raw_txt)
                if clean:
                    by_ch[(ob, int(oc))].append((int(ov), clean))

            mapped: dict[str, str] = {}
            for (ob, oc), ch_rows in sorted(by_ch.items(), key=lambda kv: (book_ord[kv[0][0]], kv[0][1])):
                # Merge duplicate verse numbers within chapter (e.g. Psalm superscriptions mapped to v1)
                merged_ch: dict[int, str] = {}
                for vn, txt in ch_rows:
                    merged_ch[vn] = (merged_ch[vn] + " " + txt).strip() if vn in merged_ch else txt
                ch_list = sorted(merged_ch.items())
                rk_ch = rk_by_ch.get((ob, oc), {})
                if set(merged_ch.keys()) != set(rk_ch.keys()) and ob not in ("Dan", "Esth"):
                    aligned_ch = align_chapter_dp(ch_list, rk_ch)
                else:
                    aligned_ch = dict(ch_list)
                for vn, txt in aligned_ch.items():
                    mapped[f"{ob}.{oc}.{vn}"] = txt
            texts_out[tid] = mapped
        else:
            mapped = {}
            for b_id, c, v, raw_txt in rows:
                if not raw_txt or not raw_txt.strip():
                    continue
                b = books[b_id]
                nat = f"{b}.{c}.{v}"
                osis = vmap.get(nat, nat)
                if tid == "ruf":
                    ms = H3_RX.findall(raw_txt)
                    if ms:
                        title = " — ".join(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m)).strip()
                                           for m in ms if m.strip())
                        if title:
                            ruf_raw_headings.append((osis, title))
                clean = clean_html(raw_txt)
                if clean:
                    mapped[osis] = (mapped[osis] + " " + clean).strip() if osis in mapped else clean
            texts_out[tid] = mapped

    # Build RUF heading ranges (osis_start, osis_end, title) bounded by chapters or next heading
    ruf_verse_list = [o for o in rk_osis_ordered if o in texts_out["ruf"]]
    osis_idx = {o: i for i, o in enumerate(ruf_verse_list)}
    ruf_headings = []
    dedup_h = []
    seen_start = set()
    for osis, title in ruf_raw_headings:
        if osis in osis_idx and osis not in seen_start:
            seen_start.add(osis)
            dedup_h.append((osis, title))
    for k, (s_osis, title) in enumerate(dedup_h):
        si = osis_idx[s_osis]
        s_book = s_osis.split(".")[0]
        if k + 1 < len(dedup_h):
            next_si = osis_idx[dedup_h[k + 1][0]]
            ei = max(si, next_si - 1)
        else:
            ei = len(ruf_verse_list) - 1
        # Do not cross book boundary
        while ei > si and ruf_verse_list[ei].split(".")[0] != s_book:
            ei -= 1
        ruf_headings.append(["ruf", s_osis, ruf_verse_list[ei], title])

    con1.close()
    con2.close()
    return texts_out, ruf_headings


def clean_efo_html(text: str, is_psalm: bool = False) -> str:
    # Strip footnote markers <f>ⓐ</f>, combined-verse markers <n>[11-12]</n>, HTML comments
    txt = re.sub(r"<f>.*?</f>", " ", text, flags=re.S | re.I)
    txt = re.sub(r"<n>.*?</n>", " ", txt, flags=re.S | re.I)
    if not is_psalm:
        txt = re.sub(r"<e>.*?</e>", " ", txt, flags=re.S | re.I)
    txt = re.sub(r"<!--.*?-->", " ", txt, flags=re.S)
    txt = re.sub(r"<[^>]+>", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def map_efo_osis(book: str, ch: int, v: int) -> str:
    if book == "Song" and ch == 7:
        return "Song.6.13" if v == 1 else f"Song.7.{v - 1}"
    if book == "3John" and ch == 1 and v == 15:
        return "3John.1.14"
    if book == "Rev" and ch == 12 and v == 18:
        return "Rev.12.17"
    return f"{book}.{ch}.{v}"


def extract_efo_text_and_headings():
    efo_db = ROOT.parent / "evaluation" / "experiments" / "data" / "raw" / "ERV-hu.SQLite3"
    con_efo = sqlite3.connect(efo_db)
    con2 = sqlite3.connect(V2_DB)

    efo_books = [r[0] for r in con_efo.execute("SELECT book_number FROM books ORDER BY book_number").fetchall()]
    v2_books = con2.execute("SELECT ord, osis FROM books ORDER BY ord").fetchall()
    bnum_to_osis = {bnum: v[1] for bnum, v in zip(efo_books, v2_books)}
    ord_to_osis = {v[0]: v[1] for v in v2_books}

    rk_osis_ordered = []
    for (vid,) in con2.execute("SELECT id FROM verses WHERE id BETWEEN 200000000 AND 299999999 ORDER BY id"):
        v = vid - 200_000_000
        b, c, vn = ord_to_osis[v // 1_000_000], v // 1000 % 1000, v % 1000
        rk_osis_ordered.append(f"{b}.{c}.{vn}")

    mapped: dict[str, str] = {}
    for bnum, ch, v, raw_txt in con_efo.execute(
        "SELECT book_number, chapter, verse, text FROM verses ORDER BY book_number, chapter, verse"
    ):
        if not raw_txt or not raw_txt.strip():
            continue
        b = bnum_to_osis[bnum]
        osis = map_efo_osis(b, ch, v)
        clean = clean_efo_html(raw_txt, is_psalm=(b == "Ps"))
        if clean:
            mapped[osis] = (mapped[osis] + " " + clean).strip() if osis in mapped else clean

    efo_verse_list = [o for o in rk_osis_ordered if o in mapped]
    osis_idx = {o: i for i, o in enumerate(efo_verse_list)}

    raw_stories = con_efo.execute(
        "SELECT book_number, chapter, verse, order_if_several, title "
        "FROM stories WHERE title NOT LIKE '%<x>%' "
        "ORDER BY book_number, chapter, verse, order_if_several"
    ).fetchall()

    dedup_h = []
    by_start: dict[str, list[str]] = defaultdict(list)
    start_order = []
    for bnum, ch, v, _, title in raw_stories:
        b = bnum_to_osis[bnum]
        osis = map_efo_osis(b, ch, v)
        clean_t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", title)).strip()
        if clean_t and osis in osis_idx:
            if osis not in by_start:
                start_order.append(osis)
            by_start[osis].append(clean_t)

    for osis in start_order:
        dedup_h.append((osis, " — ".join(by_start[osis])))

    efo_headings = []
    for k, (s_osis, title) in enumerate(dedup_h):
        si = osis_idx[s_osis]
        s_book = s_osis.split(".")[0]
        if k + 1 < len(dedup_h):
            next_si = osis_idx[dedup_h[k + 1][0]]
            ei = max(si, next_si - 1)
        else:
            ei = len(efo_verse_list) - 1
        while ei > si and efo_verse_list[ei].split(".")[0] != s_book:
            ei -= 1
        efo_headings.append(["efo", s_osis, efo_verse_list[ei], title])

    con_efo.close()
    con2.close()
    return mapped, efo_headings


def build_alignments_for_new_translations(texts_out: dict[str, dict[str, str]]):
    """Produce candidates_{uf,ruf,knb}.json.gz and alignments/{uf,ruf,knb}.json.gz.
    Uses:
      1. Statistical IBM Model 1 (`statistical_all`) trained over the whole Bible for UF, RUF, KNB
         against `orig` tokens.
      2. Neural/stem candidate transferred from `rk2011` and `karoli1908` LaBSE candidates in the
         same verse, backed by the corpus-wide Hungarian stem -> Strong's probability table from
         RK2011 + Károli 1908 alignments + lexicon Hungarian glosses (constrained to tokens in the verse).
      3. `decide()` from `apply_alignments.py`."""
    with gzip.open(JOB / "input_bundle.json.gz", "rt", encoding="utf-8") as f:
        bundle = json.load(f)
    orig = bundle["orig"]
    renumber = bundle.get("bsb_renumber", {})
    rk_targets = bundle["targets"]["rk2011"]
    ka_targets = bundle["targets"]["karoli1908"]

    with gzip.open(JOB / "output" / "candidates_rk2011.json.gz", "rt", encoding="utf-8") as f:
        cands_rk = json.load(f)
    with gzip.open(JOB / "output" / "candidates_karoli1908.json.gz", "rt", encoding="utf-8") as f:
        cands_ka = json.load(f)

    # Build corpus-wide stem -> Counter(strong) from high-confidence RK2011 & Károli1908 alignments + lexicon
    stem_strong: dict[str, Counter] = defaultdict(Counter)
    for ref_tid in ("rk2011", "karoli1908"):
        with gzip.open(ALIGN_DIR / f"{ref_tid}.json.gz", "rt", encoding="utf-8") as f:
            al = json.load(f)
        for rows in al.values():
            for r in rows:
                if r[1] and (r[4] or 0) >= 0.75:
                    k = norm_key(r[0])[:5]
                    if k:
                        stem_strong[k][r[1]] += 1.0

    con2 = sqlite3.connect(V2_DB)
    for strong, g_hu in con2.execute("SELECT strong, gloss_hu FROM lexicon WHERE gloss_hu IS NOT NULL"):
        for w in re.findall(r"\w+", g_hu.lower()):
            k = norm_key(w)[:5]
            if len(k) >= 3:
                stem_strong[k][strong] += 2.0
    con2.close()

    stop = FUNCTION_WORDS["hu"]

    for tid, verse_texts in texts_out.items():
        print(f"Tokenising & running statistical IBM Model 1 for {tid} ...")
        tokenized = {o: tokenize(t) for o, t in verse_texts.items()}
        stat = statistical_all({o: [w for _, w in rows] for o, rows in tokenized.items()}, orig)

        cands_out = {}
        align_out = {}
        how = Counter()

        for osis, rows in tokenized.items():
            src = orig.get(osis, [])
            content = {t[0]: t[2] for t in src}
            ren = renumber.get(osis, {})

            # Index RK2011 and Károli 1908 words in this verse by normalized stem (5, 4, and 3 chars)
            ref_by_stem5: dict[str, list[tuple[int, int, list]]] = defaultdict(list)
            ref_by_stem4: dict[str, list[tuple[int, int, list]]] = defaultdict(list)
            ref_by_stem3: dict[str, list[tuple[int, int, list]]] = defaultdict(list)
            for ref_rows, ref_cands in ((rk_targets.get(osis, []), cands_rk.get(osis, [])),
                                        (ka_targets.get(osis, []), cands_ka.get(osis, []))):
                n_ref = max(1, len(ref_rows))
                for idx, ((_, rw), rc) in enumerate(zip(ref_rows, ref_cands)):
                    rc_mapped = ren[rc[0]] + rc[2:] if rc[1] is None and rc[0] in ren else rc
                    if rc_mapped[0] is not None:
                        k = norm_key(rw)
                        if k:
                            ref_by_stem5[k[:5]].append((idx, n_ref, rc_mapped))
                            if len(k) >= 4:
                                ref_by_stem4[k[:4]].append((idx, n_ref, rc_mapped))
                            if len(k) >= 3:
                                ref_by_stem3[k[:3]].append((idx, n_ref, rc_mapped))

            n_words = max(1, len(rows))
            n_src = max(1, len(src))
            stat_verse = stat.get(osis, [(-1, 0.0)] * len(rows))

            vc = []
            for i, (_, word) in enumerate(rows):
                j, s_score = stat_verse[i] if i < len(stat_verse) else (-1, 0.0)
                ss, spos = (src[j][1], src[j][0]) if (j >= 0 and j < len(src)) else (None, None)

                k = norm_key(word)
                ns, npos, nsc, mutual, cos = None, None, 0.0, 0, 0.0
                if k:
                    hits = (ref_by_stem5.get(k[:5])
                            or (ref_by_stem4.get(k[:4]) if len(k) >= 4 else None)
                            or (ref_by_stem3.get(k[:3]) if len(k) >= 3 else None))
                    if hits:
                        # Pick the hit closest in relative verse position with highest neural score
                        best_h = max(hits, key=lambda h: h[2][2] - 0.15 * abs(i / n_words - h[0] / h[1]))
                        ns, npos, nsc, mutual, cos = best_h[2][:5]
                    elif src and len(k) >= 3 and k[:5] in stem_strong:
                        # Check if any original token in this verse matches this Hungarian stem in corpus/lexicon
                        sc_counts = stem_strong[k[:5]]
                        tot_stem = sum(sc_counts.values())
                        best_tok = None
                        for t_idx, (t_pos, t_strong, t_cont) in enumerate(src):
                            if t_strong in sc_counts:
                                p_lex = sc_counts[t_strong] / tot_stem
                                diag = math.exp(-2.0 * abs((i + 0.5) / n_words - (t_idx + 0.5) / n_src))
                                sc = min(0.95, math.sqrt(p_lex * diag) * 1.25)
                                if best_tok is None or sc > best_tok[2]:
                                    best_tok = (t_strong, t_pos, sc, 1 if sc >= 0.50 else 0, round(sc, 3))
                        if best_tok is not None and best_tok[2] >= 0.25:
                            ns, npos, nsc, mutual, cos = best_tok

                cand = [ns, npos, round(float(nsc), 3), int(mutual), round(float(cos), 3),
                        ss, spos, round(float(s_score), 3)]
                vc.append(cand)

            cands_out[osis] = vc
            func = [norm_key(word) in stop for _, word in rows]
            first = [decide(c, content, f) for c, f in zip(vc, func)]
            claimed = frozenset(d[1] for d in first if d and d[3] == "agree" and d[1] is not None)
            recs = []
            for (surface, _), cand, f in zip(rows, vc, func):
                d = decide(cand, content, f, claimed)
                how[d[3] if d else "untagged"] += 1
                recs.append([surface, d[0], d[1], "m", round(d[2], 2)] if d else [surface, None, None, None, None])
            align_out[osis] = recs

        with gzip.open(JOB / "output" / f"candidates_{tid}.json.gz", "wt", encoding="utf-8") as f:
            json.dump(cands_out, f, ensure_ascii=False, separators=(",", ":"))
        with gzip.open(ALIGN_DIR / f"{tid}.json.gz", "wt", encoding="utf-8") as f:
            json.dump(align_out, f, ensure_ascii=False, separators=(",", ":"))

        n_tot = sum(how.values())
        tagged = n_tot - how["untagged"]
        print(f"  {tid}: {len(align_out):,} verses, {n_tot:,} words, {tagged:,} tagged ({100 * tagged / n_tot:.1f}%) | "
              + " | ".join(f"{k} {100 * v / n_tot:.1f}%" for k, v in how.most_common()))


def patch_local_databases(texts_out: dict[str, dict[str, str]], new_headings: list[list[str]]):
    """Insert new translations, headings, verses, and alignments into all 4 local SQLite DBs."""
    from build_local_db import T_ORD, TRANSLATIONS, dumps, split_osis, strip_marks, table_stats, verse_id
    tids = tuple(texts_out.keys())
    new_trans = [t for t in TRANSLATIONS if t[0] in tids]
    heading_tids = sorted({r[0] for r in new_headings})

    align_data = {}
    for tid in tids:
        with gzip.open(ALIGN_DIR / f"{tid}.json.gz", "rt", encoding="utf-8") as f:
            align_data[tid] = json.load(f)

    report = []
    summary = ["| Variant | File | Size | Rows | D1 rows written | Free-plan load days (95k/day) |",
               "| --- | --- | ---: | ---: | ---: | ---: |"]

    for variant in ("plan", "d1", "int", "int_compact"):
        path = OUT / f"bible_v2_{variant}.sqlite"
        if not path.exists():
            continue
        print(f"Patching {path.name} ...")
        con = sqlite3.connect(path)
        is_int = variant.startswith("int")
        compact = variant == "int_compact"
        d1 = variant == "d1"

        if is_int:
            con.executemany("INSERT OR REPLACE INTO translations VALUES (?,?,?,?,?,?)",
                            [(t[0], T_ORD[t[0]], *t[1:]) for t in new_trans])
        else:
            con.executemany("INSERT OR REPLACE INTO translations VALUES (?,?,?,?,?)", new_trans)

        for h_tid in heading_tids:
            con.execute("DELETE FROM headings WHERE translation_id = ?", (h_tid,))
        con.executemany("INSERT OR REPLACE INTO headings VALUES (?,?,?,?)",
                        [tuple(r) for r in new_headings])

        vrows = []
        al_rows = []
        for tid in tids:
            t_ord = T_ORD[tid]
            al_map = align_data[tid]
            for osis, text in texts_out[tid].items():
                plain = strip_marks(text)
                vid = verse_id(osis)
                b, c, v = split_osis(osis)
                if is_int:
                    vrows.append((t_ord * 100_000_000 + vid, text, plain if plain != text else None))
                elif d1:
                    vrows.append((tid, b, c, v, text, plain if plain != text else None))
                else:
                    vrows.append((tid, osis, b, c, v, text, plain))

                ar = al_map.get(osis) or [[w, None, None, None, None] for w in text.split()]
                if is_int:
                    js = dumps([w if w[1] is not None else [w[0]] for w in ar] if compact else ar)
                    al_rows.append((t_ord * 100_000_000 + vid, js))
                else:
                    al_rows.append((tid, osis, dumps(ar)))

        con.executemany(f"INSERT OR REPLACE INTO verses VALUES ({','.join('?' * len(vrows[0]))})", vrows)
        con.executemany(f"INSERT OR REPLACE INTO verse_alignments VALUES ({','.join('?' * len(al_rows[0]))})", al_rows)
        con.commit()
        con.close()

        stats, total = table_stats(path)
        writes = sum(s[3] for s in stats)
        summary.append(f"| `{variant}` | {path.name} | {total / 1e6:.0f} MB | {sum(s[1] for s in stats):,} | "
                       f"{writes:,} | {math.ceil(writes / 95_000)} |")
        report += [f"## Variant `{variant}` - {path.name}: **{total / 1e6:.1f} MB**", "",
                   "| Table | Rows | Indexes | D1 rows written | Table MB | Index MB |",
                   "| --- | ---: | ---: | ---: | ---: | ---: |"]
        for t, rows, ni, w, tb, ib in stats:
            report.append(f"| {t} | {rows:,} | {ni} | {w:,} | {tb / 1e6:.1f} | {ib / 1e6:.1f} |")
        report += [f"| **total** | **{sum(s[1] for s in stats):,}** | | **{writes:,}** | "
                   f"**{sum(s[4] for s in stats) / 1e6:.1f}** | **{sum(s[5] for s in stats) / 1e6:.1f}** |", ""]

    full_report = ["# API v2 database - local size measurement", "",
                   "Generated by `pipeline/v2db/build_local_db.py` + `pipeline/v2db/import_v1_translations.py` (10 translations). "
                   "D1 free limit: 500 MB per database.", "",
                   *summary, "",
                   "D1 rows written = rows x (1 + indexes on the table, incl. SQLite's hidden autoindex "
                   "for a non-integer PRIMARY KEY); verified against local workerd D1.", "",
                   *report]
    (OUT / "size_report.md").write_text("\n".join(full_report), encoding="utf-8")
    print("Updated pipeline/v2db/out/size_report.md")


def main():
    if "--efo-only" in sys.argv:
        print("Extracting EFO (Biblia: Egyszerű fordítás 2012) texts and headings ...")
        efo_map, efo_headings = extract_efo_text_and_headings()
        out_p = PROC / "hu_efo.json"
        out_p.write_text(json.dumps(efo_map, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  wrote {out_p.name}: {len(efo_map):,} canonical OSIS verses")
        h_p = PROC / "hu_efo_headings.json"
        h_p.write_text(json.dumps(efo_headings, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  wrote {h_p.name}: {len(efo_headings):,} section headings")
        texts_out = {"efo": efo_map}
        build_alignments_for_new_translations(texts_out)
        patch_local_databases(texts_out, efo_headings)
        return

    print("Extracting UF, RUF, KNB, EFO texts and RUF/EFO headings ...")
    texts_out, ruf_headings = extract_texts_and_headings()
    efo_map, efo_headings = extract_efo_text_and_headings()
    texts_out["efo"] = efo_map
    for tid, mp in texts_out.items():
        out_p = PROC / f"hu_{tid}.json"
        out_p.write_text(json.dumps(mp, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  wrote {out_p.name}: {len(mp):,} canonical OSIS verses")
    h_p = PROC / "hu_ruf_headings.json"
    h_p.write_text(json.dumps(ruf_headings, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  wrote {h_p.name}: {len(ruf_headings):,} section headings")
    eh_p = PROC / "hu_efo_headings.json"
    eh_p.write_text(json.dumps(efo_headings, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  wrote {eh_p.name}: {len(efo_headings):,} section headings")

    build_alignments_for_new_translations(texts_out)
    patch_local_databases(texts_out, ruf_headings + efo_headings)


if __name__ == "__main__":
    main()
