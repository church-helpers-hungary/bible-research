#!/usr/bin/env python3
"""
Download and preprocess public-domain / open-licensed Bible datasets:
- English (OT+NT): Berean Standard Bible (BSB) from scrollmapper/bible_databases (Public Domain)
- English (LXX): Brenton's Septuagint from eBible.org (Public Domain)
- Hungarian (OT+NT): Károli (1908 public-domain edition) from scrollmapper/bible_databases (Public Domain)
- Ancient Greek (NT): SBLGNT via STEPBible TAGNT (CC BY 4.0)
- Ancient Greek (LXX): Swete's Septuagint from nathans/lxx-swete (CC BY-SA 4.0)
  + lemma/Strong's lookup via STEPBible TBESG (CC BY 4.0) & LXX-Strongs/lemmatized table
- Biblical Hebrew (OT): Westminster Leningrad Codex (WLC) from openscriptures/morphhb (Text PD, Tagging CC BY 4.0)
- Topics: Nave's Topical Bible from BradyStephenson/bible-data (CC BY 4.0)
- Cross-references: OpenBible.info cross-references (CC BY)
"""

import csv
import io
import json
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from pathlib import Path
import requests

BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR / "raw"
PROC_DIR = BASE_DIR / "processed"

HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}

# Canonical 66 OSIS Book Abbreviations (matching morphhb and OpenBible)
SCROLLMAPPER_TO_OSIS = {
    "Genesis": "Gen", "Exodus": "Exod", "Leviticus": "Lev", "Numbers": "Num",
    "Deuteronomy": "Deut", "Joshua": "Josh", "Judges": "Judg", "Ruth": "Ruth",
    "I Samuel": "1Sam", "II Samuel": "2Sam", "I Kings": "1Kgs", "II Kings": "2Kgs",
    "I Chronicles": "1Chr", "II Chronicles": "2Chr", "Ezra": "Ezra", "Nehemiah": "Neh",
    "Esther": "Esth", "Job": "Job", "Psalms": "Ps", "Proverbs": "Prov",
    "Ecclesiastes": "Eccl", "Song of Solomon": "Song", "Isaiah": "Isa", "Jeremiah": "Jer",
    "Lamentations": "Lam", "Ezekiel": "Ezek", "Daniel": "Dan", "Hosea": "Hos",
    "Joel": "Joel", "Amos": "Amos", "Obadiah": "Obad", "Jonah": "Jonah",
    "Micah": "Mic", "Nahum": "Nah", "Habakkuk": "Hab", "Zephaniah": "Zeph",
    "Haggai": "Hag", "Zechariah": "Zech", "Malachi": "Mal",
    "Matthew": "Matt", "Mark": "Mark", "Luke": "Luke", "John": "John",
    "Acts": "Acts", "Romans": "Rom", "I Corinthians": "1Cor", "II Corinthians": "2Cor",
    "Galatians": "Gal", "Ephesians": "Eph", "Philippians": "Phil", "Colossians": "Col",
    "I Thessalonians": "1Thess", "II Thessalonians": "2Thess", "I Timothy": "1Tim",
    "II Timothy": "2Tim", "Titus": "Titus", "Philemon": "Phlm", "Hebrews": "Heb",
    "James": "Jas", "I Peter": "1Pet", "II Peter": "2Pet", "I John": "1John",
    "II John": "2John", "III John": "3John", "Jude": "Jude", "Revelation of John": "Rev",
}

OT_BOOKS = list(SCROLLMAPPER_TO_OSIS.values())[:39]
NT_BOOKS = list(SCROLLMAPPER_TO_OSIS.values())[39:]

TAGNT_TO_OSIS = {
    "Mat": "Matt", "Mrk": "Mark", "Luk": "Luke", "Jhn": "John", "Act": "Acts",
    "Rom": "Rom", "1Co": "1Cor", "2Co": "2Cor", "Gal": "Gal", "Eph": "Eph",
    "Php": "Phil", "Col": "Col", "1Th": "1Thess", "2Th": "2Thess", "1Ti": "1Tim",
    "2Ti": "2Tim", "Tit": "Titus", "Phm": "Phlm", "Heb": "Heb", "Jas": "Jas",
    "1Pe": "1Pet", "2Pe": "2Pet", "1Jn": "1John", "2Jn": "2John", "3Jn": "3John",
    "Jud": "Jude", "Rev": "Rev",
}

BRENTON_TO_OSIS = {
    "GEN": "Gen", "EXO": "Exod", "LEV": "Lev", "NUM": "Num", "DEU": "Deut",
    "JOS": "Josh", "JDG": "Judg", "RUT": "Ruth", "1SA": "1Sam", "2SA": "2Sam",
    "1KI": "1Kgs", "2KI": "2Kgs", "1CH": "1Chr", "2CH": "2Chr", "EZR": "Ezra",
    "NEH": "Neh", "ESG": "Esth", "JOB": "Job", "PSA": "Ps", "PRO": "Prov",
    "ECC": "Eccl", "SOL": "Song", "ISA": "Isa", "JER": "Jer", "LAM": "Lam",
    "EZE": "Ezek", "DNG": "Dan", "HOS": "Hos", "JOE": "Joel", "AMO": "Amos",
    "OBA": "Obad", "JON": "Jonah", "MIC": "Mic", "NAH": "Nah", "HAB": "Hab",
    "ZEP": "Zeph", "HAG": "Hag", "ZEC": "Zech", "MAL": "Mal",
}

SWETE_Canonical_FILES = {
    "01.Genesis.txt": "Gen",
    "02.Exodus.txt": "Exod",
    "03.Leviticus.txt": "Lev",
    "04.Numeri.txt": "Num",
    "05.Deuteronomium.txt": "Deut",
    "06.Josue.txt": "Josh",
    "08.Judices.txt": "Judg",
    "10.Ruth.txt": "Ruth",
    "11.Regnorum_I.txt": "1Sam",
    "12.Regnorum_II.txt": "2Sam",
    "13.Regnorum_III.txt": "1Kgs",
    "14.Regnorum_IV.txt": "2Kgs",
    "15.Paralipomenon_I.txt": "1Chr",
    "16.Paralipomenon_II.txt": "2Chr",
    "18.Esdras_B.txt": "Ezra_Neh",  # 1-10 -> Ezra, 11-23 -> Neh (ch - 10)
    "19.Esther.txt": "Esth",
    "27.Psalmi.txt": "Ps",
    "29.Proverbia.txt": "Prov",
    "31.Canticum.txt": "Song",
    "32.Job.txt": "Job",
    "36.Osee.txt": "Hos",
    "37.Amos.txt": "Amos",
    "38.Michaeas.txt": "Mic",
    "39.Joel.txt": "Joel",
    "40.Abdias.txt": "Obad",
    "41.Jonas.txt": "Jonah",
    "42.Nahum.txt": "Nah",
    "43.Habacuc.txt": "Hab",
    "44.Sophonias.txt": "Zeph",
    "45.Aggaeus.txt": "Hag",
    "46.Zacharias.txt": "Zech",
    "47.Malachias.txt": "Mal",
    "48.Isaias.txt": "Isa",
    "49.Jeremias.txt": "Jer",
    "51.Threni_seu_Lamentationes.txt": "Lam",
    "53.Ezechiel.txt": "Ezek",
    "57.Daniel_Theodotionis_versio.txt": "Dan",
}

NAVES_TO_OSIS = {
    "GEN": "Gen", "EXO": "Exod", "LEV": "Lev", "NUM": "Num", "DEU": "Deut",
    "JOS": "Josh", "JDG": "Judg", "RUT": "Ruth", "1SA": "1Sam", "2SA": "2Sam",
    "1KI": "1Kgs", "2KI": "2Kgs", "1CH": "1Chr", "2CH": "2Chr", "EZR": "Ezra",
    "NEH": "Neh", "EST": "Esth", "JOB": "Job", "PSA": "Ps", "PRO": "Prov",
    "ECC": "Eccl", "SNG": "Song", "SOL": "Song", "ISA": "Isa", "JER": "Jer",
    "LAM": "Lam", "EZK": "Ezek", "EZE": "Ezek", "DAN": "Dan", "HOS": "Hos",
    "JOL": "Joel", "JOE": "Joel", "AMO": "Amos", "OBA": "Obad", "JON": "Jonah",
    "MIC": "Mic", "NAM": "Nah", "NAH": "Nah", "HAB": "Hab", "ZEP": "Zeph",
    "HAG": "Hag", "ZEC": "Zech", "MAL": "Mal", "MAT": "Matt", "MRK": "Mark",
    "LUK": "Luke", "JHN": "John", "ACT": "Acts", "ROM": "Rom", "1CO": "1Cor",
    "2CO": "2Cor", "GAL": "Gal", "EPH": "Eph", "PHP": "Phil", "COL": "Col",
    "1TH": "1Thess", "2TH": "2Thess", "1TI": "1Tim", "2TI": "2Tim", "TIT": "Titus",
    "PHM": "Phlm", "HEB": "Heb", "JAS": "Jas", "1PE": "1Pet", "2PE": "2Pet",
    "1JN": "1John", "1JHN": "1John", "2JN": "2John", "3JN": "3John", "JUD": "Jude",
    "REV": "Rev",
}


def fetch_cached(url: str, filename: str, binary: bool = False):
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / filename
    if not path.exists():
        print(f"Downloading {filename} from {url} ...")
        r = requests.get(url, headers=HEADERS, timeout=60)
        r.raise_for_status()
        if binary:
            path.write_bytes(r.content)
        else:
            path.write_text(r.text, encoding="utf-8")
    return path.read_bytes() if binary else path.read_text(encoding="utf-8")


def clean_hebrew(text: str) -> str:
    """
    Hebrew preprocessing per task specification:
    - replace maqaf (U+05BE) with a space
    - remove sof pasuq (U+05C3) and paseq (U+05C0)
    - strip niqqud and cantillation marks (Unicode U+0591-U+05C7)
    - collapse whitespace
    """
    text = text.replace("\u05be", " ")
    text = text.replace("/", "")
    # Strip U+0591 to U+05C7 (cantillation, niqqud, paseq, sof pasuq, nun hafukha)
    text = re.sub(r"[\u0591-\u05c7]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def clean_greek_nfc(text: str) -> str:
    """NFC-normalize Greek text."""
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def strip_greek_accents(text: str) -> str:
    """NFD-decompose, remove combining diacritics (U+0300-U+036F), NFC-normalize."""
    nfd = unicodedata.normalize("NFD", text)
    stripped = "".join(ch for ch in nfd if not (0x0300 <= ord(ch) <= 0x036F))
    return unicodedata.normalize("NFC", stripped)


def normalize_greek_token(token: str) -> str:
    """Lowercase, strip punctuation and diacritics for dictionary lookup."""
    t = strip_greek_accents(token).lower()
    t = re.sub(r"[^\u0370-\u03ff\u1f00-\u1fff]", "", t)
    return t


def process_scrollmapper_csv(csv_name: str) -> dict[str, str]:
    url = f"https://raw.githubusercontent.com/scrollmapper/bible_databases/master/formats/csv/{csv_name}"
    text = fetch_cached(url, csv_name)
    reader = csv.DictReader(io.StringIO(text))
    verses = {}
    for row in reader:
        book = SCROLLMAPPER_TO_OSIS.get(row["Book"])
        if not book:
            continue
        ch = int(row["Chapter"])
        v = int(row["Verse"])
        t = row["Text"].strip()
        if t:
            verses[f"{book}.{ch}.{v}"] = t
    return verses


def process_brenton() -> tuple[dict[str, str], dict[str, int]]:
    content = fetch_cached(
        "https://ebible.org/Scriptures/eng-Brenton_vpl.zip",
        "eng-Brenton_vpl.zip",
        binary=True,
    )
    z = zipfile.ZipFile(io.BytesIO(content))
    raw_lines = z.read("eng-Brenton_vpl.txt").decode("utf-8").splitlines()
    verses = {}
    stats = {"total_lines": len(raw_lines), "deuterocanonical_lines": 0, "subverse_dropped": 0}
    for line in raw_lines:
        if not line.strip():
            continue
        parts = line.split(" ", 2)
        if len(parts) < 3:
            continue
        b_code, cv, txt = parts[0], parts[1], parts[2].strip()
        if b_code not in BRENTON_TO_OSIS:
            stats["deuterocanonical_lines"] += 1
            continue
        osis_book = BRENTON_TO_OSIS[b_code]
        # Handle Esther 1:1s in Brenton which corresponds to canonical Esth.1.1
        if b_code == "ESG" and cv == "1:1s":
            cv = "1:1"
        elif b_code == "ESG" and cv == "1:1":
            # In Brenton, ESG 1:1..1:1r is Addition A (prologue)
            stats["subverse_dropped"] += 1
            continue
        m = re.match(r"^(\d+):(\d+)$", cv)
        if not m:
            stats["subverse_dropped"] += 1
            continue
        ch, v = int(m.group(1)), int(m.group(2))
        if b_code == "EZR" and ch > 10:
            # EZR 11..23 in eng-Brenton_vpl.txt duplicates NEH 1..13 (Esdras B)
            stats["ezra_11_23_duplicate_neh_skipped"] = stats.get("ezra_11_23_duplicate_neh_skipped", 0) + 1
            continue
        if txt:
            verses[f"{osis_book}.{ch}.{v}"] = txt
    return verses, stats


def process_swete_lxx() -> tuple[dict[str, str], dict[str, str], dict[str, int]]:
    verses_Tokens = defaultdict(list)
    stats = {"canonical_files": len(SWETE_Canonical_FILES), "non_standard_vers_tokens": 0}
    for fn, osis_target in SWETE_Canonical_FILES.items():
        url = f"https://raw.githubusercontent.com/nathans/lxx-swete/master/data/{fn}"
        raw = fetch_cached(url, f"swete_{fn}")
        for line in raw.splitlines():
            if not line.strip():
                continue
            parts = line.split(None, 1)
            if len(parts) < 2:
                continue
            ref, word = parts[0], parts[1].strip()
            ref_parts = ref.split(".")
            if len(ref_parts) != 3:
                stats["non_standard_vers_tokens"] += 1
                continue
            _, ch_s, v_s = ref_parts
            if not (ch_s.isdigit() and v_s.isdigit()):
                stats["non_standard_vers_tokens"] += 1
                continue
            ch, v = int(ch_s), int(v_s)
            if v == 0 or ch == 0:
                stats["non_standard_vers_tokens"] += 1
                continue
            if osis_target == "Ezra_Neh":
                if ch <= 10:
                    osis_book = "Ezra"
                else:
                    osis_book = "Neh"
                    ch = ch - 10
            else:
                osis_book = osis_target
            verses_Tokens[f"{osis_book}.{ch}.{v}"].append(word)

    verses_nfc = {}
    verses_unacc = {}
    for osis_id, toks in verses_Tokens.items():
        joined = clean_greek_nfc(" ".join(toks))
        verses_nfc[osis_id] = joined
        verses_unacc[osis_id] = strip_greek_accents(joined)
    return verses_nfc, verses_unacc, stats


def process_greek_nt_and_lexicon(
    lxx_verses: dict[str, str]
) -> tuple[dict[str, str], dict[str, str], dict[str, list[str]], dict[str, list[str]]]:
    """
    Process STEPBible TAGNT (SBLGNT) for Greek NT text + Strong's numbers,
    and build a Strong's/lemma mapping for Swete LXX using TAGNT + TBESG + LXX-Strongs.
    """
    nt_tokens = defaultdict(list)
    nt_strongs = defaultdict(list)
    lemma_to_strongs = {}
    wordform_to_strongs = {}

    # 1. Load TBESG lexicon to map Greek lemmas -> Gxxxx Strong's numbers
    tbesg_url = "https://raw.githubusercontent.com/STEPBible/STEPBible-Data/master/Lexicons/TBESG%20-%20Translators%20Brief%20lexicon%20of%20Extended%20Strongs%20for%20Greek%20-%20STEPBible.org%20CC%20BY.txt"
    tbesg_text = fetch_cached(tbesg_url, "TBESG.txt")
    for line in tbesg_text.splitlines():
        if not line.startswith("G"):
            continue
        cols = line.split("\t")
        if len(cols) >= 4:
            strong_code = re.sub(r"[A-Za-z]+$", "", cols[0].strip())  # e.g. G0001
            greek_lemmas = cols[3].strip()
            for g_lem in greek_lemmas.split(","):
                norm_lem = normalize_greek_token(g_lem)
                if norm_lem and norm_lem not in lemma_to_strongs:
                    lemma_to_strongs[norm_lem] = strong_code

    # 2. Load TAGNT (Mat-Jhn and Act-Rev)
    for idx, part in enumerate([
        "TAGNT%20Mat-Jhn%20-%20Translators%20Amalgamated%20Greek%20NT%20-%20STEPBible.org%20CC-BY.txt",
        "TAGNT%20Act-Rev%20-%20Translators%20Amalgamated%20Greek%20NT%20-%20STEPBible.org%20CC-BY.txt",
    ]):
        url = f"https://raw.githubusercontent.com/STEPBible/STEPBible-Data/master/Translators%20Amalgamated%20OT%2BNT/{part}"
        raw = fetch_cached(url, f"TAGNT_{idx+1}.txt")
        for line in raw.splitlines():
            if not line or line.startswith("#") or "\t" not in line:
                continue
            cols = line.split("\t")
            if len(cols) < 6:
                continue
            ref_col = cols[0]
            m = re.match(r"^([1-3]?[A-Za-z]+)\.(\d+)\.(\d+)#", ref_col)
            if not m:
                continue
            editions = cols[5]
            # Keep words present in SBLGNT ("SBL" or "NKO" standard text)
            if "SBL" not in editions and "=NKO" not in ref_col:
                continue
            b_code, ch, v = m.group(1), int(m.group(2)), int(m.group(3))
            osis_book = TAGNT_TO_OSIS.get(b_code)
            if not osis_book:
                continue
            osis_id = f"{osis_book}.{ch}.{v}"
            # Greek word is before ' (' in cols[1]
            grk_word = cols[1].split(" (")[0].strip()
            nt_tokens[osis_id].append(grk_word)

            # Strong's number in cols[3], e.g. G0976=N-NSF
            strong_match = re.findall(r"G\d{4}", cols[3])
            lemma_str = cols[4].split("=")[0].strip() if "=" in cols[4] else ""
            norm_lem = normalize_greek_token(lemma_str)
            norm_wf = normalize_greek_token(grk_word)

            if strong_match:
                sc = strong_match[0]
                # Normalise zero-padded Strong's like G0976
                nt_strongs[osis_id].append(sc)
                if norm_lem:
                    lemma_to_strongs[norm_lem] = sc
                if norm_wf:
                    wordform_to_strongs[norm_wf] = sc
            elif norm_lem and norm_lem in lemma_to_strongs:
                nt_strongs[osis_id].append(lemma_to_strongs[norm_lem])

    # 3. Also load lxxmorph-rc.zip to map LXX inflected wordforms -> Greek lemmas -> Strong's numbers
    lxxmorph_bytes = fetch_cached(
        "https://raw.githubusercontent.com/SalitaNgDiyos/LXX-Strongs-and-RMA-Codes/master/lxxmorph-rc.zip",
        "lxxmorph-rc.zip",
        binary=True,
    )
    z = zipfile.ZipFile(io.BytesIO(lxxmorph_bytes))
    lxxmorph_txt = z.read("lxxmorph-rc.ot").decode("utf-8", errors="replace")
    for m in re.finditer(r"<wt>([^<]+)<WT[^>]+l=\"([^\"]+)\"", lxxmorph_txt):
        wf, lem = m.group(1), m.group(2)
        n_wf = normalize_greek_token(wf)
        n_lem = normalize_greek_token(lem)
        if n_wf and n_lem:
            sc = lemma_to_strongs.get(n_lem, f"LEM_{n_lem}")
            if n_wf not in wordform_to_strongs:
                wordform_to_strongs[n_wf] = sc

    nt_nfc = {}
    nt_unacc = {}
    for osis_id, toks in nt_tokens.items():
        joined = clean_greek_nfc(" ".join(toks))
        nt_nfc[osis_id] = joined
        nt_unacc[osis_id] = strip_greek_accents(joined)

    # Map Swete LXX verses to Strong's/Lemma IDs
    lxx_strongs = {}
    for osis_id, text in lxx_verses.items():
        s_list = []
        for tok in text.split():
            n_wf = normalize_greek_token(tok)
            if not n_wf:
                continue
            sc = wordform_to_strongs.get(n_wf) or lemma_to_strongs.get(n_wf) or f"WF_{n_wf}"
            s_list.append(sc)
        lxx_strongs[osis_id] = s_list

    return nt_nfc, nt_unacc, dict(nt_strongs), lxx_strongs


def process_hebrew_wlc() -> tuple[dict[str, str], dict[str, list[str]], dict[str, int]]:
    """
    Download and parse all 39 OT XML files from openscriptures/morphhb (WLC).
    Extract consonantal Hebrew text (per spec) and Strong's numbers per verse.
    """
    verses_hbo = {}
    strongs_hbo = {}
    stats = {"books": 0, "verses": 0}
    ns = {"osis": "http://www.bibletechnologies.net/2003/OSIS/namespace"}

    for book in OT_BOOKS:
        url = f"https://raw.githubusercontent.com/openscriptures/morphhb/master/wlc/{book}.xml"
        xml_text = fetch_cached(url, f"wlc_{book}.xml")
        root = ET.fromstring(xml_text)
        stats["books"] += 1
        for verse_el in root.findall(".//osis:verse", ns):
            osis_id = verse_el.attrib.get("osisID")
            if not osis_id:
                continue
            words = []
            s_nums = []
            for child in verse_el:
                tag = child.tag.split("}")[-1]
                if tag == "w":
                    w_text = "".join(child.itertext())
                    words.append(w_text)
                    lemma_attr = child.attrib.get("lemma", "")
                    # Extract numeric Strong's numbers, e.g. "b/7225" -> "H7225", "1254 a" -> "H1254"
                    for num in re.findall(r"\d+", lemma_attr):
                        s_nums.append(f"H{int(num):04d}")
                elif tag == "seg":
                    seg_type = child.attrib.get("type", "")
                    if "maqqef" in seg_type:
                        words.append(" ")
            raw_joined = " ".join(words)
            cleaned = clean_hebrew(raw_joined)
            if cleaned:
                verses_hbo[osis_id] = cleaned
                strongs_hbo[osis_id] = s_nums
                stats["verses"] += 1

    return verses_hbo, strongs_hbo, stats


def process_naves_topics(valid_osis: set[str]) -> dict[str, list[str]]:
    url = "https://raw.githubusercontent.com/BradyStephenson/bible-data/main/NavesTopicalDictionary.csv"
    text = fetch_cached(url, "NavesTopicalDictionary.csv")
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    topics = {}
    # Regex matching BOOK CH:V(-V|,V)* (; CH:V)*
    book_pattern = "|".join( sorted(NAVES_TO_OSIS.keys(), key=len, reverse=True) )
    ref_re = re.compile(rf"\b({book_pattern})\s+([0-9:,\-\s;]+)")

    for row in reader:
        subj = row["subject"].strip()
        entry = row["entry"]
        osis_set = []
        seen = set()
        for m in ref_re.finditer(entry):
            b_code = m.group(1)
            osis_book = NAVES_TO_OSIS[b_code]
            rest = m.group(2)
            current_ch = None
            for chunk in re.split(r"[;\s]+", rest):
                chunk = chunk.strip(",")
                if not chunk:
                    continue
                if ":" in chunk:
                    ch_str, v_part = chunk.split(":", 1)
                    if not ch_str.isdigit():
                        continue
                    current_ch = int(ch_str)
                else:
                    v_part = chunk
                if current_ch is None:
                    continue
                for v_item in v_part.split(","):
                    v_item = v_item.strip()
                    if "-" in v_item:
                        bounds = v_item.split("-", 1)
                        if bounds[0].isdigit() and bounds[1].isdigit():
                            for v_num in range(int(bounds[0]), int(bounds[1]) + 1):
                                oid = f"{osis_book}.{current_ch}.{v_num}"
                                if oid in valid_osis and oid not in seen:
                                    seen.add(oid)
                                    osis_set.append(oid)
                    elif v_item.isdigit():
                        oid = f"{osis_book}.{current_ch}.{int(v_item)}"
                        if oid in valid_osis and oid not in seen:
                            seen.add(oid)
                            osis_set.append(oid)
        if osis_set:
            topics[subj] = osis_set
    return topics


def expand_osis_range(ref_str: str) -> list[str]:
    if "-" not in ref_str:
        return [ref_str]
    start, end = ref_str.split("-", 1)
    s_parts = start.split(".")
    e_parts = end.split(".")
    if len(s_parts) == 3 and len(e_parts) == 3 and s_parts[0] == e_parts[0] and s_parts[1] == e_parts[1]:
        try:
            v1, v2 = int(s_parts[2]), int(e_parts[2])
            return [f"{s_parts[0]}.{s_parts[1]}.{v}" for v in range(v1, v2 + 1)]
        except ValueError:
            return [start]
    return [start, end]


def process_cross_references() -> dict[str, dict[str, int]]:
    content = fetch_cached(
        "https://a.openbible.info/data/cross-references.zip",
        "cross-references.zip",
        binary=True,
    )
    z = zipfile.ZipFile(io.BytesIO(content))
    lines = z.read("cross_references.txt").decode("utf-8").splitlines()
    xrefs = defaultdict(dict)
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        from_v, to_v_raw, votes_s = parts[0].strip(), parts[1].strip(), parts[2].strip()
        try:
            votes = int(votes_s)
        except ValueError:
            continue
        for to_v in expand_osis_range(to_v_raw):
            if to_v != from_v:
                prev = xrefs[from_v].get(to_v, -999999)
                if votes > prev:
                    xrefs[from_v][to_v] = votes
    return dict(xrefs)


def save_json(obj, filename: str):
    PROC_DIR.mkdir(parents=True, exist_ok=True)
    path = PROC_DIR / filename
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    print(f"Saved {path} ({len(obj)} entries)")


def main():
    print("=== Step 1: Processing English (BSB) and Hungarian (Károli) ===")
    en_bsb = process_scrollmapper_csv("BSB.csv")
    hu_karoli = process_scrollmapper_csv("HunKar.csv")

    print("=== Step 2: Processing English Septuagint (Brenton) ===")
    en_brenton, brenton_stats = process_brenton()

    print("=== Step 3: Processing Ancient Greek Septuagint (Swete LXX) ===")
    grc_lxx, grc_lxx_unacc, swete_stats = process_swete_lxx()

    print("=== Step 4: Processing Ancient Greek NT (SBLGNT / TAGNT) & Strong's ===")
    grc_nt, grc_nt_unacc, strongs_grc_nt, strongs_grc_lxx = process_greek_nt_and_lexicon(grc_lxx)

    print("=== Step 5: Processing Biblical Hebrew (Westminster Leningrad Codex) ===")
    hbo_wlc, strongs_hbo, hbo_stats = process_hebrew_wlc()

    print("=== Step 6: Processing Nave's Topical Bible & OpenBible Cross-References ===")
    naves_topics = process_naves_topics(set(en_bsb.keys()))
    cross_refs = process_cross_references()

    # Compute versification pairing & dropped verse statistics
    en_ot_keys = {k for k in en_bsb if k.split(".")[0] in OT_BOOKS}
    en_nt_keys = {k for k in en_bsb if k.split(".")[0] in NT_BOOKS}

    pairs_info = {}
    pair_specs = [
        ("hu_en", set(hu_karoli.keys()), set(en_bsb.keys())),
        ("grc_nt_en", set(grc_nt.keys()), en_nt_keys),
        ("grc_lxx_en_brenton", set(grc_lxx.keys()), set(en_brenton.keys())),
        ("hbo_en", set(hbo_wlc.keys()), en_ot_keys),
    ]
    for name, keys_a, keys_b in pair_specs:
        shared = keys_a & keys_b
        only_a = keys_a - keys_b
        only_b = keys_b - keys_a
        by_book_a = defaultdict(int)
        for k in only_a:
            by_book_a[k.split(".")[0]] += 1
        by_book_b = defaultdict(int)
        for k in only_b:
            by_book_b[k.split(".")[0]] += 1
        pairs_info[name] = {
            "count_a": len(keys_a),
            "count_b": len(keys_b),
            "paired": len(shared),
            "dropped_from_a": len(only_a),
            "dropped_from_b": len(only_b),
            "top_dropped_books_a": dict(sorted(by_book_a.items(), key=lambda x: -x[1])[:8]),
            "top_dropped_books_b": dict(sorted(by_book_b.items(), key=lambda x: -x[1])[:8]),
        }

    stats = {
        "counts": {
            "en_bsb": len(en_bsb),
            "en_bsb_ot": len(en_ot_keys),
            "en_bsb_nt": len(en_nt_keys),
            "hu_karoli": len(hu_karoli),
            "en_brenton_canonical_ot": len(en_brenton),
            "grc_nt": len(grc_nt),
            "grc_lxx_canonical_ot": len(grc_lxx),
            "hbo_wlc": len(hbo_wlc),
            "naves_topics_total": len(naves_topics),
            "naves_topics_ge10": sum(1 for v in naves_topics.values() if len(v) >= 10),
            "cross_references_source_verses": len(cross_refs),
        },
        "brenton_stats": brenton_stats,
        "swete_stats": swete_stats,
        "hbo_stats": hbo_stats,
        "pairings": pairs_info,
    }

    save_json(en_bsb, "en_bsb.json")
    save_json(en_brenton, "en_brenton.json")
    save_json(hu_karoli, "hu_karoli.json")
    save_json(grc_nt, "grc_nt.json")
    save_json(grc_nt_unacc, "grc_nt_unaccented.json")
    save_json(grc_lxx, "grc_lxx.json")
    save_json(grc_lxx_unacc, "grc_lxx_unaccented.json")
    save_json(hbo_wlc, "hbo_wlc.json")
    save_json(strongs_hbo, "strongs_hbo.json")
    save_json(strongs_grc_nt, "strongs_grc_nt.json")
    save_json(strongs_grc_lxx, "strongs_grc_lxx.json")
    save_json(naves_topics, "naves_topics.json")
    save_json(cross_refs, "cross_references.json")
    save_json(stats, "dataset_stats.json")
    print("Done! Summary stats:")
    print(json.dumps(stats["counts"], indent=2))
    print(json.dumps(stats["pairings"], indent=2))


if __name__ == "__main__":
    main()
