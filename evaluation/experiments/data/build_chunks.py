#!/usr/bin/env python3
"""
Round 2 Chunking, Versification Audit & Strong's TF-IDF Index Builder.
Implements all rules from 'Task: Bible vector search evaluation, round 2.md':
1. Cleans Revised Karoli 2011 (`hu_karoli_2011.json`) and maps its 1,665 official
   section headings from `karoli_2011_wp.json`, plus outputs `results/versification_karoli_2011.csv`.
2. Extracts pericope boundaries & headings for:
   - `revised-karoli-2011` (native Veritas 2011 headings)
   - `bsb` (BSB USFM \s1/\s2 headings)
   - `brenton` (borrows BSB OT boundaries & headings via verse ID)
   - `sblgnt` (SBLGNT XML <p> paragraph breaks, no headings)
   - `lxx-swete` (borrows BSB OT boundaries via verse ID, no headings)
   - `wlc` (WLC XML petuhot פ and setumot ס markers, no headings)
3. Builds chunks at 3 levels (`verse`, `window`, `pericope`, plus `pericope-noheading`
   for Hungarian and English), counting tokens with each model's own tokenizer and
   splitting pericopes > 409 tokens (80% of 512) at verse boundaries into ~200-token
   parts with 1 verse of overlap.
4. Builds the non-neural Strong's TF-IDF baseline (`L`) at all 3 levels for `wlc` and `sblgnt`
   under `vectors/tfidf-strongs/{wlc,sblgnt}/{verse,window,pericope}/`.
"""

import csv
import datetime
import hashlib
import html
import json
import os
import re
import socket
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict

import numpy as np
import pandas as pd
import scipy.sparse as sp
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize
from transformers import AutoTokenizer

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(BASE_DIR, "data", "raw")
PROC_DIR = os.path.join(BASE_DIR, "data", "processed")
CHUNKS_DIR = os.path.join(BASE_DIR, "data", "chunks")
VECTORS_DIR = os.path.join(BASE_DIR, "vectors")
RESULTS_DIR = os.path.join(BASE_DIR, "results")

os.makedirs(CHUNKS_DIR, exist_ok=True)
os.makedirs(VECTORS_DIR, exist_ok=True)
os.makedirs(RESULTS_DIR, exist_ok=True)

OSIS_BOOKS = [
    "Gen", "Exod", "Lev", "Num", "Deut", "Josh", "Judg", "Ruth", "1Sam", "2Sam",
    "1Kgs", "2Kgs", "1Chr", "2Chr", "Ezra", "Neh", "Esth", "Job", "Ps", "Prov",
    "Eccl", "Song", "Isa", "Jer", "Lam", "Ezek", "Dan", "Hos", "Joel", "Amos",
    "Obad", "Jonah", "Mic", "Nah", "Hab", "Zeph", "Hag", "Zech", "Mal",
    "Matt", "Mark", "Luke", "John", "Acts", "Rom", "1Cor", "2Cor", "Gal", "Eph",
    "Phil", "Col", "1Thess", "2Thess", "1Tim", "2Tim", "Titus", "Phlm", "Heb",
    "Jas", "1Pet", "2Pet", "1John", "2John", "3John", "Jude", "Rev",
]
BOOK_RANK = {b: i for i, b in enumerate(OSIS_BOOKS)}

USFM_TO_OSIS = {
    "GEN": "Gen", "EXO": "Exod", "LEV": "Lev", "NUM": "Num", "DEU": "Deut",
    "JOS": "Josh", "JDG": "Judg", "RUT": "Ruth", "1SA": "1Sam", "2SA": "2Sam",
    "1KI": "1Kgs", "2KI": "2Kgs", "1CH": "1Chr", "2CH": "2Chr", "EZR": "Ezra",
    "NEH": "Neh", "EST": "Esth", "JOB": "Job", "PSA": "Ps", "PRO": "Prov",
    "ECC": "Eccl", "SNG": "Song", "ISA": "Isa", "JER": "Jer", "LAM": "Lam",
    "EZK": "Ezek", "DAN": "Dan", "HOS": "Hos", "JOL": "Joel", "AMO": "Amos",
    "OBA": "Obad", "JON": "Jonah", "MIC": "Mic", "NAM": "Nah", "HAB": "Hab",
    "ZEP": "Zeph", "HAG": "Hag", "ZEC": "Zech", "MAL": "Mal",
    "MAT": "Matt", "MRK": "Mark", "LUK": "Luke", "JHN": "John", "ACT": "Acts",
    "ROM": "Rom", "1CO": "1Cor", "2CO": "2Cor", "GAL": "Gal", "EPH": "Eph",
    "PHP": "Phil", "COL": "Col", "1TH": "1Thess", "2TH": "2Thess", "1TI": "1Tim",
    "2TI": "2Tim", "TIT": "Titus", "PHM": "Phlm", "HEB": "Heb", "JAS": "Jas",
    "1PE": "1Pet", "2PE": "2Pet", "1JN": "1John", "2JN": "2John", "3JN": "3John",
    "JUD": "Jude", "REV": "Rev",
}

SBLGNT_NAME_TO_OSIS = {
    "Matthew": "Matt", "Mark": "Mark", "Luke": "Luke", "John": "John",
    "Acts": "Acts", "Romans": "Rom", "1 Corinthians": "1Cor", "2 Corinthians": "2Cor",
    "Galatians": "Gal", "Ephesians": "Eph", "Philippians": "Phil", "Colossians": "Col",
    "1 Thessalonians": "1Thess", "2 Thessalonians": "2Thess", "1 Timothy": "1Tim",
    "2 Timothy": "2Tim", "Titus": "Titus", "Philemon": "Phlm", "Hebrews": "Heb",
    "James": "Jas", "1 Peter": "1Pet", "2 Peter": "2Pet", "1 John": "1John",
    "2 John": "2John", "3 John": "3John", "Jude": "Jude", "Revelation": "Rev",
}


def sort_osis_ids(osis_ids: list[str]) -> list[str]:
    def key_fn(oid: str):
        b, c, v = oid.split(".")
        return (BOOK_RANK[b], int(c), int(v))
    return sorted(osis_ids, key=key_fn)


def format_heading_prefix(heading: str, body: str) -> str:
    if not heading:
        return body
    h = heading.strip()
    if h[-1] not in ".?!:":
        return f"{h}. {body}"
    return f"{h} {body}"


def clean_karoli_2011_and_extract_headings(bsb: dict[str, str]):
    """
    1. Parse native Revised Karoli 2011 from `karoli_2011_wp.json` (`31,168` verses + `1,665` headings).
    2. Parse aligned `Hkarolirev2011-TW.ont` (`31,102` verses), extract the native->aligned OSIS map
       from parenthetical `(ch,v)` / `(v)` markers, and strip the markers for clean text.
    3. Write `results/versification_karoli_2011.csv` reporting unpaired counts by book.
    4. Return `(cleaned_karoli_2011, karoli_headings_by_aligned_osis)`.
    """
    with open(os.path.join(RAW_DIR, "karoli_2011_wp.json"), encoding="utf-8") as f:
        wp_items = json.load(f)

    parents = sorted([x for x in wp_items if x["parent"] == 0], key=lambda x: x["id"])
    assert len(parents) == 66

    native_verses = {}
    native_headings = {}
    for b_idx, p in enumerate(parents):
        book = OSIS_BOOKS[b_idx]
        children = [x for x in wp_items if x["parent"] == p["id"]]
        ch_map = {}
        for x in children:
            m = re.search(r"(\d+)", x["title"]["rendered"]) or re.search(r"(\d+)", x["slug"])
            if m:
                ch_map[int(m.group(1))] = x
        for ch_num, ch_item in sorted(ch_map.items()):
            raw_html = ch_item["content"]["rendered"]
            pending_heading = None
            curr_v = 1
            for pm in re.finditer(r"<p\s+class=\"([^\"]+)\"[^>]*>(.*?)</p>", raw_html, re.S):
                cls = pm.group(1).split()[0]
                p_html = pm.group(2)
                if cls in ("bibl_szov_cimecske", "fej_cimecsk"):
                    h_txt = re.sub(r"<br\s*/?>.*", "", p_html, flags=re.S)
                    h_txt = html.unescape(re.sub(r"<[^>]+>", "", h_txt)).strip()
                    if h_txt:
                        pending_heading = f"{pending_heading} — {h_txt}" if pending_heading else h_txt
                    continue
                p_html = re.sub(r"<span class=\"_idGenDropcap[^\"]*\">[^<]*</span>", "", p_html)
                parts = re.split(r"<span class=\"felsoindex[^\"]*\"[^>]*>\s*(\d+)\s*</span>", p_html)
                seg0 = re.sub(r"\s+", " ", re.sub(r"[∆*]", "", html.unescape(re.sub(r"<[^>]+>", "", parts[0])))).strip()
                if seg0:
                    oid = f"{book}.{ch_num}.{curr_v}"
                    if oid not in native_verses and pending_heading:
                        native_headings[oid] = pending_heading
                        pending_heading = None
                    native_verses[oid] = (native_verses.get(oid, "") + " " + seg0).strip()
                for i in range(1, len(parts), 2):
                    curr_v = int(parts[i])
                    seg = re.sub(r"\s+", " ", re.sub(r"[∆*]", "", html.unescape(re.sub(r"<[^>]+>", "", parts[i + 1])))).strip()
                    oid = f"{book}.{ch_num}.{curr_v}"
                    if pending_heading:
                        native_headings[oid] = pending_heading
                        pending_heading = None
                    if seg:
                        native_verses[oid] = (native_verses.get(oid, "") + " " + seg).strip()

    # Load KJV.csv to get the 31,102 OSIS slots of Hkarolirev2011-TW.ont
    kjv_osis = []
    from download_and_preprocess import SCROLLMAPPER_TO_OSIS
    with open(os.path.join(RAW_DIR, "KJV.csv"), encoding="utf-8") as f:
        for row in csv.DictReader(f):
            b = SCROLLMAPPER_TO_OSIS[row["Book"]]
            kjv_osis.append(f"{b}.{row['Chapter']}.{row['Verse']}")

    with open(os.path.join(RAW_DIR, "Hkarolirev2011-TW.ont"), encoding="utf-8-sig") as f:
        ont_lines = [line.strip() for line in f.read().splitlines()[:31102]]

    native_to_aligned = {}
    cleaned_karoli = {}
    for oid, raw_txt in zip(kjv_osis, ont_lines):
        book, ch_s, v_s = oid.split(".")
        ch = int(ch_s)
        m_cv = re.match(r"^\s*(?:\[[^\]]*\]\s*)?\((\d+),(\d+)\)", raw_txt)
        m_v = re.match(r"^\s*(?:\[[^\]]*\]\s*)?\((\d+)\)", raw_txt)
        if m_cv:
            nat_oid = f"{book}.{int(m_cv.group(1))}.{int(m_cv.group(2))}"
        elif m_v:
            nat_oid = f"{book}.{ch}.{int(m_v.group(1))}"
        else:
            nat_oid = oid
        native_to_aligned[nat_oid] = oid

        # Clean parenthetical verse-shift notes and Psalm title brackets
        c = re.sub(r"\(\d+(?:,\d+)?\)\s*", "", raw_txt)
        c = c.replace("[", "").replace("]", "")
        c = re.sub(r"\s+", " ", c).strip()
        # the source lost the hyphen of 51 compound names ("PaddanArámban", "KirjatJeárim"): a capital
        # inside a Hungarian word is always one (2026-11-18, pipeline/v2db/fix_rk2011_hyphens.py fixes built dbs)
        c = re.sub(r"(?<=[a-záéíóöőúüű])(?=[A-ZÁÉÍÓÖŐÚÜŰ])", "-", c)
        cleaned_karoli[oid] = c

    # Save cleaned hu_karoli_2011.json and hu_karoli_2011.csv
    with open(os.path.join(PROC_DIR, "hu_karoli_2011.json"), "w", encoding="utf-8") as f:
        json.dump(cleaned_karoli, f, ensure_ascii=False, indent=2)
    with open(os.path.join(PROC_DIR, "hu_karoli_2011.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["osis_id", "book", "chapter", "verse", "text"])
        for oid, txt in cleaned_karoli.items():
            b, c, v = oid.split(".")
            w.writerow([oid, b, int(c), int(v), txt])

    # Map native_headings onto aligned OSIS IDs
    aligned_headings = {}
    for nat_oid, h_txt in native_headings.items():
        al_oid = native_to_aligned.get(nat_oid, nat_oid)
        if al_oid in cleaned_karoli:
            aligned_headings[al_oid] = h_txt

    # Write versification audit table by book
    audit_rows = []
    for b in OSIS_BOOKS:
        nat_set = {k for k in native_verses if k.startswith(b + ".")}
        al_set = {k for k in cleaned_karoli if k.startswith(b + ".")}
        bsb_set = {k for k in bsb if k.startswith(b + ".")}
        audit_rows.append({
            "book": b,
            "native_karoli_2011_verses": len(nat_set),
            "bsb_verses": len(bsb_set),
            "native_paired_with_bsb": len(nat_set & bsb_set),
            "native_karoli_unpaired": len(nat_set - bsb_set),
            "bsb_unpaired_vs_native": len(bsb_set - nat_set),
            "mapped_karoli_2011_verses": len(al_set),
            "mapped_paired_with_bsb": len(al_set & bsb_set),
            "mapped_karoli_unpaired": len(al_set - bsb_set),
            "bsb_unpaired_vs_mapped": len(bsb_set - al_set),
        })
    with open(os.path.join(RESULTS_DIR, "versification_karoli_2011.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(audit_rows[0].keys()))
        w.writeheader()
        w.writerows(audit_rows)

    return cleaned_karoli, aligned_headings


def extract_bsb_headings() -> dict[str, str]:
    """Extract section headings (\s1, \s2) mapped to OSIS IDs from bsb_usfm.zip."""
    z = zipfile.ZipFile(os.path.join(RAW_DIR, "bsb_usfm.zip"))
    headings = {}
    for name in sorted(z.namelist()):
        if not name.endswith(".usfm"):
            continue
        code = os.path.basename(name).split(".")[0].upper()
        book = USFM_TO_OSIS.get(code)
        if not book:
            continue
        txt = z.read(name).decode("utf-8", errors="replace")
        curr_ch = 1
        pending_h = None
        for line in txt.splitlines():
            line_s = line.strip()
            mc = re.match(r"^\\c\s+(\d+)", line_s)
            if mc:
                curr_ch = int(mc.group(1))
                continue
            ms = re.match(r"^\\s[12]?\s+(.+)", line_s)
            if ms:
                h_clean = re.sub(r"\\f\s+.*?\\f\*", "", ms.group(1))
                h_clean = re.sub(r"\\[a-z0-9]+\*?", "", h_clean).strip()
                if h_clean:
                    pending_h = f"{pending_h} — {h_clean}" if pending_h else h_clean
                continue
            for mv in re.finditer(r"\\v\s+(\d+)", line_s):
                v_num = int(mv.group(1))
                oid = f"{book}.{curr_ch}.{v_num}"
                if pending_h and oid not in headings:
                    headings[oid] = pending_h
                    pending_h = None
    return headings


def extract_wlc_boundaries() -> set[str]:
    """
    Extract verse IDs that start a new paragraph in WLC (after petuhah פ or setumah ס,
    plus the start of each book and each Psalm).
    """
    starts = set()
    ns = {"osis": "http://www.bibletechnologies.net/2003/OSIS/namespace"}
    for b in OSIS_BOOKS[:39]:
        xml_path = os.path.join(RAW_DIR, f"wlc_{b}.xml")
        root = ET.parse(xml_path).getroot()
        prev_ended_para = True
        last_ch = None
        for v_el in root.findall(".//osis:verse", ns):
            oid = v_el.attrib.get("osisID")
            if not oid:
                continue
            ch = int(oid.split(".")[1])
            if prev_ended_para or (b == "Ps" and ch != last_ch):
                starts.add(oid)
            last_ch = ch
            # Check if this verse contains a petuhah (x-pe) or setumah (x-samekh)
            has_para_mark = False
            for seg in v_el.findall(".//osis:seg", ns):
                t = seg.attrib.get("type", "")
                if t in ("x-pe", "x-samekh"):
                    has_para_mark = True
            prev_ended_para = has_para_mark
    return starts


def extract_sblgnt_boundaries() -> set[str]:
    """
    Extract verse IDs that start a <p> paragraph in SBLGNT XML files.
    """
    starts = set()
    sbl_dir = os.path.join(RAW_DIR, "sblgnt_xml")
    for fn in sorted(os.listdir(sbl_dir)):
        if not fn.endswith(".xml"):
            continue
        root = ET.parse(os.path.join(sbl_dir, fn)).getroot()
        first_in_book = True
        for p_el in root.findall(".//p"):
            v_els = p_el.findall(".//verse-number")
            if v_els:
                raw_id = v_els[0].attrib.get("id", "").strip()
                m = re.match(r"^(.+?)\s+(\d+):(\d+)$", raw_id)
                if m:
                    b_name, ch, v = m.group(1), int(m.group(2)), int(m.group(3))
                    osis_b = SBLGNT_NAME_TO_OSIS.get(b_name)
                    if osis_b:
                        starts.add(f"{osis_b}.{ch}.{v}")
                        first_in_book = False
            elif first_in_book:
                pass
    return starts


def group_into_pericopes(
    verses: dict[str, str],
    boundary_starts: set[str],
    headings_map: dict[str, str] | None = None,
) -> list[dict]:
    """
    Group ordered verses into pericopes.
    A new pericope starts at:
    - The first verse of every book
    - The first verse of every Psalm (`Ps.<ch>.1`)
    - Any verse in `boundary_starts` (or `headings_map`)
    """
    ordered_ids = sort_osis_ids(list(verses.keys()))
    pericopes = []
    curr_vids = []
    curr_book = None
    curr_ps_ch = None
    curr_heading = None

    for oid in ordered_ids:
        b, c_s, _ = oid.split(".")
        c = int(c_s)
        is_new_book = (b != curr_book)
        is_new_psalm = (b == "Ps" and c != curr_ps_ch)
        has_boundary = (oid in boundary_starts) or (headings_map is not None and oid in headings_map)

        if curr_vids and (is_new_book or is_new_psalm or has_boundary):
            pericopes.append({
                "verse_ids": curr_vids,
                "heading": curr_heading,
            })
            curr_vids = []
            curr_heading = None

        if not curr_vids:
            curr_heading = headings_map.get(oid) if headings_map else None
        curr_vids.append(oid)
        curr_book = b
        curr_ps_ch = c

    if curr_vids:
        pericopes.append({
            "verse_ids": curr_vids,
            "heading": curr_heading,
        })
    return pericopes


def build_windows_from_pericopes(
    pericopes: list[dict],
    verses: dict[str, str],
    translation: str,
    lang: str,
) -> list[dict]:
    """
    Window rule:
    3 consecutive verses, stride 2 (one verse of overlap).
    Never crosses a pericope boundary; a pericope's last window may hold 2 verses.
    """
    windows = []
    w_idx = 0
    for p in pericopes:
        vids = p["verse_ids"]
        n = len(vids)
        if n <= 3:
            w_vids = vids
            txt = " ".join(verses[v] for v in w_vids)
            windows.append({
                "chunk_id": f"{translation}__window__{w_idx:05d}__{w_vids[0]}",
                "level": "window",
                "verse_ids": w_vids,
                "text": txt,
                "translation": translation,
                "lang": lang,
                "heading": None,
                "is_split_part": False,
            })
            w_idx += 1
        else:
            i = 0
            while i < n:
                w_vids = vids[i : min(i + 3, n)]
                txt = " ".join(verses[v] for v in w_vids)
                windows.append({
                    "chunk_id": f"{translation}__window__{w_idx:05d}__{w_vids[0]}",
                    "level": "window",
                    "verse_ids": w_vids,
                    "text": txt,
                    "translation": translation,
                    "lang": lang,
                    "heading": None,
                    "is_split_part": False,
                })
                w_idx += 1
                if i + 3 >= n:
                    break
                i += 2
    return windows


def build_pericope_chunks_for_tokenizer(
    pericopes: list[dict],
    verses: dict[str, str],
    translation: str,
    lang: str,
    include_heading: bool,
    tok_len_fn,
    max_tokens: int = 409,
    target_part_tokens: int = 200,
) -> list[dict]:
    """
    Build pericope (or pericope-noheading) chunks using a specific model's token length function.
    If a pericope's token count exceeds 80% of 512 (409 tokens), cut at verse boundaries
    into parts of ~200 tokens with 1 verse of overlap, prepending the heading to every part.
    """
    level_name = "pericope" if include_heading else "pericope-noheading"
    chunks = []
    p_idx = 0

    # Pre-count verse token lengths for fast splitting
    v_tok_lens = {oid: tok_len_fn(txt) for oid, txt in verses.items()}

    for p in pericopes:
        vids = p["verse_ids"]
        h = p["heading"] if include_heading else None
        body = " ".join(verses[v] for v in vids)
        full_txt = format_heading_prefix(h, body) if h else body
        total_toks = tok_len_fn(full_txt)

        if total_toks <= max_tokens or len(vids) <= 1:
            chunks.append({
                "chunk_id": f"{translation}__{level_name}__{p_idx:05d}__{vids[0]}",
                "level": level_name,
                "verse_ids": vids,
                "text": full_txt,
                "translation": translation,
                "lang": lang,
                "heading": h,
                "token_count": total_toks,
                "is_split_part": False,
            })
            p_idx += 1
        else:
            # Split at verse boundaries into ~200-token parts with 1 verse of overlap
            h_toks = tok_len_fn(h + ". ") if h else 0
            start = 0
            n = len(vids)
            part_num = 1
            while start < n:
                acc_toks = h_toks
                end = start
                while end < n:
                    v_len = v_tok_lens[vids[end]]
                    # Always take at least 2 verses if possible so overlap=1 advances
                    if end > start + 1 and (acc_toks + v_len > target_part_tokens):
                        break
                    acc_toks += v_len
                    end += 1
                part_vids = vids[start:end]
                part_body = " ".join(verses[v] for v in part_vids)
                part_txt = format_heading_prefix(h, part_body) if h else part_body
                part_toks = tok_len_fn(part_txt)
                chunks.append({
                    "chunk_id": f"{translation}__{level_name}__{p_idx:05d}__{part_vids[0]}__p{part_num}",
                    "level": level_name,
                    "verse_ids": part_vids,
                    "text": part_txt,
                    "translation": translation,
                    "lang": lang,
                    "heading": h,
                    "token_count": part_toks,
                    "is_split_part": True,
                })
                p_idx += 1
                part_num += 1
                if end >= n:
                    break
                # 1 verse of overlap
                start = max(start + 1, end - 1)
    return chunks


def save_parquet_and_meta(chunks: list[dict], out_dir: str, meta: dict):
    os.makedirs(out_dir, exist_ok=True)
    rows = []
    for i, c in enumerate(chunks):
        txt_sha = hashlib.sha256(c["text"].encode("utf-8")).hexdigest()
        rows.append({
            "row": i,
            "chunk_id": c["chunk_id"],
            "level": c["level"],
            "verse_ids": c["verse_ids"],
            "heading": c["heading"],
            "is_split_part": bool(c["is_split_part"]),
            "token_count": int(c["token_count"]),
            "text_sha256": txt_sha,
        })
    df = pd.DataFrame(rows)
    df.to_parquet(os.path.join(out_dir, "chunks.parquet"), index=False)
    with open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


def build_tfidf_strongs_index(
    chunks: list[dict],
    strongs_map: dict[str, list[str]],
    text_slug: str,
    level: str,
    source_info: dict,
):
    """
    Build L (Strong's TF-IDF) baseline at verse, window, or pericope level.
    """
    docs = []
    for c in chunks:
        lemmas = []
        for vid in c["verse_ids"]:
            lemmas.extend(strongs_map.get(vid, []))
        docs.append(" ".join(lemmas))

    vec = TfidfVectorizer(lowercase=False, token_pattern=r"(?u)\b\w+\b", norm="l2")
    mat = vec.fit_transform(docs).astype(np.float32)
    mat = normalize(mat, norm="l2", axis=1, copy=False)

    out_dir = os.path.join(VECTORS_DIR, "tfidf-strongs", text_slug, level)
    os.makedirs(out_dir, exist_ok=True)
    sp.save_npz(os.path.join(out_dir, "matrix.npz"), mat)
    vocab = {k: int(v) for k, v in vec.vocabulary_.items()}
    with open(os.path.join(out_dir, "vocab.json"), "w", encoding="utf-8") as f:
        json.dump(vocab, f, ensure_ascii=False, indent=2)

    for c, d in zip(chunks, docs):
        c["token_count"] = len(d.split())

    meta = {
        "model_id": "tfidf-strongs",
        "hf_revision": None,
        "dims": int(mat.shape[1]),
        "chunks": int(mat.shape[0]),
        "dtype": "float32_sparse_csr",
        "normalisation": "l2",
        "query_prefix": "",
        "max_seq_length": None,
        "chunking": {
            "level": level,
            "window_size": 3 if level == "window" else None,
            "window_stride": 2 if level == "window" else None,
            "pericope_Heading_prepended": False,
        },
        "text_source": source_info["source"],
        "licence": source_info["licence"],
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "run_host": socket.gethostname(),
    }
    save_parquet_and_meta(chunks, out_dir, meta)
    print(f"  Built tfidf-strongs/{text_slug}/{level}: shape={mat.shape}")


def main():
    print("1. Loading processed corpora...")
    with open(os.path.join(PROC_DIR, "en_bsb.json")) as f:
        bsb = json.load(f)
    with open(os.path.join(PROC_DIR, "en_brenton.json")) as f:
        brenton = json.load(f)
    with open(os.path.join(PROC_DIR, "grc_nt.json")) as f:
        sblgnt = json.load(f)
    with open(os.path.join(PROC_DIR, "grc_lxx.json")) as f:
        lxx_swete = json.load(f)
    with open(os.path.join(PROC_DIR, "hbo_wlc.json")) as f:
        wlc = json.load(f)
    with open(os.path.join(PROC_DIR, "strongs_hbo.json")) as f:
        strongs_hbo = json.load(f)
    with open(os.path.join(PROC_DIR, "strongs_grc_nt.json")) as f:
        strongs_grc_nt = json.load(f)

    print("2. Cleaning Revised Karoli 2011 and extracting headings + versification audit...")
    karoli_2011, karoli_headings = clean_karoli_2011_and_extract_headings(bsb)
    bsb_headings = extract_bsb_headings()
    wlc_starts = extract_wlc_boundaries()
    sblgnt_starts = extract_sblgnt_boundaries()

    print(f"   Revised Karoli 2011 verses: {len(karoli_2011)}, headings: {len(karoli_headings)}")
    print(f"   BSB verses: {len(bsb)}, headings: {len(bsb_headings)}")
    print(f"   WLC verses: {len(wlc)}, paragraph starts: {len(wlc_starts)}")
    print(f"   SBLGNT verses: {len(sblgnt)}, paragraph starts: {len(sblgnt_starts)}")

    # Group each text into base pericopes
    pericopes_map = {
        "revised-karoli-2011": group_into_pericopes(karoli_2011, set(karoli_headings.keys()), karoli_headings),
        "bsb": group_into_pericopes(bsb, set(bsb_headings.keys()), bsb_headings),
        # Brenton has no headings in source -> borrow BSB's boundaries & headings via verse ID
        "brenton": group_into_pericopes(brenton, set(bsb_headings.keys()), bsb_headings),
        # SBLGNT uses its own <p> paragraph breaks, no headings
        "sblgnt": group_into_pericopes(sblgnt, sblgnt_starts, None),
        # Swete LXX has no paragraph breaks -> borrow BSB's boundaries via verse ID, no headings
        "lxx-swete": group_into_pericopes(lxx_swete, set(bsb_headings.keys()), None),
        # WLC uses petuhot/setumot paragraph markers, no headings
        "wlc": group_into_pericopes(wlc, wlc_starts, None),
    }

    corpora_info = {
        "revised-karoli-2011": {
            "verses": karoli_2011, "lang": "hu", "has_headings": True,
            "source": "Veritas Kiado / Protestans Media Alapitvany (2011)",
            "licence": "Copyrighted: experiment only, never commit or publish the text",
        },
        "bsb": {
            "verses": bsb, "lang": "en", "has_headings": True,
            "source": "Berean Standard Bible (scrollmapper/bible_databases & bereanbible.com USFM)",
            "licence": "Public domain (CC0)",
        },
        "brenton": {
            "verses": brenton, "lang": "en", "has_headings": True,
            "source": "Brenton English Septuagint (eBible.org; boundaries borrowed from BSB)",
            "licence": "Public domain",
        },
        "sblgnt": {
            "verses": sblgnt, "lang": "grc", "has_headings": False,
            "source": "SBLGNT via STEPBible TAGNT & LogosBible/SBLGNT XML",
            "licence": "CC BY 4.0",
        },
        "lxx-swete": {
            "verses": lxx_swete, "lang": "grc", "has_headings": False,
            "source": "Swete Old Testament in Greek (nathans/lxx-swete; boundaries borrowed from BSB)",
            "licence": "CC BY-SA 4.0",
        },
        "wlc": {
            "verses": wlc, "lang": "hbo", "has_headings": False,
            "source": "Westminster Leningrad Codex (openscriptures/morphhb)",
            "licence": "Text public domain, tagging CC BY 4.0",
        },
    }

    print("3. Loading tokenizers to count tokens and split long pericopes (>409 tokens)...")
    # Tokenizer families:
    # - xlmr: BAAI/bge-m3 & intfloat/multilingual-e5-large (identical XLM-R tokenizer)
    # - sphilberta: bowphs/SPhilBerta
    # - berel: dicta-il/BEREL_3.0
    # - qwen3: Qwen/Qwen3-Embedding-0.6B & Qwen/Qwen3-Embedding-4B (identical Qwen3 tokenizer)
    tok_xlmr = AutoTokenizer.from_pretrained("BAAI/bge-m3")
    tok_sphil = AutoTokenizer.from_pretrained("bowphs/SPhilBerta")
    tok_berel = AutoTokenizer.from_pretrained("dicta-il/BEREL_3.0")
    tok_qwen = AutoTokenizer.from_pretrained("Qwen/Qwen3-Embedding-0.6B")

    tokenizers = {
        "xlmr": lambda s: len(tok_xlmr.encode(s, add_special_tokens=True)),
        "sphilberta": lambda s: len(tok_sphil.encode(s, add_special_tokens=True)),
        "berel": lambda s: len(tok_berel.encode(s, add_special_tokens=True)),
        "qwen3": lambda s: len(tok_qwen.encode(s, add_special_tokens=True)),
    }

    # Which tokenizer family each text needs:
    text_tok_families = {
        "revised-karoli-2011": ["xlmr", "qwen3"],
        "bsb": ["xlmr", "sphilberta", "qwen3"],
        "brenton": ["xlmr", "sphilberta"],
        "sblgnt": ["xlmr", "sphilberta"],
        "lxx-swete": ["xlmr", "sphilberta"],
        "wlc": ["xlmr", "berel"],
    }

    chunk_summary = []

    for text_slug, info in corpora_info.items():
        v_map = info["verses"]
        lang = info["lang"]
        pericopes = pericopes_map[text_slug]
        ordered_vids = sort_osis_ids(list(v_map.keys()))

        # Base verse chunks
        verse_chunks = []
        for idx, vid in enumerate(ordered_vids):
            verse_chunks.append({
                "chunk_id": f"{text_slug}__verse__{idx:05d}__{vid}",
                "level": "verse",
                "verse_ids": [vid],
                "text": v_map[vid],
                "translation": text_slug,
                "lang": lang,
                "heading": None,
                "is_split_part": False,
            })

        # Base window chunks
        window_chunks = build_windows_from_pericopes(pericopes, v_map, text_slug, lang)

        # For each tokenizer family needed by this text, compute token counts & split pericopes
        for fam in text_tok_families[text_slug]:
            t_fn = tokenizers[fam]
            v_c = []
            for c in verse_chunks:
                cc = dict(c)
                cc["token_count"] = t_fn(c["text"])
                v_c.append(cc)

            w_c = []
            for c in window_chunks:
                cc = dict(c)
                cc["token_count"] = t_fn(c["text"])
                w_c.append(cc)

            p_c = build_pericope_chunks_for_tokenizer(
                pericopes, v_map, text_slug, lang,
                include_heading=info["has_headings"],
                tok_len_fn=t_fn,
            )

            out_bundle = {
                "verse": v_c,
                "window": w_c,
                "pericope": p_c,
            }

            if info["has_headings"]:
                p_noh = build_pericope_chunks_for_tokenizer(
                    pericopes, v_map, text_slug, lang,
                    include_heading=False,
                    tok_len_fn=t_fn,
                )
                out_bundle["pericope-noheading"] = p_noh

            bundle_path = os.path.join(CHUNKS_DIR, f"{text_slug}__{fam}.json")
            with open(bundle_path, "w", encoding="utf-8") as f:
                json.dump(out_bundle, f, ensure_ascii=False)

            for lvl, clist in out_bundle.items():
                n_split = sum(1 for x in clist if x["is_split_part"])
                tot_tok = sum(x["token_count"] for x in clist)
                chunk_summary.append({
                    "text": text_slug,
                    "tokenizer_family": fam,
                    "level": lvl,
                    "chunks": len(clist),
                    "split_parts": n_split,
                    "total_tokens": tot_tok,
                    "mean_tokens": round(tot_tok / max(len(clist), 1), 1),
                })
                print(f"  [{text_slug} | {fam} | {lvl}] chunks={len(clist)} (split_parts={n_split}), total_tokens={tot_tok:,}")

        # Build Strong's TF-IDF baseline (L) for wlc and sblgnt using xlmr pericope split
        if text_slug in ("wlc", "sblgnt"):
            s_map = strongs_hbo if text_slug == "wlc" else strongs_grc_nt
            with open(os.path.join(CHUNKS_DIR, f"{text_slug}__xlmr.json"), encoding="utf-8") as f:
                xlmr_bundle = json.load(f)
            for lvl in ("verse", "window", "pericope"):
                build_tfidf_strongs_index(xlmr_bundle[lvl], s_map, text_slug, lvl, info)

    with open(os.path.join(RESULTS_DIR, "chunk_stats.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(chunk_summary[0].keys()))
        w.writeheader()
        w.writerows(chunk_summary)
    print("Done! Wrote chunk_stats.csv and tfidf-strongs indices.")


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.join(BASE_DIR, "data"))
    main()
